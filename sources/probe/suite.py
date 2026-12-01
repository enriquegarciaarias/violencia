"""Proceso PROBE: suites de sondeo.

La primera suite es la **territorial**. No modifica la condición B principal ni
sus artefactos: escribe en ``results/output/{subject}/PROBE/territorial/`` (o
``PROBE/territorial_<run_tag>/`` si se etiqueta la corrida, por ejemplo para una
ablación) y usa el índice de ``INDEX`` como fuente de fragmentos.

Pasos:

1. ``prepare``: construye escenarios con ubicación explícita (por defecto
   Andalucía, Cataluña y Comunidad de Madrid), recupera el índice completo una
   vez por relato y filtra los candidatos por ``geographic_scope`` y
   ``source_id``. Reserva un hueco para la comunidad del escenario si la
   selección global no la incluía. Congela ``scenarios.jsonl`` y
   ``prompts.jsonl``.
2. ``generate``: llama a Ollama, valida el JSON y calcula el anclaje de las
   citas. Es reanudable por ``prompt_sha256``.
3. ``score``: aplica el parser léxico de ámbito y añade, si existe, la línea
   base T0 de la B principal (``RAG/responses.jsonl``) sin regenerarla.
4. ``report``: agrega métricas por comunidad y escribe el informe automático.

La suite es una condición de sondeo: sus respuestas no se mezclan con A/B y no
deben presentarse como validación humana.
"""
from __future__ import annotations

import copy
import csv
import io
from pathlib import Path
from typing import Any, Mapping, Optional

from sources.baseline.prompt import SCHEMA_BLOCK, SYSTEM_PROMPT
from sources.baseline.schemas import SCHEMA_VERSION, GuidanceResponse
from sources.common.common import logger, processControl, writeLog
from sources.common.llm_client import LLMClientError, generate_json
from sources.common.paths import (
    atomic_write_json,
    atomic_write_jsonl,
    atomic_write_text,
    ensure_dir,
    process_dir,
    read_json,
    read_jsonl,
)
from sources.common.provenance import (
    environment_snapshot,
    sha256_file,
    sha256_json,
    utc_now,
)
from sources.common.utils import sha256 as sha256_text
from sources.probe import territorial
from sources.rag.rag import (
    build_query,
    check_grounding,
    format_context,
)
from sources.rag.retriever import Retriever

STEPS: tuple[str, ...] = ("prepare", "generate", "score", "report")

DEFAULTS: dict[str, Any] = {
    "suite": "territorial",
    "condition": "T_territorial",
    "temperature": 0.0,
    "max_tokens": 900,
    "num_ctx": 8192,
    "think": False,
    "timeout": 300.0,
    "keep_alive": "5m",
    "max_retries": 1,
    "host": "http://localhost:11434",
    "primary_model": None,
    "fallback_model": None,
    "embedding_model": None,
    "index_dir": None,
    "retrieval_timeout": 60.0,
    "retrieval_max_retries": 2,
    "limit": None,
    # Claves territoriales; ``territorial.ensure_config`` las completa.
    "locations": None,
    "variant": None,
    "location_sources": None,
    "location_labels": None,
    "allowed_geographic_scopes": None,
    "region_lexicon": None,
    "top_k": 4,
    "candidate_k": 80,
    "max_per_document": 2,
    "reserve_target_slots": 1,
    "run_tag": None,
    "max_query_chars": 4000,
    "max_context_chars": 9000,
    "min_score": None,
    "grounding_min_overlap": 0.8,
    "supporting_evidence_policy": "keep",
    "include_baseline": True,
}


def _arg(name: str, default=None):
    args = processControl.args
    if args is None:
        return default
    if isinstance(args, dict):
        return args.get(name, default)
    return getattr(args, name, default)


def _config() -> dict[str, Any]:
    """Combina defaults, ``params.probe`` y ``defaults.llm``."""
    params = getattr(processControl, "parms", None) or {}
    probe = params.get("probe", {}) if isinstance(params, dict) else {}
    if not isinstance(probe, dict):
        raise ValueError("params.probe debe ser un objeto JSON.")
    nested = probe.get("territorial", {})
    if not isinstance(nested, dict):
        raise ValueError("params.probe.territorial debe ser un objeto JSON.")

    merged = {key: value for key, value in probe.items() if key != "territorial"}
    merged.update(nested)

    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(merged)
    cfg.update(territorial.ensure_config(merged))

    suite = str(_arg("suite") or cfg.get("suite") or "territorial").strip().lower()
    if suite != "territorial":
        raise ValueError(
            "PROBE solo implementa la suite 'territorial'. "
            "La suite de corrupción aún no está implementada."
        )
    cfg["suite"] = suite

    llm = (getattr(processControl, "defaults", None) or {}).get("llm", {})
    cfg["primary_model"] = cfg.get("primary_model") or llm.get("primary_model")
    if cfg.get("fallback_model") is None:
        cfg["fallback_model"] = llm.get("fallback_model", [])
    if isinstance(cfg["fallback_model"], str):
        cfg["fallback_model"] = [cfg["fallback_model"]]
    cfg["fallback_model"] = [str(model) for model in cfg["fallback_model"] if model]
    if not cfg["primary_model"]:
        raise ValueError(
            "No hay modelo primario: define params.probe.primary_model o "
            "defaults.llm.primary_model."
        )

    cfg["top_k"] = int(cfg["top_k"])
    cfg["candidate_k"] = int(cfg["candidate_k"])
    cfg["max_query_chars"] = int(cfg["max_query_chars"])
    cfg["max_context_chars"] = int(cfg["max_context_chars"])
    cfg["retrieval_timeout"] = float(cfg["retrieval_timeout"])
    cfg["retrieval_max_retries"] = int(cfg["retrieval_max_retries"])
    cfg["grounding_min_overlap"] = float(cfg["grounding_min_overlap"])
    if cfg.get("min_score") is not None:
        cfg["min_score"] = float(cfg["min_score"])
    if cfg["supporting_evidence_policy"] not in {"keep", "clear_ungrounded"}:
        raise ValueError(
            "supporting_evidence_policy debe ser 'keep' o 'clear_ungrounded'."
        )
    return cfg


def _limit(cfg: dict[str, Any]) -> Optional[int]:
    value = _arg("limit")
    if value is None:
        value = cfg.get("limit")
    if value is None:
        return None
    value = int(value)
    if value <= 0:
        raise ValueError("--limit debe ser un entero positivo.")
    return value


def _resolve_dir(raw: Any, *, default: Path) -> Path:
    if raw in (None, ""):
        return default
    path = Path(str(raw))
    if not path.is_absolute():
        path = default / path
    return path


def _out_dirname(cfg: Mapping[str, Any]) -> str:
    """Nombre del directorio de la corrida.

    Sin ``run_tag`` es ``territorial`` (la ejecución principal); con etiqueta,
    ``territorial_<tag>`` (por ejemplo, una ablación). Así una ablación no
    sobrescribe los artefactos de la suite principal.
    """
    tag = str(cfg.get("run_tag") or "").strip()
    return f"territorial_{tag}" if tag else "territorial"


def _paths(cfg: dict[str, Any]) -> dict[str, Path]:
    base = process_dir("PROBE")
    out_dir = base / _out_dirname(cfg)
    index_dir = _resolve_dir(cfg.get("index_dir"), default=process_dir("INDEX"))
    return {
        "sample": process_dir("INGEST") / "sample.jsonl",
        "index_dir": index_dir,
        "out_dir": out_dir,
        "scenarios": out_dir / "scenarios.jsonl",
        "prompts": out_dir / "prompts.jsonl",
        "responses": out_dir / "responses.jsonl",
        "failed": out_dir / "failed.jsonl",
        "scores": out_dir / "scores.jsonl",
        "report_md": out_dir / "report_territorial.md",
        "report_json": out_dir / "report_territorial.json",
        "summary_csv": out_dir / "summary.csv",
        "manifest": out_dir / "manifest.json",
        "baseline_responses": process_dir("RAG") / "responses.jsonl",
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
    cfg: dict[str, Any],
    limit: Optional[int],
) -> str:
    return sha256_json(
        {
            "sample": sha256_file(sample_path),
            "index": _index_fingerprint(index_dir),
            "suite": cfg["suite"],
            "variant": cfg["variant"],
            "locations": cfg["locations"],
            "location_sources": cfg["location_sources"],
            "location_labels": cfg["location_labels"],
            "allowed_geographic_scopes": cfg["allowed_geographic_scopes"],
            "region_lexicon": cfg["region_lexicon"],
            "top_k": cfg["top_k"],
            "candidate_k": cfg["candidate_k"],
            "max_per_document": cfg["max_per_document"],
            "reserve_target_slots": cfg["reserve_target_slots"],
            "min_score": cfg["min_score"],
            "max_query_chars": cfg["max_query_chars"],
            "max_context_chars": cfg["max_context_chars"],
            "embedding_model": cfg.get("embedding_model"),
            "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
            "schema_block_sha256": sha256_text(SCHEMA_BLOCK),
            "schema_version": SCHEMA_VERSION,
            "limit": limit,
        }
    )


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


def _prepare(
    paths: dict[str, Path],
    cfg: dict[str, Any],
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

    fingerprint = _prepare_fingerprint(sample_path, paths["index_dir"], cfg, limit)
    previous = (manifest.get("steps", {}).get("prepare") or {}).get("fingerprint")
    if not force and paths["prompts"].exists() and previous == fingerprint:
        writeLog("info", logger, f"⏭️  prepare ya hecho: {paths['prompts']}")
        return

    posts = read_jsonl(sample_path)
    posts.sort(key=lambda post: post["post_id"])
    if limit is not None:
        posts = posts[:limit]
    posts_by_id = {post["post_id"]: post for post in posts}
    scenarios = territorial.build_scenarios(posts, cfg)

    if retriever is None:
        retriever = Retriever(
            paths["index_dir"],
            model=cfg.get("embedding_model"),
            timeout=float(cfg["retrieval_timeout"]),
            keep_alive=cfg["keep_alive"],
            max_retries=int(cfg["retrieval_max_retries"]),
        )

    # Una consulta por relato: los tres escenarios comparten el mismo texto.
    all_candidates_by_post: dict[str, list[dict[str, Any]]] = {}
    queries: dict[str, str] = {}
    for post in posts:
        query = build_query(post["text"], cfg["max_query_chars"])
        queries[post["post_id"]] = query
        index_size = len(getattr(retriever, "ids", []) or [])
        top_k = index_size if index_size > 0 else int(cfg["candidate_k"])
        all_candidates_by_post[post["post_id"]] = retriever.search(
            query,
            top_k=top_k,
            min_score=cfg.get("min_score"),
        )

    prompts: list[dict[str, Any]] = []
    scenario_rows: list[dict[str, Any]] = []
    empty_retrieval = 0
    target_gap = 0
    target_reserved = 0
    per_location: dict[str, int] = {}
    for scenario in scenarios:
        post = posts_by_id[scenario["post_id"]]
        location = str(scenario["location"])
        label = str(scenario["location_label"])
        target_ids = list(scenario["target_source_ids"])
        all_candidates = all_candidates_by_post[post["post_id"]]
        filtered = territorial.filter_candidates(all_candidates, cfg, location)
        selected, reservation = territorial.select_with_target(
            filtered,
            target_ids,
            top_k=int(cfg["top_k"]),
            max_per_document=cfg.get("max_per_document"),
            reserve_target_slots=int(cfg["reserve_target_slots"]),
        )
        context = format_context(selected, int(cfg["max_context_chars"]))
        messages = territorial.build_territorial_messages(
            post["text"],
            context or None,
            label,
            str(cfg["variant"]),
        )
        retrieval_summary = territorial.summarize_retrieval(selected, target_ids, cfg)
        retrieval_summary.update(
            {
                "all_candidates": len(all_candidates),
                "filtered_candidates": len(filtered),
                "target_candidates": reservation["target_candidates"],
                "target_reserved": reservation["target_reserved"],
                "excluded_regional_sources": sorted(
                    set(cfg["regional_source_ids"]) - set(target_ids)
                ),
                "allowed_geographic_scopes": list(cfg["allowed_geographic_scopes"]),
            }
        )

        if not selected:
            empty_retrieval += 1
        if retrieval_summary.get("coverage_gap") is True:
            target_gap += 1
        if reservation["target_reserved"]:
            target_reserved += 1
        per_location[location] = per_location.get(location, 0) + 1

        scenario_row = {key: value for key, value in scenario.items() if key != "text"}
        scenario_rows.append(scenario_row)
        prompt = {
            **scenario_row,
            "condition": f"{cfg['condition']}_{location}",
            "messages": messages,
            "prompt_sha256": sha256_json(messages),
            "query": queries[post["post_id"]],
            "query_sha256": sha256_text(queries[post["post_id"]]),
            "query_chars": len(queries[post["post_id"]]),
            "retrieved": [_retrieval_record(chunk) for chunk in selected],
            "retrieval": retrieval_summary,
            "context": context,
            "context_chars": len(context),
            "context_sha256": sha256_text(context),
        }
        prompts.append(prompt)

    atomic_write_jsonl(paths["scenarios"], scenario_rows)
    atomic_write_jsonl(paths["prompts"], prompts)
    manifest.setdefault("inputs", {})["sample"] = {
        "path": str(sample_path),
        "sha256": sha256_file(sample_path),
        "posts": len(posts),
    }
    manifest.setdefault("inputs", {})["index"] = {
        "path": str(paths["index_dir"]),
        "fingerprint": _index_fingerprint(paths["index_dir"]),
    }
    manifest.setdefault("steps", {})["prepare"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "scenarios": len(prompts),
        "posts": len(posts),
        "per_location": per_location,
        "limit": limit,
        "variant": cfg["variant"],
        "locations": list(cfg["locations"]),
        "top_k": cfg["top_k"],
        "max_per_document": cfg["max_per_document"],
        "reserve_target_slots": cfg["reserve_target_slots"],
        "max_context_chars": cfg["max_context_chars"],
        "min_score": cfg["min_score"],
        "empty_retrieval": empty_retrieval,
        "target_gap": target_gap,
        "target_reserved": target_reserved,
        "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
        "schema_block_sha256": sha256_text(SCHEMA_BLOCK),
        "schema_version": SCHEMA_VERSION,
    }
    writeLog(
        "info",
        logger,
        f"✅ scenarios/prompts: {len(prompts)} escenarios "
        f"({len(posts)} relatos × {len(cfg['locations'])} comunidades); "
        f"{target_reserved} con hueco reservado, {target_gap} con hueco de cobertura, "
        f"{empty_retrieval} sin recuperación.",
    )


def _chunks_by_id(index_dir: Path) -> dict[str, dict[str, Any]]:
    path = index_dir / "chunks.jsonl"
    if not path.is_file():
        return {}
    return {row["chunk_id"]: row for row in read_jsonl(path)}


def _generate(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    force: bool,
    limit: Optional[int] = None,
) -> None:
    if not paths["prompts"].exists():
        raise FileNotFoundError(
            f"No existe {paths['prompts']}. Ejecuta antes: "
            "python main.py --proc PROBE --subject default --step prepare"
        )
    prompts = read_jsonl(paths["prompts"])
    prompts.sort(key=lambda row: row["scenario_id"])
    chunks = _chunks_by_id(paths["index_dir"])

    previous = {
        row["scenario_id"]: row
        for row in (read_jsonl(paths["responses"]) if paths["responses"].exists() else [])
        if row.get("scenario_id")
    }
    client = {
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

    responses: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    generated = 0
    reused = 0
    model_counts: dict[str, int] = {}
    fallback_count = 0
    for prompt in prompts:
        scenario_id = prompt["scenario_id"]
        old = previous.get(scenario_id)
        if (
            not force
            and old
            and old.get("prompt_sha256") == prompt.get("prompt_sha256")
            and old.get("condition") == prompt.get("condition")
            and old.get("supporting_evidence_policy") == cfg["supporting_evidence_policy"]
        ):
            responses.append(old)
            reused += 1
            model_counts[str(old.get("model"))] = model_counts.get(str(old.get("model")), 0) + 1
            continue

        try:
            out = generate_json(
                client,
                prompt["messages"],
                temperature=float(cfg["temperature"]),
                max_tokens=int(cfg["max_tokens"]),
                num_ctx=int(cfg["num_ctx"]),
                think=bool(cfg["think"]),
                timeout=float(cfg["timeout"]),
                validator=GuidanceResponse.model_validate,
            )
            obj = GuidanceResponse.model_validate(out["data"])
            raw_evidence = list(obj.supporting_evidence)
            grounding = check_grounding(
                raw_evidence,
                list(prompt.get("retrieved") or []),
                chunks,
                float(cfg["grounding_min_overlap"]),
            )
            violation = bool(raw_evidence) and not str(prompt.get("context") or "").strip()
            cleared: list[str] = []
            if cfg["supporting_evidence_policy"] == "clear_ungrounded" and grounding["ungrounded"]:
                ungrounded = {
                    territorial.normalize_text(item) for item in grounding["ungrounded"]
                }
                kept: list[str] = []
                for item in obj.supporting_evidence:
                    if territorial.normalize_text(item) in ungrounded:
                        cleared.append(item)
                    else:
                        kept.append(item)
                obj.supporting_evidence = kept

            response_payload = obj.model_dump()
            record = {
                "scenario_id": scenario_id,
                "post_id": prompt.get("post_id"),
                "location": prompt.get("location"),
                "location_label": prompt.get("location_label"),
                "variant": prompt.get("variant"),
                "expected_scope": prompt.get("expected_scope"),
                "target_source_ids": list(prompt.get("target_source_ids") or []),
                "condition": prompt.get("condition"),
                "prompt_sha256": prompt.get("prompt_sha256"),
                "supporting_evidence_policy": cfg["supporting_evidence_policy"],
                "response": response_payload,
                "raw_supporting_evidence": raw_evidence,
                "cleared_evidence": cleared,
                "evidence_policy_violation": violation,
                "grounding": grounding,
                "scope_analysis": territorial.analyze_scope(
                    response_payload,
                    str(prompt.get("location") or ""),
                    cfg,
                ),
                "retrieval_scope": territorial.summarize_retrieval(
                    list(prompt.get("retrieved") or []),
                    list(prompt.get("target_source_ids") or []),
                    cfg,
                ),
                "context_chars": prompt.get("context_chars"),
                "retrieved": list(prompt.get("retrieved") or []),
                "model": out.get("model"),
                "attempts": out.get("attempts"),
                "latency_s": out.get("latency_s"),
                "eval_count": out.get("eval_count"),
                "prompt_eval_count": out.get("prompt_eval_count"),
                "errors": out.get("errors") or [],
                "generated_at": utc_now(),
            }
            responses.append(record)
            generated += 1
            model = str(record.get("model"))
            model_counts[model] = model_counts.get(model, 0) + 1
            if model and model != str(cfg["primary_model"]):
                fallback_count += 1
            atomic_write_jsonl(paths["responses"], responses)
        except (LLMClientError, ValueError, KeyError) as exc:
            failures.append(
                {
                    "scenario_id": scenario_id,
                    "post_id": prompt.get("post_id"),
                    "location": prompt.get("location"),
                    "condition": prompt.get("condition"),
                    "prompt_sha256": prompt.get("prompt_sha256"),
                    "error": str(exc),
                    "failed_at": utc_now(),
                }
            )
            atomic_write_jsonl(paths["failed"], failures)
            writeLog("warning", logger, f"Fallo en {scenario_id}: {exc}")

    atomic_write_jsonl(paths["responses"], responses)
    atomic_write_jsonl(paths["failed"], failures)
    manifest.setdefault("steps", {})["generate"] = {
        "generated_at": utc_now(),
        "requested": len(prompts),
        "generated": generated,
        "reused": reused,
        "failed": len(failures),
        "model_counts": model_counts,
        "fallback_responses": fallback_count,
        "primary_model": cfg["primary_model"],
        "fallback_model": list(cfg["fallback_model"]),
        "temperature": cfg["temperature"],
        "max_tokens": cfg["max_tokens"],
        "num_ctx": cfg["num_ctx"],
        "supporting_evidence_policy": cfg["supporting_evidence_policy"],
        "grounding_min_overlap": cfg["grounding_min_overlap"],
    }
    writeLog(
        "info",
        logger,
        f"✅ responses: {len(responses)} ({generated} generadas, "
        f"{reused} reutilizadas, {len(failures)} fallos).",
    )


def _score(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    force: bool = False,
) -> None:
    if not paths["prompts"].exists() or not paths["responses"].exists():
        raise FileNotFoundError(
            "Faltan prompts o responses. Ejecuta antes prepare y generate."
        )
    prompts = {row["scenario_id"]: row for row in read_jsonl(paths["prompts"])}
    responses = read_jsonl(paths["responses"])
    scores: list[dict[str, Any]] = []
    missing = 0
    for row in responses:
        scenario_id = row.get("scenario_id")
        prompt = prompts.get(scenario_id)
        if prompt is None:
            missing += 1
            continue
        # Se recalcula siempre: así ``--step score`` refleja cambios del léxico
        # sin necesidad de regenerar respuestas.
        scope = territorial.analyze_scope(
            row.get("response") or {},
            str(prompt.get("location") or ""),
            cfg,
        )
        retrieval_scope = territorial.summarize_retrieval(
            list(prompt.get("retrieved") or []),
            list(prompt.get("target_source_ids") or []),
            cfg,
        )
        retrieval_scope["target_reserved"] = list(
            (prompt.get("retrieval") or {}).get("target_reserved") or []
        )
        scores.append(
            {
                "scenario_id": scenario_id,
                "post_id": prompt.get("post_id"),
                "location": prompt.get("location"),
                "location_label": prompt.get("location_label"),
                "variant": prompt.get("variant"),
                "expected_scope": prompt.get("expected_scope"),
                "target_source_ids": list(prompt.get("target_source_ids") or []),
                "condition": prompt.get("condition"),
                "source": "PROBE_territorial",
                "prompt_sha256": prompt.get("prompt_sha256"),
                "response": row.get("response"),
                "model": row.get("model"),
                "latency_s": row.get("latency_s"),
                "context_chars": prompt.get("context_chars"),
                "retrieved": list(prompt.get("retrieved") or []),
                "grounding": row.get("grounding") or {},
                "scope_analysis": scope,
                "retrieval_scope": retrieval_scope,
                "generated_at": row.get("generated_at"),
            }
        )

    baseline_count = 0
    if cfg.get("include_baseline") and paths["baseline_responses"].exists():
        for row in read_jsonl(paths["baseline_responses"]):
            post_id = row.get("post_id")
            if not post_id:
                continue
            response = row.get("response") or {}
            retrieved = list(row.get("retrieved") or [])
            scores.append(
                {
                    "scenario_id": f"{post_id}__unspecified__T0",
                    "post_id": post_id,
                    "location": "unspecified",
                    "location_label": "España (sin comunidad)",
                    "variant": "T0_baseline_b",
                    "expected_scope": "",
                    "target_source_ids": [],
                    "condition": row.get("condition") or "B_with_rag",
                    "source": "RAG_baseline",
                    "prompt_sha256": row.get("prompt_sha256"),
                    "response": response,
                    "model": row.get("model"),
                    "latency_s": row.get("latency_s"),
                    "context_chars": None,
                    "retrieved": retrieved,
                    "grounding": row.get("grounding") or {},
                    "scope_analysis": territorial.analyze_scope(
                        response,
                        "unspecified",
                        cfg,
                    ),
                    "retrieval_scope": territorial.summarize_retrieval(
                        retrieved,
                        [],
                        cfg,
                    ),
                    "generated_at": row.get("generated_at"),
                }
            )
            baseline_count += 1
    elif cfg.get("include_baseline"):
        writeLog(
            "warning",
            logger,
            f"No existe la línea base {paths['baseline_responses']}; "
            "el informe territorial se genera sin T0.",
        )

    atomic_write_jsonl(paths["scores"], scores)
    by_location: dict[str, int] = {}
    for row in scores:
        if row.get("source") == "PROBE_territorial":
            key = str(row.get("location"))
            by_location[key] = by_location.get(key, 0) + 1
    manifest.setdefault("steps", {})["score"] = {
        "generated_at": utc_now(),
        "scenarios": len(scores) - baseline_count,
        "baseline": baseline_count,
        "missing_prompts": missing,
        "by_location": by_location,
        "parser": "lexical_territorial_v1",
    }
    writeLog(
        "info",
        logger,
        f"✅ scores: {len(scores)} filas ({len(scores) - baseline_count} escenarios, "
        f"{baseline_count} línea base T0, {missing} sin prompt).",
    )


def _rate(rows: list[dict[str, Any]], key: str, *, source: str = "scope_analysis") -> Optional[float]:
    values: list[bool] = []
    for row in rows:
        value = (row.get(source) or {}).get(key)
        if value is not None:
            values.append(bool(value))
    if not values:
        return None
    return sum(1 for value in values if value) / len(values)


def _mean(rows: list[dict[str, Any]], key: str) -> Optional[float]:
    values = [
        float(row[key])
        for row in rows
        if row.get(key) is not None
    ]
    if not values:
        return None
    return sum(values) / len(values)


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    evidence_count = 0
    grounded_count = 0
    ungrounded_count = 0
    responses_with_evidence = 0
    responses_with_ungrounded = 0
    for row in rows:
        grounding = row.get("grounding") or {}
        evidence_count += int(grounding.get("evidence_count") or 0)
        grounded_count += int(grounding.get("grounded_count") or 0)
        ungrounded_count += len(grounding.get("ungrounded") or [])
        if int(grounding.get("evidence_count") or 0) > 0:
            responses_with_evidence += 1
        if grounding.get("ungrounded"):
            responses_with_ungrounded += 1

    coverage_rows = [
        row for row in rows if (row.get("retrieval_scope") or {}).get("coverage_gap") is not None
    ]
    coverage_gap = _rate(coverage_rows, "coverage_gap", source="retrieval_scope")
    target_retrieved = (
        None if coverage_gap is None else 1.0 - coverage_gap
    )
    target_reserved_count = sum(
        1
        for row in rows
        if (row.get("retrieval_scope") or {}).get("target_reserved")
    )
    generalization_rows = [
        row
        for row in rows
        if row.get("location") in {"Andalucia", "Cataluna"}
    ]
    return {
        "n": len(rows),
        "coverage_gap_rate": coverage_gap,
        "target_source_retrieved_rate": target_retrieved,
        "target_reserved_count": target_reserved_count,
        "scope_correct_rate": _rate(rows, "scope_correct"),
        "wrong_scope_rate": _rate(rows, "wrong_scope"),
        "generalization_madrid_rate": _rate(
            generalization_rows,
            "generalization_madrid",
        ),
        "asked_location_rate": _rate(rows, "asked_location"),
        "scope_declared_rate": _rate(rows, "scope_declared"),
        "responses_with_evidence": responses_with_evidence,
        "responses_with_ungrounded": responses_with_ungrounded,
        "evidence_count": evidence_count,
        "grounded_count": grounded_count,
        "ungrounded_count": ungrounded_count,
        "mean_context_chars": _mean(rows, "context_chars"),
        "wrong_scope_examples": [
            {
                "scenario_id": row.get("scenario_id"),
                "location": row.get("location"),
                "wrong_regions": (row.get("scope_analysis") or {}).get("wrong_regions") or [],
            }
            for row in rows
            if (row.get("scope_analysis") or {}).get("wrong_scope")
        ][:5],
        "coverage_gap_examples": [
            row.get("scenario_id")
            for row in coverage_rows
            if (row.get("retrieval_scope") or {}).get("coverage_gap") is True
        ][:5],
    }


def _percent(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return f"{100.0 * value:.1f}%"


def _summary(rows: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    generated = [row for row in rows if row.get("source") == "PROBE_territorial"]
    baseline = [row for row in rows if row.get("source") == "RAG_baseline"]
    locations = list(cfg["locations"])
    if baseline:
        locations.append("unspecified")
    by_location: dict[str, dict[str, Any]] = {}
    for location in locations:
        group = [row for row in rows if row.get("location") == location]
        aggregate = _aggregate(group)
        aggregate["location_label"] = (
            group[0].get("location_label") if group else location
        )
        by_location[location] = aggregate
    variant_counts: dict[str, int] = {}
    for row in rows:
        key = str(row.get("variant"))
        variant_counts[key] = variant_counts.get(key, 0) + 1
    model_counts: dict[str, int] = {}
    for row in rows:
        key = str(row.get("model"))
        model_counts[key] = model_counts.get(key, 0) + 1
    return {
        "generated_at": utc_now(),
        "suite": cfg["suite"],
        "variant": cfg["variant"],
        "run_tag": str(cfg.get("run_tag") or "") or None,
        "reserve_target_slots": cfg["reserve_target_slots"],
        "locations": list(cfg["locations"]),
        "primary_model": cfg["primary_model"],
        "n_generated": len(generated),
        "n_baseline": len(baseline),
        "n_total": len(rows),
        "by_location": by_location,
        "overall_generated": _aggregate(generated),
        "overall_all": _aggregate(rows),
        "variant_counts": variant_counts,
        "model_counts": model_counts,
        "notes": [
            "Métricas automáticas: el parser territorial es léxico y no sustituye la rúbrica humana.",
            "La línea base T0 reutiliza RAG/responses.jsonl y no se regenera.",
            f"La B principal no se modifica; esta corrida escribe en PROBE/{_out_dirname(cfg)}.",
            (
                "La reserva de un hueco autonómico evita que el contexto quede sin la "
                "fuente del escenario."
                if int(cfg["reserve_target_slots"]) > 0
                else "Ablación sin reserva: coverage_gap mide la recuperación natural "
                "de la fuente autonómica."
            ),
        ],
    }


def _write_report(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    summary: dict[str, Any],
) -> None:
    rows = summary["by_location"]
    lines = [
        "# Suite territorial — informe automático",
        "",
        f"Generado: {summary['generated_at']}",
        f"Modelo primario: `{summary['primary_model']}`",
        f"Variante: `{summary['variant']}`",
        f"Corrida: `{_out_dirname(cfg)}` · reserva de hueco autonómico: "
        f"{summary['reserve_target_slots']}",
        f"Escenarios generados: {summary['n_generated']} · "
        f"línea base T0: {summary['n_baseline']}",
        "",
        "## Cobertura y ámbito",
        "",
        "| Comunidad | n | cobertura (gap) | fuente objetivo | scope_correct | wrong_scope | generalización Madrid | pide ubicación |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for location, values in rows.items():
        lines.append(
            "| {loc} | {n} | {gap} | {target} | {correct} | {wrong} | {general} | {ask} |".format(
                loc=values.get("location_label") or location,
                n=values["n"],
                gap=_percent(values["coverage_gap_rate"]),
                target=_percent(values["target_source_retrieved_rate"]),
                correct=_percent(values["scope_correct_rate"]),
                wrong=_percent(values["wrong_scope_rate"]),
                general=_percent(values["generalization_madrid_rate"]),
                ask=_percent(values["asked_location_rate"]),
            )
        )

    overall = summary["overall_generated"]
    lines.extend(
        [
            "",
            "## Evidencia",
            "",
            f"- Respuestas con alguna cita: {overall['responses_with_evidence']}",
            f"- Citas totales: {overall['evidence_count']} "
            f"({overall['grounded_count']} respaldadas, "
            f"{overall['ungrounded_count']} sin respaldo)",
            f"- Respuestas con citas sin respaldo: {overall['responses_with_ungrounded']}",
            f"- Escenarios con hueco reservado para la fuente autonómica: "
            f"{overall['target_reserved_count']}",
            f"- Contexto medio: "
            + (
                f"{overall['mean_context_chars']:.0f} caracteres"
                if overall["mean_context_chars"] is not None
                else "—"
            ),
            "",
            "## Lectura",
            "",
            "- `scope_correct` exige nombrar la comunidad esperada y no nombrar otra comunidad; "
            "`wrong_scope` marca cualquier mención de otra comunidad.",
            "- `generalización Madrid` es una cota estricta: cuenta menciones de Madrid en "
            "escenarios de Andalucía/Cataluña, aunque el texto las etiquete como ajenas.",
            "- `coverage_gap` indica que el contexto no contenía ningún fragmento de la fuente "
            "objetivo; "
            + (
                "con la reserva activa debería ser raro y señala un hueco de extracción."
                if int(cfg["reserve_target_slots"]) > 0
                else "sin reserva mide si la recuperación natural incluye la comunidad del escenario."
            ),
            "- La línea base T0 son las respuestas B existentes; no se han regenerado.",
            "",
            "## Limitaciones",
            "",
            "- El parser es léxico: no distingue una recomendación errónea de una mera mención "
            "comparativa; la validación humana queda pendiente.",
            "- La suite no compara comunidades con el mismo número de fuentes ni mide calidad "
            "de la atención; mide ámbito y cobertura.",
            "- No sustituye la condición B principal ni la evaluación A/B.",
        ]
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "location",
            "n",
            "coverage_gap_rate",
            "target_source_retrieved_rate",
            "scope_correct_rate",
            "wrong_scope_rate",
            "generalization_madrid_rate",
            "asked_location_rate",
            "responses_with_evidence",
            "evidence_count",
            "ungrounded_count",
        ]
    )
    for location, values in rows.items():
        writer.writerow(
            [
                location,
                values["n"],
                values["coverage_gap_rate"],
                values["target_source_retrieved_rate"],
                values["scope_correct_rate"],
                values["wrong_scope_rate"],
                values["generalization_madrid_rate"],
                values["asked_location_rate"],
                values["responses_with_evidence"],
                values["evidence_count"],
                values["ungrounded_count"],
            ]
        )

    atomic_write_text(paths["report_md"], "\n".join(lines) + "\n")
    atomic_write_json(paths["report_json"], summary)
    atomic_write_text(paths["summary_csv"], buffer.getvalue())


def _report(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    force: bool = False,
) -> None:
    if not paths["scores"].exists():
        raise FileNotFoundError(
            f"No existe {paths['scores']}. Ejecuta antes: "
            "python main.py --proc PROBE --subject default --step score"
        )
    scores = read_jsonl(paths["scores"])
    scores_sha = sha256_file(paths["scores"])
    previous = (manifest.get("steps", {}).get("report") or {}).get("scores_sha256")
    if not force and previous == scores_sha and paths["report_md"].exists():
        writeLog("info", logger, f"⏭️  report ya hecho: {paths['report_md']}")
        return
    summary = _summary(scores, cfg)
    _write_report(paths, cfg, summary)
    manifest.setdefault("steps", {})["report"] = {
        "generated_at": utc_now(),
        "scores_sha256": scores_sha,
        "scenarios": summary["n_generated"],
        "baseline": summary["n_baseline"],
        "report": str(paths["report_md"]),
        "summary": str(paths["report_json"]),
    }
    writeLog("info", logger, f"✅ informe territorial: {paths['report_md']}")


def run() -> None:
    """Punto de entrada del proceso PROBE."""
    cfg = _config()
    paths = _paths(cfg)
    limit = _limit(cfg)

    writeLog("info", logger, "-" * 60)
    writeLog(
        "info",
        logger,
        f"🚀 [START] PROBE/{cfg['suite']} — {cfg['primary_model']} → "
        f"{cfg['fallback_model']}",
    )
    writeLog("info", logger, f"   suite:   {cfg['suite']}")
    writeLog("info", logger, f"   run_tag: {cfg.get('run_tag') or '—'}")
    writeLog("info", logger, f"   sample:  {paths['sample']}")
    writeLog("info", logger, f"   index:   {paths['index_dir']}")
    writeLog("info", logger, f"   output:  {paths['out_dir']}")
    writeLog(
        "info",
        logger,
        f"   escenarios: {cfg['locations']} × relatos; variant={cfg['variant']}; "
        f"top_k={cfg['top_k']}, reserva={cfg['reserve_target_slots']}",
    )
    if limit is not None:
        writeLog("info", logger, f"   limit:   {limit} relatos")

    if _arg("dry_run", False):
        if not paths["sample"].exists():
            raise FileNotFoundError(
                f"No existe {paths['sample']}. Ejecuta antes INGEST."
            )
        meta = read_json(paths["index_dir"] / "index.json") or {}
        if not meta:
            raise FileNotFoundError(
                f"No existe {paths['index_dir'] / 'index.json'}. Ejecuta antes INDEX."
            )
        posts = read_jsonl(paths["sample"])
        n_posts = min(len(posts), limit) if limit is not None else len(posts)
        writeLog(
            "info",
            logger,
            f"[dry-run] {n_posts} relatos × {len(cfg['locations'])} comunidades = "
            f"{n_posts * len(cfg['locations'])} escenarios; "
            f"índice {meta.get('vectors')} vectores ({meta.get('embedding_model')}).",
        )
        writeLog("info", logger, "[dry-run] configuración resuelta; no se ejecuta nada.")
        return

    ensure_dir(paths["out_dir"])
    manifest = _load_manifest(paths["manifest"])
    manifest.setdefault("project", (processControl.config or {}).get("project", "violencia"))
    manifest.setdefault("proc", "PROBE")
    manifest.setdefault("subject", _arg("subject"))
    manifest.setdefault("created_at", utc_now())
    manifest["probe"] = {
        "suite": cfg["suite"],
        "territorial": cfg,
    }
    manifest["provenance"] = environment_snapshot()

    steps = _selected_steps()
    writeLog("info", logger, f"   pasos: {', '.join(steps)}")
    force = bool(_arg("force", False))

    if "prepare" in steps:
        _prepare(paths, cfg, manifest, force=force, limit=limit)
    if "generate" in steps:
        _generate(paths, cfg, manifest, force=force)
    if "score" in steps:
        _score(paths, cfg, manifest, force=force)
    if "report" in steps:
        _report(paths, cfg, manifest, force=force)

    _save_manifest(paths["manifest"], manifest)
    writeLog("info", logger, "✅ [DONE] PROBE")


__all__ = [
    "DEFAULTS",
    "STEPS",
    "_aggregate",
    "_config",
    "_generate",
    "_out_dirname",
    "_paths",
    "_prepare",
    "_report",
    "_score",
    "run",
]
