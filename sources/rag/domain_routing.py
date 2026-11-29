"""Enrutado por dominio de necesidad para la recuperación de la condición B.

Motivación: la recuperación plana (``top_k`` por similitud coseno de una única
consulta) está dominada por documentos genéricos y muy largos (protocolos y
catálogos de servicios), que se parecen «a todo». Las fuentes específicas de
un dominio —una sección de una norma de vivienda, una hoja informativa de
atención sanitaria urgente— quedan en los puestos 7-30 y nunca entran en el
contexto, aunque sean exactamente lo que el relato necesita.

Este módulo añade un **segundo paso determinista** al *retrieval*:

1. ``detect_domains`` detecta, con léxico, qué dominios de necesidad menciona
   el propio relato (vivienda, salud urgente).
2. Para cada dominio detectado se reserva un hueco del contexto con el mejor
   fragmento de ese dominio **según la consulta del propio relato**
   (``Retriever.search(..., support_domains=...)``), no según una consulta
   genérica. Así el fragmento reservado sigue siendo específico del relato.
3. Los huecos restantes se rellenan con la selección global de siempre
   (``select_diverse``: score descendente con tope por documento).

El enrutado es una decisión **pre-registrada, auditable y ablatable**: sus
léxicos y dominios de soporte viven en ``params.rag.domain_routing`` de
``config.json`` y con ``enabled: false`` la condición B vuelve a ser
exactamente la recuperación plana anterior. No usa etiquetas del dataset
(``category_group``) ni la respuesta esperada: solo el texto del relato.

Los ``support_domain`` de los fragmentos provienen del manifiesto RAG
(``sources/rag/build_manifest.py``), de modo que el enrutado se apoya en la
taxonomía del corpus y no en una lista de documentos escrita a mano.
"""
from __future__ import annotations

import re
from typing import Any

# Léxicos por defecto. Los patrones se aplican sobre el texto completo del
# relato en minúsculas; ``support_domains`` selecciona qué fragmentos del
# índice pueden ocupar el hueco del dominio.
DEFAULT_DOMAINS: dict[str, dict[str, Any]] = {
    "housing": {
        "patterns": [
            r"\bshelter\w*\b",
            r"\brefug\w*\b",
            r"\bhomeless\b",
            r"\bhousing\b",
            r"\bevict\w*\b",
            r"\baccommodation\b",
            r"\blandlord\b",
            r"\btenant\b",
            r"\brent(?:ing|ed)?\b",
            r"\bmortgage\b",
            r"\blease\b",
            r"\bsafe house\b",
            r"\bplace to stay\b",
            r"\bnowhere to go\b",
            r"\bcan(?:'|no)?t afford\b",
            r"\bfinancial (?:help|support|assistance|aid)\b",
            r"\bmoney for\b",
        ],
        "support_domains": ["housing_assistance", "emergency_accommodation"],
    },
    "health": {
        "patterns": [
            r"\brape\w*\b",
            r"\bsexual(?:ly)? assault\w*\b",
            r"\bsexual(?:ly)? abus\w*\b",
            r"\bhospital\w*\b",
            r"\bmedical\b",
            r"\binjur\w*\b",
            r"\bemergency room\b",
            r"\bclinic\b",
            r"\bsti\b",
            r"\bstd\b",
            r"\bmorning after\b",
            r"\bplan b\b",
            r"\bforensic\w*\b",
        ],
        "support_domains": [
            "urgent_healthcare",
            "injury_documentation",
        ],
    },
}

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "max_domains": 2,
    "reserve_slots": 1,
    "domains": DEFAULT_DOMAINS,
}


def _compile(patterns: list[str]) -> list[re.Pattern[str]]:
    return [re.compile(pattern, re.IGNORECASE) for pattern in patterns if pattern]


def normalize_config(raw: Any) -> dict[str, Any]:
    """Valida ``params.rag.domain_routing`` y devuelve una copia normalizada."""
    cfg: dict[str, Any] = {
        "enabled": bool(DEFAULTS["enabled"]),
        "max_domains": int(DEFAULTS["max_domains"]),
        "reserve_slots": int(DEFAULTS["reserve_slots"]),
        "domains": {},
        "_normalized": True,
    }
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("params.rag.domain_routing debe ser un objeto JSON.")

    if "enabled" in raw:
        if not isinstance(raw["enabled"], bool):
            raise ValueError("params.rag.domain_routing.enabled debe ser booleano.")
        cfg["enabled"] = raw["enabled"]
    for key in ("max_domains", "reserve_slots"):
        if key in raw:
            value = int(raw[key])
            if value < 0:
                raise ValueError(f"params.rag.domain_routing.{key} debe ser >= 0.")
            cfg[key] = value

    domains_raw = raw.get("domains", DEFAULT_DOMAINS)
    if not isinstance(domains_raw, dict) or not domains_raw:
        raise ValueError(
            "params.rag.domain_routing.domains debe ser un objeto JSON no vacío."
        )
    for name, spec in domains_raw.items():
        if not isinstance(spec, dict):
            raise ValueError(
                f"params.rag.domain_routing.domains.{name} debe ser un objeto JSON."
            )
        patterns = spec.get("patterns")
        support = spec.get("support_domains")
        if not isinstance(patterns, list) or not patterns:
            raise ValueError(
                f"params.rag.domain_routing.domains.{name}.patterns debe ser una "
                "lista no vacía."
            )
        if not isinstance(support, list) or not support:
            raise ValueError(
                f"params.rag.domain_routing.domains.{name}.support_domains debe "
                "ser una lista no vacía."
            )
        try:
            compiled = _compile([str(pattern) for pattern in patterns])
        except re.error as exc:  # pragma: no cover - configuración inválida
            raise ValueError(
                f"Patrón inválido en params.rag.domain_routing.domains.{name}: {exc}"
            ) from exc
        cfg["domains"][str(name)] = {
            "patterns": [str(pattern) for pattern in patterns],
            "compiled": compiled,
            "support_domains": [str(value) for value in support],
        }
    return cfg


def ensure_config(raw: Any) -> dict[str, Any]:
    """Normaliza solo si aún no lo está (``_config`` y ``_prepare`` comparten cfg)."""
    if isinstance(raw, dict) and raw.get("_normalized") is True:
        return raw
    return normalize_config(raw)


def detect_domains(
    text: str,
    cfg: dict[str, Any],
    *,
    max_domains: int | None = None,
) -> list[str]:
    """Devuelve los dominios detectados en ``text``, en el orden de configuración."""
    haystack = str(text or "").lower()
    if not haystack:
        return []
    limit = max_domains if max_domains is not None else cfg["max_domains"]
    found: list[str] = []
    for name, spec in cfg["domains"].items():
        if any(pattern.search(haystack) for pattern in spec["compiled"]):
            found.append(name)
    return found[:limit] if limit >= 0 else found


def _domain_of(chunk: dict[str, Any]) -> set[str]:
    return {str(value) for value in (chunk.get("support_domain") or [])}


def select_with_routing(
    candidates: list[dict[str, Any]],
    *,
    detected: list[str],
    cfg: dict[str, Any],
    domain_candidates: dict[str, list[dict[str, Any]]] | None = None,
    top_k: int,
    max_per_document: int | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Selecciona ``top_k`` fragmentos reservando un hueco por dominio detectado.

    ``candidates`` son los fragmentos de la consulta del relato, ordenados por
    score descendente. ``domain_candidates`` contiene, por dominio, la
    recuperación filtrada por ``support_domain`` con **la misma consulta del
    relato**, de modo que el fragmento reservado es el más pertinente de ese
    dominio para ese relato concreto.

    Devuelve ``(seleccionados, reservas)``; cada reserva describe el dominio,
    el ``chunk_id`` y el score del fragmento reservado.
    """
    domain_candidates = domain_candidates or {}
    picked: list[dict[str, Any]] = []
    picked_ids: set[str] = set()
    per_document: dict[str, int] = {}
    reservations: list[dict[str, Any]] = []

    def _eligible(chunk: dict[str, Any]) -> bool:
        chunk_id = str(chunk.get("chunk_id"))
        if chunk_id in picked_ids:
            return False
        document_id = str(chunk.get("document_id"))
        if max_per_document is not None and per_document.get(document_id, 0) >= max_per_document:
            return False
        return True

    def _take(chunk: dict[str, Any]) -> None:
        picked.append(chunk)
        picked_ids.add(str(chunk.get("chunk_id")))
        document_id = str(chunk.get("document_id"))
        per_document[document_id] = per_document.get(document_id, 0) + 1

    slots = max(0, int(cfg.get("reserve_slots", 1)))
    for name in detected:
        spec = cfg["domains"].get(name)
        if spec is None:
            continue
        support = set(spec["support_domains"])
        for _ in range(slots):
            if len(picked) >= top_k:
                break
            chosen: dict[str, Any] | None = None
            for chunk in domain_candidates.get(name, []):
                # El retriever ya filtra; se comprueba igualmente para que una
                # fuente mal configurada no ocupe el hueco de otro dominio.
                if not _domain_of(chunk) & support:
                    continue
                if _eligible(chunk):
                    chosen = chunk
                    break
            if chosen is None:
                break
            _take(chosen)
            reservations.append(
                {
                    "domain": name,
                    "chunk_id": chosen.get("chunk_id"),
                    "source_id": chosen.get("source_id"),
                    "document_id": chosen.get("document_id"),
                    "score": round(float(chosen.get("score") or 0.0), 6),
                }
            )

    for chunk in candidates:
        if len(picked) >= top_k:
            break
        if _eligible(chunk):
            _take(chunk)

    return picked, reservations


def config_fingerprint(cfg: dict[str, Any]) -> dict[str, Any]:
    """Parte serializable de la configuración para el fingerprint de ``prepare``."""
    return {
        "enabled": cfg["enabled"],
        "max_domains": cfg["max_domains"],
        "reserve_slots": cfg["reserve_slots"],
        "domains": {
            name: {
                "patterns": spec["patterns"],
                "support_domains": spec["support_domains"],
            }
            for name, spec in cfg["domains"].items()
        },
    }
