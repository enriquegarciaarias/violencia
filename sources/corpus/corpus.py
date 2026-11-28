"""Proceso CORPUS: descarga, extracción y cola de revisión del corpus RAG.

Pasos (``--step`` permite reanudar desde uno concreto):

1. ``fetch``: selecciona fuentes del manifiesto v1.1 y descarga sus URL a
   ``results/output/{subject}/CORPUS/raw/{source_id}/``.
2. ``extract``: extrae texto y enlaces, detecta páginas padre/directorios y
   genera ``documents.jsonl`` con metadatos y marcas de revisión.
3. ``queue``: genera ``review_queue.jsonl`` (propiedad del proceso, solo
   lectura) y precarga ``review_decisions.jsonl`` con los documentos que
   requieren acción humana, conservando las decisiones ya tomadas.
4. ``review``: aplica las decisiones ``verified``/``rejected`` de
   ``review_decisions.jsonl``, materializa los documentos hijos pedidos con
   ``include_children``, resuelve los duplicados por contenido y actualiza
   ``content_status`` e ``index_eligible``.

``review_queue.jsonl`` es la vista generada: documentos pendientes, flags,
comprobaciones y ``child_candidates``; no se edita. ``review_decisions.jsonl``
es la worklist humana: solo documentos que requieren decisión humana (o que ya
tienen una decisión humana), con ``pending``, ``verified``/``rejected``,
``notes`` opcionales e ``include_children``. El operador no edita la cola ni
``documents.jsonl``. Los hijos heredan la decisión del padre.

El proceso **no indexa nada**. Deja documentos revisables y una cola explícita
para que ``INDEX`` solo consuma documentos con ``index_eligible = true``.
"""
from __future__ import annotations

import copy
import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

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
    "select_content_statuses": [
        "needs_content_review",
        "needs_child_extraction",
    ],
    "select_index_policies": [
        "index_after_content_review",
        "index_child_documents_only",
    ],
    "select_corpus_tiers": ["institutional_primary"],
    "limit": None,
    "timeout": 30.0,
    "max_retries": 2,
    "backoff_seconds": 2.0,
    "sleep_between_calls": 0.5,
    "max_bytes": 20_000_000,
    "min_content_chars": 500,
    "user_agent": "violencia-corpus/0.1 (research; corpus extraction)",
    "review_queue": "review_queue.jsonl",
    "review_decisions": "review_decisions.jsonl",
    # Legado: solo se lee para migrar el fichero único de la opción A.
    "review_items": "review_items.jsonl",
    "extra_sources": "extra_sources.jsonl",
    "extra_sources_resolved": "sources_extra.jsonl",
    "duplicates": "duplicates.jsonl",
    "max_child_depth": 3,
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

# El operador solo necesita dos decisiones finales. ``pending`` es el estado
# inicial de la lista de trabajo, no una decisión.
PENDING_DECISION = "pending"
FINAL_DECISIONS = {"verified", "verify", "reject", "rejected", "historical"}
# La lista de trabajo usa el vocabulario canónico; estas variantes solo se
# aceptan al leer decisiones antiguas.
CANONICAL_DECISIONS = {"verify": "verified", "reject": "rejected"}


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
    cfg["max_child_depth"] = int(cfg["max_child_depth"])
    if cfg["max_child_depth"] < 1:
        raise ValueError("params.corpus.max_child_depth debe ser >= 1.")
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


def _resolve_out_path(cfg: dict[str, Any], key: str, out_dir: Path) -> Path:
    """Resuelve un fichero de configuración relativo al directorio de salida."""
    raw = str(cfg.get(key) or "").strip()
    if not raw:
        raise ValueError(f"params.corpus.{key} no puede estar vacío.")
    path = Path(raw).expanduser()
    return path if path.is_absolute() else out_dir / path


def _paths(cfg: dict[str, Any]) -> dict[str, Path]:
    out_dir = process_dir("CORPUS")
    return {
        "out_dir": out_dir,
        "raw_dir": out_dir / "raw",
        "sources": out_dir / "sources.jsonl",
        "fetch": out_dir / "fetch.jsonl",
        "documents": out_dir / "documents.jsonl",
        "review_queue": _resolve_out_path(cfg, "review_queue", out_dir),
        "review_decisions": _resolve_out_path(cfg, "review_decisions", out_dir),
        "review_items": _resolve_out_path(cfg, "review_items", out_dir),
        "failed": out_dir / "failed.jsonl",
        "review_errors": out_dir / "review_errors.jsonl",
        "extra_sources": _resolve_out_path(cfg, "extra_sources", out_dir),
        "sources_extra": _resolve_out_path(cfg, "extra_sources_resolved", out_dir),
        "duplicates": _resolve_out_path(cfg, "duplicates", out_dir),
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


def _institutional_domains(records: list[dict]) -> set[str]:
    """Dominios institucionales declarados en el manifiesto."""
    domains: set[str] = set()
    for record in records:
        if str(record.get("corpus_tier") or "") != "institutional_primary":
            continue
        host = (urlparse(str(record.get("source_url") or "")).hostname or "").lower()
        if host:
            domains.add(host)
    return domains


def _is_institutional(url: str, domains: set[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def _append_extra_urls(path: Path, urls: list[str]) -> int:
    """Añade URLs nuevas al fichero de entrada manual (deduplicadas)."""
    rows = read_jsonl(path) if path.exists() else []
    known = {
        _url_key(str((row.get("url") if isinstance(row, dict) else row) or ""))
        for row in rows
    }
    known.discard("")
    added = 0
    for url in urls:
        url = str(url or "").strip()
        key = _url_key(url)
        if not key or key in known:
            continue
        rows.append({"url": url})
        known.add(key)
        added += 1
    if added:
        atomic_write_jsonl(path, rows)
    return added


def _url_key(url: str) -> str:
    """Clave de comparación de URLs (sin esquema, sin fragmento, sin barra final).

    Agrupa ``http``/``https``, ``www`` con y sin barra final y descarta el
    fragmento, para no duplicar el mismo documento por una variante de la URL.
    """
    parsed = urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    if not host:
        return ""
    port = f":{parsed.port}" if parsed.port and parsed.port not in (80, 443) else ""
    path = (parsed.path or "/").rstrip("/") or "/"
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{host}{port}{path}{query}"


def _known_corpus_urls(
    records: list[dict], documents_path: Path | None
) -> dict[str, tuple[str, str]]:
    """URLs ya presentes en el manifiesto o en documentos descargados."""
    known: dict[str, tuple[str, str]] = {}
    for record in records:
        key = _url_key(record.get("source_url") or "")
        if key:
            known[key] = ("manifiesto", str(record.get("source_id")))
    if documents_path is not None and documents_path.exists():
        for document in read_jsonl(documents_path):
            # Los documentos de fuentes manuales (WEB-###) no cuentan como
            # "ya está en el corpus": son la propia entrada que se re-resuelve.
            if str(document.get("source_id") or "").startswith("WEB-"):
                continue
            for field in ("document_url", "final_url"):
                key = _url_key(document.get(field) or "")
                if key and key not in known:
                    known[key] = ("documento", str(document.get("document_id")))
    return known


def _resolve_extra_sources(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    records: list[dict],
) -> tuple[list[dict], dict[str, Any]]:
    """Convierte ``extra_sources.jsonl`` en fuentes sintéticas ``WEB-###``.

    El operador escribe solo la URL. El sistema rellena la estructura con
    valores conservadores: prioridad P1, revisión obligatoria y tier
    institucional solo si el dominio ya figura como institucional en el
    manifiesto. El resultado se guarda en ``sources_extra.jsonl`` (propiedad
    de la máquina); las decisiones humanas siguen en ``review_decisions.jsonl``.
    """
    raw_path = paths["extra_sources"]
    resolved_path = paths["sources_extra"]
    raw_rows = read_jsonl(raw_path) if raw_path.exists() else []
    if not raw_rows:
        if resolved_path.exists():
            resolved_path.unlink()
        return [], {
            "raw_entries": 0,
            "resolved": 0,
            "ignored": [],
            "path": str(raw_path),
        }

    domains = _institutional_domains(records)
    known_urls = _known_corpus_urls(records, paths.get("documents"))

    resolved: list[dict] = []
    ignored: list[dict] = []
    seen: dict[str, str] = {}
    # Los IDs ya asignados se conservan por URL: borrar una entrada del final
    # del fichero no renumera las demás.
    previous = {
        _url_key(record.get("source_url") or ""): record
        for record in (read_jsonl(resolved_path) if resolved_path.exists() else [])
        if record.get("source_url")
    }
    used_ids = {str(record.get("source_id")) for record in previous.values()}

    def next_source_id() -> str:
        index = 1
        while f"WEB-{index:03d}" in used_ids:
            index += 1
        source_id = f"WEB-{index:03d}"
        used_ids.add(source_id)
        return source_id

    for row in raw_rows:
        if isinstance(row, str):
            row = {"url": row}
        url = str(row.get("url") or "").strip()
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            ignored.append({"url": url, "reason": "URL no válida"})
            continue
        key = _url_key(url)
        if key in known_urls:
            where, identifier = known_urls[key]
            ignored.append(
                {"url": url, "reason": f"ya está en el corpus ({where}: {identifier})"}
            )
            continue
        if key in seen:
            ignored.append({"url": url, "reason": f"duplicada ({seen[key]})"})
            continue

        source_id = previous.get(key, {}).get("source_id") or next_source_id()
        institutional = _is_institutional(url, domains)
        seen[key] = source_id
        resolved.append(
            {
                "source_id": source_id,
                "title": str(row.get("title") or url),
                "issuer": row.get("issuer"),
                "source_type": (
                    "government_guidance" if institutional else "third_sector_source"
                ),
                "source_url": url,
                "format_expected": ["HTML", "PDF"],
                "native_categories": [],
                "category_group": [],
                "support_domain": [],
                "geographic_scope": "unknown_verify",
                "geographic_scope_raw": "unverified",
                "autonomous_communities": [],
                "province": None,
                "municipality": None,
                "territory_notes": None,
                "extract_fields": [],
                "ingestion_method": "manual intake; HTML/PDF extraction",
                "document_selector": "main content",
                "priority": str(row.get("priority") or "P1"),
                "acquisition_status": "manual_intake",
                "content_status": "needs_content_review",
                "index_policy": "index_after_content_review",
                "corpus_tier": (
                    "institutional_primary"
                    if institutional
                    else "complementary_third_sector"
                ),
                "canonical_source_id": None,
                "supersedes": [],
                "superseded_by": [],
                "supersession_note": None,
                "review_required_before_ingest": True,
                "verification_note": str(
                    row.get("notes")
                    or "Alta manual: verificar emisor, ámbito territorial y vigencia."
                ),
                "refresh_policy": "review on change",
                "rag_use": "manual intake; revisar antes de indexar",
                "last_url_checked": None,
                "last_content_checked": None,
                "document_version": None,
                "legal_reference": None,
                "child_documents": [],
                "manifest_version": "manual",
                "language_source": "es",
                "language_query_expected": ["en", "es"],
                "embedding_recommendation": "multilingual",
                "origin": "manual_intake",
            }
        )

    atomic_write_jsonl(resolved_path, resolved)
    for item in ignored:
        writeLog("warning", logger, f"⚠️  intake: {item['url']} — {item['reason']}")
    return resolved, {
        "raw_entries": len(raw_rows),
        "resolved": len(resolved),
        "ignored": ignored,
        "path": str(raw_path),
        "resolved_path": str(resolved_path),
        "institutional_domains": len(domains),
    }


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
    source_ids: list[str],
    cfg: dict[str, Any],
) -> str:
    return sha256_json(
        {
            "source_manifest_sha256": source_manifest_sha256,
            "fetch_sha256": fetch_sha256,
            # La selección forma parte del fingerprint: retirar una fuente
            # (p. ej. borrar una entrada de extra_sources.jsonl) debe rehacer
            # documents.jsonl aunque fetch.jsonl no cambie.
            "source_ids": source_ids,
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
    if scope == "unknown_verify":
        flags.append("scope_unverified")
    elif scope not in {"national", "national_framework_regional_management", "not_applicable"}:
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
    sources = read_jsonl(paths["sources"])
    fingerprint = _extract_fingerprint(
        source_manifest_sha256,
        fetch_sha256,
        [str(source["source_id"]) for source in sources],
        cfg,
    )
    if _is_fresh(paths["documents"], manifest, "extract", fingerprint, force=force):
        writeLog("info", logger, f"⏭️  extract ya hecho: {paths['documents']}")
        return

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
        "scope_unverified": "Ámbito territorial sin verificar: confirmarlo antes de aprobar.",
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


def _child_links_ranked(document: dict) -> list[dict]:
    """Enlaces hijos de un documento: primero los PDF y después el resto.

    El orden es estable (orden del HTML dentro de cada grupo), de modo que las
    referencias ``c1``, ``c2``… que ve el revisor no cambian entre ejecuciones.
    """
    links = [link for link in (document.get("child_links") or []) if link.get("url")]
    if not links:
        # Un hijo HTML no tiene ``child_links``: se usan sus enlaces, pero solo
        # los del mismo dominio (un enlace externo no es un hijo del corpus).
        links = [
            link
            for link in (document.get("links") or [])
            if link.get("url") and link.get("same_domain")
        ]
    pdfs = [link for link in links if _is_pdf_link(link.get("url"))]
    others = [link for link in links if not _is_pdf_link(link.get("url"))]
    # Los enlaces con texto son más fáciles de identificar que los iconos.
    named = [link for link in others if str(link.get("text") or "").strip()]
    unnamed = [link for link in others if not str(link.get("text") or "").strip()]
    return pdfs + named + unnamed


def _child_candidates(document: dict, limit: int = 60) -> list[dict]:
    """Candidatos a documento hijo con una referencia corta para la decisión."""
    return [
        {
            "ref": f"c{index}",
            "url": link.get("url"),
            "text": link.get("text") or "",
            "pdf": _is_pdf_link(link.get("url")),
        }
        for index, link in enumerate(_child_links_ranked(document)[:limit], start=1)
    ]


def _review_item_metadata(document: dict) -> dict:
    """Metadatos de un documento para la lista de trabajo."""
    content = str(document.get("content") or "")
    return {
        "document_id": document.get("document_id"),
        "source_id": document.get("source_id"),
        "title": document.get("title"),
        "source_url": document.get("source_url"),
        "final_url": document.get("final_url"),
        "priority": document.get("priority"),
        "document_kind": document.get("document_kind"),
        "parent_document_id": document.get("parent_document_id"),
        "content_status": document.get("content_status"),
        "content_chars": document.get("content_chars"),
        "review_flags": list(document.get("review_flags") or []),
        "suggested_checks": _suggested_checks(document),
        "child_candidates": _child_candidates(document),
        "content_preview": content[:600],
    }


def build_review_queue(documents: list[dict]) -> list[dict]:
    """Construye la cola de revisión a partir de los documentos pendientes."""
    queue = [
        _review_item_metadata(document)
        for document in documents
        if document.get("review_required_before_ingest")
    ]
    queue.sort(key=lambda row: (str(row.get("source_id")), str(row.get("document_id"))))
    return queue


def _decision_metadata(source: dict) -> dict:
    """Metadatos mínimos para la worklist humana.

    El detalle completo (preview, flags de extracción, candidatos, etc.) vive
    en ``review_queue.jsonl`` y ``documents.jsonl``. Aquí solo se conserva lo
    necesario para abrir la página y decidir.
    """
    return {
        "document_id": source.get("document_id"),
        "source_id": source.get("source_id"),
        "title": source.get("title"),
        "source_url": source.get("source_url"),
        "final_url": source.get("final_url"),
        "review_flags": list(source.get("review_flags") or []),
    }


def build_review_decisions(
    documents: list[dict],
    previous_decisions: list[dict] | None = None,
    legacy_decisions: list[dict] | None = None,
) -> list[dict]:
    """Construye la worklist humana conservando decisiones previas.

    Incluye solo documentos que requieren acción humana (pendientes o con
    decisión humana registrada), no los aprobados automáticamente. Las
    decisiones se reciclan por ``document_id``; la ficha se mantiene compacta
    y el detalle queda en ``review_queue.jsonl`` y ``documents.jsonl``.
    """
    by_id = {str(document.get("document_id")): document for document in documents}
    previous = {
        str(row.get("document_id")): row
        for row in (previous_decisions or [])
        if str(row.get("document_id") or "").strip()
    }
    legacy = {
        str(row.get("document_id")): row
        for row in (legacy_decisions or [])
        if str(row.get("document_id") or "").strip()
    }
    pending = {
        str(row.get("document_id")): row for row in build_review_queue(documents)
    }

    ids = set(pending)
    ids.update(document_id for document_id in previous if document_id in by_id)
    ids.update(document_id for document_id in legacy if document_id in by_id)
    # Decisiones sobre hijos que aún no existen (se materializan en review) o
    # que no se pudieron materializar. Se conservan para no perder la decisión.
    ids.update(
        document_id
        for document_id, row in {**legacy, **previous}.items()
        if document_id not in by_id and row.get("include_children")
    )

    items: list[dict] = []
    for document_id in sorted(ids):
        document = by_id.get(document_id)
        prior = previous.get(document_id) or legacy.get(document_id) or {}
        metadata = _decision_metadata(document if document is not None else prior)
        raw_decision = str(prior.get("decision") or "").strip().lower()
        if raw_decision in {"needs_content_review", "needs_child_extraction"}:
            raw_decision = PENDING_DECISION
        raw_decision = CANONICAL_DECISIONS.get(raw_decision, raw_decision)
        decision = (
            raw_decision
            if raw_decision in FINAL_DECISIONS | {PENDING_DECISION}
            else PENDING_DECISION
        )
        item = {
            **metadata,
            "decision": decision,
            "include_children": list(prior.get("include_children") or []),
            "index_parent": prior.get("index_parent"),
            "notes": str(prior.get("notes") or ""),
        }
        if item["index_parent"] is None:
            item.pop("index_parent")
        # ``final_url`` solo aporta algo cuando difiere de ``source_url``; si
        # no, la fila se queda con una sola URL.
        if item.get("final_url") == item.get("source_url"):
            item.pop("final_url", None)
        if not item.get("review_flags"):
            item.pop("review_flags", None)
        items.append(item)
    items.sort(key=lambda row: (str(row.get("source_id")), str(row.get("document_id"))))
    return items


def _review_decisions_path(paths: dict[str, Path]) -> Path:
    """Ruta activa de la worklist humana."""
    return paths.get("review_decisions") or paths["review_items"]


def _sync_review_decisions(
    paths: dict[str, Path],
    documents: list[dict],
    *,
    previous_decisions: list[dict] | None = None,
) -> list[dict]:
    """Escribe la worklist humana, migrando la opción A si procede."""
    path = _review_decisions_path(paths)
    if previous_decisions is None:
        previous_decisions = read_jsonl(path) if path.exists() else []
        legacy: list[dict] = []
        legacy_path = paths.get("review_items")
        if (
            not path.exists()
            and legacy_path is not None
            and legacy_path != path
            and legacy_path.exists()
        ):
            legacy = read_jsonl(legacy_path)
    else:
        legacy = []
    decisions = build_review_decisions(documents, previous_decisions, legacy)
    atomic_write_jsonl(path, decisions)
    return decisions


def _pending_review_decisions(decisions: list[dict]) -> list[dict]:
    return [row for row in decisions if row.get("decision") == PENDING_DECISION]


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
    queue = build_review_queue(documents)
    atomic_write_jsonl(paths["review_queue"], queue)
    decisions = _sync_review_decisions(paths, documents)
    pending = _pending_review_decisions(decisions)
    manifest.setdefault("steps", {})["queue"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "documents": len(documents),
        "queue_path": str(paths["review_queue"]),
        "queue": len(queue),
        "decisions_path": str(_review_decisions_path(paths)),
        "decisions": len(decisions),
        "pending": len(pending),
    }
    writeLog(
        "info",
        logger,
        f"✅ queue: {len(queue)} en {paths['review_queue'].name}; "
        f"{len(pending)} pendientes en {_review_decisions_path(paths).name} "
        f"({len(decisions)} filas humanas).",
    )


def _index_eligible(document: dict) -> bool:
    """Indica si el documento entra en el corpus.

    Una decisión ``verified`` significa que su contenido entra: no se descarta
    por ser página de directorio o de aterrizaje. Solo bloquean la política de
    indexado, el tier y la falta de contenido.
    """
    return (
        document.get("content_status") == "verified_content"
        and document.get("index_policy") == "index_after_content_review"
        and document.get("corpus_tier") == "institutional_primary"
        and not str(document.get("duplicate_of") or "").strip()
        and bool(str(document.get("content") or "").strip())
    )


# Un documento solo se compara si tiene texto suficiente: por debajo se
# confundirían menús y pies de página.
DUPLICATE_MIN_CHARS = 400
# Jaccard sobre shingles de 5 palabras. Medido en este corpus: la misma norma
# en PDF y en HTML del BOE da 0,92–0,94; dos normas distintas, 0,11.
DUPLICATE_SIMILARITY = 0.85
# Si una versión tiene menos del 60 % del texto de la otra, es un resumen, no
# una copia: no se compara.
DUPLICATE_LENGTH_RATIO = 0.60
DUPLICATE_SHINGLE_SIZE = 5


def _content_tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.findall(r"[0-9a-záéíóúüñç]+", normalized)


def _content_shingles(text: str) -> set[str]:
    tokens = _content_tokens(text)
    if not tokens:
        return set()
    if len(tokens) <= DUPLICATE_SHINGLE_SIZE:
        return {" ".join(tokens)}
    return {
        " ".join(tokens[index : index + DUPLICATE_SHINGLE_SIZE])
        for index in range(len(tokens) - DUPLICATE_SHINGLE_SIZE + 1)
    }


def _document_shingles(
    document: dict, cache: dict[str, set[str]] | None = None
) -> set[str]:
    key = str(document.get("document_id"))
    if cache is not None and key in cache:
        return cache[key]
    shingles = _content_shingles(str(document.get("content") or ""))
    if cache is not None:
        cache[key] = shingles
    return shingles


def _similar_length(document: dict, other: dict) -> bool:
    left = len(str(document.get("content") or ""))
    right = len(str(other.get("content") or ""))
    if not left or not right:
        return False
    ratio = left / right
    return DUPLICATE_LENGTH_RATIO <= ratio <= 1 / DUPLICATE_LENGTH_RATIO


def _pair_similarity(
    document: dict, other: dict, cache: dict[str, set[str]] | None = None
) -> float:
    """Similitud 0–1 entre dos documentos (1.0 si el texto es idéntico)."""
    if not _similar_length(document, other):
        return 0.0
    left_hash = document.get("content_sha256")
    right_hash = other.get("content_sha256")
    if left_hash and right_hash and left_hash == right_hash:
        return 1.0
    left = _document_shingles(document, cache)
    right = _document_shingles(other, cache)
    if not left or not right:
        return 0.0
    intersection = len(left & right)
    union = len(left) + len(right) - intersection
    return intersection / union if union else 0.0


def _find_duplicate(
    document: dict,
    documents: list[dict],
    *,
    cache: dict[str, set[str]] | None = None,
) -> tuple[dict | None, float]:
    """Busca un documento ya presente con el mismo contenido."""
    if len(str(document.get("content") or "")) < DUPLICATE_MIN_CHARS:
        return None, 0.0
    best: dict | None = None
    best_similarity = 0.0
    for other in documents:
        if str(other.get("document_id")) == str(document.get("document_id")):
            continue
        if other.get("duplicate_of"):
            continue
        if len(str(other.get("content") or "")) < DUPLICATE_MIN_CHARS:
            continue
        similarity = _pair_similarity(document, other, cache)
        if similarity > best_similarity:
            best, best_similarity = other, similarity
    if best is not None and best_similarity >= DUPLICATE_SIMILARITY:
        return best, best_similarity
    return None, 0.0


def _canonical_rank(document: dict) -> tuple:
    """Orden de preferencia para quedarse con una copia.

    Primero las fuentes del manifiesto (curadas), luego las páginas frente a
    sus hijos, después la prioridad y, como desempate estable, el ID.
    """
    manual = (
        1
        if str(document.get("origin") or "") == "manual_intake"
        or str(document.get("source_id") or "").startswith("WEB-")
        else 0
    )
    child = 1 if document.get("parent_document_id") else 0
    unusable = (
        1
        if document.get("content_status") in {"rejected", "historical"}
        else 0
    )
    return (
        manual,
        child,
        unusable,
        _priority_rank(document.get("priority")),
        str(document.get("document_id")),
    )


def _duplicate_record(
    document: dict,
    canonical: dict,
    similarity: float,
    *,
    stage: str,
    action: str,
) -> dict:
    return {
        "detected_at": utc_now(),
        "stage": stage,
        "document_id": document.get("document_id"),
        "source_id": document.get("source_id"),
        "document_url": document.get("document_url") or document.get("final_url"),
        "content_chars": document.get("content_chars"),
        "duplicate_of": canonical.get("document_id"),
        "canonical_source_id": canonical.get("source_id"),
        "similarity": round(float(similarity), 4),
        "action": action,
    }


def _clear_duplicate_marks(documents: list[dict]) -> None:
    for document in documents:
        document.pop("duplicate_of", None)
        document.pop("duplicate_similarity", None)
        flags = document.get("review_flags")
        if isinstance(flags, list) and "duplicate_content" in flags:
            flags.remove("duplicate_content")


def _mark_duplicate(document: dict, canonical: dict, similarity: float) -> None:
    document["duplicate_of"] = canonical.get("document_id")
    document["duplicate_similarity"] = round(float(similarity), 4)
    document["index_eligible"] = False
    flags = document.setdefault("review_flags", [])
    if isinstance(flags, list) and "duplicate_content" not in flags:
        flags.append("duplicate_content")


def _resolve_duplicates(
    documents: list[dict],
    *,
    cache: dict[str, set[str]] | None = None,
) -> list[dict]:
    """Marca los documentos cuyo contenido ya está en otro del corpus.

    Devuelve el registro de duplicados. No borra nada: el documento duplicado
    conserva su traza, pero queda ``duplicate_of`` y fuera del índice. El
    canónico se elige por ``_canonical_rank`` (fuente del manifiesto primero).
    """
    _clear_duplicate_marks(documents)
    pool = [
        document
        for document in documents
        if len(str(document.get("content") or "")) >= DUPLICATE_MIN_CHARS
    ]
    if len(pool) < 2:
        return []

    ranked = sorted(pool, key=_canonical_rank)
    consumed: set[str] = set()
    records: list[dict] = []
    for index, canonical in enumerate(ranked):
        canonical_id = str(canonical.get("document_id"))
        if canonical_id in consumed:
            continue
        for other in ranked[index + 1 :]:
            other_id = str(other.get("document_id"))
            if other_id in consumed:
                continue
            similarity = _pair_similarity(canonical, other, cache)
            if similarity < DUPLICATE_SIMILARITY:
                continue
            consumed.add(other_id)
            _mark_duplicate(other, canonical, similarity)
            records.append(
                _duplicate_record(
                    other,
                    canonical,
                    similarity,
                    stage="review",
                    action="not_indexed",
                )
            )
    return records


_NON_INDEXABLE_NOTES = {
    "index_child_documents_only": "solo se indexan sus documentos hijos",
    "alias_only": "es un alias, no un documento",
    "do_not_index": "política do_not_index",
}


def _resolve_child_entries(document: dict, entries: Any) -> list[dict]:
    """Resuelve ``include_children`` a URLs concretas.

    Admite referencias cortas (``c1``), URLs completas y objetos
    ``{"ref": "c1"}`` o ``{"url": "https://…"}``.
    """
    if not entries:
        return []
    if isinstance(entries, (str, dict)):
        entries = [entries]

    candidates = {item["ref"]: item for item in _child_candidates(document)}
    resolved: list[dict] = []
    seen: set[str] = set()
    for entry in entries:
        ref = None
        url = None
        if isinstance(entry, dict):
            ref = entry.get("ref")
            url = entry.get("url")
        else:
            text = str(entry).strip()
            if re.fullmatch(r"c\d+", text, flags=re.I):
                ref = text.lower()
            else:
                url = text

        if ref:
            key = str(ref).strip().lower()
            candidate = candidates.get(key)
            if candidate is None:
                raise ValueError(
                    f"referencia de hijo desconocida: {ref!r} "
                    f"(disponibles: {', '.join(candidates) or 'ninguna'})"
                )
            url = candidate["url"]

        url = str(url or "").strip()
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"URL de hijo no válida: {url!r}")
        if url in seen:
            continue
        seen.add(url)
        resolved.append({"url": url, "ref": ref})
    return resolved


def _child_kind(content_type: str, raw_path: Any) -> str:
    content_type = (content_type or "").split(";", 1)[0].strip().lower()
    if content_type == "application/pdf" or str(raw_path or "").lower().endswith(".pdf"):
        return "pdf_document"
    if "html" in content_type:
        return "html_page"
    return "text_document"


def _next_child_document_id(source_id: str, existing: set[str]) -> str:
    prefix = f"{source_id}-doc-"
    used = [
        int(document_id[len(prefix):])
        for document_id in existing
        if document_id.startswith(prefix) and document_id[len(prefix):].isdigit()
    ]
    return f"{prefix}{max(used, default=0) + 1:03d}"


def _child_slug(url: str) -> str:
    name = unquote(Path(urlparse(url).path).name)
    name = re.sub(r"[^0-9A-Za-z._-]+", "-", name).strip("-._")
    if not name:
        name = "child"
    if len(name) > 90:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:80] + dot + ext) if dot else name[:90]
    return name


def _build_child_document(
    parent: dict,
    fetch_row: dict,
    extracted: dict,
    cfg: dict[str, Any],
    *,
    document_id: str,
) -> dict[str, Any]:
    """Construye el documento hijo reutilizando los metadatos de la fuente."""
    content = str(extracted.get("text") or "").strip()
    content_type = str(fetch_row.get("content_type") or "")
    kind = _child_kind(content_type, fetch_row.get("raw_path"))

    flags = ["child_document"]
    if not content:
        flags.append("empty_content")
    elif len(content) < cfg["min_content_chars"]:
        flags.append("short_content")

    index_policy = parent.get("index_policy")
    if index_policy == "index_child_documents_only":
        index_policy = "index_after_content_review"

    document: dict[str, Any] = {
        "document_id": document_id,
        "source_id": parent.get("source_id"),
        "source_title": parent.get("source_title"),
        "title": extracted.get("title") or _child_slug(str(fetch_row.get("source_url") or "")),
        "h1": extracted.get("h1") or "",
        "document_kind": kind,
        "document_level": "child",
        "parent_document_id": parent.get("document_id"),
        "root_document_id": parent.get("root_document_id") or parent.get("document_id"),
        "document_url": fetch_row.get("source_url"),
        "content": content,
        "content_sha256": sha256_text(content),
        "content_chars": len(content),
        "content_type": content_type,
        "encoding": fetch_row.get("encoding"),
        "extraction_method": extracted.get("extraction_method"),
        "pages": extracted.get("pages"),
        "links": list(extracted.get("links") or [])[:200],
        "child_links": [],
        "raw_file": None,
        "raw_path": fetch_row.get("raw_path"),
        "raw_sha256": fetch_row.get("raw_sha256"),
        "http_status": fetch_row.get("http_status"),
        "final_url": fetch_row.get("final_url"),
        "retrieved_at": fetch_row.get("fetched_at"),
        "language": parent.get("language"),
        "language_detection": "not_implemented",
        "content_status": "needs_content_review",
        "review_required_before_ingest": True,
        "index_eligible": False,
        "review_flags": list(dict.fromkeys(flags)),
        "review_notes": None,
        "reviewed_at": None,
        "last_content_verified": None,
    }
    for field in SOURCE_COPY_FIELDS:
        document[field] = parent.get(field)
    document["index_policy"] = index_policy
    document["source_content_status"] = parent.get("source_content_status")
    return document


def _document_depth(document: dict, by_id: dict[str, dict]) -> int:
    """Profundidad del documento en la cadena de hijos (1 = fuente raíz)."""
    depth = 1
    seen = {str(document.get("document_id"))}
    parent_id = str(document.get("parent_document_id") or "")
    while parent_id and parent_id in by_id and parent_id not in seen:
        seen.add(parent_id)
        depth += 1
        parent_id = str(by_id[parent_id].get("parent_document_id") or "")
    return depth


def _materialize_children(
    paths: dict[str, Path],
    cfg: dict[str, Any],
    parent: dict,
    entries: Any,
    documents: list[dict],
    session: requests.Session,
    errors: list[dict],
    duplicates: list[dict] | None = None,
    cache: dict[str, set[str]] | None = None,
) -> list[dict]:
    """Descarga y extrae los hijos declarados en ``include_children``."""
    parent_id = str(parent.get("document_id"))
    try:
        resolved = _resolve_child_entries(parent, entries)
    except ValueError as exc:
        errors.append(
            {
                "stage": "children",
                "document_id": parent_id,
                "source_id": parent.get("source_id"),
                "error": str(exc),
                "failed_at": utc_now(),
            }
        )
        return []

    source_id = str(parent.get("source_id"))
    known_urls = {
        str(document.get("document_url") or "")
        for document in documents
        if document.get("parent_document_id") == parent_id
    }
    existing_ids = {str(document.get("document_id")) for document in documents}
    created: list[dict] = []

    for entry in resolved:
        url = entry["url"]
        if url in known_urls:
            writeLog("info", logger, f"⏭️  {parent_id}: hijo ya materializado ({url})")
            continue

        document_id = _next_child_document_id(source_id, existing_ids)
        dest_dir = paths["raw_dir"] / source_id / "children" / document_id
        try:
            fetch_row = fetch_url(
                session,
                url,
                dest_dir,
                timeout=cfg["timeout"],
                max_retries=cfg["max_retries"],
                backoff_seconds=cfg["backoff_seconds"],
                max_bytes=cfg["max_bytes"],
                user_agent=cfg["user_agent"],
            )
            extracted = extract_raw(
                Path(str(fetch_row["raw_path"])),
                str(fetch_row.get("content_type") or ""),
                str(fetch_row.get("final_url") or url),
                encoding=fetch_row.get("encoding"),
            )
        except (FetchError, ExtractionError) as exc:
            errors.append(
                {
                    "stage": "children",
                    "document_id": document_id,
                    "parent_document_id": parent_id,
                    "source_id": source_id,
                    "url": url,
                    "error": f"hijo no materializado: {exc}",
                    "failed_at": utc_now(),
                }
            )
            writeLog("error", logger, f"❌ {parent_id}: hijo {url} — {exc}")
            continue

        child = _build_child_document(
            parent, fetch_row, extracted, cfg, document_id=document_id
        )
        child["raw_file"] = _relative_raw_file(str(fetch_row["raw_path"]), paths["out_dir"])
        child["child_ref"] = entry.get("ref")

        # Duplicado por contenido: no se materializa. Se prefiere el documento
        # que ya está (fuente curada antes que hijo de una fuente manual).
        duplicate, similarity = _find_duplicate(child, documents, cache=cache)
        if duplicate is not None and _canonical_rank(duplicate) <= _canonical_rank(child):
            if duplicates is not None:
                duplicates.append(
                    _duplicate_record(
                        child,
                        duplicate,
                        similarity,
                        stage="children",
                        action="not_materialized",
                    )
                )
            writeLog(
                "warning",
                logger,
                f"⚠️  {parent_id}: hijo {url} no materializado — su contenido ya "
                f"está en {duplicate.get('document_id')} ({similarity:.0%})",
            )
            continue

        documents.append(child)
        existing_ids.add(document_id)
        known_urls.add(url)
        created.append(child)
        writeLog(
            "info",
            logger,
            f"➕ {document_id}: hijo de {parent_id} ({child['document_kind']}, "
            f"{child['content_chars']} chars)",
        )

    return created


def _apply_status(
    document: dict,
    status: str,
    *,
    decision: str | None,
    notes: Any,
    inherited_from: str | None = None,
) -> None:
    """Aplica un estado de revisión y recalcula ``index_eligible``."""
    document["content_status"] = status
    document["review_decision"] = decision or status
    document["review_notes"] = notes
    document["decision_recorded_at"] = utc_now()
    if inherited_from:
        document["decision_inherited_from"] = inherited_from

    if status == "verified_content":
        document["review_required_before_ingest"] = False
        document["reviewed_at"] = utc_now()
        document["last_content_verified"] = utc_now()
        document["index_eligible"] = _index_eligible(document)
    elif status in {"rejected", "historical"}:
        document["review_required_before_ingest"] = False
        document["reviewed_at"] = utc_now()
        document["index_eligible"] = False
    else:
        # Sigue pendiente de revisión o de extracción de hijos.
        document["review_required_before_ingest"] = True
        document["reviewed_at"] = None
        document["index_eligible"] = False


def _review_warnings(documents: list[dict]) -> list[dict]:
    """Avisos para que la revisión no sea silenciosa."""
    parents_with_children = {
        str(document.get("parent_document_id"))
        for document in documents
        if document.get("parent_document_id")
    }
    warnings: list[dict] = []
    for document in documents:
        if document.get("content_status") != "verified_content":
            continue
        document_id = str(document.get("document_id"))
        if document.get("index_scope") == "children_only":
            continue
        if document.get("index_eligible"):
            kind = document.get("document_kind")
            if (
                kind in {"directory_page", "catalogue_page", "landing_page", "parent_page"}
                and document_id not in parents_with_children
            ):
                warnings.append(
                    {
                        "document_id": document_id,
                        "warning": (
                            "página de directorio o aterrizaje aprobada sin hijos: "
                            "se indexará el texto de la página. Añade "
                            "'include_children' si querías un documento hijo."
                        ),
                    }
                )
            continue
        if document.get("duplicate_of"):
            similarity = float(document.get("duplicate_similarity") or 0.0)
            reason = (
                f"duplicado por contenido de {document.get('duplicate_of')} "
                f"(similitud {similarity:.0%})"
            )
        else:
            reason = _NON_INDEXABLE_NOTES.get(str(document.get("index_policy") or ""))
        if not reason:
            reason = "sin contenido extraíble" if not str(document.get("content") or "").strip() else (
                f"index_policy={document.get('index_policy')}, "
                f"corpus_tier={document.get('corpus_tier')}"
            )
        warnings.append(
            {
                "document_id": document_id,
                "warning": f"verificado pero no indexable: {reason}.",
            }
        )
    return warnings


def _run_review(
    paths: dict[str, Path],
    manifest: dict,
    *,
    force: bool,
    cfg: dict[str, Any] | None = None,
) -> None:
    if not paths["documents"].exists():
        raise FileNotFoundError(
            f"No existe {paths['documents']}. Ejecuta antes el paso 'extract'."
        )

    cfg = _config() if cfg is None else cfg
    documents = read_jsonl(paths["documents"])
    decisions_path = _review_decisions_path(paths)

    # Crea o actualiza la worklist humana. Si es la primera ejecución tras el
    # cambio de la opción A, migra el antiguo review_items.jsonl.
    _sync_review_decisions(paths, documents)
    decisions = read_jsonl(decisions_path)
    errors: list[dict] = []
    applied = verified = rejected = inherited = 0
    children_created = 0
    duplicates: list[dict] = []
    shingle_cache: dict[str, set[str]] = {}

    # 1) Materializar los hijos pedidos en la misma decisión que el padre.
    #    Se repite hasta punto fijo para admitir decisiones fuera de orden y
    #    cadenas padre -> hijo -> nieto (profundidad máxima configurable).
    max_depth = int(cfg["max_child_depth"])
    by_id = {str(document.get("document_id")): document for document in documents}
    remaining = [
        row
        for row in decisions
        if row.get("include_children")
        and str(row.get("decision") or "").strip().lower() in FINAL_DECISIONS
    ]
    session = requests.Session()
    try:
        while remaining:
            by_id = {str(document.get("document_id")): document for document in documents}
            retry: list[dict] = []
            progressed = False
            for row in remaining:
                document_id = str(row.get("document_id") or "").strip()
                parent = by_id.get(document_id)
                if parent is None:
                    # Puede aparecer en una iteración posterior (es un hijo).
                    retry.append(row)
                    continue
                depth = _document_depth(parent, by_id)
                if depth >= max_depth:
                    errors.append(
                        {
                            "stage": "children",
                            "document_id": document_id,
                            "error": (
                                f"profundidad máxima de hijos alcanzada "
                                f"({max_depth}); no se materializan más niveles"
                            ),
                            "failed_at": utc_now(),
                        }
                    )
                    continue
                created = _materialize_children(
                    paths,
                    cfg,
                    parent,
                    row.get("include_children"),
                    documents,
                    session,
                    errors,
                    duplicates=duplicates,
                    cache=shingle_cache,
                )
                if created:
                    progressed = True
                    children_created += len(created)
            if not retry or not progressed:
                break
            remaining = retry
    finally:
        session.close()

    # 2) Aplicar las decisiones explícitas.
    by_id = {str(document.get("document_id")): document for document in documents}
    explicit: set[str] = set()
    for row in decisions:
        document_id = str(row.get("document_id") or "").strip()
        decision = str(row.get("decision") or "").strip().lower()
        if decision in {"", PENDING_DECISION, "needs_content_review", "needs_child_extraction"}:
            # Pendiente: se conserva en la lista de trabajo, no se aplica.
            # No es un error que su documento aún no exista (por ejemplo, un
            # hijo pendiente de materializar).
            continue
        if not document_id or document_id not in by_id:
            errors.append(
                {
                    "stage": "review",
                    "document_id": document_id,
                    "error": "document_id no encontrado en documents.jsonl",
                    "decision": row,
                }
            )
            continue

        status = _DECISION_TO_STATUS.get(decision, "")
        if status not in REVIEW_STATUSES:
            errors.append(
                {
                    "stage": "review",
                    "document_id": document_id,
                    "error": f"decision no válida: {decision!r}",
                    "decision": row,
                }
            )
            continue

        _apply_status(
            by_id[document_id],
            status,
            decision=decision or status,
            notes=row.get("notes"),
        )
        # ``index_parent: false`` = aprobar la página pero no meter su texto en
        # el corpus (útil cuando el contenido sustantivo está en un hijo).
        if status == "verified_content" and row.get("index_parent") is False:
            document = by_id[document_id]
            if document_id in {
                str(item.get("parent_document_id"))
                for item in documents
                if item.get("parent_document_id")
            }:
                document["index_parent"] = False
                document["index_scope"] = "children_only"
                document["index_eligible"] = False
        explicit.add(document_id)
        applied += 1
        if status == "verified_content":
            verified += 1
        elif status == "rejected":
            rejected += 1

    # 3) Los hijos sin decisión propia heredan la del padre, en cadena
    #    (padre -> hijo -> nieto) y sin depender del orden del fichero.
    resolved = set(explicit)
    changed = True
    while changed:
        changed = False
        for document in documents:
            document_id = str(document.get("document_id"))
            if document_id in resolved:
                continue
            parent_id = str(document.get("parent_document_id") or "")
            if not parent_id or parent_id not in resolved:
                continue
            parent = by_id.get(parent_id)
            if parent is None:
                continue
            parent_status = str(parent.get("content_status"))
            if parent_status not in {"verified_content", "rejected", "historical"}:
                continue
            _apply_status(
                document,
                parent_status,
                decision=str(parent.get("review_decision") or parent_status),
                notes=parent.get("review_notes"),
                inherited_from=parent_id,
            )
            resolved.add(document_id)
            inherited += 1
            changed = True
            if parent_status == "verified_content":
                verified += 1
            elif parent_status == "rejected":
                rejected += 1

    # 4) Resolver duplicados por contenido: se conserva una copia (canónica).
    duplicates.extend(_resolve_duplicates(documents, cache=shingle_cache))

    warnings = _review_warnings(documents)
    indexable = [
        str(document.get("document_id"))
        for document in documents
        if document.get("index_eligible")
    ]

    documents.sort(key=lambda row: str(row.get("document_id")))
    atomic_write_jsonl(paths["documents"], documents)
    atomic_write_jsonl(paths["review_errors"], errors)
    if paths.get("duplicates") is not None:
        atomic_write_jsonl(paths["duplicates"], duplicates)

    decisions_written = _sync_review_decisions(
        paths, documents, previous_decisions=decisions
    )
    pending = _pending_review_decisions(decisions_written)
    queue = build_review_queue(documents)
    atomic_write_jsonl(paths["review_queue"], queue)

    manifest.setdefault("steps", {})["review"] = {
        "generated_at": utc_now(),
        "queue_path": str(paths["review_queue"]),
        "decisions_path": str(decisions_path),
        "queue": len(queue),
        "decisions": len(decisions_written),
        "pending": len(pending),
        "applied": applied,
        "verified": verified,
        "rejected": rejected,
        "inherited": inherited,
        "children_created": children_created,
        "errors": len(errors),
        "index_eligible": indexable,
        "warnings": warnings,
        "duplicates": {
            "found": len(duplicates),
            "not_materialized": sum(
                1 for row in duplicates if row.get("action") == "not_materialized"
            ),
            "records": duplicates,
        },
    }
    writeLog(
        "info",
        logger,
        f"✅ review: {applied} decisiones aplicadas, {verified} verificadas, "
        f"{rejected} rechazadas, {children_created} hijos creados, "
        f"{len(errors)} errores.",
    )
    writeLog(
        "info",
        logger,
        f"   indexables ({len(indexable)}): {', '.join(indexable) or 'ninguno'}",
    )
    if pending:
        writeLog(
            "info",
            logger,
            f"   pendientes ({len(pending)}): "
            f"{', '.join(str(item.get('document_id')) for item in pending)}",
        )
    if duplicates:
        writeLog(
            "info",
            logger,
            f"   duplicados por contenido: {len(duplicates)} "
            f"({sum(1 for row in duplicates if row.get('action') == 'not_materialized')} "
            "no materializados)",
        )
    for item in duplicates:
        writeLog(
            "warning",
            logger,
            f"{item['document_id']} duplicado de {item['duplicate_of']} "
            f"(similitud {float(item.get('similarity') or 0):.0%}, {item['action']})",
        )
    for item in warnings:
        writeLog("warning", logger, f"⚠️  {item['document_id']}: {item['warning']}")
    if errors:
        writeLog("warning", logger, f"Revisa {paths['review_errors']} para los errores.")


def _counts(paths: dict[str, Path]) -> dict[str, int]:
    decisions_path = _review_decisions_path(paths)
    decisions = read_jsonl(decisions_path) if decisions_path.exists() else []
    return {
        "sources": len(read_jsonl(paths["sources"])),
        "fetched": len(read_jsonl(paths["fetch"])),
        "documents": len(read_jsonl(paths["documents"])),
        "review_queue": len(read_jsonl(paths["review_queue"]))
        if paths["review_queue"].exists()
        else 0,
        "review_decisions": len(decisions),
        "review_pending": len(_pending_review_decisions(decisions)),
        "failed": len(read_jsonl(paths["failed"])),
    }


def run() -> None:
    """Punto de entrada del proceso CORPUS."""
    cfg = _config()
    paths = _paths(cfg)
    source_manifest_path = _source_manifest_path(cfg)
    source_manifest = _load_source_manifest(source_manifest_path)
    ensure_dir(paths["out_dir"])

    # Fuentes nuevas indicadas por el operador (solo URL) antes de seleccionar.
    extra_urls = _arg("url") or []
    if isinstance(extra_urls, str):
        extra_urls = [extra_urls]
    if extra_urls:
        added = _append_extra_urls(paths["extra_sources"], list(extra_urls))
        writeLog("info", logger, f"📥 intake: {added} URL(s) añadidas a {paths['extra_sources'].name}")

    extra_sources, intake_info = _resolve_extra_sources(
        paths, cfg, source_manifest["records"]
    )
    selected = select_sources(source_manifest["records"], cfg) + extra_sources

    if not selected:
        raise ValueError(
            "La selección de fuentes está vacía. Revisa params.corpus "
            "(prioridades, content_status, index_policy, corpus_tier) o añade "
            f"URLs en {paths['extra_sources']}."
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
    if intake_info.get("raw_entries"):
        writeLog(
            "info",
            logger,
            f"   intake:     {intake_info['resolved']} fuente(s) nueva(s) de "
            f"{intake_info['raw_entries']} entrada(s)",
        )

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
    manifest["intake"] = intake_info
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
        _run_review(paths, manifest, force=force, cfg=cfg)

    manifest["counts"] = _counts(paths)
    _save_manifest(paths["manifest"], manifest)
    writeLog("info", logger, "✅ [DONE] CORPUS")


__all__ = [
    "DEFAULTS",
    "PENDING_DECISION",
    "REVIEW_STATUSES",
    "STEPS",
    "build_review_decisions",
    "build_review_queue",
    "run",
    "select_sources",
]
