"""Proceso INGEST: descarga, parseo, QC y muestreo del corpus de posts.

Pasos (``--step`` permite reanudar desde uno concreto):

1. ``download``: descarga el Parquet original de la revisión fijada y lo copia
   a ``results/input/{subject}/raw/``.
2. ``parse``: convierte las filas en ``posts.jsonl`` (post + etiqueta + QC) y
   escribe ``qc.json``.
3. ``sample``: muestreo estratificado reproducible (``sample.jsonl``).

Salidas en ``results/output/{subject}/INGEST/``:

- ``posts.jsonl``: los 273 registros parseados, incluidos los excluidos.
- ``qc.json``: conteos, distribución y posts excluidos.
- ``sample.jsonl``: la muestra de 60 (o la configurada).
- ``manifest.json``: huellas, configuración, procedencia y resultados por paso.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Optional

from sources.common.common import logger, processControl, writeLog
from sources.common.paths import (
    atomic_write_json,
    atomic_write_jsonl,
    corpus_dir,
    ensure_dir,
    read_json,
    read_jsonl,
    subject_input_dir,
)
from sources.common.provenance import environment_snapshot, sha256_json, utc_now
from sources.ingest.hf_dataset import (
    DEFAULT_DELIMITER,
    DEFAULT_PREFIX,
    DEFAULT_TEXT_COLUMN,
    build_posts,
    download_parquet,
    load_hf_split,
    summarize_posts,
)
from sources.ingest.sampler import stratified_sample

DEFAULTS: dict = {
    "dataset_id": "Spiderman01/Domestic_violence_info_support_fromposts",
    # Revisión fijada: cualquier cambio del dataset cambia este SHA.
    "revision": "e80969d0805e77d3129a06e4758d95a32dc834d9",
    "split": "train",
    "text_column": DEFAULT_TEXT_COLUMN,
    "prefix": DEFAULT_PREFIX,
    "assistant_delimiter": DEFAULT_DELIMITER,
    "min_chars": 100,
    "max_chars": 12000,
    "seed": 20261126,
    "strata": {
        "shelters_agencies": 7,
        "legal": 7,
        "childbearing": 7,
        "police": 7,
        "reporting": 7,
        "safety_planning": 7,
        "dv_knowledge": 9,
        "communication": 9,
    },
}

STEPS: tuple[str, ...] = ("download", "parse", "sample")


def _arg(name: str, default=None):
    """Lee un atributo de ``processControl.args`` (Namespace o dict)."""
    args = processControl.args
    if args is None:
        return default
    if isinstance(args, dict):
        return args.get(name, default)
    return getattr(args, name, default)


def _config() -> dict:
    """Combina los defaults con ``params.ingestion`` de la configuración."""
    params = getattr(processControl, "parms", None) or {}
    ingestion = params.get("ingestion", {}) if isinstance(params, dict) else {}
    if not isinstance(ingestion, dict):
        raise ValueError("params.ingestion debe ser un objeto JSON.")

    cfg = copy.deepcopy(DEFAULTS)
    for key, value in ingestion.items():
        if key == "strata":
            cfg["strata"] = {str(k): int(v) for k, v in value.items()}
        else:
            cfg[key] = value
    return cfg


def _paths() -> tuple[Path, Path]:
    return subject_input_dir(), corpus_dir()


def _fingerprints(cfg: dict) -> dict:
    dataset_fp = sha256_json(
        {
            "dataset_id": cfg["dataset_id"],
            "revision": cfg["revision"],
            "split": cfg["split"],
            "text_column": cfg["text_column"],
            "prefix": cfg["prefix"],
            "delimiter": cfg["assistant_delimiter"],
        }
    )
    parse_fp = sha256_json(
        {
            "dataset": dataset_fp,
            "min_chars": cfg["min_chars"],
            "max_chars": cfg["max_chars"],
        }
    )
    sample_fp = sha256_json(
        {
            "parse": parse_fp,
            "strata": cfg["strata"],
            "seed": cfg["seed"],
        }
    )
    return {"download": dataset_fp, "parse": parse_fp, "sample": sample_fp}


def _load_manifest(out_dir: Path) -> dict:
    manifest = read_json(out_dir / "manifest.json")
    return manifest if isinstance(manifest, dict) else {}


def _save_manifest(out_dir: Path, manifest: dict) -> None:
    manifest["updated_at"] = utc_now()
    atomic_write_json(out_dir / "manifest.json", manifest)


def _selected_steps() -> list[str]:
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


def _run_download(cfg: dict, in_dir: Path, out_dir: Path, manifest: dict, *, force: bool) -> None:
    fingerprint = _fingerprints(cfg)["download"]
    previous = manifest.get("dataset", {}) or {}
    raw_path = previous.get("path")
    if (
        not force
        and raw_path
        and Path(raw_path).exists()
        and (manifest.get("steps", {}).get("download") or {}).get("fingerprint") == fingerprint
    ):
        writeLog("info", logger, f"⏭️  download ya hecho: {raw_path}")
        return

    writeLog(
        "info",
        logger,
        f"📥 Descargando {cfg['dataset_id']}@{cfg['revision'][:8]}…",
    )
    info = download_parquet(
        cfg["dataset_id"],
        cfg["revision"],
        in_dir / "raw",
    )
    manifest.setdefault("dataset", {}).update(info)
    manifest.setdefault("steps", {})["download"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "repo_file": info["repo_file"],
        "sha256": info["sha256"],
        "size_bytes": info["size_bytes"],
    }


def _run_parse(cfg: dict, out_dir: Path, manifest: dict, *, force: bool) -> None:
    posts_path = out_dir / "posts.jsonl"
    fingerprint = _fingerprints(cfg)["parse"]
    if _is_fresh(posts_path, manifest, "parse", fingerprint, force=force):
        writeLog("info", logger, f"⏭️  parse ya hecho: {posts_path}")
        return

    writeLog("info", logger, "🔎 Parseando filas del dataset…")
    dataset = load_hf_split(cfg["dataset_id"], cfg["revision"], cfg["split"])
    posts = build_posts(
        dataset,
        prefix=cfg["prefix"],
        delimiter=cfg["assistant_delimiter"],
        text_column=cfg["text_column"],
        min_chars=int(cfg["min_chars"]),
        max_chars=cfg["max_chars"],
        dataset_id=cfg["dataset_id"],
        revision=cfg["revision"],
        split=cfg["split"],
    )

    atomic_write_jsonl(posts_path, posts)
    qc = summarize_posts(posts)
    atomic_write_json(out_dir / "qc.json", qc)

    manifest.setdefault("steps", {})["parse"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "rows": qc["total"],
        "ok": qc["ok"],
        "excluded": qc["excluded"],
        "flags": qc["flags"],
    }

    writeLog(
        "info",
        logger,
        f"✅ posts.jsonl: {qc['total']} filas, {qc['ok']} válidas, "
        f"{qc['excluded']} excluidas.",
    )
    for flag, count in qc["flags"].items():
        writeLog("info", logger, f"   QC {flag}: {count}")


def _run_sample(cfg: dict, out_dir: Path, manifest: dict, *, force: bool) -> None:
    sample_path = out_dir / "sample.jsonl"
    fingerprint = _fingerprints(cfg)["sample"]
    if _is_fresh(sample_path, manifest, "sample", fingerprint, force=force):
        writeLog("info", logger, f"⏭️  sample ya hecho: {sample_path}")
        return

    posts_path = out_dir / "posts.jsonl"
    if not posts_path.exists():
        raise FileNotFoundError(
            f"No existe {posts_path}. Ejecuta primero el paso 'parse'."
        )
    posts = read_jsonl(posts_path)

    selected, report = stratified_sample(posts, cfg["strata"], seed=int(cfg["seed"]))
    rows = []
    for post in selected:
        row = dict(post)
        row["sampling"] = {
            "stratum": post["category_group"],
            "seed": int(cfg["seed"]),
        }
        rows.append(row)

    atomic_write_jsonl(sample_path, rows)
    manifest.setdefault("steps", {})["sample"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "total": len(rows),
        "seed": int(cfg["seed"]),
        "strata": report,
    }

    writeLog("info", logger, f"✅ sample.jsonl: {len(rows)} posts.")
    for group, info in report.items():
        writeLog(
            "info",
            logger,
            f"   {group}: {info['selected']}/{info['requested']} "
            f"(disponibles {info['available']})",
        )


def run() -> None:
    """Punto de entrada del proceso INGEST."""
    cfg = _config()
    in_dir, out_dir = _paths()

    writeLog("info", logger, "-" * 60)
    writeLog(
        "info",
        logger,
        f"🚀 [START] INGEST — {cfg['dataset_id']}@{str(cfg['revision'])[:8]}",
    )
    writeLog("info", logger, f"   input:  {in_dir}")
    writeLog("info", logger, f"   output: {out_dir}")

    if _arg("dry_run", False):
        writeLog("info", logger, "[dry-run] configuración resuelta; no se ejecuta nada.")
        writeLog("info", logger, f"[dry-run] {json.dumps(cfg, ensure_ascii=False, indent=2)}")
        return

    ensure_dir(out_dir)
    manifest = _load_manifest(out_dir)
    manifest.setdefault("project", (processControl.config or {}).get("project", "violencia"))
    manifest.setdefault("proc", "INGEST")
    manifest.setdefault("subject", _arg("subject"))
    manifest.setdefault("created_at", utc_now())
    manifest["ingestion"] = cfg
    manifest["provenance"] = environment_snapshot()

    steps = _selected_steps()
    writeLog("info", logger, f"   pasos: {', '.join(steps)}")

    force = bool(_arg("force", False))
    if "download" in steps:
        _run_download(cfg, in_dir, out_dir, manifest, force=force)
    if "parse" in steps:
        _run_parse(cfg, out_dir, manifest, force=force)
    if "sample" in steps:
        _run_sample(cfg, out_dir, manifest, force=force)

    _save_manifest(out_dir, manifest)
    writeLog("info", logger, "✅ [DONE] INGEST")


__all__ = ["run", "DEFAULTS", "STEPS"]
