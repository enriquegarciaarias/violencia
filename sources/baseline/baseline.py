"""Proceso BASELINE (condición A: LLM sin RAG).

Pasos:

1. ``prepare``: lee ``results/output/{subject}/INGEST/sample.jsonl`` y congela
   ``prompts.jsonl`` (mensajes exactos, hash por prompt y configuración).
2. ``generate``: llama a Ollama con el modelo primario y fallback, valida el
   JSON con Pydantic y escribe ``responses.jsonl`` y ``failed.jsonl``.

La condición A no recibe documentación institucional. El prompt pide que
``supporting_evidence`` quede vacío; si el modelo lo rellena (por ejemplo, con
frases del propio relato), se marca ``evidence_policy_violation`` y se conserva
el valor original en ``raw_supporting_evidence``. La política se controla con
``params.baseline.supporting_evidence_policy``: ``keep`` (por defecto, no altera
la salida) o ``clear`` (vacía el campo normalizado, conservando el original).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Optional

from sources.baseline.prompt import SCHEMA_BLOCK, SYSTEM_PROMPT, build_messages
from sources.baseline.schemas import SCHEMA_VERSION, GuidanceResponse
from sources.common.common import logger, processControl, writeLog
from sources.common.llm_client import (
    LLMClientError,
    generate_json,
)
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

DEFAULTS: dict = {
    "condition": "A_no_rag",
    "temperature": 0.0,
    "max_tokens": 900,
    "num_ctx": 8192,
    "think": False,
    "timeout": 300.0,
    "keep_alive": "5m",
    "max_retries": 1,
    "host": "http://localhost:11434",
    "supporting_evidence_policy": "keep",
}

STEPS: tuple[str, ...] = ("prepare", "generate")


def _arg(name: str, default=None):
    args = processControl.args
    if args is None:
        return default
    if isinstance(args, dict):
        return args.get(name, default)
    return getattr(args, name, default)


def _config() -> dict:
    """Combina defaults, ``params.baseline`` y ``defaults.llm``."""
    params = getattr(processControl, "parms", None) or {}
    baseline = params.get("baseline", {}) if isinstance(params, dict) else {}
    if not isinstance(baseline, dict):
        raise ValueError("params.baseline debe ser un objeto JSON.")

    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(baseline)

    llm = (getattr(processControl, "defaults", None) or {}).get("llm", {})
    cfg["primary_model"] = cfg.get("primary_model") or llm.get("primary_model")
    if cfg.get("fallback_model") is None:
        cfg["fallback_model"] = llm.get("fallback_model", [])
    if isinstance(cfg["fallback_model"], str):
        cfg["fallback_model"] = [cfg["fallback_model"]]
    cfg["fallback_model"] = [m for m in cfg["fallback_model"] if m]

    if not cfg["primary_model"]:
        raise ValueError(
            "No hay modelo primario: define params.baseline.primary_model o "
            "defaults.llm.primary_model."
        )
    if cfg["condition"] != "A_no_rag":
        raise ValueError(
            "Este proceso implementa solo la condición 'A_no_rag'. "
            "La condición con RAG llegará después de CORPUS e INDEX."
        )
    if cfg["supporting_evidence_policy"] not in {"keep", "clear"}:
        raise ValueError(
            "supporting_evidence_policy debe ser 'keep' o 'clear'."
        )
    return cfg


def _limit(cfg: dict) -> Optional[int]:
    """Límite de elementos (CLI ``--limit`` o ``params.baseline.limit``)."""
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


def _paths() -> dict:
    out_dir = process_dir("BASELINE")
    return {
        "out_dir": out_dir,
        "sample": process_dir("INGEST") / "sample.jsonl",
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
    """Devuelve los pasos a ejecutar.

    En BASELINE los pasos son operaciones explícitas: ``--step prepare``
    congela prompts sin llamar al LLM; ``--step generate`` reanuda la
    generación. Sin ``--step`` se ejecutan ambos.
    """
    requested = _arg("step")
    if requested is None:
        return list(STEPS)
    requested = str(requested).strip().lower()
    if requested not in STEPS:
        raise ValueError(
            f"Paso desconocido: {requested!r}. Pasos válidos: {', '.join(STEPS)}"
        )
    return [requested]


def _prepare_fingerprint(sample_path: Path, cfg: dict, limit: Optional[int]) -> str:
    return sha256_json(
        {
            "sample_sha256": sha256_file(sample_path),
            "condition": cfg["condition"],
            "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
            "schema_block_sha256": sha256_text(SCHEMA_BLOCK),
            "schema_version": SCHEMA_VERSION,
            "limit": limit,
        }
    )


def _prepare(paths: dict, cfg: dict, manifest: dict, *, force: bool, limit: Optional[int]) -> None:
    sample_path = paths["sample"]
    if not sample_path.exists():
        raise FileNotFoundError(
            f"No existe {sample_path}. Ejecuta antes: "
            "python main.py --proc INGEST --subject default"
        )

    fingerprint = _prepare_fingerprint(sample_path, cfg, limit)
    previous = (manifest.get("steps", {}).get("prepare") or {}).get("fingerprint")
    if not force and paths["prompts"].exists() and previous == fingerprint:
        writeLog("info", logger, f"⏭️  prepare ya hecho: {paths['prompts']}")
        return

    posts = read_jsonl(sample_path)
    posts.sort(key=lambda post: post["post_id"])
    if limit is not None:
        posts = posts[:limit]

    prompts = []
    for post in posts:
        messages = build_messages(post["text"])
        prompts.append(
            {
                "post_id": post["post_id"],
                "category_original": post.get("category_original"),
                "category_group": post.get("category_group"),
                "chars": post.get("chars"),
                "text_sha256": post.get("text_sha256"),
                "messages": messages,
                "prompt_sha256": sha256_json(messages),
            }
        )

    atomic_write_jsonl(paths["prompts"], prompts)
    manifest.setdefault("inputs", {})["sample"] = {
        "path": str(sample_path),
        "sha256": sha256_file(sample_path),
        "rows": len(posts),
    }
    manifest.setdefault("steps", {})["prepare"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "count": len(prompts),
        "limit": limit,
        "condition": cfg["condition"],
        "system_prompt_sha256": sha256_text(SYSTEM_PROMPT),
        "schema_version": SCHEMA_VERSION,
    }

    writeLog("info", logger, f"✅ prompts.jsonl: {len(prompts)} prompts congelados.")


def _normalize(
    obj: GuidanceResponse,
    condition: str,
    policy: str = "keep",
) -> tuple[GuidanceResponse, list[str], bool, bool]:
    """Normaliza la respuesta y separa la evidencia declarada por el modelo.

    Returns:
        ``(respuesta, evidencia_original, violacion_politica, vaciada)``.
        En la condición A, ``violacion_politica`` indica que el modelo rellenó
        ``supporting_evidence`` sin documentación. Con ``policy='clear'`` se
        vacía el campo normalizado, pero nunca se pierde el original.
    """
    raw_evidence = list(obj.supporting_evidence)
    violation = condition == "A_no_rag" and bool(raw_evidence)
    cleared = False
    if violation and policy == "clear":
        obj.supporting_evidence = []
        cleared = True
    return obj, raw_evidence, violation, cleared


def _generate(paths: dict, cfg: dict, manifest: dict, *, force: bool, limit: Optional[int]) -> None:
    if not paths["prompts"].exists():
        raise FileNotFoundError(
            f"No existe {paths['prompts']}. Ejecuta antes: "
            "python main.py --proc BASELINE --subject default --step prepare"
        )

    prompts = read_jsonl(paths["prompts"])
    prompts.sort(key=lambda prompt: prompt["post_id"])
    if limit is not None:
        prompts = prompts[:limit]

    client = _client(cfg)
    responses = {row["post_id"]: row for row in read_jsonl(paths["responses"])}
    failures = {row["post_id"]: row for row in read_jsonl(paths["failed"])}

    fingerprint = sha256_json(
        {
            "prompts_sha256": sha256_file(paths["prompts"]),
            "condition": cfg["condition"],
            "client": client,
            "supporting_evidence_policy": cfg["supporting_evidence_policy"],
        }
    )

    generated = skipped = 0
    evidence_cleared = 0
    evidence_violations = 0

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
            obj, raw_evidence, violation, cleared = _normalize(
                obj, cfg["condition"], cfg["supporting_evidence_policy"]
            )

            responses[post_id] = {
                "post_id": post_id,
                "prompt_sha256": prompt["prompt_sha256"],
                "condition": cfg["condition"],
                "evidence_policy": cfg["supporting_evidence_policy"],
                "response": obj.model_dump(),
                "raw": out["raw"],
                "raw_supporting_evidence": raw_evidence,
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
            evidence_cleared += int(cleared)
            evidence_violations += int(violation)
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
    total_cleared = sum(1 for row in selected_rows if row.get("evidence_cleared"))
    models = sorted({row["model"] for row in selected_rows if row.get("model")})

    manifest.setdefault("steps", {})["generate"] = {
        "fingerprint": fingerprint,
        "generated_at": utc_now(),
        "selected": len(prompts),
        "generated": generated,
        "skipped": skipped,
        "failed": len(selected_failures),
        "responses_total": len(selected_rows),
        "models": models,
        "evidence_policy": cfg["supporting_evidence_policy"],
        "evidence_policy_violations": total_violations,
        "evidence_cleared": total_cleared,
        "run_evidence_policy_violations": evidence_violations,
        "run_evidence_cleared": evidence_cleared,
        "limit": limit,
    }

    writeLog(
        "info",
        logger,
        f"✅ generate: {generated} generados, {skipped} reutilizados, "
        f"{len(selected_failures)} fallidos.",
    )
    if total_violations:
        writeLog(
            "warning",
            logger,
            f"{total_violations}/{len(selected_rows)} respuestas de A rellenaron "
            "supporting_evidence sin documentación (marcadas y conservadas).",
        )
    if not selected_rows and selected_failures:
        raise RuntimeError("No se generó ninguna respuesta; revisa failed.jsonl.")


def run() -> None:
    """Punto de entrada del proceso BASELINE."""
    cfg = _config()
    paths = _paths()
    limit = _limit(cfg)

    writeLog("info", logger, "-" * 60)
    writeLog(
        "info",
        logger,
        f"🚀 [START] BASELINE ({cfg['condition']}) — "
        f"{cfg['primary_model']} → {cfg['fallback_model']}",
    )
    writeLog("info", logger, f"   sample: {paths['sample']}")
    writeLog("info", logger, f"   output: {paths['out_dir']}")
    if limit is not None:
        writeLog("info", logger, f"   limit:  {limit}")

    if _arg("dry_run", False):
        writeLog("info", logger, "[dry-run] configuración resuelta; no se ejecuta nada.")
        return

    ensure_dir(paths["out_dir"])
    manifest = _load_manifest(paths["manifest"])
    manifest.setdefault("project", (processControl.config or {}).get("project", "violencia"))
    manifest.setdefault("proc", "BASELINE")
    manifest.setdefault("subject", _arg("subject"))
    manifest.setdefault("condition", cfg["condition"])
    manifest.setdefault("created_at", utc_now())
    manifest["baseline"] = cfg
    manifest["provenance"] = environment_snapshot()

    steps = _selected_steps()
    writeLog("info", logger, f"   pasos: {', '.join(steps)}")
    force = bool(_arg("force", False))

    if "prepare" in steps:
        _prepare(paths, cfg, manifest, force=force, limit=limit)
    if "generate" in steps:
        _generate(paths, cfg, manifest, force=force, limit=limit)

    _save_manifest(paths["manifest"], manifest)
    writeLog("info", logger, "✅ [DONE] BASELINE")


__all__ = ["run", "DEFAULTS", "STEPS"]
