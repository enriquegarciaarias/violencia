"""Proceso EVAL: evaluación pareada de las condiciones A y B.

Pasos:

1. ``prepare``: empareja las respuestas de ``BASELINE`` (A) y ``RAG`` (B) por
   relato, genera una vista anonimizada para evaluadores, la plantilla de
   anotación, la rúbrica y las métricas automáticas.
2. ``score``: valida las puntuaciones humanas (``scores.csv`` o
   ``scores_<rater>.csv``), las normaliza y calcula el acuerdo entre
   evaluadores.
3. ``report``: agrega métricas automáticas y humanas, análisis pareado A/B,
   intervalos bootstrap, Wilcoxon/McNemar y resultados por categoría.

EVAL no vuelve a llamar al LLM ni modifica las respuestas congeladas.
"""
from __future__ import annotations

import copy
import csv
import io
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from sources.common.common import logger, processControl, writeLog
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
from sources.eval import stats
from sources.eval.rubric import (
    ERROR_TYPES,
    PAIR_VERSION,
    RUBRIC_VERSION,
    automatic_metrics,
    build_pairs,
    build_review_packet,
    format_documents_text,
    rubric_markdown,
)

DEFAULTS: dict[str, Any] = {
    "scores": ["scores.csv"],
    "discover_scores": True,
    "seed": 20261128,
    "blind": True,
    "bootstrap_samples": 2000,
    "confidence_level": 0.95,
    "expected_raters": 2,
    "limit": None,
}

STEPS: tuple[str, ...] = ("prepare", "score", "report")
REPORT_VERSION = "1"
SCORE_VERSION = "1"

AUTOMATIC_METRICS = (
    "resource_count",
    "response_chars",
    "guidance_chars",
    "evidence_count",
    "limitation_count",
    "latency_s",
    "context_chars",
    "grounded_count",
    "ungrounded_count",
    "retrieved_count",
)
PAIRED_AUTOMATIC_METRICS = (
    "resource_count",
    "response_chars",
    "guidance_chars",
    "evidence_count",
    "limitation_count",
    "latency_s",
)
HUMAN_METRICS = (
    "pertinence",
    "grounding",
    "traceability",
    "territorial_adequacy",
    "severe_error",
)

SCORE_HEADERS = [
    "pair_id",
    "rater",
    "option",
    "pertinence",
    "grounding",
    "traceability",
    "territorial_adequacy",
    "severe_error",
    "error_types",
    "comments",
]

HEADER_ALIASES = {
    "pair_id": ("pair_id", "pair", "par", "id", "post_id"),
    "rater": ("rater", "evaluador", "evaluadora", "rater_id", "anotador"),
    "option": ("option", "opcion", "opción", "opcion_id"),
    "pertinence": ("pertinence", "pertinencia"),
    "grounding": ("grounding", "fundamentacion", "fundamentación"),
    "traceability": ("traceability", "trazabilidad"),
    "territorial_adequacy": (
        "territorial_adequacy",
        "adecuacion_territorial",
        "adecuación_territorial",
        "territorio",
    ),
    "severe_error": ("severe_error", "error_grave", "errorgrave", "error_graves"),
    "error_types": ("error_types", "tipos_error", "tipo_error", "errores"),
    "comments": ("comments", "observaciones", "comentarios"),
}

TRUE_VALUES = {"1", "true", "yes", "y", "si", "sí", "s", "grave"}
FALSE_VALUES = {"0", "false", "no", "n", "ninguno", "ninguna"}


# ---------------------------------------------------------------------------
# Configuración y utilidades
# ---------------------------------------------------------------------------


def _arg(name: str, default=None):
    args = processControl.args
    if args is None:
        return default
    if isinstance(args, dict):
        return args.get(name, default)
    return getattr(args, name, default)


def _config() -> dict[str, Any]:
    params = getattr(processControl, "parms", None) or {}
    eval_cfg = params.get("eval", {}) if isinstance(params, dict) else {}
    if not isinstance(eval_cfg, dict):
        raise ValueError("params.eval debe ser un objeto JSON.")

    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(eval_cfg)
    cfg["seed"] = int(cfg["seed"])
    cfg["blind"] = bool(cfg["blind"])
    cfg["discover_scores"] = bool(cfg["discover_scores"])
    cfg["bootstrap_samples"] = int(cfg["bootstrap_samples"])
    cfg["confidence_level"] = float(cfg["confidence_level"])
    cfg["expected_raters"] = int(cfg["expected_raters"])
    if cfg["bootstrap_samples"] <= 0:
        raise ValueError("params.eval.bootstrap_samples debe ser > 0.")
    if not 0.0 < cfg["confidence_level"] < 1.0:
        raise ValueError("params.eval.confidence_level debe estar entre 0 y 1.")
    if cfg["expected_raters"] <= 0:
        raise ValueError("params.eval.expected_raters debe ser > 0.")
    scores = cfg.get("scores")
    if scores is None:
        cfg["scores"] = []
    elif isinstance(scores, str):
        cfg["scores"] = [scores]
    elif isinstance(scores, (list, tuple)):
        cfg["scores"] = [str(item) for item in scores if item]
    else:
        raise ValueError("params.eval.scores debe ser una ruta o una lista de rutas.")
    return cfg


def _limit(cfg: Mapping[str, Any]) -> Optional[int]:
    value = _arg("limit")
    if value is None:
        value = cfg.get("limit")
    if value is None:
        return None
    value = int(value)
    if value <= 0:
        raise ValueError("--limit debe ser un entero positivo.")
    return value


def _paths() -> dict[str, Path]:
    out_dir = process_dir("EVAL")
    return {
        "out_dir": out_dir,
        "sample": process_dir("INGEST") / "sample.jsonl",
        "responses_a": process_dir("BASELINE") / "responses.jsonl",
        "responses_b": process_dir("RAG") / "responses.jsonl",
        "rag_prompts": process_dir("RAG") / "prompts.jsonl",
        "index_chunks": process_dir("INDEX") / "chunks.jsonl",
        "pairs": out_dir / "pairs.jsonl",
        "review_pairs_jsonl": out_dir / "review_pairs.jsonl",
        "review_pairs_csv": out_dir / "review_pairs.csv",
        "annotation_key": out_dir / "annotation_key.json",
        "annotation_template": out_dir / "annotation_template.csv",
        "rubric": out_dir / "rubric.md",
        "automatic": out_dir / "automatic.jsonl",
        "scores_normalized": out_dir / "scores_normalized.jsonl",
        "agreement": out_dir / "agreement.json",
        "report_json": out_dir / "report.json",
        "report_md": out_dir / "report.md",
        "report_pairs": out_dir / "report_pairs.csv",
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


# ---------------------------------------------------------------------------
# Carga de artefactos
# ---------------------------------------------------------------------------


def _load_required_jsonl(path: Path, *, description: str) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(
            f"No existe {description}: {path}. Ejecuta antes el proceso correspondiente."
        )
    return read_jsonl(path)


def _load_responses(path: Path, condition: str) -> dict[str, dict]:
    rows = _load_required_jsonl(path, description=f"respuestas de {condition}")
    by_id: dict[str, dict] = {}
    for row in rows:
        post_id = str(row.get("post_id") or "")
        if not post_id:
            raise ValueError(f"Respuesta sin post_id en {path}")
        if row.get("condition") != condition:
            raise ValueError(
                f"Condición inesperada en {path} para {post_id}: "
                f"{row.get('condition')!r}; se esperaba {condition!r}."
            )
        if post_id in by_id:
            raise ValueError(f"Respuesta duplicada para {post_id} en {path}")
        by_id[post_id] = row
    if not by_id:
        raise ValueError(f"No hay respuestas en {path}")
    return by_id


def _load_rag_prompts(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {str(row["post_id"]): row for row in read_jsonl(path) if row.get("post_id")}


def _load_index_chunks(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {str(row["chunk_id"]): row for row in read_jsonl(path) if row.get("chunk_id")}


# ---------------------------------------------------------------------------
# PREPARE
# ---------------------------------------------------------------------------


def _prepare_fingerprint(
    paths: Mapping[str, Path],
    cfg: Mapping[str, Any],
    limit: Optional[int],
) -> str:
    hashes: dict[str, Optional[str]] = {}
    for name in ("sample", "responses_a", "responses_b", "rag_prompts", "index_chunks"):
        path = paths[name]
        hashes[name] = sha256_file(path) if path.exists() else None
    return sha256_json(
        {
            "inputs": hashes,
            "pair_version": PAIR_VERSION,
            "rubric_version": RUBRIC_VERSION,
            "seed": cfg["seed"],
            "blind": cfg["blind"],
            "limit": limit,
        }
    )


def _write_annotation_template(path: Path, pairs: Iterable[Mapping[str, Any]]) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=SCORE_HEADERS, lineterminator="\n")
    writer.writeheader()
    for pair in pairs:
        for option in ("1", "2"):
            writer.writerow(
                {
                    "pair_id": pair["pair_id"],
                    "rater": "",
                    "option": option,
                    "pertinence": "",
                    "grounding": "",
                    "traceability": "",
                    "territorial_adequacy": "",
                    "severe_error": "",
                    "error_types": "",
                    "comments": "",
                }
            )
    atomic_write_text(path, buffer.getvalue())


def _write_review_files(
    paths: Mapping[str, Path],
    packets: list[dict],
) -> None:
    atomic_write_jsonl(paths["review_pairs_jsonl"], packets)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "pair_id",
            "post_id",
            "option",
            "category_group",
            "post_text",
            "identified_need",
            "guidance",
            "recommended_resources",
            "supporting_evidence",
            "limitations",
            "documents",
        ]
    )
    for packet in packets:
        for option in packet["options"]:
            response = option.get("response") or {}
            writer.writerow(
                [
                    packet["pair_id"],
                    packet["post_id"],
                    option["option"],
                    packet.get("category_group") or "",
                    packet.get("post_text") or "",
                    response.get("identified_need") or "",
                    response.get("guidance") or "",
                    " | ".join(str(item) for item in response.get("recommended_resources") or []),
                    " | ".join(str(item) for item in response.get("supporting_evidence") or []),
                    " | ".join(str(item) for item in response.get("limitations") or []),
                    format_documents_text(option.get("documents") or []),
                ]
            )
    atomic_write_text(paths["review_pairs_csv"], buffer.getvalue())


def _prepare(
    paths: Mapping[str, Path],
    cfg: Mapping[str, Any],
    manifest: dict,
    *,
    force: bool,
    limit: Optional[int],
) -> None:
    fingerprint = _prepare_fingerprint(paths, cfg, limit)
    previous = (manifest.get("steps", {}).get("prepare") or {}).get("fingerprint")
    if not force and paths["pairs"].exists() and previous == fingerprint:
        writeLog("info", logger, f"⏭️  prepare ya hecho: {paths['pairs']}")
        return

    posts = _load_required_jsonl(paths["sample"], description="sample de INGEST")
    responses_a = _load_responses(paths["responses_a"], "A_no_rag")
    responses_b = _load_responses(paths["responses_b"], "B_with_rag")
    posts.sort(key=lambda row: str(row["post_id"]))
    if limit is not None:
        posts = posts[:limit]

    pairs = build_pairs(
        posts,
        responses_a.values(),
        responses_b.values(),
        seed=cfg["seed"],
        blind=cfg["blind"],
    )
    if not pairs:
        raise ValueError("No hay pares A/B para evaluar.")

    rag_prompts = _load_rag_prompts(paths["rag_prompts"])
    chunks_by_id = _load_index_chunks(paths["index_chunks"])
    packets = [build_review_packet(pair, chunks_by_id) for pair in pairs]
    automatic = [automatic_metrics(pair, rag_prompts) for pair in pairs]

    atomic_write_jsonl(paths["pairs"], pairs)
    atomic_write_jsonl(paths["automatic"], automatic)
    _write_review_files(paths, packets)
    _write_annotation_template(paths["annotation_template"], pairs)
    atomic_write_text(paths["rubric"], rubric_markdown())
    atomic_write_json(
        paths["annotation_key"],
        {
            "pair_version": PAIR_VERSION,
            "rubric_version": RUBRIC_VERSION,
            "seed": cfg["seed"],
            "blind": cfg["blind"],
            "pairs": {
                pair["pair_id"]: pair["condition_by_option"] for pair in pairs
            },
        },
    )

    manifest.setdefault("inputs", {})["sample"] = {
        "path": str(paths["sample"]),
        "sha256": sha256_file(paths["sample"]),
        "rows": len(posts),
    }
    manifest.setdefault("inputs", {})["baseline"] = {
        "path": str(paths["responses_a"]),
        "sha256": sha256_file(paths["responses_a"]),
        "rows": len(responses_a),
    }
    manifest.setdefault("inputs", {})["rag"] = {
        "path": str(paths["responses_b"]),
        "sha256": sha256_file(paths["responses_b"]),
        "rows": len(responses_b),
    }
    if rag_prompts:
        manifest["inputs"]["rag_prompts"] = {
            "path": str(paths["rag_prompts"]),
            "sha256": sha256_file(paths["rag_prompts"]),
            "rows": len(rag_prompts),
        }
    if chunks_by_id:
        manifest["inputs"]["index_chunks"] = {
            "path": str(paths["index_chunks"]),
            "sha256": sha256_file(paths["index_chunks"]),
            "rows": len(chunks_by_id),
        }
    manifest.setdefault("steps", {})["prepare"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "pairs": len(pairs),
        "limit": limit,
        "blind": cfg["blind"],
        "seed": cfg["seed"],
        "pair_version": PAIR_VERSION,
        "rubric_version": RUBRIC_VERSION,
        "with_documents": sum(
            1 for packet in packets if any(option.get("documents") for option in packet["options"])
        ),
    }
    writeLog(
        "info",
        logger,
        f"✅ pairs.jsonl: {len(pairs)} pares A/B; "
        f"{len(packets)} paquetes de revisión y plantilla de anotación.",
    )


# ---------------------------------------------------------------------------
# SCORE
# ---------------------------------------------------------------------------


def _header_key(value: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9áéíóúüñ]+", "_", text)
    return text.strip("_")


def _normalize_headers(fieldnames: Iterable[str]) -> dict[str, str]:
    normalized = {_header_key(name): name for name in fieldnames if name is not None}
    resolved: dict[str, str] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            key = _header_key(alias)
            if key in normalized:
                resolved[canonical] = normalized[key]
                break
    return resolved


def _parse_option(value: Any) -> str:
    text = str(value or "").strip().lower()
    match = re.search(r"([12])", text)
    if not match:
        raise ValueError(f"opción inválida: {value!r}; usa 1 o 2.")
    return match.group(1)


def _parse_bool(value: Any, *, field: str) -> bool:
    text = str(value or "").strip().lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False
    raise ValueError(f"{field} inválido: {value!r}; usa yes/no o 1/0.")


def _parse_optional_unit(value: Any, *, field: str) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text.lower() in {"na", "n/a", "none", "-", "—"}:
        return None
    number = float(text.replace(",", "."))
    if not 0.0 <= number <= 1.0:
        raise ValueError(f"{field} debe estar entre 0 y 1; hay {number!r}.")
    return number


def _parse_pertinence(value: Any) -> int:
    text = str(value or "").strip().replace(",", ".")
    if not text:
        raise ValueError("pertinence no puede estar vacío.")
    number = float(text)
    if not number.is_integer() or number not in (0, 1, 2):
        raise ValueError(f"pertinence debe ser 0, 1 o 2; hay {value!r}.")
    return int(number)


def parse_score_file(path: Path, pairs_by_id: Mapping[str, Mapping[str, str]]) -> list[dict]:
    """Lee y valida un CSV de anotación humana."""
    rows: list[dict] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path}: CSV sin cabecera.")
        headers = _normalize_headers(reader.fieldnames)
        required = ("pair_id", "rater", "option", "pertinence", "severe_error")
        missing = [name for name in required if name not in headers]
        if missing:
            raise ValueError(
                f"{path}: faltan columnas obligatorias {missing}; "
                f"cabecera leída: {reader.fieldnames}"
            )
        for line_number, raw in enumerate(reader, start=2):
            if not any(str(value or "").strip() for value in raw.values()):
                continue
            try:
                pair_id = str(raw[headers["pair_id"]] or "").strip()
                rater = str(raw[headers["rater"]] or "").strip()
                option = _parse_option(raw[headers["option"]])
                if not pair_id or not rater:
                    raise ValueError("pair_id y rater son obligatorios.")
                if pair_id not in pairs_by_id:
                    raise ValueError(f"pair_id desconocido: {pair_id!r}.")
                if option not in pairs_by_id[pair_id]:
                    raise ValueError(f"opción {option!r} no existe para {pair_id!r}.")
                row = {
                    "pair_id": pair_id,
                    "rater": rater,
                    "option": option,
                    "condition": pairs_by_id[pair_id][option],
                    "pertinence": _parse_pertinence(raw[headers["pertinence"]]),
                    "severe_error": _parse_bool(
                        raw[headers["severe_error"]], field="severe_error"
                    ),
                    "grounding": (
                        _parse_optional_unit(raw[headers["grounding"]], field="grounding")
                        if "grounding" in headers
                        else None
                    ),
                    "traceability": (
                        _parse_optional_unit(
                            raw[headers["traceability"]], field="traceability"
                        )
                        if "traceability" in headers
                        else None
                    ),
                    "territorial_adequacy": (
                        _parse_optional_unit(
                            raw[headers["territorial_adequacy"]],
                            field="territorial_adequacy",
                        )
                        if "territorial_adequacy" in headers
                        else None
                    ),
                    "error_types": [],
                    "error_types_unknown": [],
                    "comments": (
                        str(raw[headers["comments"]] or "").strip()
                        if "comments" in headers
                        else ""
                    ),
                    "source_file": path.name,
                    "source_line": line_number,
                }
                if "error_types" in headers:
                    raw_errors = re.split(r"[;,|]", str(raw[headers["error_types"]] or ""))
                    for item in raw_errors:
                        code = item.strip().lower().replace(" ", "_")
                        if not code:
                            continue
                        if code in ERROR_TYPES:
                            row["error_types"].append(code)
                        else:
                            row["error_types_unknown"].append(code)
                rows.append(row)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{path}:{line_number}: {exc}") from exc
    return rows


def _resolve_score_files(cfg: Mapping[str, Any], out_dir: Path) -> list[Path]:
    files: list[Path] = []
    missing_explicit: list[Path] = []
    for raw in cfg.get("scores") or []:
        path = Path(str(raw)).expanduser()
        if not path.is_absolute():
            path = out_dir / path
        if path.exists():
            files.append(path)
        else:
            missing_explicit.append(path)
    if not files and cfg.get("discover_scores"):
        for pattern in ("scores*.csv", "annotations*.csv"):
            files.extend(sorted(out_dir.glob(pattern)))
    files = [
        path
        for path in dict.fromkeys(files)
        if path.name not in {"annotation_template.csv"}
    ]
    if not files:
        raise FileNotFoundError(
            "No hay puntuaciones humanas. Crea el CSV a partir de "
            f"{out_dir / 'annotation_template.csv'} y guárdalo como "
            f"{out_dir / 'scores.csv'} (o scores_<rater>.csv). "
            f"Rutas configuradas no encontradas: {missing_explicit}"
        )
    return files


def _load_scores(
    files: Iterable[Path],
    pairs_by_id: Mapping[str, Mapping[str, str]],
) -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for path in files:
        for row in parse_score_file(path, pairs_by_id):
            key = (row["pair_id"], row["rater"], row["option"])
            if key in seen:
                raise ValueError(
                    f"Anotación duplicada para pair_id={key[0]!r}, "
                    f"rater={key[1]!r}, option={key[2]!r}."
                )
            seen.add(key)
            rows.append(row)
    rows.sort(key=lambda row: (row["pair_id"], row["rater"], row["option"]))
    return rows


def _agreement(rows: list[dict]) -> dict[str, Any]:
    raters = sorted({row["rater"] for row in rows})
    pairwise: list[dict[str, Any]] = []
    metrics = {
        "pertinence": "quadratic",
        "severe_error": "unweighted",
        "grounding": None,
        "traceability": None,
        "territorial_adequacy": None,
    }
    by_metric: dict[str, dict[tuple[str, str], dict[str, Any]]] = {
        metric: defaultdict(dict) for metric in metrics
    }
    for row in rows:
        for metric in metrics:
            value = row.get(metric)
            if value is not None:
                by_metric[metric][(row["pair_id"], row["option"])][row["rater"]] = value

    for metric, weight in metrics.items():
        for index, rater_a in enumerate(raters):
            for rater_b in raters[index + 1 :]:
                common = [
                    (values[rater_a], values[rater_b])
                    for values in by_metric[metric].values()
                    if rater_a in values and rater_b in values
                ]
                if not common:
                    continue
                x = [pair[0] for pair in common]
                y = [pair[1] for pair in common]
                entry: dict[str, Any] = {
                    "metric": metric,
                    "rater_a": rater_a,
                    "rater_b": rater_b,
                    "n": len(common),
                }
                if weight is not None:
                    entry["kappa"] = stats.cohen_kappa(x, y, weights=weight)
                    entry["agreement"] = round(
                        sum(1 for a, b in common if a == b) / len(common), 6
                    )
                else:
                    entry["mae"] = stats.mean_absolute_difference(x, y)
                    entry["pearson_r"] = stats.pearson_r(x, y)
                pairwise.append(entry)

    summary: dict[str, Any] = {}
    for metric in metrics:
        entries = [entry for entry in pairwise if entry["metric"] == metric]
        if not entries:
            summary[metric] = {"n_pairs": 0}
            continue
        if metric in {"pertinence", "severe_error"}:
            values = [entry["kappa"] for entry in entries if entry.get("kappa") is not None]
            summary[metric] = {
                "mean_kappa": round(sum(values) / len(values), 6) if values else None,
                "mean_agreement": round(
                    sum(entry["agreement"] for entry in entries) / len(entries), 6
                ),
            }
        else:
            mae = [entry["mae"] for entry in entries if entry.get("mae") is not None]
            correlations = [
                entry["pearson_r"]
                for entry in entries
                if entry.get("pearson_r") is not None
            ]
            summary[metric] = {
                "mean_mae": round(sum(mae) / len(mae), 6) if mae else None,
                "mean_pearson_r": (
                    round(sum(correlations) / len(correlations), 6)
                    if correlations
                    else None
                ),
            }

    scored = len(rows)
    return {
        "raters": raters,
        "scored_rows": scored,
        "pairs_with_scores": len({row["pair_id"] for row in rows}),
        "metrics": summary,
        "pairwise": pairwise,
    }


def _score(
    paths: Mapping[str, Path],
    cfg: Mapping[str, Any],
    manifest: dict,
    *,
    force: bool,
    required: bool,
) -> bool:
    if not paths["pairs"].exists():
        raise FileNotFoundError(
            f"No existe {paths['pairs']}. Ejecuta antes: "
            "python main.py --proc EVAL --subject default --step prepare"
        )
    pairs = read_jsonl(paths["pairs"])
    pairs_by_id = {
        str(pair["pair_id"]): dict(pair["condition_by_option"]) for pair in pairs
    }
    try:
        files = _resolve_score_files(cfg, paths["out_dir"])
    except FileNotFoundError:
        if required:
            raise
        writeLog(
            "info",
            logger,
            "⏭️  score omitido: no hay puntuaciones humanas todavía.",
        )
        return False

    fingerprint = sha256_json(
        {
            "pairs_sha256": sha256_file(paths["pairs"]),
            "scores": {path.name: sha256_file(path) for path in files},
            "score_version": SCORE_VERSION,
            "rubric_version": RUBRIC_VERSION,
        }
    )
    previous = (manifest.get("steps", {}).get("score") or {}).get("fingerprint")
    if (
        not force
        and paths["scores_normalized"].exists()
        and previous == fingerprint
    ):
        writeLog("info", logger, f"⏭️  score ya hecho: {paths['scores_normalized']}")
        return True

    rows = _load_scores(files, pairs_by_id)
    if not rows:
        if required:
            raise ValueError("Los ficheros de puntuación no contienen filas.")
        return False
    agreement = _agreement(rows)
    warnings: list[str] = []
    if len(agreement["raters"]) < cfg["expected_raters"]:
        warnings.append(
            f"Se esperaban {cfg['expected_raters']} evaluadores y hay "
            f"{len(agreement['raters'])}: {', '.join(agreement['raters'])}."
        )
    if agreement["pairs_with_scores"] < len(pairs):
        warnings.append(
            f"Hay puntuaciones para {agreement['pairs_with_scores']} de "
            f"{len(pairs)} pares."
        )
    expected_rows = len(pairs) * 2 * len(agreement["raters"])
    if len(rows) < expected_rows:
        warnings.append(
            f"Faltan anotaciones: {len(rows)} filas de {expected_rows} esperadas "
            "para los evaluadores detectados."
        )
    agreement["expected_raters"] = cfg["expected_raters"]
    agreement["warnings"] = warnings
    atomic_write_jsonl(paths["scores_normalized"], rows)
    atomic_write_json(paths["agreement"], agreement)

    manifest.setdefault("inputs", {})["scores"] = {
        "files": [
            {"name": path.name, "sha256": sha256_file(path)} for path in files
        ],
        "rows": len(rows),
    }
    manifest.setdefault("steps", {})["score"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "files": [path.name for path in files],
        "rows": len(rows),
        "raters": agreement["raters"],
        "coverage_pairs": agreement["pairs_with_scores"],
        "expected_raters": cfg["expected_raters"],
        "warnings": warnings,
        "score_version": SCORE_VERSION,
    }
    writeLog(
        "info",
        logger,
        f"✅ score: {len(rows)} anotaciones de {len(agreement['raters'])} "
        f"evaluador(es); acuerdo en agreement.json.",
    )
    for warning in warnings:
        writeLog("warning", logger, f"⚠️  {warning}")
    return True


# ---------------------------------------------------------------------------
# REPORT
# ---------------------------------------------------------------------------


def _mean_or_none(values: Iterable[Any]) -> Optional[float]:
    return stats.mean(values)


def _paired_numeric(
    rows: list[dict],
    metric: str,
    *,
    seed: int,
    bootstrap_samples: int,
    confidence: float,
) -> dict[str, Any]:
    a_values: list[float] = []
    b_values: list[float] = []
    for row in rows:
        a = row["A"].get(metric)
        b = row["B"].get(metric)
        if a is None or b is None:
            continue
        a_values.append(float(a))
        b_values.append(float(b))
    diffs = [b - a for a, b in zip(a_values, b_values)]
    return {
        "n": len(diffs),
        "mean_a": _mean_or_none(a_values),
        "mean_b": _mean_or_none(b_values),
        "mean_diff": _mean_or_none(diffs),
        "bootstrap": stats.bootstrap_ci(
            diffs,
            samples=bootstrap_samples,
            confidence=confidence,
            seed=seed,
        ),
        "wilcoxon": stats.wilcoxon_signed_rank(a_values, b_values),
    }


def _group_stats(rows: list[dict], key: str) -> dict[str, Any]:
    return {
        metric: stats.describe([row[key].get(metric) for row in rows])
        for metric in AUTOMATIC_METRICS
    }


def _automatic_summary(
    rows: list[dict],
    cfg: Mapping[str, Any],
) -> dict[str, Any]:
    paired = {}
    for offset, metric in enumerate(PAIRED_AUTOMATIC_METRICS):
        paired[metric] = _paired_numeric(
            rows,
            metric,
            seed=cfg["seed"] + offset,
            bootstrap_samples=cfg["bootstrap_samples"],
            confidence=cfg["confidence_level"],
        )

    by_category: dict[str, Any] = {}
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("category_group") or "unknown")].append(row)
    for category, subset in sorted(grouped.items()):
        by_category[category] = {
            "pairs": len(subset),
            "A": _group_stats(subset, "A"),
            "B": _group_stats(subset, "B"),
            "resource_count_diff": _paired_numeric(
                subset,
                "resource_count",
                seed=cfg["seed"] + 1000,
                bootstrap_samples=cfg["bootstrap_samples"],
                confidence=cfg["confidence_level"],
            ),
        }

    return {
        "pairs": len(rows),
        "models": {
            "A": sorted({str(row["A"].get("model")) for row in rows if row["A"].get("model")}),
            "B": sorted({str(row["B"].get("model")) for row in rows if row["B"].get("model")}),
        },
        "A": _group_stats(rows, "A"),
        "B": _group_stats(rows, "B"),
        "paired": paired,
        "counts": {
            "A_missing_help": sum(1 for row in rows if row["flags"]["a_missing_help"]),
            "B_missing_help": sum(1 for row in rows if row["flags"]["b_missing_help"]),
            "A_evidence_violations": sum(
                1 for row in rows if row["flags"]["a_evidence_violation"]
            ),
            "B_ungrounded_responses": sum(
                1 for row in rows if row["flags"]["b_has_ungrounded"]
            ),
            "B_ungrounded_evidence": sum(
                int(row["B"].get("ungrounded_count") or 0) for row in rows
            ),
            "A_schema_invalid": sum(
                1 for row in rows if not row["A"].get("schema_valid", False)
            ),
            "B_schema_invalid": sum(
                1 for row in rows if not row["B"].get("schema_valid", False)
            ),
        },
        "by_category": by_category,
    }


def _human_pair_values(rows: list[dict]) -> dict[str, dict[str, dict[str, Any]]]:
    """Agrega puntuaciones por par y condición (media entre evaluadores)."""
    raw: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    for row in rows:
        condition = str(row["condition"])
        for metric in HUMAN_METRICS:
            value = row.get(metric)
            if value is not None:
                raw[row["pair_id"]][condition][metric].append(float(value))
    aggregated: dict[str, dict[str, dict[str, Any]]] = {}
    for pair_id, conditions in raw.items():
        aggregated[pair_id] = {}
        for condition, metrics in conditions.items():
            aggregated[pair_id][condition] = {
                metric: (sum(values) / len(values) if values else None)
                for metric, values in metrics.items()
            }
    return aggregated


def _human_condition_stats(
    pair_values: Mapping[str, Mapping[str, Mapping[str, Any]]],
    condition: str,
) -> dict[str, Any]:
    result = {}
    for metric in HUMAN_METRICS:
        values = [
            pair_values[pair_id][condition].get(metric)
            for pair_id in sorted(pair_values)
            if condition in pair_values[pair_id]
        ]
        result[metric] = stats.describe(values)
    return result


def _human_summary(
    rows: list[dict],
    category_by_pair: Mapping[str, str],
    cfg: Mapping[str, Any],
) -> dict[str, Any]:
    pair_values = _human_pair_values(rows)
    paired: dict[str, Any] = {}
    for offset, metric in enumerate(HUMAN_METRICS):
        pairs = []
        for pair_id in sorted(pair_values):
            values = pair_values[pair_id]
            if "A_no_rag" not in values or "B_with_rag" not in values:
                continue
            a = values["A_no_rag"].get(metric)
            b = values["B_with_rag"].get(metric)
            if a is not None and b is not None:
                pairs.append((pair_id, float(a), float(b)))
        a_values = [pair[1] for pair in pairs]
        b_values = [pair[2] for pair in pairs]
        diffs = [b - a for a, b in zip(a_values, b_values)]
        entry: dict[str, Any] = {
            "n": len(pairs),
            "mean_a": _mean_or_none(a_values),
            "mean_b": _mean_or_none(b_values),
            "mean_diff": _mean_or_none(diffs),
            "bootstrap": stats.bootstrap_ci(
                diffs,
                samples=cfg["bootstrap_samples"],
                confidence=cfg["confidence_level"],
                seed=cfg["seed"] + 200 + offset,
            ),
        }
        if metric == "severe_error":
            a_binary = [1 if value >= 0.5 else 0 for value in a_values]
            b_binary = [1 if value >= 0.5 else 0 for value in b_values]
            entry["mcnemar"] = stats.mcnemar_test(a_binary, b_binary)
        else:
            entry["wilcoxon"] = stats.wilcoxon_signed_rank(a_values, b_values)
        paired[metric] = entry

    error_counts: dict[str, dict[str, int]] = {"A_no_rag": {}, "B_with_rag": {}}
    for row in rows:
        condition = row["condition"]
        for code in row.get("error_types") or []:
            error_counts.setdefault(condition, {})
            error_counts[condition][code] = error_counts[condition].get(code, 0) + 1
    for condition in error_counts:
        error_counts[condition] = dict(
            sorted(error_counts[condition].items(), key=lambda item: (-item[1], item[0]))
        )

    by_category: dict[str, Any] = {}
    grouped: dict[str, list[str]] = defaultdict(list)
    for pair_id in pair_values:
        grouped[category_by_pair.get(pair_id, "unknown")].append(pair_id)
    for category, pair_ids in sorted(grouped.items()):
        subset = {
            pair_id: pair_values[pair_id]
            for pair_id in pair_ids
            if pair_id in pair_values
        }
        by_category[category] = {
            "pairs_with_scores": len(subset),
            "A": _human_condition_stats(subset, "A_no_rag"),
            "B": _human_condition_stats(subset, "B_with_rag"),
        }

    coverage = {
        "scored_rows": len(rows),
        "pairs_with_scores": len(pair_values),
        "pairs_with_both_conditions": sum(
            1
            for values in pair_values.values()
            if "A_no_rag" in values and "B_with_rag" in values
        ),
    }
    return {
        "available": True,
        "coverage": coverage,
        "A": _human_condition_stats(pair_values, "A_no_rag"),
        "B": _human_condition_stats(pair_values, "B_with_rag"),
        "paired": paired,
        "error_types": error_counts,
        "by_category": by_category,
    }


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "sí" if value else "no"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _fmt_p(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number < 0.001:
        return "<0.001"
    return f"{number:.4f}"


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("| " + " | ".join("---" for _ in headers) + " |")
    for row in rows:
        lines.append("| " + " | ".join(_fmt(cell) for cell in row) + " |")
    return "\n".join(lines)


def _report_markdown(report: Mapping[str, Any]) -> str:
    automatic = report["automatic"]
    human = report["human"]
    lines = [
        "# EVAL — evaluación pareada A/B",
        "",
        f"Generado: `{report['generated_at']}`  ",
        f"Pares evaluados: **{automatic['pairs']}**  ",
        f"Condición A: `{report['conditions']['A']}` · Condición B: `{report['conditions']['B']}`",
        "",
        "## Métricas automáticas",
        "",
        "Las métricas automáticas describen la forma de la respuesta y la",
        "evidencia declarada; **no sustituyen** la rúbrica humana.",
        "",
    ]
    rows = []
    for metric in PAIRED_AUTOMATIC_METRICS:
        paired = automatic["paired"][metric]
        rows.append(
            [
                metric,
                _fmt(paired["mean_a"]),
                _fmt(paired["mean_b"]),
                _fmt(paired["mean_diff"]),
                _fmt(paired["bootstrap"]["lower"]),
                _fmt(paired["bootstrap"]["upper"]),
                _fmt_p(paired["wilcoxon"]["p_value"]),
            ]
        )
    lines.append(
        _table(
            ["Métrica", "A media", "B media", "Δ B−A", "IC 95% inf.", "IC 95% sup.", "Wilcoxon p"],
            rows,
        )
    )
    counts = automatic["counts"]
    lines.extend(
        [
            "",
            "Conteos de control:",
            "",
            f"- Respuestas A sin medida de ayuda: **{counts['A_missing_help']}**.",
            f"- Respuestas B sin medida de ayuda: **{counts['B_missing_help']}**.",
            f"- A con `supporting_evidence` sin documentación: **{counts['A_evidence_violations']}**.",
            f"- B con citas sin respaldo: **{counts['B_ungrounded_responses']}** respuestas "
            f"({counts['B_ungrounded_evidence']} citas).",
            f"- Esquema inválido: A **{counts['A_schema_invalid']}**, B **{counts['B_schema_invalid']}**.",
            "",
            "### Por categoría (Δ recursos B−A)",
            "",
        ]
    )
    category_rows = []
    for category, data in automatic["by_category"].items():
        diff = data["resource_count_diff"]
        category_rows.append(
            [
                category,
                data["pairs"],
                _fmt(diff["mean_a"]),
                _fmt(diff["mean_b"]),
                _fmt(diff["mean_diff"]),
                _fmt(diff["bootstrap"]["lower"]),
                _fmt(diff["bootstrap"]["upper"]),
            ]
        )
    lines.append(
        _table(
            ["Categoría", "Pares", "A recursos", "B recursos", "Δ", "IC inf.", "IC sup."],
            category_rows,
        )
    )

    lines.extend(["", "## Evaluación humana", ""])
    if not human.get("available"):
        lines.append(
            "**Pendiente.** No hay `scores.csv`/`scores_<rater>.csv` procesado. "
            "Crea la anotación a partir de `annotation_template.csv`, ejecuta "
            "`--step score` y vuelve a generar el informe."
        )
    else:
        lines.append(
            f"Anotaciones: **{human['coverage']['scored_rows']}** filas; "
            f"pares con ambas condiciones: **{human['coverage']['pairs_with_both_conditions']}**."
        )
        lines.extend(["", "### Puntuaciones por condición", ""])
        human_rows = []
        for metric in HUMAN_METRICS:
            a = human["A"][metric]
            b = human["B"][metric]
            paired = human["paired"][metric]
            p_value = (
                paired.get("mcnemar", {}).get("p_value")
                if metric == "severe_error"
                else paired.get("wilcoxon", {}).get("p_value")
            )
            human_rows.append(
                [
                    metric,
                    _fmt(a["mean"]),
                    _fmt(b["mean"]),
                    _fmt(paired["mean_diff"]),
                    _fmt(paired["bootstrap"]["lower"]),
                    _fmt(paired["bootstrap"]["upper"]),
                    _fmt_p(p_value),
                ]
            )
        lines.append(
            _table(
                ["Métrica", "A media", "B media", "Δ B−A", "IC inf.", "IC sup.", "p"],
                human_rows,
            )
        )
        lines.extend(["", "### Errores por condición", ""])
        error_rows = []
        for condition in ("A_no_rag", "B_with_rag"):
            for code, count in human["error_types"].get(condition, {}).items():
                error_rows.append([condition, code, count])
        if error_rows:
            lines.append(_table(["Condición", "Tipo de error", "Frecuencia"], error_rows))
        else:
            lines.append("Sin errores tipificados en las anotaciones.")

    lines.extend(
        [
            "",
            "## Acuerdo entre evaluadores",
            "",
        ]
    )
    agreement = report.get("agreement") or {}
    if agreement.get("metrics"):
        agreement_rows = []
        for metric, data in agreement["metrics"].items():
            agreement_rows.append(
                [
                    metric,
                    data.get("mean_kappa", data.get("mean_mae")),
                    data.get("mean_agreement", data.get("mean_pearson_r")),
                ]
            )
        lines.append(
            _table(
                ["Métrica", "Kappa / MAE", "Acuerdo / r"],
                agreement_rows,
            )
        )
    else:
        lines.append("Sin datos de acuerdo (se necesitan al menos dos evaluadores).")

    warnings = agreement.get("warnings") or []
    if warnings:
        lines.extend(["", "### Advertencias de cobertura", ""])
        lines.extend(f"- {warning}" for warning in warnings)

    lines.extend(
        [
            "",
            "## Limitaciones",
            "",
            "- La evaluación humana requiere dos evaluadores independientes y no se",
            "  sustituye por las métricas automáticas.",
            "- El ciego es estricto para pertinencia y seguridad, pero la presencia de",
            "  documentos en B puede revelar la condición al puntuar fundamentación.",
            "- Wilcoxon usa aproximación normal con corrección de empates; con 60",
            "  pares es adecuado como análisis exploratorio.",
            "- Los intervalos bootstrap son percentiles y dependen de la semilla",
            f"  configurada (`{report['config']['seed']}`).",
            "",
        ]
    )
    return "\n".join(lines)


def _report_pairs_rows(
    automatic: list[dict],
    human_rows: Optional[list[dict]],
) -> list[list[Any]]:
    human_values = _human_pair_values(human_rows or [])
    rows = []
    for item in automatic:
        pair_id = item["pair_id"]
        human_a = human_values.get(pair_id, {}).get("A_no_rag", {})
        human_b = human_values.get(pair_id, {}).get("B_with_rag", {})
        rows.append(
            [
                pair_id,
                item.get("category_group") or "",
                item["A"].get("resource_count"),
                item["B"].get("resource_count"),
                item["A"].get("response_chars"),
                item["B"].get("response_chars"),
                item["A"].get("latency_s"),
                item["B"].get("latency_s"),
                item["B"].get("grounded_count"),
                item["B"].get("ungrounded_count"),
                human_a.get("pertinence"),
                human_b.get("pertinence"),
                human_a.get("grounding"),
                human_b.get("grounding"),
                human_a.get("traceability"),
                human_b.get("traceability"),
                human_a.get("territorial_adequacy"),
                human_b.get("territorial_adequacy"),
                human_a.get("severe_error"),
                human_b.get("severe_error"),
            ]
        )
    return rows


def _write_report_pairs(
    path: Path,
    automatic: list[dict],
    human_rows: Optional[list[dict]],
) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "pair_id",
            "category_group",
            "a_resource_count",
            "b_resource_count",
            "a_response_chars",
            "b_response_chars",
            "a_latency_s",
            "b_latency_s",
            "b_grounded_count",
            "b_ungrounded_count",
            "a_pertinence",
            "b_pertinence",
            "a_grounding",
            "b_grounding",
            "a_traceability",
            "b_traceability",
            "a_territorial_adequacy",
            "b_territorial_adequacy",
            "a_severe_error",
            "b_severe_error",
        ]
    )
    writer.writerows(_report_pairs_rows(automatic, human_rows))
    atomic_write_text(path, buffer.getvalue())


def _report(
    paths: Mapping[str, Path],
    cfg: Mapping[str, Any],
    manifest: dict,
    *,
    force: bool,
) -> None:
    if not paths["pairs"].exists() or not paths["automatic"].exists():
        raise FileNotFoundError(
            f"Faltan artefactos de EVAL en {paths['out_dir']}. Ejecuta antes: "
            "python main.py --proc EVAL --subject default --step prepare"
        )
    pairs = read_jsonl(paths["pairs"])
    automatic = read_jsonl(paths["automatic"])
    human_rows = read_jsonl(paths["scores_normalized"]) if paths["scores_normalized"].exists() else None
    category_by_pair = {
        str(pair["pair_id"]): str(pair.get("category_group") or "unknown")
        for pair in pairs
    }

    fingerprint = sha256_json(
        {
            "pairs_sha256": sha256_file(paths["pairs"]),
            "automatic_sha256": sha256_file(paths["automatic"]),
            "scores_sha256": (
                sha256_file(paths["scores_normalized"])
                if paths["scores_normalized"].exists()
                else None
            ),
            "bootstrap_samples": cfg["bootstrap_samples"],
            "confidence_level": cfg["confidence_level"],
            "seed": cfg["seed"],
            "report_version": REPORT_VERSION,
        }
    )
    previous = (manifest.get("steps", {}).get("report") or {}).get("fingerprint")
    if not force and paths["report_json"].exists() and previous == fingerprint:
        writeLog("info", logger, f"⏭️  report ya hecho: {paths['report_json']}")
        return

    agreement = read_json(paths["agreement"]) if paths["agreement"].exists() else None
    report = {
        "project": (processControl.config or {}).get("project", "violencia"),
        "proc": "EVAL",
        "subject": _arg("subject"),
        "generated_at": utc_now(),
        "conditions": {"A": "A_no_rag", "B": "B_with_rag"},
        "config": {
            "seed": cfg["seed"],
            "blind": cfg["blind"],
            "bootstrap_samples": cfg["bootstrap_samples"],
            "confidence_level": cfg["confidence_level"],
            "expected_raters": cfg["expected_raters"],
            "report_version": REPORT_VERSION,
            "rubric_version": RUBRIC_VERSION,
        },
        "inputs": {
            "pairs": {"path": str(paths["pairs"]), "sha256": sha256_file(paths["pairs"])},
            "automatic": {
                "path": str(paths["automatic"]),
                "sha256": sha256_file(paths["automatic"]),
            },
            "scores": (
                {
                    "path": str(paths["scores_normalized"]),
                    "sha256": sha256_file(paths["scores_normalized"]),
                }
                if paths["scores_normalized"].exists()
                else None
            ),
        },
        "automatic": _automatic_summary(automatic, cfg),
        "human": (
            _human_summary(human_rows, category_by_pair, cfg)
            if human_rows
            else {"available": False}
        ),
        "agreement": agreement,
    }
    atomic_write_json(paths["report_json"], report)
    atomic_write_text(paths["report_md"], _report_markdown(report))
    _write_report_pairs(paths["report_pairs"], automatic, human_rows)

    manifest.setdefault("steps", {})["report"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "pairs": len(pairs),
        "human_available": bool(human_rows),
        "report_version": REPORT_VERSION,
    }
    writeLog(
        "info",
        logger,
        f"✅ report: {len(pairs)} pares; evaluación humana "
        f"{'incluida' if human_rows else 'pendiente'} → {paths['report_md']}",
    )


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------


def _dry_run(paths: Mapping[str, Path], cfg: Mapping[str, Any], limit: Optional[int]) -> None:
    posts = _load_required_jsonl(paths["sample"], description="sample de INGEST")
    responses_a = _load_responses(paths["responses_a"], "A_no_rag")
    responses_b = _load_responses(paths["responses_b"], "B_with_rag")
    posts.sort(key=lambda row: str(row["post_id"]))
    if limit is not None:
        posts = posts[:limit]
    pairs = build_pairs(
        posts,
        responses_a.values(),
        responses_b.values(),
        seed=cfg["seed"],
        blind=cfg["blind"],
    )
    score_files: list[Path] = []
    try:
        score_files = _resolve_score_files(cfg, paths["out_dir"])
    except FileNotFoundError:
        pass
    writeLog("info", logger, f"[dry-run] pares A/B: {len(pairs)}")
    writeLog("info", logger, f"[dry-run] ciego: {cfg['blind']}; semilla: {cfg['seed']}")
    writeLog(
        "info",
        logger,
        f"[dry-run] ficheros de puntuación: "
        f"{[path.name for path in score_files] or 'ninguno'}",
    )
    writeLog("info", logger, "[dry-run] configuración resuelta; no se ejecuta nada.")


def run() -> None:
    """Punto de entrada del proceso EVAL."""
    cfg = _config()
    paths = _paths()
    limit = _limit(cfg)

    writeLog("info", logger, "-" * 60)
    writeLog("info", logger, "🚀 [START] EVAL — evaluación pareada A/B")
    writeLog("info", logger, f"   sample: {paths['sample']}")
    writeLog("info", logger, f"   A:      {paths['responses_a']}")
    writeLog("info", logger, f"   B:      {paths['responses_b']}")
    writeLog("info", logger, f"   output: {paths['out_dir']}")
    if limit is not None:
        writeLog("info", logger, f"   limit:  {limit}")

    if _arg("dry_run", False):
        _dry_run(paths, cfg, limit)
        return

    ensure_dir(paths["out_dir"])
    manifest = _load_manifest(paths["manifest"])
    manifest.setdefault("project", (processControl.config or {}).get("project", "violencia"))
    manifest.setdefault("proc", "EVAL")
    manifest.setdefault("subject", _arg("subject"))
    manifest.setdefault("created_at", utc_now())
    manifest["eval"] = cfg
    manifest["provenance"] = environment_snapshot()

    steps = _selected_steps()
    explicit_step = _arg("step") is not None
    force = bool(_arg("force", False))
    writeLog("info", logger, f"   pasos: {', '.join(steps)}")

    if "prepare" in steps:
        _prepare(paths, cfg, manifest, force=force, limit=limit)
    if "score" in steps:
        _score(paths, cfg, manifest, force=force, required=explicit_step)
    if "report" in steps:
        _report(paths, cfg, manifest, force=force)

    _save_manifest(paths["manifest"], manifest)
    writeLog("info", logger, "✅ [DONE] EVAL")


__all__ = [
    "AUTOMATIC_METRICS",
    "DEFAULTS",
    "HUMAN_METRICS",
    "STEPS",
    "parse_score_file",
    "run",
]
