"""Proceso INDEX: troceado, embeddings e índice vectorial del corpus RAG.

Pasos (``--step`` permite reanudar desde uno concreto):

1. ``prepare``: lee ``CORPUS/documents.jsonl``, se queda solo con los
   documentos ``index_eligible = true`` y los trocea en ``chunks.jsonl``.
2. ``embed``: genera embeddings multilingües con Ollama (modelo
   ``defaults.llm.embedding_model``, p. ej. ``mxbai-embed-large``) y guarda
   ``embeddings.npy`` + ``chunk_ids.json``. Hay caché por hash de fragmento,
   así que una interrupción no rehace lo ya calculado.
3. ``build``: construye un índice FAISS (producto interno sobre vectores
   normalizados = similitud coseno) y escribe ``index.faiss`` + ``index.json``.

El proceso **no genera respuestas**: solo deja el índice listo para ``RAG``.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any

import numpy as np

from sources.common.common import logger, processControl, writeLog
from sources.common.llm_client import (
    LLMClientError,
    create_ollama_client,
    ollama_embeddings,
)
from sources.common.paths import (
    atomic_write_json,
    atomic_write_jsonl,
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
from sources.index.chunker import CHUNKER_VERSION, chunk_document

try:  # faiss es opcional: si falta, se conservan los vectores en .npy
    import faiss  # type: ignore
except Exception:  # pragma: no cover - entorno sin faiss
    faiss = None

DEFAULTS: dict[str, Any] = {
    "documents": "documents.jsonl",
    "corpus_dir": None,
    "chunk_tokens": 450,
    "overlap_tokens": 80,
    "chars_per_token": 4.0,
    "min_chunk_chars": 80,
    "embedding_model": None,
    "embedding_timeout": 60.0,
    "embedding_max_retries": 2,
    "checkpoint_every": 25,
    "normalize_embeddings": True,
    "top_k": 4,
    "index_type": "faiss_flat_ip",
    # Selección de artículos por fuente: {"HOUS-001": ["124-131"]}. Se aplica
    # tras el troceado y solo tiene efecto en documentos legales, porque son los
    # únicos que llevan ``article_number``. Sirve para cumplir el
    # ``document_selector`` del manifiesto sin indexar normas completas.
    "article_filters": {},
}

STEPS: tuple[str, ...] = ("prepare", "embed", "build")

EMBEDDING_VERSION = 2
# Los índices de PDF usan líneas de puntos (``....``) que tokenizan fatal y
# agotan el contexto de modelos como mxbai-embed-large. Se colapsan antes de
# vectorizar; el texto original se conserva en ``chunks.jsonl``.
DOT_LEADER_RE = re.compile(r"\.{3,}")
LONG_RULE_RE = re.compile(r"[-_]{4,}")
EMBED_MIN_SPLIT_CHARS = 200


def _arg(name: str, default=None):
    """Lee un atributo de ``processControl.args`` (Namespace o dict)."""
    args = processControl.args
    if args is None:
        return default
    if isinstance(args, dict):
        return args.get(name, default)
    return getattr(args, name, default)


def _parse_article_selection(values: Any) -> list[str]:
    """Normaliza una selección de artículos a lista ordenada de números.

    Acepta números sueltos y rangos: ``["124-131", "132 bis"]`` →
    ``["124", "125", …, "131", "132 bis"]``. La comparación es textual porque
    el troceador conserva el número tal como aparece en la norma
    (``"124"``, ``"132 bis"``).
    """
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple)):
        raise ValueError("params.index.article_filters debe ser un objeto de listas.")
    selection: set[str] = set()
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", text)
        if match:
            low, high = int(match.group(1)), int(match.group(2))
            if low > high:
                raise ValueError(f"Rango de artículos invertido: {text}.")
            selection.update(str(number) for number in range(low, high + 1))
        else:
            selection.add(text)
    return sorted(selection, key=lambda item: (len(item), item))


def _normalize_article_filters(raw: Any) -> dict[str, list[str]]:
    """Valida ``params.index.article_filters`` como fuente → artículos."""
    if raw in (None, {}):
        return {}
    if not isinstance(raw, dict):
        raise ValueError("params.index.article_filters debe ser un objeto JSON.")
    filters: dict[str, list[str]] = {}
    for source_id, values in raw.items():
        name = str(source_id).strip()
        if not name:
            raise ValueError("params.index.article_filters tiene una fuente vacía.")
        selection = _parse_article_selection(values)
        if not selection:
            raise ValueError(
                f"params.index.article_filters['{name}'] no contiene artículos."
            )
        filters[name] = selection
    return filters


def _config() -> dict[str, Any]:
    """Combina defaults con ``params.index`` de la configuración."""
    params = getattr(processControl, "parms", None) or {}
    index_cfg = params.get("index", {}) if isinstance(params, dict) else {}
    if not isinstance(index_cfg, dict):
        raise ValueError("params.index debe ser un objeto JSON.")

    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(index_cfg)

    cfg["chunk_tokens"] = int(cfg["chunk_tokens"])
    cfg["overlap_tokens"] = int(cfg["overlap_tokens"])
    cfg["chars_per_token"] = float(cfg["chars_per_token"])
    cfg["min_chunk_chars"] = int(cfg["min_chunk_chars"])
    cfg["embedding_timeout"] = float(cfg["embedding_timeout"])
    cfg["embedding_max_retries"] = int(cfg["embedding_max_retries"])
    cfg["checkpoint_every"] = max(1, int(cfg["checkpoint_every"]))
    cfg["top_k"] = max(1, int(cfg["top_k"]))
    cfg["normalize_embeddings"] = bool(cfg["normalize_embeddings"])
    cfg["article_filters"] = _normalize_article_filters(cfg.get("article_filters"))

    if cfg["chunk_tokens"] <= 0:
        raise ValueError("params.index.chunk_tokens debe ser > 0.")
    if cfg["overlap_tokens"] < 0:
        raise ValueError("params.index.overlap_tokens debe ser >= 0.")
    if cfg["overlap_tokens"] >= cfg["chunk_tokens"]:
        raise ValueError("params.index.overlap_tokens debe ser menor que chunk_tokens.")
    if cfg["chars_per_token"] <= 0:
        raise ValueError("params.index.chars_per_token debe ser > 0.")
    if cfg["min_chunk_chars"] < 0:
        raise ValueError("params.index.min_chunk_chars debe ser >= 0.")

    if not cfg.get("embedding_model"):
        defaults = getattr(processControl, "defaults", None) or {}
        llm = defaults.get("llm", {}) if isinstance(defaults, dict) else {}
        cfg["embedding_model"] = llm.get("embedding_model") or "mxbai-embed-large"
    cfg["embedding_model"] = str(cfg["embedding_model"])
    return cfg


def _resolve_dir(raw: Any, *, default: Path) -> Path:
    if not raw:
        return default
    path = Path(str(raw)).expanduser()
    return path if path.is_absolute() else Path.cwd() / path


def _paths(cfg: dict[str, Any]) -> dict[str, Path]:
    """Rutas de entrada (CORPUS) y salida (INDEX)."""
    out_dir = process_dir("INDEX")
    corpus_dir = _resolve_dir(cfg.get("corpus_dir"), default=process_dir("CORPUS"))

    documents = Path(str(cfg.get("documents") or "documents.jsonl")).expanduser()
    if not documents.is_absolute():
        documents = corpus_dir / documents

    return {
        "out_dir": out_dir,
        "documents": documents,
        "chunks": out_dir / "chunks.jsonl",
        "embeddings": out_dir / "embeddings.npy",
        "chunk_ids": out_dir / "chunk_ids.json",
        "index": out_dir / "index.faiss",
        "index_meta": out_dir / "index.json",
        "failed": out_dir / "failed.jsonl",
        "cache": out_dir / "embedding_cache.jsonl",
        "manifest": out_dir / "manifest.json",
    }


def _load_manifest(path: Path) -> dict:
    manifest = read_json(path)
    return manifest if isinstance(manifest, dict) else {}


def _save_manifest(path: Path, manifest: dict) -> None:
    manifest["updated_at"] = utc_now()
    atomic_write_json(path, manifest)


def _selected_steps() -> list[str]:
    """Pasos a ejecutar; ``--step`` arranca desde uno y continúa."""
    requested = _arg("step")
    if requested is None:
        return list(STEPS)
    requested = str(requested).strip().lower()
    if requested not in STEPS:
        raise ValueError(
            f"Paso desconocido: {requested!r}. Pasos válidos: {', '.join(STEPS)}"
        )
    return list(STEPS[STEPS.index(requested):])


def _is_fresh(
    output: Path,
    manifest: dict,
    step: str,
    fingerprint: str,
    *,
    force: bool,
) -> bool:
    if force or not output.exists():
        return False
    previous = (manifest.get("steps", {}).get(step) or {}).get("fingerprint")
    return previous == fingerprint


def _prepare_fingerprint(
    documents_sha256: str,
    selected_ids: list[str],
    cfg: dict[str, Any],
) -> str:
    return sha256_json(
        {
            "documents_sha256": documents_sha256,
            "selected_ids": selected_ids,
            "chunker_version": CHUNKER_VERSION,
            "chunk_tokens": cfg["chunk_tokens"],
            "overlap_tokens": cfg["overlap_tokens"],
            "chars_per_token": cfg["chars_per_token"],
            "min_chunk_chars": cfg["min_chunk_chars"],
            "article_filters": cfg.get("article_filters") or {},
        }
    )


def _embed_fingerprint(
    chunks_sha256: str,
    model: str,
    cfg: dict[str, Any],
) -> str:
    return sha256_json(
        {
            "chunks_sha256": chunks_sha256,
            "embedding_model": model,
            "normalize_embeddings": cfg["normalize_embeddings"],
            "embedding_version": EMBEDDING_VERSION,
        }
    )


def _build_fingerprint(
    embeddings_sha256: str,
    chunks_sha256: str,
    cfg: dict[str, Any],
) -> str:
    return sha256_json(
        {
            "embeddings_sha256": embeddings_sha256,
            "chunks_sha256": chunks_sha256,
            "index_type": cfg["index_type"],
            "normalize_embeddings": cfg["normalize_embeddings"],
            "chunker_version": CHUNKER_VERSION,
        }
    )


def _select_documents(documents: list[dict]) -> list[dict]:
    """Documentos que entran en el índice (``index_eligible = true``)."""
    return [
        document
        for document in documents
        if document.get("index_eligible") is True
        and str(document.get("content") or "").strip()
    ]


def _run_prepare(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    documents: list[dict],
    documents_sha256: str,
    force: bool,
) -> list[dict]:
    selected = _select_documents(documents)
    selected_ids = [str(d.get("document_id")) for d in selected]
    fingerprint = _prepare_fingerprint(documents_sha256, selected_ids, cfg)

    if _is_fresh(paths["chunks"], manifest, "prepare", fingerprint, force=force):
        chunks = read_jsonl(paths["chunks"])
        writeLog("info", logger, f"⏭️  prepare: reutiliza {len(chunks)} fragmentos")
        return chunks

    chunks: list[dict] = []
    per_document: list[dict] = []
    for document in selected:
        document_chunks = chunk_document(
            document,
            chunk_tokens=cfg["chunk_tokens"],
            overlap_tokens=cfg["overlap_tokens"],
            chars_per_token=cfg["chars_per_token"],
            min_chunk_chars=cfg["min_chunk_chars"],
        )
        article_filter = (cfg.get("article_filters") or {}).get(
            str(document.get("source_id"))
        )
        if article_filter:
            allowed = set(article_filter)
            before = len(document_chunks)
            document_chunks = [
                chunk
                for chunk in document_chunks
                if str(chunk.get("article_number") or "") in allowed
            ]
            dropped = before - len(document_chunks)
            if dropped:
                writeLog(
                    "info",
                    logger,
                    f"✂️  {document.get('document_id')}: {dropped} fragmentos "
                    f"fuera de la selección de artículos {article_filter}",
                )
            if before and not document_chunks:
                raise ValueError(
                    f"{document.get('document_id')}: la selección de artículos "
                    f"{article_filter} no dejó ningún fragmento; revisa "
                    "params.index.article_filters."
                )
        if not document_chunks:
            writeLog(
                "warning",
                logger,
                f"⚠️  {document.get('document_id')}: sin fragmentos; se omite",
            )
            continue
        chunks.extend(document_chunks)
        per_document.append(
            {
                "document_id": document.get("document_id"),
                "source_id": document.get("source_id"),
                "content_chars": document.get("content_chars"),
                "chunks": len(document_chunks),
                "strategy": document_chunks[0].get("chunk_strategy"),
                "article_filter": list(article_filter) if article_filter else None,
            }
        )

    if not chunks:
        raise ValueError(
            "No se generó ningún fragmento. Revisa que CORPUS tenga documentos "
            "con index_eligible=true y contenido."
        )

    atomic_write_jsonl(paths["chunks"], chunks)
    manifest.setdefault("steps", {})["prepare"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "documents": len(documents),
        "selected_documents": len(selected),
        "chunks": len(chunks),
        "per_document": per_document,
    }
    writeLog(
        "info",
        logger,
        f"✅ prepare: {len(chunks)} fragmentos de {len(per_document)} documentos",
    )
    return chunks


def _atomic_save_npy(path: Path, matrix: np.ndarray) -> None:
    """Guarda un ``.npy`` de forma atómica."""
    path = Path(path)
    ensure_dir(path.parent)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with tmp.open("wb") as fh:
            np.save(fh, matrix)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _load_embedding_cache(path: Path) -> dict[str, list[float]]:
    """Carga la caché hash→vector tolerando una última línea incompleta."""
    cache: dict[str, list[float]] = {}
    if not path.is_file():
        return cache
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                # Escritura interrumpida: la caché se reconstruye sola.
                continue
            key = str(row.get("key") or "")
            vector = row.get("vector")
            if key and isinstance(vector, list) and vector:
                cache[key] = [float(value) for value in vector]
    return cache


def _append_cache(path: Path, key: str, model: str, vector: list[float]) -> None:
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "key": key,
                    "model": model,
                    "dim": len(vector),
                    "vector": vector,
                },
                ensure_ascii=False,
            )
            + "\n"
        )


def _sanitize_for_embedding(text: str) -> str:
    """Limpia ruido tipográfico que dispara el número de tokens.

    Las líneas de puntos de los índices de PDF (``....``) y los separadores
    largos no aportan contenido y, sin embargo, consumen contexto. Se
    colapsan antes de vectorizar; el texto de ``chunks.jsonl`` no se toca.
    """
    text = DOT_LEADER_RE.sub(" … ", str(text))
    text = LONG_RULE_RE.sub(" ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def embedding_text(text: str) -> str:
    """Texto saneado que debe usarse para consultar el índice.

    ``RAG`` reutiliza esta función para que las consultas se vectoricen con
    exactamente el mismo preprocesado que los fragmentos indexados.
    """
    return _sanitize_for_embedding(text)


def _embed_text(
    client: dict,
    model: str,
    text: str,
    *,
    depth: int = 0,
) -> list[float]:
    """Vectoriza un texto y, si agota el contexto, lo parte y promedia."""
    clean = _sanitize_for_embedding(text)
    try:
        return ollama_embeddings(client, model, clean)
    except LLMClientError:
        if depth >= 3 or len(clean) <= EMBED_MIN_SPLIT_CHARS:
            raise
        midpoint = len(clean) // 2
        cut = clean.rfind(" ", 0, midpoint)
        if cut < EMBED_MIN_SPLIT_CHARS // 2:
            cut = midpoint
        left = _embed_text(client, model, clean[:cut], depth=depth + 1)
        right = _embed_text(client, model, clean[cut:], depth=depth + 1)
        return list(np.mean(np.vstack([left, right]), axis=0))


def _cache_key(chunk: dict, model: str) -> str:
    return f"{chunk.get('content_sha256')}|{model}|e{EMBEDDING_VERSION}"


def _normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


def _run_embed(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    force: bool,
) -> tuple[np.ndarray, list[str]]:
    if not paths["chunks"].is_file():
        raise FileNotFoundError(
            f"No existe {paths['chunks']}. Ejecuta antes el paso 'prepare'."
        )
    chunks = read_jsonl(paths["chunks"])
    model = cfg["embedding_model"]
    chunks_sha256 = sha256_file(paths["chunks"])
    fingerprint = _embed_fingerprint(chunks_sha256, model, cfg)

    if (
        _is_fresh(paths["embeddings"], manifest, "embed", fingerprint, force=force)
        and paths["chunk_ids"].is_file()
    ):
        matrix = np.load(paths["embeddings"])
        ids = read_json(paths["chunk_ids"]) or []
        writeLog("info", logger, f"⏭️  embed: reutiliza {len(ids)} vectores")
        return matrix, list(ids)

    cache = {} if force else _load_embedding_cache(paths["cache"])
    client = create_ollama_client(
        timeout=cfg["embedding_timeout"],
        keep_alive="5m",
    )
    client["max_retries"] = cfg["embedding_max_retries"]

    vectors: list[list[float]] = []
    ids: list[str] = []
    failed: list[dict] = []
    cache_hits = 0
    dimension: int | None = None

    writeLog(
        "info",
        logger,
        f"   embed: {len(chunks)} fragmentos con {model} "
        f"(caché: {len(cache)} vectores)",
    )
    for position, chunk in enumerate(chunks, start=1):
        key = _cache_key(chunk, model)
        vector = cache.get(key)
        if vector is not None:
            cache_hits += 1
        else:
            try:
                vector = _embed_text(client, model, str(chunk.get("content") or ""))
            except LLMClientError as exc:
                failed.append(
                    {
                        "chunk_id": chunk.get("chunk_id"),
                        "document_id": chunk.get("document_id"),
                        "error": str(exc),
                        "stage": "embed",
                    }
                )
                writeLog(
                    "warning",
                    logger,
                    f"⚠️  {chunk.get('chunk_id')}: no se pudo vectorizar ({exc})",
                )
                continue
            cache[key] = vector
            _append_cache(paths["cache"], key, model, vector)

        if dimension is None:
            dimension = len(vector)
        elif len(vector) != dimension:
            raise ValueError(
                f"Dimensión inconsistente en {chunk.get('chunk_id')}: "
                f"{len(vector)} != {dimension}"
            )
        vectors.append(vector)
        ids.append(str(chunk.get("chunk_id")))

        if position % cfg["checkpoint_every"] == 0:
            writeLog(
                "info",
                logger,
                f"   embed: {position}/{len(chunks)} "
                f"(caché {cache_hits}, fallos {len(failed)})",
            )

    if not vectors:
        raise ValueError("No se generó ningún embedding; revisa Ollama y el modelo.")

    matrix = np.asarray(vectors, dtype=np.float32)
    if cfg["normalize_embeddings"]:
        matrix = _normalize(matrix)
    _atomic_save_npy(paths["embeddings"], matrix)
    atomic_write_json(paths["chunk_ids"], ids)
    atomic_write_jsonl(paths["failed"], failed)
    manifest.setdefault("steps", {})["embed"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "embedding_model": model,
        "chunks": len(chunks),
        "embedded": len(ids),
        "cache_hits": cache_hits,
        "failed": len(failed),
        "dimension": int(matrix.shape[1]),
        "normalized": cfg["normalize_embeddings"],
    }
    writeLog(
        "info",
        logger,
        f"✅ embed: {len(ids)}/{len(chunks)} vectores "
        f"(dim {matrix.shape[1]}, caché {cache_hits}, fallos {len(failed)})",
    )
    return matrix, ids


def _run_build(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    matrix: np.ndarray | None,
    ids: list[str] | None,
    force: bool,
) -> dict:
    if matrix is None or ids is None:
        if not paths["embeddings"].is_file() or not paths["chunk_ids"].is_file():
            raise FileNotFoundError(
                f"No existen {paths['embeddings']} / {paths['chunk_ids']}. "
                "Ejecuta antes el paso 'embed'."
            )
        matrix = np.load(paths["embeddings"])
        ids = list(read_json(paths["chunk_ids"]) or [])

    chunks_sha256 = sha256_file(paths["chunks"])
    embeddings_sha256 = sha256_file(paths["embeddings"])
    fingerprint = _build_fingerprint(embeddings_sha256, chunks_sha256, cfg)

    if (
        _is_fresh(paths["index_meta"], manifest, "build", fingerprint, force=force)
        and (faiss is None or paths["index"].exists())
    ):
        writeLog("info", logger, "⏭️  build: reutiliza el índice")
        return read_json(paths["index_meta"]) or {}

    dimension = int(matrix.shape[1])
    index_type = "numpy_flat_ip"
    if faiss is not None:
        if cfg["normalize_embeddings"]:
            index = faiss.IndexFlatIP(dimension)
            metric = "cosine"
            index_type = "faiss_flat_ip"
        else:
            index = faiss.IndexFlatL2(dimension)
            metric = "l2"
            index_type = "faiss_flat_l2"
        index.add(matrix)
        faiss.write_index(index, str(paths["index"]))
    else:  # pragma: no cover - solo si faiss no está instalado
        metric = "cosine" if cfg["normalize_embeddings"] else "l2"
        writeLog("warning", logger, "⚠️  faiss no disponible; se guardan solo los vectores .npy")

    meta = {
        "created_at": utc_now(),
        "index_type": index_type,
        "metric": metric,
        "dimension": dimension,
        "vectors": int(matrix.shape[0]),
        "normalized": cfg["normalize_embeddings"],
        "embedding_model": cfg["embedding_model"],
        "top_k": cfg["top_k"],
        "index_path": str(paths["index"]) if faiss is not None else None,
        "embeddings_path": str(paths["embeddings"]),
        "chunks_path": str(paths["chunks"]),
        "chunk_ids": list(ids),
    }
    atomic_write_json(paths["index_meta"], meta)
    manifest.setdefault("steps", {})["build"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "index_type": index_type,
        "metric": metric,
        "dimension": dimension,
        "vectors": int(matrix.shape[0]),
        "normalized": cfg["normalize_embeddings"],
    }
    writeLog(
        "info",
        logger,
        f"✅ build: índice {index_type} con {matrix.shape[0]} vectores "
        f"(dim {dimension})",
    )
    return meta


def run() -> None:
    """Punto de entrada del proceso INDEX."""
    cfg = _config()
    paths = _paths(cfg)

    if not paths["documents"].is_file():
        raise FileNotFoundError(
            f"No existe {paths['documents']}. Ejecuta antes el proceso CORPUS "
            "hasta el paso 'review'."
        )
    documents = read_jsonl(paths["documents"])
    selected = _select_documents(documents)
    if not selected:
        raise ValueError(
            f"{paths['documents']} no tiene documentos con index_eligible=true."
        )
    documents_sha256 = sha256_file(paths["documents"])

    writeLog("info", logger, "-" * 60)
    writeLog("info", logger, f"🚀 [START] INDEX — {len(selected)} documentos indexables")
    writeLog("info", logger, f"   documentos: {paths['documents']}")
    writeLog("info", logger, f"   output:     {paths['out_dir']}")
    writeLog("info", logger, f"   modelo:     {cfg['embedding_model']}")
    writeLog(
        "info",
        logger,
        f"   troceado:   {cfg['chunk_tokens']} tokens / {cfg['overlap_tokens']} solape "
        f"(~{int(cfg['chunk_tokens'] * cfg['chars_per_token'])} chars)",
    )
    writeLog(
        "info",
        logger,
        f"   documentos: {', '.join(str(d.get('document_id')) for d in selected)}",
    )

    if _arg("dry_run", False):
        chunks: list[dict] = []
        for document in selected:
            chunks.extend(
                chunk_document(
                    document,
                    chunk_tokens=cfg["chunk_tokens"],
                    overlap_tokens=cfg["overlap_tokens"],
                    chars_per_token=cfg["chars_per_token"],
                    min_chunk_chars=cfg["min_chunk_chars"],
                )
            )
        writeLog("info", logger, "[dry-run] configuración resuelta; no se ejecuta nada.")
        writeLog(
            "info",
            logger,
            f"[dry-run] {len(selected)} documentos → {len(chunks)} fragmentos "
            f"(modelo {cfg['embedding_model']})",
        )
        return

    ensure_dir(paths["out_dir"])
    manifest = _load_manifest(paths["manifest"])
    manifest.setdefault("project", (processControl.config or {}).get("project", "violencia"))
    manifest.setdefault("proc", "INDEX")
    manifest.setdefault("subject", _arg("subject"))
    manifest.setdefault("created_at", utc_now())
    manifest["index"] = cfg
    manifest["corpus_input"] = {
        "path": str(paths["documents"]),
        "sha256": documents_sha256,
        "documents": len(documents),
        "index_eligible": len(selected),
        "source_ids": sorted({str(d.get("source_id")) for d in selected}),
    }
    manifest["provenance"] = environment_snapshot()

    steps = _selected_steps()
    force = bool(_arg("force", False))
    writeLog("info", logger, f"   pasos: {', '.join(steps)}")

    chunks = None
    matrix = None
    ids = None
    if "prepare" in steps:
        chunks = _run_prepare(
            paths,
            cfg,
            manifest,
            documents=documents,
            documents_sha256=documents_sha256,
            force=force,
        )
    if "embed" in steps:
        matrix, ids = _run_embed(paths, cfg, manifest, force=force)
    if "build" in steps:
        _run_build(paths, cfg, manifest, matrix=matrix, ids=ids, force=force)

    if chunks is None and paths["chunks"].is_file():
        chunks = read_jsonl(paths["chunks"])
    embed_info = (manifest.get("steps", {}).get("embed") or {})
    build_info = (manifest.get("steps", {}).get("build") or {})
    manifest["counts"] = {
        "documents": len(documents),
        "index_eligible": len(selected),
        "chunks": len(chunks or []),
        "embedded": int(embed_info.get("embedded") or 0),
        "failed": len(read_jsonl(paths["failed"])),
        "dimension": int(build_info.get("dimension") or 0),
        "vectors": int(build_info.get("vectors") or 0),
    }
    _save_manifest(paths["manifest"], manifest)
    writeLog("info", logger, "✅ [DONE] INDEX")


__all__ = [
    "DEFAULTS",
    "STEPS",
    "chunk_document",
    "embedding_text",
    "run",
]
