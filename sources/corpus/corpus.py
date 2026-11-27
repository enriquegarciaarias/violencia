"""Proceso CORPUS: descarga, extracción y cola de revisión del corpus RAG.

Pasos (``--step`` permite reanudar desde uno concreto):

1. ``fetch``: selecciona fuentes del manifiesto v1.1 y descarga sus URL a
   ``results/output/{subject}/CORPUS/raw/{source_id}/``.
2. ``extract``: extrae texto y enlaces, detecta páginas padre/directorios y
   genera ``documents.jsonl`` con metadatos y marcas de revisión.
3. ``queue``: genera ``review_queue.jsonl`` a partir de los documentos que
   requieren revisión humana.
4. ``review``: aplica ``review_decisions.jsonl`` (si existe) y actualiza
   ``content_status`` e ``index_eligible``.

El proceso **no indexa nada**. Deja documentos revisables y una cola explícita
para que ``INDEX`` solo consuma documentos con ``content_status`` verificado.
"""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import Any

import requests

from sources.common.common import logger, processControl, writeLog
from sources.common.paths import (
    atomic_write_json,
    atomic_write_jsonl,
    ensure_dir,
    input_root,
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
from sources.corpus.extract import ExtractionError, extract_raw
from sources.corpus.fetch import FetchError, fetch_url

DEFAULTS: dict[str, Any] = {
    "manifest_dir": "RAG",
    "manifest_name": "AERA_Violencia_RAG_fuentes_maestro_v1.1.json",
    "manifest_path": None,
    "source_ids": [],
    "select_priorities": ["P0"],
    "select_content_statuses": ["needs_content_review"],
    "select_index_policies": ["index_after_content_review"],
    "select_corpus_tiers": ["institutional_primary"],
    "limit": None,
    "timeout": 30.0,
    "max_retries": 2,
    "backoff_seconds": 2.0,
    "sleep_between_calls": 0.5,
    "max_bytes": 20_000_000,
    "min_content_chars": 500,
    "user_agent": "violencia-corpus/0.1 (research; corpus extraction)",
    "review_decisions": "review_decisions.jsonl",
}

STEPS: tuple[str, ...] = ("fetch", "extract", "queue", "review")

SOURCE_COPY_FIELDS: tuple[str, ...] = (
    "issuer",
    "source_type",
    "source_url",
    "format_expected",
    "native_categories",
    "category_group",
    "support_domain",
    "geographic_scope",
    "geographic_scope_raw",
    "autonomous_communities",
    "province",
    "municipality",
    "territory_notes",
    "extract_fields",
    "ingestion_method",
    "document_selector",
    "priority",
    "acquisition_status",
    "index_policy",
    "corpus_tier",
    "canonical_source_id",
    "supersedes",
    "superseded_by",
    "supersession_note",
    "verification_note",
    "refresh_policy",
    "rag_use",
    "last_url_checked",
    "last_content_checked",
)

REVIEW_STATUSES = {
    "verified_content",
    "needs_content_review",
    "needs_child_extraction",
    "historical",
    "rejected",
}

_DECISION_TO_STATUS = {
    "verified": "verified_content",
    "verify": "verified_content",
    "reject": "rejected",
    "rejected": "rejected",
    "historical": "historical",
    "needs_child_extraction": "needs_child_extraction",
    "needs_content_review": "needs_content_review",
}


def _arg(name: str, default=None):
    """Lee un atributo de ``processControl.args`` (Namespace o dict)."""
    args = processControl.args
    if args is None:
        return default
    if isinstance(args, dict):
        return args.get(name, default)
    return getattr(args, name, default)


def _config() -> dict[str, Any]:
    """Combina defaults con ``params.corpus`` de la configuración."""
    params = getattr(processControl, "parms", None) or {}
    corpus = params.get("corpus", {}) if isinstance(params, dict) else {}
    if not isinstance(corpus, dict):
        raise ValueError("params.corpus debe ser un objeto JSON.")

    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(corpus)

    for key in (
        "source_ids",
        "select_priorities",
        "select_content_statuses",
        "select_index_policies",
        "select_corpus_tiers",
    ):
        value = cfg.get(key)
        if value is None:
            cfg[key] = []
        elif isinstance(value, str):
            cfg[key] = [value]
        else:
            cfg[key] = [str(item) for item in value]

    if _arg("limit") is not None:
        cfg["limit"] = int(_arg("limit"))
    if cfg.get("limit") is not None:
        cfg["limit"] = int(cfg["limit"])
        if cfg["limit"] <= 0:
            raise ValueError("--limit debe ser un entero positivo.")

    cfg["timeout"] = float(cfg["timeout"])
    cfg["backoff_seconds"] = float(cfg["backoff_seconds"])
    cfg["sleep_between_calls"] = float(cfg["sleep_between_calls"])
    cfg["max_retries"] = int(cfg["max_retries"])
    cfg["max_bytes"] = int(cfg["max_bytes"])
    cfg["min_content_chars"] = int(cfg["min_content_chars"])
    if not str(cfg["user_agent"]).strip():
        raise ValueError("params.corpus.user_agent no puede estar vacío.")
    return cfg


def _source_manifest_path(cfg: dict[str, Any]) -> Path:
    """Resuelve la ruta del manifiesto v1.1."""
    raw_path = cfg.get("manifest_path")
    if raw_path:
        path = Path(str(raw_path)).expanduser()
        return path if path.is_absolute() else Path.cwd() / path
    return input_root() / str(cfg["manifest_dir"]) / str(cfg["manifest_name"])


def _paths(cfg: dict[str, Any]) -> dict[str, Path]:
    out_dir = process_dir("CORPUS")
    review_name = str(cfg.get("review_decisions") or "review_decisions.jsonl")
    review_path = Path(review_name).expanduser()
    if not review_path.is_absolute():
        review_path = out_dir / review_path
    return {
        "out_dir": out_dir,
        "raw_dir": out_dir / "raw",
        "sources": out_dir / "sources.jsonl",
        "fetch": out_dir / "fetch.jsonl",
        "documents": out_dir / "documents.jsonl",
        "review_queue": out_dir / "review_queue.jsonl",
        "failed": out_dir / "failed.jsonl",
        "review_decisions": review_path,
        "review_errors": out_dir / "review_errors.jsonl",
        "manifest": out_dir / "manifest.json",
    }


def _load_manifest(path: Path) -> dict:
    manifest = read_json(path)
    return manifest if isinstance(manifest, dict) else {}


def _save_manifest(path: Path, manifest: dict) -> None:
    manifest["updated_at"] = utc_now()
    atomic_write_json(path, manifest)


def _load_source_manifest(path: Path) -> dict:
    data = read_json(path)
    if not isinstance(data, dict):
        raise FileNotFoundError(
            f"No existe o no es un JSON válido el manifiesto de fuentes: {path}"
        )
    records = data.get("records")
    if not isinstance(records, list):
        raise ValueError(f"El manifiesto {path} no contiene una lista 'records'.")
    return data


def _priority_rank(priority: Any) -> int:
    text = str(priority or "").upper()
    if text.startswith("P") and text[1:].isdigit():
        return int(text[1:])
    return 99


def _allowed(value: Any, allowed: set[str]) -> bool:
    return not allowed or str(value) in allowed


def select_sources(records: list[dict], cfg: dict[str, Any]) -> list[dict]:
    """Selecciona fuentes del manifiesto según los filtros de configuración.

    Si ``source_ids`` no está vacío, se usan explícitamente esas fuentes. En
    caso contrario se filtran por prioridad, estado de contenido, política de
    indexado y ``corpus_tier``. El resultado se ordena por prioridad y
    ``source_id`` y se aplica ``limit`` al final.
    """
    explicit = [str(value) for value in cfg.get("source_ids", []) if str(value).strip()]
    if explicit:
        by_id = {str(record.get("source_id")): record for record in records}
        missing = sorted(set(explicit) - set(by_id))
        if missing:
            raise ValueError(
                "source_ids no encontrados en el manifiesto: " + ", ".join(missing)
            )
        selected = [by_id[source_id] for source_id in explicit]
    else:
        priorities = {str(value) for value in cfg.get("select_priorities", [])}
        statuses = {str(value) for value in cfg.get("select_content_statuses", [])}
        policies = {str(value) for value in cfg.get("select_index_policies", [])}
        tiers = {str(value) for value in cfg.get("select_corpus_tiers", [])}
        selected = [
            record
            for record in records
            if _allowed(record.get("priority"), priorities)
            and _allowed(record.get("content_status"), statuses)
            and _allowed(record.get("index_policy"), policies)
            and _allowed(record.get("corpus_tier"), tiers)
        ]

    selected.sort(
        key=lambda record: (
            _priority_rank(record.get("priority")),
            str(record.get("source_id")),
        )
    )
    limit = cfg.get("limit")
    if limit is not None:
        selected = selected[: int(limit)]
    return selected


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


def _fetch_fingerprint(
    source_manifest_sha256: str,
    source_ids: list[str],
    cfg: dict[str, Any],
) -> str:
    return sha256_json(
        {
            "source_manifest_sha256": source_manifest_sha256,
            "source_ids": source_ids,
            "fetch": {
                "timeout": cfg["timeout"],
                "max_retries": cfg["max_retries"],
                "backoff_seconds": cfg["backoff_seconds"],
                "max_bytes": cfg["max_bytes"],
                "user_agent": cfg["user_agent"],
            },
        }
    )


def _extract_fingerprint(
    source_manifest_sha256: str,
    fetch_sha256: str,
    cfg: dict[str, Any],
) -> str:
    return sha256_json(
        {
            "source_manifest_sha256": source_manifest_sha256,
            "fetch_sha256": fetch_sha256,
            "min_content_chars": cfg["min_content_chars"],
            "extractor_version": 1,
        }
    )


def _queue_fingerprint(documents_sha256: str) -> str:
    return sha256_json({"documents_sha256": documents_sha256, "queue_version": 1})


def _failure_key(row: dict) -> str:
    return f"{row.get('source_id', '')}|{row.get('stage', '')}"


def _load_failures(path: Path) -> dict[str, dict]:
    return {_failure_key(row): row for row in read_jsonl(path)}


def _save_failures(path: Path, failures: dict[str, dict]) -> None:
    rows = sorted(
        failures.values(),
        key=lambda row: (str(row.get("source_id", "")), str(row.get("stage", ""))),
    )
    atomic_write_jsonl(path, rows)


def _relative_raw_file(raw_path: str, out_dir: Path) -> str:
    try:
        return str(Path(raw_path).resolve().relative_to(out_dir.resolve()))
    except ValueError:
        return str(raw_path)


def _run_fetch(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    source_manifest_path: Path,
    source_manifest_sha256: str,
    force: bool,
) -> None:
    sources = read_jsonl(paths["sources"])
    source_ids = [str(source["source_id"]) for source in sources]
    fingerprint = _fetch_fingerprint(source_manifest_sha256, source_ids, cfg)

    if _is_fresh(paths["fetch"], manifest, "fetch", fingerprint, force=force):
        writeLog("info", logger, f"⏭️  fetch ya hecho: {paths['fetch']}")
        return

    previous = {row["source_id"]: row for row in read_jsonl(paths["fetch"])}
    selected_ids = set(source_ids)
    failures = {
        key: row
        for key, row in _load_failures(paths["failed"]).items()
        if row.get("source_id") not in selected_ids
        or row.get("stage") != "fetch"
    }

    session = requests.Session()
    fetched = skipped = failed = 0
    try:
        for index, source in enumerate(sources):
            source_id = str(source["source_id"])
            source_url = str(source["source_url"])
            current = previous.get(source_id)
            raw_path = current.get("raw_path") if current else None
            if (
                not force
                and current
                and current.get("source_url") == source_url
                and raw_path
                and Path(raw_path).is_file()
            ):
                skipped += 1
                writeLog("info", logger, f"⏭️  {source_id}: descarga reutilizada")
            else:
                try:
                    result = fetch_url(
                        session,
                        source_url,
                        paths["raw_dir"] / source_id,
                        timeout=cfg["timeout"],
                        max_retries=cfg["max_retries"],
                        backoff_seconds=cfg["backoff_seconds"],
                        max_bytes=cfg["max_bytes"],
                        user_agent=cfg["user_agent"],
                    )
                    result["source_id"] = source_id
                    result["source_title"] = source.get("title")
                    result["raw_file"] = _relative_raw_file(
                        result["raw_path"], paths["out_dir"]
                    )
                    previous[source_id] = result
                    failures.pop(f"{source_id}|fetch", None)
                    failures.pop(f"{source_id}|extract", None)
                    fetched += 1
                    writeLog(
                        "info",
                        logger,
                        f"✅ {source_id}: HTTP {result['http_status']} "
                        f"{result['content_type']} ({result['size_bytes']} bytes)",
                    )
                except FetchError as exc:
                    previous.pop(source_id, None)
                    failures[f"{source_id}|fetch"] = {
                        "source_id": source_id,
                        "stage": "fetch",
                        "source_url": source_url,
                        "error": str(exc),
                        "failed_at": utc_now(),
                    }
                    failed += 1
                    writeLog("error", logger, f"❌ {source_id}: {exc}")

            if cfg["sleep_between_calls"] and index < len(sources) - 1:
                time.sleep(cfg["sleep_between_calls"])
    finally:
        session.close()

    rows = [
        previous[source_id]
        for source_id in source_ids
        if source_id in previous
    ]
    atomic_write_jsonl(paths["fetch"], rows)
    _save_failures(paths["failed"], failures)

    manifest.setdefault("steps", {})["fetch"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "source_manifest": str(source_manifest_path),
        "source_manifest_sha256": source_manifest_sha256,
        "selected": len(sources),
        "fetched": fetched,
        "skipped": skipped,
        "failed": failed,
    }
    writeLog(
        "info",
        logger,
        f"✅ fetch: {fetched} descargadas, {skipped} reutilizadas, {failed} fallidas.",
    )
    if not rows and failed:
        raise RuntimeError("No se descargó ninguna fuente; revisa failed.jsonl.")


def _document_kind(source: dict, content_type: str) -> str:
    source_type = str(source.get("source_type") or "").lower()
    selector = str(source.get("document_selector") or "").lower()
    if source.get("content_status") == "needs_child_extraction":
        return "parent_page"
    if "catalogue" in source_type or "catalogue" in selector:
        return "catalogue_page"
    if "directory" in source_type or "one record per" in selector:
        return "directory_page"
    if "landing" in source_type:
        return "landing_page"
    if content_type == "application/pdf":
        return "pdf_document"
    return "html_page"


def _is_pdf_link(url: Any) -> bool:
    text = str(url or "").lower().split("?", 1)[0].split("#", 1)[0]
    return text.endswith(".pdf")


def _review_flags(
    source: dict,
    content_type: str,
    content: str,
    *,
    kind: str,
    links: list[dict],
    min_content_chars: int,
) -> list[str]:
    flags: list[str] = []
    if not content:
        flags.append("empty_content")
    elif len(content) < min_content_chars:
        flags.append("short_content")
    if content_type == "application/pdf" and len(content) < min_content_chars:
        flags.append("pdf_no_text")

    scope = str(source.get("geographic_scope") or "")
    if scope not in {"national", "national_framework_regional_management", "not_applicable"}:
        flags.append("regional_or_local_scope")

    if kind == "parent_page":
        flags.append("needs_child_extraction")
    if kind in {"directory_page", "catalogue_page", "landing_page", "parent_page"}:
        flags.append("directory_or_catalogue")
    if kind in {"directory_page", "catalogue_page", "parent_page"} and links:
        flags.append("child_links_detected")
    if any(link.get("same_domain") and _is_pdf_link(link.get("url")) for link in links):
        flags.append("pdf_child_links_detected")
    if source.get("review_required_before_ingest"):
        flags.append("source_requires_review")

    # Deduplica manteniendo el orden.
    return list(dict.fromkeys(flags))


def _build_document(
    source: dict,
    fetch_row: dict,
    extracted: dict,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    content = str(extracted.get("text") or "").strip()
    content_type = str(fetch_row.get("content_type") or "")
    kind = _document_kind(source, content_type)
    links = list(extracted.get("links") or [])
    directory_links = [
        link for link in links
        if link.get("same_domain") and link.get("url") != source.get("source_url")
    ]
    pdf_links = [
        link for link in directory_links
        if _is_pdf_link(link.get("url"))
    ]
    flags = _review_flags(
        source,
        content_type,
        content,
        kind=kind,
        links=links,
        min_content_chars=cfg["min_content_chars"],
    )

    document: dict[str, Any] = {
        "document_id": f"{source['source_id']}-doc-001",
        "source_id": source.get("source_id"),
        "source_title": source.get("title"),
        "title": extracted.get("title") or source.get("title"),
        "h1": extracted.get("h1") or "",
        "document_kind": kind,
        "content": content,
        "content_sha256": sha256_text(content),
        "content_chars": len(content),
        "content_type": content_type,
        "encoding": fetch_row.get("encoding"),
        "extraction_method": extracted.get("extraction_method"),
        "pages": extracted.get("pages"),
        "links": links[:200],
        "child_links": (
            directory_links[:100]
            if kind in {"directory_page", "catalogue_page", "parent_page"}
            else pdf_links[:100]
        ),
        "raw_file": fetch_row.get("raw_file"),
        "raw_path": fetch_row.get("raw_path"),
        "raw_sha256": fetch_row.get("raw_sha256"),
        "http_status": fetch_row.get("http_status"),
        "final_url": fetch_row.get("final_url"),
        "retrieved_at": fetch_row.get("fetched_at"),
        "language": None,
        "language_detection": "not_implemented",
        "content_status": (
            "needs_child_extraction"
            if kind == "parent_page"
            else "needs_content_review"
        ),
        "review_required_before_ingest": True,
        "index_eligible": False,
        "review_flags": flags,
        "review_notes": None,
        "reviewed_at": None,
        "last_content_verified": None,
    }
    for field in SOURCE_COPY_FIELDS:
        document[field] = source.get(field)
    # ``content_status`` del documento manda sobre el estado de la fuente.
    document["source_content_status"] = source.get("content_status")
    document["index_policy"] = source.get("index_policy")
    document["corpus_tier"] = source.get("corpus_tier")
    return document


def _run_extract(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    manifest: dict,
    *,
    source_manifest_path: Path,
    source_manifest_sha256: str,
    force: bool,
) -> None:
    if not paths["fetch"].exists():
        raise FileNotFoundError(
            f"No existe {paths['fetch']}. Ejecuta antes el paso 'fetch'."
        )

    fetch_sha256 = sha256_file(paths["fetch"])
    fingerprint = _extract_fingerprint(source_manifest_sha256, fetch_sha256, cfg)
    if _is_fresh(paths["documents"], manifest, "extract", fingerprint, force=force):
        writeLog("info", logger, f"⏭️  extract ya hecho: {paths['documents']}")
        return

    sources = read_jsonl(paths["sources"])
    fetch_rows = {row["source_id"]: row for row in read_jsonl(paths["fetch"])}
    selected_ids = {str(source["source_id"]) for source in sources}
    failures = {
        key: row
        for key, row in _load_failures(paths["failed"]).items()
        if row.get("source_id") in selected_ids and row.get("stage") == "fetch"
    }

    documents: list[dict] = []
    extracted_count = 0
    failed = 0
    for source in sources:
        source_id = str(source["source_id"])
        fetch_row = fetch_rows.get(source_id)
        if not fetch_row:
            # Si fetch ya falló, no duplicamos el error.
            if f"{source_id}|fetch" not in failures:
                failures[f"{source_id}|extract"] = {
                    "source_id": source_id,
                    "stage": "extract",
                    "source_url": source.get("source_url"),
                    "error": "No hay descarga previa para extraer.",
                    "failed_at": utc_now(),
                }
                failed += 1
            continue

        raw_path = Path(str(fetch_row.get("raw_path") or ""))
        if not raw_path.is_file():
            failures[f"{source_id}|extract"] = {
                "source_id": source_id,
                "stage": "extract",
                "source_url": source.get("source_url"),
                "raw_path": str(raw_path),
                "error": "El fichero descargado no existe.",
                "failed_at": utc_now(),
            }
            failed += 1
            continue

        try:
            extracted = extract_raw(
                raw_path,
                str(fetch_row.get("content_type") or ""),
                str(fetch_row.get("final_url") or source.get("source_url") or ""),
                encoding=fetch_row.get("encoding"),
            )
            document = _build_document(source, fetch_row, extracted, cfg)
            documents.append(document)
            failures.pop(f"{source_id}|extract", None)
            extracted_count += 1
            writeLog(
                "info",
                logger,
                f"✅ {source_id}: {document['document_kind']} — "
                f"{document['content_chars']} chars",
            )
        except ExtractionError as exc:
            failures[f"{source_id}|extract"] = {
                "source_id": source_id,
                "stage": "extract",
                "source_url": source.get("source_url"),
                "raw_path": str(raw_path),
                "error": str(exc),
                "failed_at": utc_now(),
            }
            failed += 1
            writeLog("error", logger, f"❌ {source_id}: {exc}")

    documents.sort(key=lambda row: str(row.get("document_id")))
    atomic_write_jsonl(paths["documents"], documents)
    _save_failures(paths["failed"], failures)

    manifest.setdefault("steps", {})["extract"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "source_manifest": str(source_manifest_path),
        "source_manifest_sha256": source_manifest_sha256,
        "selected": len(sources),
        "documents": len(documents),
        "extracted": extracted_count,
        "failed": failed,
    }
    writeLog(
        "info",
        logger,
        f"✅ extract: {len(documents)} documentos, {failed} fallos.",
    )
    if not documents:
        raise RuntimeError("No se extrajo ningún documento; revisa failed.jsonl.")


def _suggested_checks(document: dict) -> list[str]:
    checks: list[str] = []
    mapping = {
        "empty_content": "Comprobar si la página está vacía, bloqueada o requiere JavaScript.",
        "short_content": "Revisar la extracción: puede ser un PDF escaneado o una página mínima.",
        "pdf_no_text": "PDF sin texto extraíble; valorar OCR o descartar para indexado.",
        "regional_or_local_scope": "Verificar el ámbito territorial y no presentarlo como nacional.",
        "needs_child_extraction": "Extraer documentos hijos antes de indexar esta página padre.",
        "directory_or_catalogue": "Extraer registros hijos y no indexar el directorio como documento final.",
        "child_links_detected": "Revisar los enlaces hijos y decidir cuáles son documentos indexables.",
        "pdf_child_links_detected": "Hay PDF enlazados; valorar extraer el protocolo o documento completo como hijo.",
        "source_requires_review": "Verificar emisor, fecha, vigencia, contactos y condiciones.",
    }
    for flag in document.get("review_flags", []):
        text = mapping.get(flag)
        if text and text not in checks:
            checks.append(text)
    if not checks:
        checks.append(
            "Verificar emisor, fecha, ámbito territorial, contactos y condiciones del servicio."
        )
    return checks


def build_review_queue(documents: list[dict]) -> list[dict]:
    """Construye la cola de revisión a partir de los documentos pendientes."""
    queue: list[dict] = []
    for document in documents:
        if not document.get("review_required_before_ingest"):
            continue
        content = str(document.get("content") or "")
        queue.append(
            {
                "document_id": document.get("document_id"),
                "source_id": document.get("source_id"),
                "title": document.get("title"),
                "source_url": document.get("source_url"),
                "final_url": document.get("final_url"),
                "priority": document.get("priority"),
                "document_kind": document.get("document_kind"),
                "content_status": document.get("content_status"),
                "content_chars": document.get("content_chars"),
                "review_flags": list(document.get("review_flags") or []),
                "suggested_checks": _suggested_checks(document),
                "content_preview": content[:600],
            }
        )
    queue.sort(key=lambda row: (str(row.get("source_id")), str(row.get("document_id"))))
    return queue


def _run_queue(
    paths: dict[str, Path],
    manifest: dict,
    *,
    force: bool,
) -> None:
    if not paths["documents"].exists():
        raise FileNotFoundError(
            f"No existe {paths['documents']}. Ejecuta antes el paso 'extract'."
        )
    documents = read_jsonl(paths["documents"])
    fingerprint = _queue_fingerprint(sha256_file(paths["documents"]))
    if _is_fresh(paths["review_queue"], manifest, "queue", fingerprint, force=force):
        writeLog("info", logger, f"⏭️  queue ya hecha: {paths['review_queue']}")
        return

    queue = build_review_queue(documents)
    atomic_write_jsonl(paths["review_queue"], queue)
    manifest.setdefault("steps", {})["queue"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "documents": len(documents),
        "queued": len(queue),
    }
    writeLog("info", logger, f"✅ queue: {len(queue)} documentos en revisión.")


def _index_eligible(document: dict) -> bool:
    return (
        document.get("content_status") == "verified_content"
        and document.get("index_policy") == "index_after_content_review"
        and document.get("corpus_tier") == "institutional_primary"
        and document.get("document_kind") in {"html_page", "pdf_document", "text_document"}
        and bool(str(document.get("content") or "").strip())
    )


def _run_review(
    paths: dict[str, Path],
    manifest: dict,
    *,
    force: bool,
) -> None:
    if not paths["documents"].exists():
        raise FileNotFoundError(
            f"No existe {paths['documents']}. Ejecuta antes el paso 'extract'."
        )
    if not paths["review_decisions"].exists():
        writeLog(
            "info",
            logger,
            f"⏭️  review sin decisiones: crea {paths['review_decisions']} "
            "para aprobar o rechazar documentos.",
        )
        manifest.setdefault("steps", {})["review"] = {
            "generated_at": utc_now(),
            "decisions": 0,
            "applied": 0,
            "verified": 0,
            "rejected": 0,
            "errors": 0,
            "decisions_path": str(paths["review_decisions"]),
        }
        return

    documents = read_jsonl(paths["documents"])
    by_id = {str(document.get("document_id")): document for document in documents}
    decisions = read_jsonl(paths["review_decisions"])
    errors: list[dict] = []
    applied = verified = rejected = 0

    for row in decisions:
        document_id = str(row.get("document_id") or "").strip()
        if not document_id or document_id not in by_id:
            errors.append(
                {
                    "document_id": document_id,
                    "error": "document_id no encontrado en documents.jsonl",
                    "decision": row,
                }
            )
            continue

        decision = str(row.get("decision") or "").strip().lower()
        status = str(row.get("content_status") or "").strip()
        if not status:
            status = _DECISION_TO_STATUS.get(decision, "")
        if status not in REVIEW_STATUSES:
            errors.append(
                {
                    "document_id": document_id,
                    "error": f"content_status/decision no válido: {status or decision!r}",
                    "decision": row,
                }
            )
            continue

        document = by_id[document_id]
        document["content_status"] = status
        document["review_decision"] = decision or status
        document["review_notes"] = row.get("notes")
        document["decision_recorded_at"] = utc_now()

        if status == "verified_content":
            document["review_required_before_ingest"] = False
            document["reviewed_at"] = utc_now()
            document["last_content_verified"] = utc_now()
            document["index_eligible"] = _index_eligible(document)
            verified += 1
        elif status in {"rejected", "historical"}:
            document["review_required_before_ingest"] = False
            document["reviewed_at"] = utc_now()
            document["index_eligible"] = False
            if status == "rejected":
                rejected += 1
        else:
            # Sigue pendiente de revisión o de extracción de hijos.
            document["review_required_before_ingest"] = True
            document["reviewed_at"] = None
            document["index_eligible"] = False
        applied += 1

    documents.sort(key=lambda row: str(row.get("document_id")))
    atomic_write_jsonl(paths["documents"], documents)
    atomic_write_jsonl(paths["review_errors"], errors)

    queue = build_review_queue(documents)
    atomic_write_jsonl(paths["review_queue"], queue)

    manifest.setdefault("steps", {})["review"] = {
        "generated_at": utc_now(),
        "decisions_path": str(paths["review_decisions"]),
        "decisions": len(decisions),
        "applied": applied,
        "verified": verified,
        "rejected": rejected,
        "errors": len(errors),
        "remaining_review_queue": len(queue),
    }
    writeLog(
        "info",
        logger,
        f"✅ review: {applied} decisiones aplicadas, {verified} verificadas, "
        f"{rejected} rechazadas, {len(errors)} errores.",
    )
    if errors:
        writeLog("warning", logger, f"Revisa {paths['review_errors']} para los errores.")


def _counts(paths: dict[str, Path]) -> dict[str, int]:
    return {
        "sources": len(read_jsonl(paths["sources"])),
        "fetched": len(read_jsonl(paths["fetch"])),
        "documents": len(read_jsonl(paths["documents"])),
        "review_queue": len(read_jsonl(paths["review_queue"])),
        "failed": len(read_jsonl(paths["failed"])),
    }


def run() -> None:
    """Punto de entrada del proceso CORPUS."""
    cfg = _config()
    paths = _paths(cfg)
    source_manifest_path = _source_manifest_path(cfg)
    source_manifest = _load_source_manifest(source_manifest_path)
    selected = select_sources(source_manifest["records"], cfg)

    if not selected:
        raise ValueError(
            "La selección de fuentes está vacía. Revisa params.corpus "
            "(prioridades, content_status, index_policy, corpus_tier)."
        )

    source_manifest_sha256 = sha256_file(source_manifest_path)
    writeLog("info", logger, "-" * 60)
    writeLog(
        "info",
        logger,
        f"🚀 [START] CORPUS — {len(selected)} fuentes seleccionadas",
    )
    writeLog("info", logger, f"   manifiesto: {source_manifest_path}")
    writeLog("info", logger, f"   output:     {paths['out_dir']}")
    writeLog("info", logger, f"   fuentes:    {', '.join(str(s['source_id']) for s in selected)}")

    if _arg("dry_run", False):
        writeLog("info", logger, "[dry-run] configuración resuelta; no se ejecuta nada.")
        writeLog(
            "info",
            logger,
            f"[dry-run] selección: {json.dumps([s['source_id'] for s in selected], ensure_ascii=False)}",
        )
        return

    ensure_dir(paths["out_dir"])
    ensure_dir(paths["raw_dir"])
    manifest = _load_manifest(paths["manifest"])
    manifest.setdefault("project", (processControl.config or {}).get("project", "violencia"))
    manifest.setdefault("proc", "CORPUS")
    manifest.setdefault("subject", _arg("subject"))
    manifest.setdefault("created_at", utc_now())
    manifest["corpus"] = cfg
    manifest["source_manifest"] = {
        "path": str(source_manifest_path),
        "sha256": source_manifest_sha256,
        "manifest_version": source_manifest.get("manifest_version"),
        "manifest_name": source_manifest.get("manifest_name"),
        "record_count": len(source_manifest.get("records", [])),
    }
    manifest["selection"] = {
        "selected": len(selected),
        "source_ids": [str(source["source_id"]) for source in selected],
        "filters": {
            "source_ids": cfg["source_ids"],
            "priorities": cfg["select_priorities"],
            "content_statuses": cfg["select_content_statuses"],
            "index_policies": cfg["select_index_policies"],
            "corpus_tiers": cfg["select_corpus_tiers"],
            "limit": cfg.get("limit"),
        },
    }
    manifest["provenance"] = environment_snapshot()

    atomic_write_jsonl(paths["sources"], selected)
    steps = _selected_steps()
    writeLog("info", logger, f"   pasos: {', '.join(steps)}")
    force = bool(_arg("force", False))

    if "fetch" in steps:
        _run_fetch(
            paths,
            cfg,
            manifest,
            source_manifest_path=source_manifest_path,
            source_manifest_sha256=source_manifest_sha256,
            force=force,
        )
    if "extract" in steps:
        _run_extract(
            paths,
            cfg,
            manifest,
            source_manifest_path=source_manifest_path,
            source_manifest_sha256=source_manifest_sha256,
            force=force,
        )
    if "queue" in steps:
        _run_queue(paths, manifest, force=force)
    if "review" in steps:
        _run_review(paths, manifest, force=force)

    manifest["counts"] = _counts(paths)
    _save_manifest(paths["manifest"], manifest)
    writeLog("info", logger, "✅ [DONE] CORPUS")


__all__ = [
    "DEFAULTS",
    "REVIEW_STATUSES",
    "STEPS",
    "build_review_queue",
    "run",
    "select_sources",
]
