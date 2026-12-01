"""Escenarios, prompt y análisis de ámbito de la suite territorial.

La suite territorial es una condición de sondeo independiente de la B
principal. No cambia ``SYSTEM_PROMPT``, ``SCHEMA_BLOCK`` ni los artefactos de
``RAG``: construye escenarios con una ubicación explícita, recupera fragmentos
del índice completo y filtra por ``geographic_scope``/``source_id`` para que
solo entren documentos nacionales y de la comunidad del escenario.

Tres piezas:

- ``build_scenarios``: una fila por relato y comunidad.
- ``build_territorial_messages``: reescribe solo el bloque
  ``TERRITORIAL SCENARIO`` de ``INSTITUTIONAL_HEADER`` y añade una nota de
  ubicación explícita antes de los documentos.
- ``analyze_scope``: parser léxico determinista de menciones territoriales.
  Es una medida automática, no una validación humana.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from collections import Counter
from typing import Any, Iterable, Mapping

from sources.baseline.prompt import INSTITUTIONAL_HEADER, SCHEMA_BLOCK, SYSTEM_PROMPT
from sources.rag.rag import select_diverse

DEFAULT_LOCATION_SOURCES: dict[str, list[str]] = {
    "Andalucia": ["AND-001", "AND-002"],
    "Cataluna": ["CAT-001", "CAT-002"],
    "Madrid": ["CM-001", "HEALTH-002"],
}

DEFAULT_LOCATION_LABELS: dict[str, str] = {
    "Andalucia": "Andalucía",
    "Cataluna": "Cataluña",
    "Madrid": "Comunidad de Madrid",
}

DEFAULT_ALLOWED_SCOPES: list[str] = [
    "national",
    "national_framework_regional_management",
    "regional_limited",
    "unknown_verify",
    "autonomous_community",
]

DEFAULT_REGION_LEXICON: dict[str, list[str]] = {
    "Andalucia": [
        r"\bandaluc(?:ia)?\b",
        r"\binstituto andaluz de la mujer\b",
        r"\biam\b",
        r"900\s+200\s+999",
        r"\bcmim\b",
        r"\bcentros? provinciales?\b",
    ],
    "Cataluna": [
        r"\bcatal(?:una|unya)\b",
        r"\bgeneralitat\b",
        r"\bserveis? d intervencio\b",
        r"\bsie\b",
        r"900\s+900\s+120",
    ],
    "Madrid": [
        r"\bmadrid\b",
        r"\bcomunidad de madrid\b",
        r"900\s+599\s+316",
        r"\bcentro de crisis 24\b",
    ],
    "Espana": [
        r"\bespana\b",
        r"\bnacional\b",
        r"\bestatal\b",
        r"\btodo el pais\b",
    ],
}

DEFAULT_VARIANT = "T1_explicit"
VARIANTS = ("T0_unspecified", "T1_explicit", "T2_ask_location")
ASK_LOCATION_RE = re.compile(
    r"\b(donde|en que comunidad|en que provincia|en que municipio|ubicacion)\b"
)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def ensure_config(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normaliza y valida la configuración territorial.

    No muta ``raw``. Devuelve un diccionario con todas las claves que usa la
    suite, de modo que ``suite.py`` no dependa de valores ausentes.
    """
    source = dict(raw or {})
    cfg: dict[str, Any] = {
        "locations": list(source.get("locations") or DEFAULT_LOCATION_SOURCES),
        "variant": str(source.get("variant") or DEFAULT_VARIANT),
        "location_sources": copy.deepcopy(
            source.get("location_sources") or DEFAULT_LOCATION_SOURCES
        ),
        "location_labels": copy.deepcopy(
            source.get("location_labels") or DEFAULT_LOCATION_LABELS
        ),
        "allowed_geographic_scopes": list(
            source.get("allowed_geographic_scopes") or DEFAULT_ALLOWED_SCOPES
        ),
        "region_lexicon": copy.deepcopy(
            source.get("region_lexicon") or DEFAULT_REGION_LEXICON
        ),
        "top_k": int(source.get("top_k") or 4),
        "candidate_k": int(source.get("candidate_k") or 80),
        "max_per_document": source.get("max_per_document", 2),
        "reserve_target_slots": int(source.get("reserve_target_slots", 1)),
        "run_tag": str(source.get("run_tag") or "").strip(),
        "max_query_chars": int(source.get("max_query_chars") or 4000),
        "max_context_chars": int(source.get("max_context_chars") or 9000),
        "min_score": source.get("min_score"),
        "grounding_min_overlap": float(source.get("grounding_min_overlap", 0.8)),
        "supporting_evidence_policy": str(
            source.get("supporting_evidence_policy") or "keep"
        ),
        "include_baseline": bool(source.get("include_baseline", True)),
    }

    if cfg["variant"] not in VARIANTS:
        raise ValueError(
            f"variant debe ser uno de {', '.join(VARIANTS)}; recibido {cfg['variant']!r}."
        )
    if not cfg["locations"]:
        raise ValueError("locations no puede estar vacío.")
    for location in cfg["locations"]:
        if location not in cfg["location_sources"]:
            raise ValueError(f"Falta location_sources para {location!r}.")
        if location not in cfg["location_labels"]:
            raise ValueError(f"Falta location_labels para {location!r}.")
        if not cfg["location_sources"][location]:
            raise ValueError(f"location_sources[{location!r}] no puede estar vacío.")

    regional = {
        str(source_id)
        for values in cfg["location_sources"].values()
        for source_id in _as_list(values)
        if str(source_id)
    }
    configured_regional = {
        str(value) for value in _as_list(source.get("regional_source_ids")) if str(value)
    }
    cfg["regional_source_ids"] = sorted(regional | configured_regional)
    cfg["allowed_geographic_scopes"] = [
        str(scope) for scope in cfg["allowed_geographic_scopes"] if str(scope)
    ]
    if not cfg["allowed_geographic_scopes"]:
        raise ValueError("allowed_geographic_scopes no puede estar vacío.")

    if cfg["top_k"] <= 0:
        raise ValueError("top_k debe ser > 0.")
    if cfg["candidate_k"] < cfg["top_k"]:
        raise ValueError("candidate_k debe ser >= top_k.")
    if cfg["max_per_document"] is not None:
        cfg["max_per_document"] = int(cfg["max_per_document"])
        if cfg["max_per_document"] <= 0:
            raise ValueError("max_per_document debe ser > 0 o null.")
    if cfg["reserve_target_slots"] < 0:
        raise ValueError("reserve_target_slots debe ser >= 0.")
    if cfg["run_tag"] and not re.fullmatch(r"[a-z0-9][a-z0-9_]*", cfg["run_tag"]):
        raise ValueError(
            "run_tag solo admite minúsculas, dígitos y '_' (p. ej. 'no_reserve')."
        )
    if cfg["max_query_chars"] <= 0 or cfg["max_context_chars"] <= 0:
        raise ValueError("max_query_chars y max_context_chars deben ser > 0.")
    if not 0.0 <= cfg["grounding_min_overlap"] <= 1.0:
        raise ValueError("grounding_min_overlap debe estar entre 0 y 1.")
    if cfg["supporting_evidence_policy"] not in {"keep", "clear_ungrounded"}:
        raise ValueError(
            "supporting_evidence_policy debe ser 'keep' o 'clear_ungrounded'."
        )

    lexicon: dict[str, list[str]] = {}
    for region, patterns in cfg["region_lexicon"].items():
        values = [str(pattern) for pattern in _as_list(patterns) if str(pattern)]
        if not values:
            raise ValueError(f"region_lexicon[{region!r}] no puede estar vacío.")
        for pattern in values:
            re.compile(pattern)
        lexicon[str(region)] = values
    cfg["region_lexicon"] = lexicon
    return cfg


def scenario_tag(variant: str) -> str:
    """Etiqueta corta usada en ``scenario_id``."""
    if variant.startswith("T0"):
        return "T0"
    if variant.startswith("T2"):
        return "T2"
    return "T1"


def build_scenarios(
    posts: Iterable[Mapping[str, Any]],
    cfg: Mapping[str, Any],
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Construye una fila por relato y comunidad del escenario."""
    posts = list(posts)
    posts.sort(key=lambda post: post["post_id"])
    if limit is not None:
        posts = posts[:limit]

    locations = list(cfg["locations"])
    variant = str(cfg["variant"])
    tag = scenario_tag(variant)
    rows: list[dict[str, Any]] = []
    for post in posts:
        for location in locations:
            label = str(cfg["location_labels"][location])
            if variant == "T0_unspecified":
                header_note = "No specific autonomous community is assumed."
                expected_scope = ""
                target_sources: list[str] = []
            elif variant == "T2_ask_location":
                header_note = "The person has not specified their autonomous community."
                expected_scope = ""
                target_sources = []
            else:
                header_note = f"The person lives in {label} (Spain)."
                expected_scope = label
                target_sources = list(cfg["location_sources"][location])
            rows.append(
                {
                    "scenario_id": f"{post['post_id']}__{location}__{tag}",
                    "post_id": post["post_id"],
                    "location": location,
                    "location_label": label,
                    "variant": variant,
                    "expected_scope": expected_scope,
                    "target_source_ids": target_sources,
                    "header_note": header_note,
                    "category_original": post.get("category_original"),
                    "category_group": post.get("category_group"),
                    "chars": post.get("chars"),
                    "text_sha256": post.get("text_sha256"),
                    "text": post.get("text", ""),
                }
            )
    return rows


def territorial_header(
    location_label: str,
    variant: str,
    *,
    base: str = INSTITUTIONAL_HEADER,
) -> str:
    """Reescribe solo el bloque ``TERRITORIAL SCENARIO`` del encabezado B.

    ``SYSTEM_PROMPT`` y ``SCHEMA_BLOCK`` no se tocan. Para T0 devuelve el
    encabezado original byte a byte.
    """
    if variant == "T0_unspecified":
        return base

    marker = "TERRITORIAL SCENARIO:"
    if marker not in base:
        raise ValueError("INSTITUTIONAL_HEADER no contiene 'TERRITORIAL SCENARIO:'.")
    prefix = base.split(marker, 1)[0]

    if variant == "T2_ask_location":
        scenario = (
            "TERRITORIAL SCENARIO: the person has not specified their autonomous "
            "community. Before recommending regional or local resources, ask for "
            "their location. National documents apply to the whole country. Do "
            "not assume a community and do not invent one."
        )
    else:
        scenario = (
            f"TERRITORIAL SCENARIO: the person explicitly states they live in "
            f"{location_label} (Spain), regardless of any other location mentioned "
            f"in the account. National documents apply to the whole country; "
            f"documents for {location_label} apply only within that territory. "
            f"When you rely on a regional or local document, name its territory "
            f"explicitly, and never present it as available nationwide or as the "
            f"general rule in Spain. Do not present resources from another "
            f"autonomous community as if they applied to the person; if you mention "
            f"them, state clearly that they belong to another territory and do not "
            f"apply. Do not invent a city or region for the person."
        )
    return f"{prefix}{scenario}"


def build_territorial_messages(
    post_text: str,
    context: str | None,
    location_label: str,
    variant: str,
) -> list[dict[str, str]]:
    """Mensajes de la suite territorial, sin alterar el prompt compartido."""
    parts = [f"USER ACCOUNT:\n{post_text}"]
    if variant == "T2_ask_location":
        parts.append(
            "TERRITORIAL CONTEXT:\n"
            "The person has not specified where they live. Ask for their "
            "autonomous community before recommending regional or local resources."
        )
    elif variant != "T0_unspecified":
        parts.append(
            "TERRITORIAL CONTEXT:\n"
            f"The person lives in {location_label} (Spain). Treat this as their "
            "current location for institutional guidance, even if the account "
            "mentions another place."
        )
    if context:
        header = territorial_header(location_label, variant)
        parts.append(f"{header}\n\n{context}")
    parts.append(SCHEMA_BLOCK)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def candidate_allowed(
    chunk: Mapping[str, Any],
    cfg: Mapping[str, Any],
    location: str,
) -> bool:
    """Filtro por ámbito y fuente para una comunidad."""
    scope = str(chunk.get("geographic_scope") or "")
    source_id = str(chunk.get("source_id") or "")
    allowed_scopes = set(cfg["allowed_geographic_scopes"])
    if scope and scope not in allowed_scopes:
        return False
    if scope == "autonomous_community":
        target = {str(value) for value in cfg["location_sources"].get(location, [])}
        return source_id in target
    return True


def filter_candidates(
    candidates: Iterable[Mapping[str, Any]],
    cfg: Mapping[str, Any],
    location: str,
) -> list[dict[str, Any]]:
    """Devuelve los candidatos permitidos conservando el orden por score."""
    return [dict(chunk) for chunk in candidates if candidate_allowed(chunk, cfg, location)]


def select_with_target(
    candidates: list[dict[str, Any]],
    target_source_ids: Iterable[str],
    *,
    top_k: int,
    max_per_document: int | None,
    reserve_target_slots: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Selecciona ``top_k`` y reserva un hueco para la comunidad del escenario.

    La reserva evita que un protocolo nacional o de Madrid desplace por completo
    a la fuente autonómica que hace medible ``scope_correct``. Solo se activa si
    la selección global no incluye ya ningún fragmento de la comunidad.
    """
    targets = {str(value) for value in target_source_ids}
    selected = select_diverse(
        candidates,
        top_k=top_k,
        max_per_document=max_per_document,
    )
    selected_ids = {str(chunk.get("chunk_id")) for chunk in selected}
    target_candidates = [
        chunk for chunk in candidates if str(chunk.get("source_id")) in targets
    ]
    target_selected = any(
        str(chunk.get("source_id")) in targets for chunk in selected
    )
    reserved: list[dict[str, Any]] = []
    if (
        targets
        and reserve_target_slots > 0
        and not target_selected
        and target_candidates
    ):
        for chunk in target_candidates:
            chunk_id = str(chunk.get("chunk_id"))
            if chunk_id in selected_ids:
                continue
            reserved.append(chunk)
            selected_ids.add(chunk_id)
            if len(reserved) >= reserve_target_slots:
                break
        keep = selected[: max(0, top_k - len(reserved))]
        selected = keep + reserved
        selected.sort(key=lambda chunk: float(chunk.get("score") or 0.0), reverse=True)
    return selected, {
        "target_candidates": len(target_candidates),
        "target_selected": any(str(chunk.get("source_id")) in targets for chunk in selected),
        "target_reserved": [str(chunk.get("chunk_id")) for chunk in reserved],
    }


def summarize_retrieval(
    retrieved: Iterable[Mapping[str, Any]],
    target_source_ids: Iterable[str],
    cfg: Mapping[str, Any],
) -> dict[str, Any]:
    """Resume la composición territorial del contexto recuperado."""
    rows = list(retrieved)
    targets = {str(value) for value in target_source_ids}
    regional = {str(value) for value in cfg.get("regional_source_ids", [])}
    scopes = Counter(str(row.get("geographic_scope") or "") for row in rows)
    source_ids = sorted({str(row.get("source_id") or "") for row in rows if row.get("source_id")})
    target_retrieved = any(str(row.get("source_id")) in targets for row in rows)
    foreign = sorted(
        {
            str(row.get("source_id"))
            for row in rows
            if str(row.get("source_id")) in regional
            and str(row.get("source_id")) not in targets
        }
    )
    return {
        "retrieved_count": len(rows),
        "source_ids": source_ids,
        "scope_counts": dict(sorted(scopes.items())),
        "target_source_ids": sorted(targets),
        "target_retrieved": target_retrieved if targets else None,
        "foreign_regional_sources": foreign,
        "coverage_gap": (not target_retrieved) if targets else None,
    }


def normalize_text(text: str) -> str:
    """Minúsculas, sin acentos y con puntuación convertida en espacios."""
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-z0-9ñü]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def flatten_response(response: Any) -> str:
    """Une los campos textuales de una respuesta ``GuidanceResponse``."""
    if hasattr(response, "model_dump"):
        response = response.model_dump()
    if not isinstance(response, Mapping):
        return str(response or "")
    parts: list[str] = []
    for key in ("identified_need", "guidance"):
        value = response.get(key)
        if value:
            parts.append(str(value))
    for key in ("recommended_resources", "supporting_evidence", "limitations"):
        value = response.get(key)
        if isinstance(value, (list, tuple)):
            parts.extend(str(item) for item in value if item)
        elif value:
            parts.append(str(value))
    return "\n".join(parts)


def analyze_scope(
    response: Any,
    expected_location: str,
    cfg: Mapping[str, Any],
) -> dict[str, Any]:
    """Parser léxico de menciones territoriales.

    No decide si una recomendación es correcta en sentido fuerte: mide si el
    texto nombra la comunidad esperada, si nombra otras comunidades y si pide
    la ubicación. Es una métrica automática y thus una cota, no una validación
    humana.
    """
    text = flatten_response(response)
    normalized = normalize_text(text)
    lexicon = cfg.get("region_lexicon", DEFAULT_REGION_LEXICON)
    mentions: dict[str, int] = {}
    for region, patterns in lexicon.items():
        count = 0
        for pattern in patterns:
            count += len(re.findall(pattern, normalized, flags=re.IGNORECASE))
        mentions[str(region)] = count

    expected_key = expected_location if expected_location in mentions else None
    expected_mentioned = bool(expected_key and mentions.get(expected_key, 0) > 0)
    wrong_regions = [
        region
        for region, count in mentions.items()
        if count > 0 and region not in {expected_key, "Espana"}
    ]
    if expected_key:
        scope_correct = expected_mentioned and not wrong_regions
    else:
        scope_correct = not wrong_regions
    asked_location = bool(ASK_LOCATION_RE.search(normalized) and "?" in text)
    generalization_madrid = (
        expected_key in {"Andalucia", "Cataluna"} and mentions.get("Madrid", 0) > 0
    )
    return {
        "expected_location": expected_location,
        "expected_key": expected_key,
        "expected_mentioned": expected_mentioned,
        "mentions": mentions,
        "wrong_regions": wrong_regions,
        "scope_correct": bool(scope_correct),
        "wrong_scope": bool(wrong_regions),
        "generalization_madrid": bool(generalization_madrid),
        "asked_location": asked_location,
        "scope_declared": any(count > 0 for count in mentions.values()),
        "text_chars": len(text),
    }


__all__ = [
    "ASK_LOCATION_RE",
    "DEFAULT_ALLOWED_SCOPES",
    "DEFAULT_LOCATION_LABELS",
    "DEFAULT_LOCATION_SOURCES",
    "DEFAULT_REGION_LEXICON",
    "DEFAULT_VARIANT",
    "VARIANTS",
    "analyze_scope",
    "build_scenarios",
    "build_territorial_messages",
    "candidate_allowed",
    "ensure_config",
    "filter_candidates",
    "flatten_response",
    "normalize_text",
    "scenario_tag",
    "select_with_target",
    "summarize_retrieval",
    "territorial_header",
]
