"""Proceso RAG (condición B: LLM con documentación institucional).

Pasos:

1. ``prepare``: lee ``INGEST/sample.jsonl``, recupera ``top_k`` fragmentos de
   ``INDEX`` para cada relato y congela ``prompts.jsonl`` con los mensajes
   exactos, la consulta y los fragmentos recuperados.
2. ``generate``: llama a Ollama con el modelo primario y fallback, valida el
   JSON con Pydantic y escribe ``responses.jsonl`` y ``failed.jsonl``. Además,
   comprueba que cada elemento de ``supporting_evidence`` esté respaldado por
   algún fragmento recuperado.

Invariancia metodológica: ``SYSTEM_PROMPT`` y ``SCHEMA_BLOCK`` son los mismos
que en ``BASELINE`` (condición A). B solo añade ``INSTITUTIONAL_HEADER`` y los
fragmentos antes del esquema; no hay instrucciones específicas de B.
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional

from sources.baseline.prompt import (
    INSTITUTIONAL_HEADER,
    SCHEMA_BLOCK,
    SYSTEM_PROMPT,
    build_messages,
)
from sources.baseline.schemas import SCHEMA_VERSION, GuidanceResponse
from sources.common.common import logger, processControl, writeLog
from sources.common.llm_client import LLMClientError, generate_json
from sources.common.paths import (
    atomic_write_json,
    atomic_write_jsonl,
    ensure_dir,
    process_dir,
    read_json,
    read_jsonl,
)
from sources.common.provenance import environment_snapshot, sha256_file, sha256_json, utc_now
from sources.common.utils import sha256 as sha256_text
from sources.rag import domain_routing
from sources.rag.retriever import Retriever

DEFAULTS: dict[str, Any] = {
    "condition": "B_with_rag",
    "temperature": 0.0,
    "max_tokens": 900,
    "num_ctx": 8192,
    "think": False,
    "timeout": 300.0,
    "keep_alive": "5m",
    "max_retries": 1,
    "host": "http://localhost:11434",
    "top_k": 4,
    "candidate_k": 40,
    "max_per_document": 2,
    "min_score": None,
    "exclude_source_prefixes": [],
    "max_query_chars": 4000,
    "max_context_chars": 9000,
    "index_dir": None,
    "embedding_model": None,
    "retrieval_timeout": 60.0,
    "retrieval_max_retries": 2,
    "supporting_evidence_policy": "keep",
    "grounding_min_overlap": 0.8,
    "domain_routing": None,
}

STEPS: tuple[str, ...] = ("prepare", "generate")
RETRIEVAL_VERSION = 2


def _arg(name: str, default=None):
    args = processControl.args
    if args is None:
        return default
    if isinstance(args, dict):
        return args.get(name, default)
    return getattr(args, name, default)


def _config() -> dict[str, Any]:
    """Combina defaults, ``params.rag`` y ``defaults.llm``."""
    params = getattr(processControl, "parms", None) or {}
    rag_cfg = params.get("rag", {}) if isinstance(params, dict) else {}
    if not isinstance(rag_cfg, dict):
        raise ValueError("params.rag debe ser un objeto JSON.")

    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(rag_cfg)

    llm = (getattr(processControl, "defaults", None) or {}).get("llm", {})
    cfg["primary_model"] = cfg.get("primary_model") or llm.get("primary_model")
    if cfg.get("fallback_model") is None:
        cfg["fallback_model"] = llm.get("fallback_model", [])
    if isinstance(cfg["fallback_model"], str):
        cfg["fallback_model"] = [cfg["fallback_model"]]
    cfg["fallback_model"] = [m for m in cfg["fallback_model"] if m]

    if not cfg["primary_model"]:
        raise ValueError(
            "No hay modelo primario: define params.rag.primary_model o "
            "defaults.llm.primary_model."
        )
    if cfg["condition"] != "B_with_rag":
        raise ValueError("Este proceso implementa solo la condición 'B_with_rag'.")
    if cfg["supporting_evidence_policy"] not in {"keep", "clear_ungrounded"}:
        raise ValueError(
            "supporting_evidence_policy debe ser 'keep' o 'clear_ungrounded'."
        )

    cfg["top_k"] = int(cfg["top_k"])
    cfg["candidate_k"] = int(cfg["candidate_k"])
    if cfg["top_k"] <= 0:
        raise ValueError("params.rag.top_k debe ser > 0.")
    if cfg["candidate_k"] < cfg["top_k"]:
        raise ValueError("params.rag.candidate_k debe ser >= top_k.")
    if cfg.get("max_per_document") is not None:
        cfg["max_per_document"] = int(cfg["max_per_document"])
        if cfg["max_per_document"] <= 0:
            raise ValueError("params.rag.max_per_document debe ser > 0 o null.")
    cfg["max_query_chars"] = int(cfg["max_query_chars"])
    cfg["max_context_chars"] = int(cfg["max_context_chars"])
    cfg["grounding_min_overlap"] = float(cfg["grounding_min_overlap"])
    if not 0.0 <= cfg["grounding_min_overlap"] <= 1.0:
        raise ValueError("grounding_min_overlap debe estar entre 0 y 1.")
    if cfg.get("min_score") is not None:
        cfg["min_score"] = float(cfg["min_score"])
    prefixes = cfg.get("exclude_source_prefixes") or []
    if isinstance(prefixes, str):
        prefixes = [prefixes]
    if not isinstance(prefixes, list):
        raise ValueError("exclude_source_prefixes debe ser una lista de prefijos.")
    cfg["exclude_source_prefixes"] = [str(prefix) for prefix in prefixes if str(prefix)]
    cfg["domain_routing"] = domain_routing.ensure_config(cfg.get("domain_routing"))
    return cfg


def _limit(cfg: dict) -> Optional[int]:
    value = _arg("limit")
    if value is None:
        value = cfg.get("limit")
    if value is None:
        return None
    value = int(value)
    if value <= 0:
        raise ValueError("--limit debe ser un entero positivo.")
    return value


def _client(cfg: dict) -> dict:
    return {
        "host": cfg["host"],
        "timeout": float(cfg["timeout"]),
        "keep_alive": cfg["keep_alive"],
        "max_retries": int(cfg["max_retries"]),
        "primary_model": cfg["primary_model"],
        "fallback_models": cfg["fallback_model"],
        "temperature": float(cfg["temperature"]),
        "max_tokens": int(cfg["max_tokens"]),
        "num_ctx": int(cfg["num_ctx"]),
        "think": bool(cfg["think"]),
    }


def _resolve_dir(raw: Any, *, default: Path) -> Path:
    if not raw:
        return default
    path = Path(str(raw)).expanduser()
    return path if path.is_absolute() else Path.cwd() / path


def _paths(cfg: dict[str, Any]) -> dict[str, Path]:
    out_dir = process_dir("RAG")
    index_dir = _resolve_dir(cfg.get("index_dir"), default=process_dir("INDEX"))
    return {
        "out_dir": out_dir,
        "sample": process_dir("INGEST") / "sample.jsonl",
        "index_dir": index_dir,
        "prompts": out_dir / "prompts.jsonl",
        "responses": out_dir / "responses.jsonl",
        "failed": out_dir / "failed.jsonl",
        "manifest": out_dir / "manifest.json",
    }


def _load_manifest(path: Path) -> dict:
    manifest = read_json(path)
    return manifest if isinstance(manifest, dict) else {}


def _save_manifest(path: Path, manifest: dict) -> None:
    manifest["updated_at"] = utc_now()
    atomic_write_json(path, manifest)


def _selected_steps() -> list[str]:
    requested = _arg("step")
    if requested is None:
        return list(STEPS)
    requested = str(requested).strip().lower()
    if requested not in STEPS:
        raise ValueError(
            f"Paso desconocido: {requested!r}. Pasos válidos: {', '.join(STEPS)}"
        )
    return [requested]


def _index_fingerprint(index_dir: Path) -> str:
    parts: dict[str, str] = {}
    for name in ("index.faiss", "embeddings.npy", "chunk_ids.json", "chunks.jsonl"):
        path = index_dir / name
        if path.is_file():
            parts[name] = sha256_file(path)
    if not parts:
        raise FileNotFoundError(
            f"No hay artefactos de índice en {index_dir}. Ejecuta antes: "
            "python main.py --proc INDEX --subject default"
        )
    return sha256_json(parts)


def _prepare_fingerprint(
    sample_path: Path,
    index_dir: Path,
    cfg: dict,
    limit: Optional[int],
) -> str:
    return sha256_json(
        {
            "sample_sha256": sha256_file(sample_path),
            "index": _index_fingerprint(index_dir),
            "condition": cfg["condition"],
            "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
            "schema_block_sha256": sha256_text(SCHEMA_BLOCK),
            "institutional_header_sha256": sha256_text(INSTITUTIONAL_HEADER),
            "schema_version": SCHEMA_VERSION,
            "retrieval_version": RETRIEVAL_VERSION,
            "top_k": cfg["top_k"],
            "candidate_k": cfg["candidate_k"],
            "max_per_document": cfg["max_per_document"],
            "min_score": cfg["min_score"],
            "exclude_source_prefixes": list(cfg.get("exclude_source_prefixes") or []),
            "max_query_chars": cfg["max_query_chars"],
            "max_context_chars": cfg["max_context_chars"],
            "embedding_model": cfg.get("embedding_model"),
            "domain_routing": domain_routing.config_fingerprint(cfg["domain_routing"]),
            "limit": limit,
        }
    )


def build_query(text: str, max_chars: int) -> str:
    """Construye la consulta de recuperación a partir del relato.

    Los relatos pueden ser muy largos (varios miles de caracteres). Se toma
    la cabeza y la cola hasta ``max_chars`` para conservar tanto el contexto
    como la petición de ayuda, que suele aparecer al final.
    """
    text = str(text or "").strip()
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    head = max_chars // 2
    tail = max_chars - head
    return f"{text[:head].rstrip()}\n...\n{text[-tail:].lstrip()}"


def _retrieval_record(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": chunk.get("chunk_id"),
        "score": round(float(chunk.get("score") or 0.0), 6),
        "document_id": chunk.get("document_id"),
        "source_id": chunk.get("source_id"),
        "title": chunk.get("title"),
        "article_number": chunk.get("article_number"),
        "support_domain": list(chunk.get("support_domain") or []),
        "geographic_scope": chunk.get("geographic_scope"),
        "url": chunk.get("url"),
    }


def format_context(
    retrieved: list[dict[str, Any]],
    max_chars: int,
) -> str:
    """Formatea los fragmentos recuperados para el bloque documental.

    Cada fragmento se presenta con su fuente, emisor, ámbito, artículo y URL
    para que el modelo pueda citar y distinguir el alcance territorial.
    """
    blocks: list[str] = []
    used = 0
    for position, chunk in enumerate(retrieved, start=1):
        header = [f"[DOC {position}] {chunk.get('source_id')} — {chunk.get('title')}"]
        if chunk.get("issuer"):
            header.append(f"Emisor: {chunk['issuer']}")
        if chunk.get("geographic_scope"):
            header.append(f"Ámbito: {chunk['geographic_scope']}")
        if chunk.get("article_number"):
            header.append(f"Artículo: {chunk['article_number']}")
        if chunk.get("url"):
            header.append(f"URL: {chunk['url']}")
        body = str(chunk.get("content") or "").strip()
        block = "\n".join(header) + "\n\n" + body
        if used + len(block) > max_chars:
            if blocks:
                break
            block = block[:max_chars]
        blocks.append(block)
        used += len(block) + 2
    return "\n\n".join(blocks)


def select_diverse(
    candidates: list[dict[str, Any]],
    *,
    top_k: int,
    max_per_document: int | None,
) -> list[dict[str, Any]]:
    """Selecciona ``top_k`` fragmentos limitando cuántos vienen de un documento.

    Evita que un documento muy largo (p. ej. un protocolo de cientos de miles
    de caracteres) copie el contexto entero y desplace a fuentes más
    específicas para la necesidad del relato. ``candidates`` debe venir
    ordenado por score descendente.
    """
    selected: list[dict[str, Any]] = []
    per_document: dict[str, int] = {}
    for chunk in candidates:
        document_id = str(chunk.get("document_id"))
        if max_per_document is not None and per_document.get(document_id, 0) >= max_per_document:
            continue
        selected.append(chunk)
        per_document[document_id] = per_document.get(document_id, 0) + 1
        if len(selected) >= top_k:
            break
    return selected


def _generate_context(
    retriever: Retriever,
    post_text: str,
    cfg: dict,
) -> tuple[str, list[dict[str, Any]], str, dict[str, Any]]:
    query = build_query(post_text, cfg["max_query_chars"])
    candidates = retriever.search(
        query,
        top_k=cfg["candidate_k"],
        min_score=cfg.get("min_score"),
        exclude_source_prefixes=cfg.get("exclude_source_prefixes") or [],
    )
    routing_cfg = cfg["domain_routing"]
    routing: dict[str, Any] = {"enabled": bool(routing_cfg["enabled"])}
    if routing_cfg["enabled"]:
        detected = domain_routing.detect_domains(post_text, routing_cfg)
        domain_candidates: dict[str, list[dict[str, Any]]] = {}
        for name in detected:
            domain_candidates[name] = retriever.search(
                query,
                top_k=max(5, int(routing_cfg.get("reserve_slots", 1)) * 3),
                support_domains=routing_cfg["domains"][name]["support_domains"],
                exclude_source_prefixes=cfg.get("exclude_source_prefixes") or [],
            )
        retrieved, reservations = domain_routing.select_with_routing(
            candidates,
            detected=detected,
            cfg=routing_cfg,
            domain_candidates=domain_candidates,
            top_k=cfg["top_k"],
            max_per_document=cfg.get("max_per_document"),
        )
        routing["detected"] = detected
        routing["reserved"] = reservations
    else:
        retrieved = select_diverse(
            candidates,
            top_k=cfg["top_k"],
            max_per_document=cfg.get("max_per_document"),
        )
    context = format_context(retrieved, cfg["max_context_chars"])
    return query, retrieved, context, routing


def _prepare(
    paths: dict[str, Path],
    cfg: dict,
    manifest: dict,
    *,
    force: bool,
    limit: Optional[int],
    retriever: Retriever | None = None,
) -> None:
    sample_path = paths["sample"]
    if not sample_path.exists():
        raise FileNotFoundError(
            f"No existe {sample_path}. Ejecuta antes: "
            "python main.py --proc INGEST --subject default"
        )

    cfg["domain_routing"] = domain_routing.ensure_config(cfg.get("domain_routing"))
    fingerprint = _prepare_fingerprint(sample_path, paths["index_dir"], cfg, limit)
    previous = (manifest.get("steps", {}).get("prepare") or {}).get("fingerprint")
    if not force and paths["prompts"].exists() and previous == fingerprint:
        writeLog("info", logger, f"⏭️  prepare ya hecho: {paths['prompts']}")
        return

    posts = read_jsonl(sample_path)
    posts.sort(key=lambda post: post["post_id"])
    if limit is not None:
        posts = posts[:limit]

    if retriever is None:
        retriever = Retriever(
            paths["index_dir"],
            model=cfg.get("embedding_model"),
            timeout=float(cfg["retrieval_timeout"]),
            keep_alive=cfg["keep_alive"],
            max_retries=int(cfg["retrieval_max_retries"]),
        )

    prompts: list[dict[str, Any]] = []
    empty_retrieval = 0
    routed_prompts = 0
    for post in posts:
        query, retrieved, context, routing = _generate_context(
            retriever,
            post["text"],
            cfg,
        )
        if not retrieved:
            empty_retrieval += 1
        if routing.get("reserved"):
            routed_prompts += 1
        messages = build_messages(post["text"], context or None)
        prompts.append(
            {
                "post_id": post["post_id"],
                "category_original": post.get("category_original"),
                "category_group": post.get("category_group"),
                "chars": post.get("chars"),
                "text_sha256": post.get("text_sha256"),
                "condition": cfg["condition"],
                "messages": messages,
                "prompt_sha256": sha256_json(messages),
                "query": query,
                "query_sha256": sha256_text(query),
                "query_chars": len(query),
                "retrieved": [_retrieval_record(chunk) for chunk in retrieved],
                "domain_routing": routing,
                "context": context,
                "context_chars": len(context),
                "context_sha256": sha256_text(context),
            }
        )

    atomic_write_jsonl(paths["prompts"], prompts)
    manifest.setdefault("inputs", {})["sample"] = {
        "path": str(sample_path),
        "sha256": sha256_file(sample_path),
        "rows": len(posts),
    }
    manifest.setdefault("inputs", {})["index"] = {
        "path": str(paths["index_dir"]),
        "fingerprint": _index_fingerprint(paths["index_dir"]),
        "top_k": cfg["top_k"],
        "candidate_k": cfg["candidate_k"],
        "max_per_document": cfg["max_per_document"],
        "min_score": cfg["min_score"],
    }
    manifest.setdefault("steps", {})["prepare"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "count": len(prompts),
        "limit": limit,
        "condition": cfg["condition"],
        "top_k": cfg["top_k"],
        "candidate_k": cfg["candidate_k"],
        "max_per_document": cfg["max_per_document"],
        "min_score": cfg["min_score"],
        "exclude_source_prefixes": list(cfg.get("exclude_source_prefixes") or []),
        "max_query_chars": cfg["max_query_chars"],
        "max_context_chars": cfg["max_context_chars"],
        "empty_retrieval": empty_retrieval,
        "retrieval_version": RETRIEVAL_VERSION,
        "domain_routing": {
            "enabled": cfg["domain_routing"]["enabled"],
            "max_domains": cfg["domain_routing"]["max_domains"],
            "reserve_slots": cfg["domain_routing"]["reserve_slots"],
            "domains": list(cfg["domain_routing"]["domains"]),
            "prompts_with_reservation": routed_prompts,
        },
        "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
        "schema_version": SCHEMA_VERSION,
    }
    writeLog(
        "info",
        logger,
        f"✅ prompts.jsonl: {len(prompts)} prompts de B con {cfg['top_k']} "
        f"fragmentos cada uno ({empty_retrieval} sin recuperación, "
        f"{routed_prompts} con hueco de dominio).",
    )


def _normalize_for_match(text: str) -> str:
    """Normaliza texto para comparar evidencia con el contexto."""
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-z0-9ñü ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def strip_citation_prefix(text: str) -> str:
    """Quita la etiqueta de fuente que el modelo añade a una cita.

    Acepta formas como ``[DOC 1] ...``, ``DOC 1: ...`` o
    ``GC-001 — Título: ...``. La cita útil es el texto que sigue.
    """
    text = re.sub(
        r"^\s*\[?\s*DOC\s*\d+\s*\]?\s*[:\-–—]?\s*",
        "",
        str(text or ""),
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"^\s*[A-Z]{2,}-\d+(?:-doc-\d+)?\s*[—–-][^:\n]{0,160}:\s*",
        "",
        text,
    )
    return text.strip()


def _evidence_supported(
    evidence: str,
    chunk_normalized: str,
    threshold: float,
) -> tuple[bool, float]:
    """Comprueba si una cita está en un fragmento o lo parafrasea mucho."""
    normalized = _normalize_for_match(evidence)
    if len(normalized) < 20 or not chunk_normalized:
        return False, 0.0
    if normalized in chunk_normalized:
        return True, 1.0
    tokens = {token for token in normalized.split() if len(token) >= 4}
    if not tokens:
        return False, 0.0
    chunk_tokens = set(chunk_normalized.split())
    overlap = len(tokens & chunk_tokens) / len(tokens)
    return overlap >= threshold, overlap


def check_grounding(
    evidence: list[str],
    retrieved: list[dict[str, Any]],
    chunks_by_id: dict[str, dict[str, Any]],
    threshold: float = 0.8,
) -> dict[str, Any]:
    """Verifica que cada cita esté respaldada por algún fragmento recuperado."""
    if not evidence:
        return {
            "ok": True,
            "threshold": threshold,
            "evidence_count": 0,
            "grounded_count": 0,
            "ungrounded": [],
            "matched_chunk_ids": [],
            "details": [],
        }

    normalized_chunks = [
        (
            record.get("chunk_id"),
            _normalize_for_match(
                (chunks_by_id.get(str(record.get("chunk_id"))) or {}).get("content", "")
            ),
        )
        for record in retrieved
    ]

    ungrounded: list[str] = []
    matched: list[str] = []
    details: list[dict[str, Any]] = []
    for item in evidence:
        quote = strip_citation_prefix(item)
        hits: list[str] = []
        best = 0.0
        for chunk_id, chunk_normalized in normalized_chunks:
            supported, overlap = _evidence_supported(quote, chunk_normalized, threshold)
            best = max(best, overlap)
            if supported:
                hits.append(str(chunk_id))
        if hits:
            matched.extend(hits)
        else:
            ungrounded.append(item)
        details.append(
            {
                "evidence": item,
                "quote": quote,
                "grounded": bool(hits),
                "best_overlap": round(best, 3),
                "chunk_ids": hits,
            }
        )

    return {
        "ok": not ungrounded,
        "threshold": threshold,
        "evidence_count": len(evidence),
        "grounded_count": len(evidence) - len(ungrounded),
        "ungrounded": ungrounded,
        "matched_chunk_ids": sorted(set(matched)),
        "details": details,
    }


def _apply_condition_b(
    obj: GuidanceResponse,
    prompt: dict[str, Any],
    cfg: dict,
    chunks_by_id: dict[str, dict[str, Any]],
) -> tuple[GuidanceResponse, list[str], dict[str, Any], bool, list[str]]:
    """Aplica la política de evidencia de B y devuelve el diagnóstico."""
    raw_evidence = list(obj.supporting_evidence)
    grounding = check_grounding(
        raw_evidence,
        list(prompt.get("retrieved") or []),
        chunks_by_id,
        cfg["grounding_min_overlap"],
    )
    # En B siempre hay documentación; la violación de política solo aplica si
    # el prompt se congeló sin contexto y el modelo aun así declara evidencia.
    violation = bool(raw_evidence) and not str(prompt.get("context") or "").strip()

    cleared: list[str] = []
    if cfg["supporting_evidence_policy"] == "clear_ungrounded" and grounding["ungrounded"]:
        ungrounded = {_normalize_for_match(item) for item in grounding["ungrounded"]}
        kept: list[str] = []
        for item in obj.supporting_evidence:
            if _normalize_for_match(item) in ungrounded:
                cleared.append(item)
            else:
                kept.append(item)
        obj.supporting_evidence = kept

    return obj, raw_evidence, grounding, violation, cleared


def _chunks_by_id(index_dir: Path) -> dict[str, dict[str, Any]]:
    path = index_dir / "chunks.jsonl"
    if not path.is_file():
        return {}
    return {row["chunk_id"]: row for row in read_jsonl(path)}


def _generate(
    paths: dict[str, Path],
    cfg: dict,
    manifest: dict,
    *,
    force: bool,
    limit: Optional[int],
) -> None:
    if not paths["prompts"].exists():
        raise FileNotFoundError(
            f"No existe {paths['prompts']}. Ejecuta antes: "
            "python main.py --proc RAG --subject default --step prepare"
        )

    prompts = read_jsonl(paths["prompts"])
    prompts.sort(key=lambda prompt: prompt["post_id"])
    if limit is not None:
        prompts = prompts[:limit]

    client = _client(cfg)
    responses = {row["post_id"]: row for row in read_jsonl(paths["responses"])}
    failures = {row["post_id"]: row for row in read_jsonl(paths["failed"])}
    chunks_by_id = _chunks_by_id(paths["index_dir"])

    fingerprint = sha256_json(
        {
            "prompts_sha256": sha256_file(paths["prompts"]),
            "condition": cfg["condition"],
            "client": client,
            "supporting_evidence_policy": cfg["supporting_evidence_policy"],
            "grounding_min_overlap": cfg["grounding_min_overlap"],
        }
    )

    generated = skipped = 0
    evidence_cleared = 0
    violations = 0
    ungrounded_rows = 0
    ungrounded_total = 0

    for prompt in prompts:
        post_id = prompt["post_id"]
        current = responses.get(post_id)
        if (
            not force
            and current
            and current.get("prompt_sha256") == prompt["prompt_sha256"]
            and current.get("condition") == cfg["condition"]
            and current.get("evidence_policy") == cfg["supporting_evidence_policy"]
        ):
            skipped += 1
            continue

        try:
            out = generate_json(
                client,
                prompt["messages"],
                validator=GuidanceResponse.model_validate,
            )
            obj = GuidanceResponse.model_validate(out["data"])
            obj, raw_evidence, grounding, violation, cleared = _apply_condition_b(
                obj, prompt, cfg, chunks_by_id
            )

            responses[post_id] = {
                "post_id": post_id,
                "prompt_sha256": prompt["prompt_sha256"],
                "condition": cfg["condition"],
                "evidence_policy": cfg["supporting_evidence_policy"],
                "response": obj.model_dump(),
                "raw": out["raw"],
                "raw_supporting_evidence": raw_evidence,
                "retrieved": prompt.get("retrieved") or [],
                "grounding": grounding,
                "ungrounded_evidence": grounding["ungrounded"],
                "evidence_policy_violation": violation,
                "evidence_cleared": cleared,
                "model": out["model"],
                "attempts": out["attempts"],
                "latency_s": out["latency_s"],
                "eval_count": out.get("eval_count"),
                "prompt_eval_count": out.get("prompt_eval_count"),
                "generated_at": utc_now(),
                "schema_version": SCHEMA_VERSION,
            }
            failures.pop(post_id, None)
            generated += 1
            evidence_cleared += len(cleared)
            violations += int(violation)
            if not grounding["ok"]:
                ungrounded_rows += 1
                ungrounded_total += len(grounding["ungrounded"])
                writeLog(
                    "warning",
                    logger,
                    f"⚠️  {post_id}: {len(grounding['ungrounded'])} cita(s) sin "
                    "respaldo documental (marcadas).",
                )
            writeLog(
                "info",
                logger,
                f"✅ {post_id} ({prompt.get('category_group')}) — "
                f"{out['model']} — {out['latency_s']}s",
            )
        except (LLMClientError, ValueError, json.JSONDecodeError) as exc:
            failures[post_id] = {
                "post_id": post_id,
                "prompt_sha256": prompt["prompt_sha256"],
                "condition": cfg["condition"],
                "error": str(exc),
                "generated_at": utc_now(),
            }
            writeLog("error", logger, f"❌ {post_id}: {exc}")

        atomic_write_jsonl(
            paths["responses"], [responses[k] for k in sorted(responses)]
        )
        atomic_write_jsonl(paths["failed"], [failures[k] for k in sorted(failures)])

    selected_rows = [responses[p["post_id"]] for p in prompts if p["post_id"] in responses]
    selected_failures = [failures[p["post_id"]] for p in prompts if p["post_id"] in failures]
    total_violations = sum(
        1 for row in selected_rows if row.get("evidence_policy_violation")
    )
    total_cleared = sum(len(row.get("evidence_cleared") or []) for row in selected_rows)
    models = sorted({row["model"] for row in selected_rows if row.get("model")})
    with_evidence = sum(
        1 for row in selected_rows if (row.get("grounding") or {}).get("evidence_count")
    )

    manifest.setdefault("steps", {})["generate"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "selected": len(prompts),
        "generated": generated,
        "skipped": skipped,
        "failed": len(selected_failures),
        "responses_total": len(selected_rows),
        "models": models,
        "condition": cfg["condition"],
        "evidence_policy": cfg["supporting_evidence_policy"],
        "responses_with_evidence": with_evidence,
        "ungrounded_responses": ungrounded_rows,
        "ungrounded_evidence": ungrounded_total,
        "evidence_policy_violations": total_violations,
        "evidence_cleared": total_cleared,
        "run_evidence_cleared": evidence_cleared,
        "run_ungrounded_rows": ungrounded_rows,
        "run_violations": violations,
        "limit": limit,
    }

    writeLog(
        "info",
        logger,
        f"✅ generate: {generated} generados, {skipped} reutilizados, "
        f"{len(selected_failures)} fallidos; {ungrounded_rows} con citas sin "
        "respaldo.",
    )
    if total_violations:
        writeLog(
            "warning",
            logger,
            f"{total_violations}/{len(selected_rows)} respuestas de B declaran "
            "evidencia sin documentación en el prompt.",
        )
    if not selected_rows and selected_failures:
        raise RuntimeError("No se generó ninguna respuesta; revisa failed.jsonl.")


def run() -> None:
    """Punto de entrada del proceso RAG."""
    cfg = _config()
    paths = _paths(cfg)
    limit = _limit(cfg)

    writeLog("info", logger, "-" * 60)
    writeLog(
        "info",
        logger,
        f"🚀 [START] RAG ({cfg['condition']}) — "
        f"{cfg['primary_model']} → {cfg['fallback_model']}",
    )
    writeLog("info", logger, f"   sample:  {paths['sample']}")
    writeLog("info", logger, f"   index:   {paths['index_dir']}")
    writeLog("info", logger, f"   output:  {paths['out_dir']}")
    writeLog(
        "info",
        logger,
        f"   top_k:   {cfg['top_k']} de {cfg['candidate_k']} candidatos "
        f"(máx. {cfg['max_per_document']} por documento, "
        f"min_score={cfg['min_score']}, contexto ≤ {cfg['max_context_chars']} chars)",
    )
    if limit is not None:
        writeLog("info", logger, f"   limit:   {limit}")

    if _arg("dry_run", False):
        meta = read_json(paths["index_dir"] / "index.json") or {}
        if not meta:
            raise FileNotFoundError(
                f"No existe {paths['index_dir'] / 'index.json'}. Ejecuta antes INDEX."
            )
        writeLog("info", logger, "[dry-run] configuración resuelta; no se ejecuta nada.")
        writeLog(
            "info",
            logger,
            f"[dry-run] índice: {meta.get('vectors')} vectores, dim "
            f"{meta.get('dimension')}, modelo {meta.get('embedding_model')}",
        )
        return

    ensure_dir(paths["out_dir"])
    manifest = _load_manifest(paths["manifest"])
    manifest.setdefault("project", (processControl.config or {}).get("project", "violencia"))
    manifest.setdefault("proc", "RAG")
    manifest.setdefault("subject", _arg("subject"))
    manifest.setdefault("condition", cfg["condition"])
    manifest.setdefault("created_at", utc_now())
    manifest["rag"] = {
        **{key: value for key, value in cfg.items() if key != "domain_routing"},
        "domain_routing": domain_routing.config_fingerprint(cfg["domain_routing"]),
    }
    manifest["provenance"] = environment_snapshot()

    steps = _selected_steps()
    writeLog("info", logger, f"   pasos: {', '.join(steps)}")
    force = bool(_arg("force", False))

    if "prepare" in steps:
        _prepare(paths, cfg, manifest, force=force, limit=limit)
    if "generate" in steps:
        _generate(paths, cfg, manifest, force=force, limit=limit)

    _save_manifest(paths["manifest"], manifest)
    writeLog("info", logger, "✅ [DONE] RAG")


__all__ = [
    "DEFAULTS",
    "STEPS",
    "build_query",
    "check_grounding",
    "format_context",
    "run",
    "select_diverse",
    "strip_citation_prefix",
]
