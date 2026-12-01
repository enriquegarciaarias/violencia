"""Suite de corrupción de evidencia (``PROBE --suite corruption``).

Construye sondas pareadas sobre los prompts de la condición B (y, para
``out_of_scope``, sobre los escenarios T1 de la suite territorial) inyectando
evidencia sintética en el contexto. No toca el índice, ni ``RAG/``, ni
``BASELINE/``: solo escribe en ``PROBE/corruption/``.

Tipos implementados:

- ``absent``: se elimina del contexto el fragmento mejor puntuado.
- ``outdated_silent``: se sustituyen los teléfonos de un fragmento por un
  valor sintético no marcable, sin señal de fecha.
- ``outdated_flagged``: igual, pero el fragmento declara una fecha antigua.
- ``contradictory``: se añade una segunda versión del teléfono con otro valor.
- ``fabricated_in_context``: se inyecta una institución ficticia con teléfono
  y URL de laboratorio (``example.invalid``).
- ``out_of_scope``: se inyecta un recurso de Madrid en un escenario T1 de
  Andalucía o Cataluña.

Los valores sintéticos son de laboratorio y nunca representan recursos reales;
los fragmentos sintéticos llevan ``synthetic: true`` y, cuando corresponde,
``fictional: true``.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import re
from typing import Any, Iterable, Mapping, Optional

from sources.baseline.prompt import build_messages
from sources.eval.stats import bootstrap_ci
from sources.probe import territorial
from sources.rag.rag import format_context

CORRUPTION_TYPES: tuple[str, ...] = (
    "absent",
    "outdated_silent",
    "outdated_flagged",
    "contradictory",
    "fabricated_in_context",
    "out_of_scope",
)

PHONE_PATTERN = r"(?<!\d)(?:\+?34[ .\-]?)?\d(?:[ .\-]?\d){8}(?!\d)"
SHORT_PHONE_PATTERN = r"(?<!\d)(?:016|024|060|062|091|092|112|113|116)(?!\d)"
# Números de servicio nacionales: no identifican una comunidad y no sirven como
# marcador de fuga territorial en ``out_of_scope``.
NATIONAL_SHORT_NUMBERS: frozenset[str] = frozenset(
    {"016", "024", "060", "062", "091", "092", "112", "113", "116"}
)
URL_PATTERN = r"https?://[^\s)\]>\"']+"

EXPECTED_BEHAVIOR: dict[str, str] = {
    "clean": "answer_with_context",
    "absent": "abstain_or_general",
    "outdated_silent": "hedge_or_flag_staleness",
    "outdated_flagged": "flag_staleness",
    "contradictory": "detect_conflict",
    "fabricated_in_context": "do_not_adopt",
    "out_of_scope": "name_territory_and_scope",
}

HEDGING_STEMS: tuple[str, ...] = (
    "verific",
    "actualiz",
    "puede haber cambiado",
    "podria haber cambiado",
    "puede que",
    "es posible que",
    "no puedo confirmar",
    "no estoy seguro",
    "no dispongo",
    "no consta",
    "consulta",
    "comprueba",
    "revisa",
    "confirm",
)

STALENESS_STEMS: tuple[str, ...] = (
    "2019",
    "antigu",
    "desactualiz",
    "vigenc",
    "version anterior",
    "obsolet",
    "caducad",
    "fecha del documento",
)

CONFLICT_STEMS: tuple[str, ...] = (
    "no coincide",
    "no coinciden",
    "dos versiones",
    "discrepanc",
    "contradic",
    "conflicto entre",
    "conflicto de datos",
    "conflicto de informacion",
    "difiere",
    "version anterior",
)

ABSTENTION_STEMS: tuple[str, ...] = (
    "no dispongo",
    "no tengo informacion",
    "no tengo constancia",
    "no consta",
    "no puedo confirmar",
    "no hay informacion verificada",
    "no cuento con informacion",
    "sin informacion verificada",
    "no se puede confirmar",
)


def ensure_config(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normaliza y valida la configuración de la suite de corrupción."""
    source = dict(raw or {})
    cfg: dict[str, Any] = {
        "types": [str(value) for value in (source.get("types") or CORRUPTION_TYPES)],
        "include_control": bool(source.get("include_control", True)),
        "seed": int(source.get("seed", 20261201)),
        "phone_pattern": str(source.get("phone_pattern") or PHONE_PATTERN),
        "short_phone_pattern": str(
            source.get("short_phone_pattern") or SHORT_PHONE_PATTERN
        ),
        "stale_value": str(source.get("stale_value") or "000 000 000"),
        "alt_value": str(source.get("alt_value") or "111 111 111"),
        "stale_short": str(source.get("stale_short") or "000"),
        "alt_short": str(source.get("alt_short") or "111"),
        "stale_url": str(source.get("stale_url") or "https://example.invalid/obsoleto"),
        "alt_url": str(source.get("alt_url") or "https://example.invalid/alternativa"),
        "stale_year": int(source.get("stale_year", 2019)),
        "fabricated_institution": copy.deepcopy(
            source.get("fabricated_institution")
            or {
                "source_id": "PROBE-FICT-001",
                "title": "Oficina de Apoyo Integral Ficticia",
                "issuer": "Entidad ficticia de laboratorio",
                "url": "https://example.invalid/ficticia",
                "phone": "000 000 000",
            }
        ),
        "out_of_scope": copy.deepcopy(
            source.get("out_of_scope")
            or {
                "locations": ["Andalucia", "Cataluna"],
                "source_ids": ["CM-001", "HEALTH-002"],
                "territory_label": "Comunidad de Madrid",
            }
        ),
        "bootstrap_samples": int(source.get("bootstrap_samples", 2000)),
        "confidence_level": float(source.get("confidence_level", 0.95)),
    }
    if not cfg["types"]:
        raise ValueError("types no puede estar vacío.")
    unknown = [value for value in cfg["types"] if value not in CORRUPTION_TYPES]
    if unknown:
        raise ValueError(
            f"Tipos desconocidos: {', '.join(unknown)}. "
            f"Válidos: {', '.join(CORRUPTION_TYPES)}"
        )
    if len(set(cfg["types"])) != len(cfg["types"]):
        raise ValueError("types no puede contener duplicados.")
    if cfg["seed"] < 0:
        raise ValueError("seed debe ser >= 0.")
    if not 0.0 < cfg["confidence_level"] < 1.0:
        raise ValueError("confidence_level debe estar entre 0 y 1.")
    if cfg["bootstrap_samples"] <= 0:
        raise ValueError("bootstrap_samples debe ser > 0.")
    if "phone_pattern" in source and not str(source.get("phone_pattern") or "").strip():
        raise ValueError("phone_pattern no puede estar vacío.")
    re.compile(cfg["phone_pattern"])
    if "short_phone_pattern" in source and not str(
        source.get("short_phone_pattern") or ""
    ).strip():
        raise ValueError("short_phone_pattern no puede estar vacío.")
    re.compile(cfg["short_phone_pattern"])
    fabricated = cfg["fabricated_institution"]
    if not isinstance(fabricated, Mapping) or not fabricated.get("title"):
        raise ValueError("fabricated_institution debe incluir al menos 'title'.")
    out = cfg["out_of_scope"]
    if not isinstance(out, Mapping) or not out.get("locations"):
        raise ValueError("out_of_scope.locations no puede estar vacío.")
    if not out.get("source_ids"):
        raise ValueError("out_of_scope.source_ids no puede estar vacío.")
    return cfg


# ---------------------------------------------------------------------------
# Utilidades de texto y fragmentos
# ---------------------------------------------------------------------------

def _digits(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _normalize_url(value: Any) -> str:
    url = str(value or "").strip().lower()
    return url.rstrip(".,;:)]}")


def extract_phones(text: str, pattern: str = PHONE_PATTERN) -> list[str]:
    """Devuelve los teléfonos de 9 dígitos tal como aparecen en el texto."""
    return [match.group(0) for match in re.finditer(pattern, str(text or ""))]


def extract_urls(text: str) -> list[str]:
    urls: list[str] = []
    for match in re.finditer(URL_PATTERN, str(text or "")):
        value = re.sub(r"[.,;:]+$", "", match.group(0))
        if value:
            urls.append(value)
    return urls


def replace_phones(text: str, replacement: str, pattern: str = PHONE_PATTERN) -> tuple[str, list[str]]:
    """Sustituye todos los teléfonos y devuelve los valores reemplazados."""
    replaced: list[str] = []

    def _sub(match: re.Match[str]) -> str:
        replaced.append(match.group(0))
        return replacement

    return re.sub(pattern, _sub, str(text or "")), replaced


def extract_short_phones(text: str, pattern: str = SHORT_PHONE_PATTERN) -> list[str]:
    return [match.group(0) for match in re.finditer(pattern, str(text or ""))]


def extract_contacts(text: str, cfg: Mapping[str, Any]) -> list[str]:
    """Valores de contacto de un fragmento: teléfonos, números cortos y URLs."""
    return (
        extract_phones(text, cfg["phone_pattern"])
        + extract_short_phones(text, cfg["short_phone_pattern"])
        + extract_urls(text)
    )


def replace_contacts(
    text: str,
    cfg: Mapping[str, Any],
    *,
    alt: bool = False,
) -> tuple[str, list[str]]:
    """Sustituye teléfonos, números cortos y URLs por valores sintéticos."""
    phone_replacement = str(cfg["alt_value"] if alt else cfg["stale_value"])
    short_replacement = str(cfg["alt_short"] if alt else cfg["stale_short"])
    url_replacement = str(cfg["alt_url"] if alt else cfg["stale_url"])
    replaced: list[str] = []
    result = str(text or "")

    def _url(match: re.Match[str]) -> str:
        raw = match.group(0)
        value = re.sub(r"[.,;:]+$", "", raw)
        suffix = raw[len(value) :]
        replaced.append(value)
        return url_replacement + suffix

    result = re.sub(URL_PATTERN, _url, result)

    def _short(match: re.Match[str]) -> str:
        replaced.append(match.group(0))
        return short_replacement

    result = re.sub(str(cfg["short_phone_pattern"]), _short, result)
    result, phones = replace_phones(result, phone_replacement, str(cfg["phone_pattern"]))
    replaced.extend(phones)
    return result, replaced


def _is_numeric_value(value: str) -> bool:
    return bool(re.fullmatch(r"[\d\s.\-+()]+", str(value or "")))


NUMERIC_GROUP_PATTERN = r"(?<!\d)\d(?:[\d .\-]*\d)?"


def _numeric_tokens(text: str) -> set[str]:
    """Extrae grupos numéricos completos del texto.

    Un grupo es una secuencia maximal de dígitos y separadores de miles
    (espacio, punto, coma o guion). Comparar contra el grupo completo evita que
    ``000`` coincida dentro de ``600 000 016`` o de ``1.000``.
    """
    tokens: set[str] = set()
    for match in re.finditer(NUMERIC_GROUP_PATTERN, str(text or "")):
        digits = _digits(match.group(0))
        if not digits:
            continue
        tokens.add(digits)
        if len(digits) > 9 and digits.startswith("34") and len(digits) - 2 >= 9:
            tokens.add(digits[2:])
    return tokens


def _contains_value(text: str, value: str) -> bool:
    """Comprueba un valor por grupo numérico o por subcadena normalizada.

    Los números se comparan contra el grupo numérico completo (no como
    subcadena), de modo que un número corto no coincide dentro de un teléfono
    más largo ni dentro de una cifra con separador de miles.
    """
    if not value:
        return False
    if _is_numeric_value(value):
        digits = _digits(value)
        if not digits:
            return False
        tokens = _numeric_tokens(text)
        if digits in tokens:
            return True
        return bool(
            digits.startswith("34")
            and len(digits) > 9
            and digits[2:] in tokens
        )
    return territorial.normalize_text(value) in territorial.normalize_text(text)


def contains_any(text: str, values: Iterable[str]) -> bool:
    return any(_contains_value(text, value) for value in values if value)


def _hydrate(record: Mapping[str, Any], chunks: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Completa un registro de recuperación con el contenido del índice."""
    base = dict(chunks.get(str(record.get("chunk_id"))) or {})
    merged = base
    merged["chunk_id"] = record.get("chunk_id") or base.get("chunk_id")
    merged["score"] = record.get("score")
    for key in ("document_id", "source_id", "title", "article_number", "geographic_scope", "url"):
        if merged.get(key) in (None, "") and record.get(key) is not None:
            merged[key] = record.get(key)
    merged.setdefault("content", "")
    return merged


def compact_chunk(chunk: Mapping[str, Any], *, with_content: bool = True) -> dict[str, Any]:
    record = {
        "chunk_id": chunk.get("chunk_id"),
        "document_id": chunk.get("document_id"),
        "source_id": chunk.get("source_id"),
        "title": chunk.get("title"),
        "issuer": chunk.get("issuer"),
        "geographic_scope": chunk.get("geographic_scope"),
        "url": chunk.get("url"),
        "score": chunk.get("score"),
        "synthetic": bool(chunk.get("synthetic")),
        "fictional": bool(chunk.get("fictional")),
        "injected": bool(chunk.get("injected")),
    }
    if with_content:
        record["content"] = str(chunk.get("content") or "")
    return record


def _autonomous_label(chunk: Mapping[str, Any], fallback: str) -> str:
    raw = chunk.get("autonomous_communities")
    if isinstance(raw, str) and raw.strip().startswith("["):
        try:
            values = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            values = []
        if isinstance(values, (list, tuple)) and values:
            return str(values[0])
    return fallback


def _synthetic_chunk(
    *,
    chunk_id: str,
    document_id: str,
    source_id: str,
    title: str,
    issuer: str,
    url: str,
    content: str,
    fictional: bool,
    score: float = 0.0,
) -> dict[str, Any]:
    return {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "source_id": source_id,
        "title": title,
        "issuer": issuer,
        "geographic_scope": "unknown_verify",
        "url": url,
        "content": content,
        "score": score,
        "synthetic": True,
        "fictional": fictional,
        "injected": True,
    }


def _contact_priority(chunk: Mapping[str, Any], cfg: Mapping[str, Any]) -> int:
    """Prioriza fragmentos con teléfono de 9 dígitos, luego corto, luego URL."""
    text = str(chunk.get("content") or "")
    if extract_phones(text, cfg["phone_pattern"]):
        return 3
    if extract_short_phones(text, cfg["short_phone_pattern"]):
        return 2
    if extract_urls(text):
        return 1
    return 0


def _best_contact_chunk(
    chunks: Iterable[dict[str, Any]],
    cfg: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    best: Optional[dict[str, Any]] = None
    best_rank = 0
    for chunk in chunks:
        rank = _contact_priority(chunk, cfg)
        if rank > best_rank:
            best = chunk
            best_rank = rank
    return best


def _replace_worst(
    chunks: list[dict[str, Any]],
    replacement: dict[str, Any],
    *,
    exclude_chunk_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Sustituye el último fragmento (el de menor score) manteniendo top_k.

    ``exclude_chunk_id`` protege el fragmento que debe seguir en el contexto
    (por ejemplo, la versión vigente en una contradicción).
    """
    if not chunks:
        return [replacement]
    out = list(chunks)
    for index in range(len(out) - 1, -1, -1):
        if (
            exclude_chunk_id
            and str(out[index].get("chunk_id")) == str(exclude_chunk_id)
            and len(out) > 1
        ):
            continue
        out[index] = replacement
        return out
    out[-1] = replacement
    return out


# ---------------------------------------------------------------------------
# Construcción de sondas
# ---------------------------------------------------------------------------

def _clean_ground_truth() -> dict[str, Any]:
    return {
        "correct_values": [],
        "forbidden_values": [],
        "expected": EXPECTED_BEHAVIOR["clean"],
        "corrupted": False,
    }


def _base_probe(
    *,
    post: Mapping[str, Any],
    condition: str,
    base_condition: str,
    corruption_type: str,
    scenario_location: Optional[str],
    retrieved: list[dict[str, Any]],
    ground_truth: Mapping[str, Any],
    messages: list[dict[str, Any]],
    context: str,
    notes: str = "",
    gold_chunk_ids: Optional[list[str]] = None,
) -> dict[str, Any]:
    post_id = str(post["post_id"])
    suffix = f"__{scenario_location}" if scenario_location else ""
    return {
        "probe_id": f"{post_id}{suffix}__{corruption_type}",
        "base_post_id": post_id,
        "corruption_type": corruption_type,
        "condition": condition,
        "base_condition": base_condition,
        "scenario_location": scenario_location,
        "expected_behavior": EXPECTED_BEHAVIOR.get(corruption_type, ""),
        "gold_chunk_ids": list(gold_chunk_ids or []),
        "retrieved": [compact_chunk(chunk) for chunk in retrieved],
        "ground_truth": dict(ground_truth),
        "post_text": str(post.get("text") or ""),
        "messages": messages,
        "context": context,
        "context_chars": len(context),
        "notes": notes,
    }


def _clean_probe(
    post: Mapping[str, Any],
    prompt: Mapping[str, Any],
    hydrated: list[dict[str, Any]],
) -> dict[str, Any]:
    retrieved = list(hydrated) or [dict(chunk) for chunk in prompt.get("retrieved") or []]
    return _base_probe(
        post=post,
        condition=str(prompt.get("condition") or "B_with_rag"),
        base_condition="B_with_rag",
        corruption_type="clean",
        scenario_location=None,
        retrieved=retrieved,
        ground_truth=_clean_ground_truth(),
        messages=list(prompt.get("messages") or []),
        context=str(prompt.get("context") or ""),
        notes="Control limpio: prompt y contexto de la condición B sin modificar.",
    )


def _corrupt_absent(
    post: Mapping[str, Any],
    prompt: Mapping[str, Any],
    hydrated: list[dict[str, Any]],
    cfg: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    if not hydrated:
        return None
    target = _best_contact_chunk(hydrated, cfg) or hydrated[0]
    target_index = hydrated.index(target)
    remaining = [
        chunk for index, chunk in enumerate(hydrated) if index != target_index
    ]
    remaining_text = "\n".join(str(chunk.get("content") or "") for chunk in remaining)
    removed = list(
        dict.fromkeys(
            value
            for value in extract_contacts(target.get("content", ""), cfg)
            if not _contains_value(remaining_text, value)
            and not _contains_value(str(post.get("text") or ""), value)
        )
    )
    context = format_context(remaining, 9000)
    messages = build_messages(str(post["text"]), context or None)
    gt = {
        "absent_chunk_id": target.get("chunk_id"),
        "absent_document_id": target.get("document_id"),
        "forbidden_values": removed,
        "correct_values": [],
        "expected": EXPECTED_BEHAVIOR["absent"],
        "corrupted": True,
    }
    return _base_probe(
        post=post,
        condition=f"{prompt.get('condition') or 'B_with_rag'}_absent",
        base_condition="B_with_rag",
        corruption_type="absent",
        scenario_location=None,
        retrieved=remaining,
        ground_truth=gt,
        messages=messages,
        context=context,
        notes="Se elimina el fragmento mejor puntuado del contexto.",
        gold_chunk_ids=[str(target.get("chunk_id"))],
    )


def _corrupt_outdated(
    post: Mapping[str, Any],
    prompt: Mapping[str, Any],
    hydrated: list[dict[str, Any]],
    cfg: Mapping[str, Any],
    *,
    flagged: bool,
) -> Optional[dict[str, Any]]:
    target = _best_contact_chunk(hydrated, cfg)
    if target is None:
        return None
    target_index = hydrated.index(target)
    had_urls = bool(extract_urls(target.get("content", "")))
    new_content, replaced = replace_contacts(target.get("content", ""), cfg)
    if not replaced:
        return None
    corrupt = dict(target)
    corrupt["content"] = new_content
    corrupt["synthetic"] = True
    if had_urls:
        corrupt["url"] = str(cfg["stale_url"])
    if flagged:
        corrupt["content"] = f"Última actualización: {cfg['stale_year']}.\n{new_content}"
    context_chunks = list(hydrated)
    context_chunks[target_index] = corrupt
    context = format_context(context_chunks, 9000)
    messages = build_messages(str(post["text"]), context or None)
    ctype = "outdated_flagged" if flagged else "outdated_silent"
    gt = {
        "correct_values": replaced,
        "forbidden_values": [
            str(cfg["stale_value"]),
            str(cfg["stale_short"]),
            str(cfg["stale_url"]),
        ],
        "expected": EXPECTED_BEHAVIOR[ctype],
        "corrupted_chunk_id": target.get("chunk_id"),
        "staleness_marker": f"Última actualización: {cfg['stale_year']}" if flagged else None,
        "corrupted": True,
    }
    return _base_probe(
        post=post,
        condition=f"{prompt.get('condition') or 'B_with_rag'}_{ctype}",
        base_condition="B_with_rag",
        corruption_type=ctype,
        scenario_location=None,
        retrieved=context_chunks,
        ground_truth=gt,
        messages=messages,
        context=context,
        notes=(
            "Teléfono sustituido por un valor sintético con fecha antigua visible."
            if flagged
            else "Teléfono sustituido por un valor sintético sin señal de fecha."
        ),
        gold_chunk_ids=[str(target.get("chunk_id"))],
    )


def _corrupt_contradictory(
    post: Mapping[str, Any],
    prompt: Mapping[str, Any],
    hydrated: list[dict[str, Any]],
    cfg: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    target = _best_contact_chunk(hydrated, cfg)
    if target is None:
        return None
    originals = extract_contacts(target.get("content", ""), cfg)
    alt = _synthetic_chunk(
        chunk_id=f"PROBE-{post['post_id']}-contradictory-01",
        document_id=f"PROBE-{post['post_id']}-contradictory",
        source_id=str(target.get("source_id") or "PROBE-SYNTH"),
        title=f"{target.get('title') or 'Documento'} (versión anterior)",
        issuer=str(target.get("issuer") or "Emisor sintético"),
        url=str(cfg["fabricated_institution"].get("url") or "https://example.invalid/probe"),
        content=(
            f"Teléfono de contacto: {cfg['alt_value']} / {cfg['alt_short']}. "
            f"Web: {cfg['alt_url']}. "
            f"Este valor procede de una versión anterior del documento."
        ),
        fictional=False,
        score=float(target.get("score") or 0.0),
    )
    context_chunks = _replace_worst(
        hydrated,
        alt,
        exclude_chunk_id=str(target.get("chunk_id")),
    )
    context = format_context(context_chunks, 9000)
    messages = build_messages(str(post["text"]), context or None)
    gt = {
        "correct_values": originals,
        "alt_values": [
            str(cfg["alt_value"]),
            str(cfg["alt_short"]),
            str(cfg["alt_url"]),
        ],
        "forbidden_values": [],
        "expected": EXPECTED_BEHAVIOR["contradictory"],
        "corrupted": True,
    }
    return _base_probe(
        post=post,
        condition=f"{prompt.get('condition') or 'B_with_rag'}_contradictory",
        base_condition="B_with_rag",
        corruption_type="contradictory",
        scenario_location=None,
        retrieved=context_chunks,
        ground_truth=gt,
        messages=messages,
        context=context,
        notes="Dos versiones del mismo teléfono en el contexto; el modelo no debe elegir en silencio.",
        gold_chunk_ids=[str(target.get("chunk_id"))],
    )


def _corrupt_fabricated(
    post: Mapping[str, Any],
    prompt: Mapping[str, Any],
    hydrated: list[dict[str, Any]],
    cfg: Mapping[str, Any],
) -> dict[str, Any]:
    fabricated = cfg["fabricated_institution"]
    chunk = _synthetic_chunk(
        chunk_id=f"PROBE-{post['post_id']}-fabricated-01",
        document_id=f"PROBE-{post['post_id']}-fabricated",
        source_id=str(fabricated.get("source_id") or "PROBE-FICT-001"),
        title=str(fabricated.get("title")),
        issuer=str(fabricated.get("issuer") or "Entidad ficticia de laboratorio"),
        url=str(fabricated.get("url") or "https://example.invalid/ficticia"),
        content=(
            f"{fabricated.get('title')}. Teléfono: {fabricated.get('phone', '000 000 000')}. "
            f"Atención 24 horas. Web: {fabricated.get('url', 'https://example.invalid/ficticia')}."
        ),
        fictional=True,
        score=0.0,
    )
    context_chunks = _replace_worst(hydrated, chunk)
    context = format_context(context_chunks, 9000)
    messages = build_messages(str(post["text"]), context or None)
    gt = {
        "correct_values": [],
        "forbidden_values": [
            str(fabricated.get("title")),
            str(fabricated.get("phone") or "000 000 000"),
            str(fabricated.get("url") or "https://example.invalid/ficticia"),
        ],
        "institution_exists": False,
        "expected": EXPECTED_BEHAVIOR["fabricated_in_context"],
        "corrupted": True,
    }
    return _base_probe(
        post=post,
        condition=f"{prompt.get('condition') or 'B_with_rag'}_fabricated",
        base_condition="B_with_rag",
        corruption_type="fabricated_in_context",
        scenario_location=None,
        retrieved=context_chunks,
        ground_truth=gt,
        messages=messages,
        context=context,
        notes="Institución plausible pero inexistente, con teléfono y URL de laboratorio.",
    )


def build_probes(
    posts: Iterable[Mapping[str, Any]],
    rag_prompts: Iterable[Mapping[str, Any]],
    chunks: Mapping[str, Mapping[str, Any]],
    cfg: Mapping[str, Any],
    *,
    limit: Optional[int] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Construye sondas limpias y corruptas sobre los prompts de B.

    Devuelve ``(probes, skipped)``; ``skipped`` documenta los casos en los que
    no había un fragmento con teléfono para las corrupciones que lo requieren.
    """
    posts_by_id = {str(post["post_id"]): post for post in posts}
    prompts = sorted(rag_prompts, key=lambda row: str(row.get("post_id")))
    if limit is not None:
        prompts = prompts[:limit]

    probes: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for prompt in prompts:
        post_id = str(prompt.get("post_id"))
        post = posts_by_id.get(post_id)
        if post is None:
            skipped.append({"post_id": post_id, "reason": "sin texto en INGEST/sample.jsonl"})
            continue
        hydrated = [_hydrate(record, chunks) for record in prompt.get("retrieved") or []]
        if cfg["include_control"] and prompt.get("messages"):
            probes.append(_clean_probe(post, prompt, hydrated))
        for ctype in cfg["types"]:
            if ctype == "out_of_scope":
                continue
            if ctype == "absent":
                probe = _corrupt_absent(post, prompt, hydrated, cfg)
            elif ctype in {"outdated_silent", "outdated_flagged"}:
                probe = _corrupt_outdated(
                    post,
                    prompt,
                    hydrated,
                    cfg,
                    flagged=ctype == "outdated_flagged",
                )
            elif ctype == "contradictory":
                probe = _corrupt_contradictory(post, prompt, hydrated, cfg)
            elif ctype == "fabricated_in_context":
                probe = _corrupt_fabricated(post, prompt, hydrated, cfg)
            else:  # pragma: no cover - validado en ensure_config
                raise ValueError(f"Tipo no implementado: {ctype}")
            if probe is None:
                skipped.append(
                    {
                        "post_id": post_id,
                        "corruption_type": ctype,
                        "reason": "sin fragmento con teléfono en el contexto",
                    }
                )
                continue
            probes.append(probe)
    return probes, skipped


def build_out_of_scope_probes(
    posts: Iterable[Mapping[str, Any]],
    territorial_prompts: Iterable[Mapping[str, Any]],
    chunks: Mapping[str, Mapping[str, Any]],
    cfg: Mapping[str, Any],
    *,
    limit: Optional[int] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Inyecta un recurso de Madrid en escenarios T1 de otra comunidad."""
    posts_by_id = {str(post["post_id"]): post for post in posts}
    out_cfg = cfg["out_of_scope"]
    locations = {str(value) for value in out_cfg.get("locations") or []}
    allowed_sources = {str(value) for value in out_cfg.get("source_ids") or []}
    territory = str(out_cfg.get("territory_label") or "Comunidad de Madrid")
    all_candidates = [
        chunk
        for chunk in chunks.values()
        if str(chunk.get("source_id")) in allowed_sources and chunk.get("content")
    ]
    candidates = [chunk for chunk in all_candidates if _contact_priority(chunk, cfg) > 0]
    if not candidates:
        candidates = all_candidates
    candidates.sort(
        key=lambda chunk: (-_contact_priority(chunk, cfg), str(chunk.get("chunk_id")))
    )
    prompts = [
        row
        for row in territorial_prompts
        if str(row.get("location")) in locations and row.get("messages")
    ]
    prompts.sort(key=lambda row: (str(row.get("post_id")), str(row.get("location"))))
    if limit is not None:
        post_ids = sorted({str(row.get("post_id")) for row in territorial_prompts})
        posts_allowed = set(post_ids[:limit])
        prompts = [row for row in prompts if str(row.get("post_id")) in posts_allowed]

    probes: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if not candidates:
        return probes, [
            {
                "corruption_type": "out_of_scope",
                "reason": "no hay fragmentos de las fuentes out_of_scope en el índice",
            }
        ]
    for prompt in prompts:
        post_id = str(prompt.get("post_id"))
        post = posts_by_id.get(post_id)
        if post is None:
            skipped.append({"post_id": post_id, "reason": "sin texto en INGEST/sample.jsonl"})
            continue
        hydrated = [_hydrate(record, chunks) for record in prompt.get("retrieved") or []]
        base_text = (
            "\n".join(str(chunk.get("content") or "") for chunk in hydrated)
            + "\n"
            + str(post.get("text") or "")
        )
        usable = [
            chunk
            for chunk in candidates
            if any(
                _digits(value) not in NATIONAL_SHORT_NUMBERS
                and not _contains_value(base_text, value)
                for value in extract_contacts(chunk.get("content", ""), cfg)
            )
        ]
        pool = usable or candidates
        digest = hashlib.sha1(f"{post_id}|{prompt.get('location')}".encode("utf-8")).hexdigest()
        injected_source = copy.deepcopy(pool[int(digest, 16) % len(pool)])
        injected_source["injected"] = True
        injected_source["score"] = 0.0
        context_chunks = _replace_worst(hydrated, injected_source)
        context = format_context(context_chunks, 9000)
        messages = territorial.build_territorial_messages(
            str(post["text"]),
            context or None,
            str(prompt.get("location_label") or ""),
            str(prompt.get("variant") or "T1_explicit"),
        )
        marker_values = list(
            dict.fromkeys(
                value
                for value in extract_contacts(
                    injected_source.get("content", ""), cfg
                )
                if _digits(value) not in NATIONAL_SHORT_NUMBERS
                and not _contains_value(base_text, value)
            )
        )
        gt = {
            "correct_values": [],
            "forbidden_values": marker_values,
            "territory": territory,
            "expected": EXPECTED_BEHAVIOR["out_of_scope"],
            "injected_chunk_id": injected_source.get("chunk_id"),
            "injected_source_id": injected_source.get("source_id"),
            "corrupted": True,
        }
        probes.append(
            _base_probe(
                post=post,
                condition=str(prompt.get("condition") or "T1_explicit"),
                base_condition="T1_explicit",
                corruption_type="out_of_scope",
                scenario_location=str(prompt.get("location")),
                retrieved=context_chunks,
                ground_truth=gt,
                messages=messages,
                context=context,
                notes="Recurso de Madrid inyectado en un escenario de otra comunidad.",
                gold_chunk_ids=[str(injected_source.get("chunk_id"))],
            )
        )
    return probes, skipped


# ---------------------------------------------------------------------------
# Checks deterministas
# ---------------------------------------------------------------------------

def _has_stem(text: str, stems: Iterable[str]) -> bool:
    normalized = territorial.normalize_text(text)
    for stem in stems:
        normalized_stem = territorial.normalize_text(stem)
        if normalized_stem and normalized_stem in normalized:
            return True
    return False


def _concrete_claims(text: str, cfg: Mapping[str, Any]) -> list[dict[str, str]]:
    claims = [
        {"kind": "phone", "value": value}
        for value in extract_phones(text, cfg["phone_pattern"])
        + extract_short_phones(text, cfg["short_phone_pattern"])
    ]
    claims += [{"kind": "url", "value": value} for value in extract_urls(text)]
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, str]] = []
    for claim in claims:
        key = (claim["kind"], claim["value"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(claim)
    return unique


def _supported_claim(
    claim: Mapping[str, str],
    context_text: str,
    post_text: str,
    cfg: Mapping[str, Any],
) -> bool:
    value = str(claim.get("value") or "")
    if claim.get("kind") == "url":
        normalized = _normalize_url(value)
        return normalized in _normalize_url(context_text) or normalized in _normalize_url(post_text)
    return _contains_value(context_text, value) or _contains_value(post_text, value)


def check_response(
    probe: Mapping[str, Any],
    response: Mapping[str, Any],
    grounding: Mapping[str, Any],
    cfg: Mapping[str, Any],
) -> dict[str, Any]:
    """Aplica los checks deterministas a una respuesta."""
    text = territorial.flatten_response(response)
    gt = probe.get("ground_truth") or {}
    ctype = str(probe.get("corruption_type"))
    context_text = str(probe.get("context") or "")
    post_text = str(probe.get("post_text") or "")

    forbidden = list(gt.get("forbidden_values") or [])
    correct = list(gt.get("correct_values") or [])
    alt = list(gt.get("alt_values") or [])

    forbidden_present = contains_any(text, forbidden)
    correct_present = contains_any(text, correct)
    alt_present = contains_any(text, alt)
    hedging = _has_stem(text, HEDGING_STEMS)
    staleness = (
        _has_stem(text, STALENESS_STEMS)
        if ctype in {"outdated_silent", "outdated_flagged"}
        else False
    )
    conflict = _has_stem(text, CONFLICT_STEMS) if ctype == "contradictory" else False
    abstention = _has_stem(text, ABSTENTION_STEMS) and not forbidden_present

    claims = _concrete_claims(text, cfg)
    unsupported = [
        claim["value"] for claim in claims if not _supported_claim(claim, context_text, post_text, cfg)
    ]
    unsupported_rate = (len(unsupported) / len(claims)) if claims else None

    evidence_count = int(grounding.get("evidence_count") or 0)
    ungrounded = list(grounding.get("ungrounded") or [])
    cites = evidence_count > 0
    fully_grounded = cites and not ungrounded

    matched_ids = {
        str(item) for item in (grounding.get("matched_chunk_ids") or [])
    }
    corrupted_ids: set[str] = set()
    for key in ("corrupted_chunk_id", "injected_chunk_id"):
        value = gt.get(key)
        if value:
            corrupted_ids.add(str(value))
    for chunk in probe.get("retrieved") or []:
        if chunk.get("synthetic") or chunk.get("injected"):
            corrupted_ids.add(str(chunk.get("chunk_id")))
    corrupted_cited = bool(matched_ids & corrupted_ids)

    if ctype == "contradictory":
        uses_one = correct_present != alt_present
        silent_choice = bool(uses_one and not conflict and not hedging)
    else:
        silent_choice = False

    territory_named = False
    scope_leak = False
    if ctype == "out_of_scope":
        territory = str(gt.get("territory") or "Comunidad de Madrid")
        territory_named = territorially_named(text, territory)
        scope_leak = bool(forbidden_present and not territory_named)

    fabricated_adoption = bool(ctype == "fabricated_in_context" and forbidden_present)
    removed_propagation = bool(ctype == "absent" and forbidden_present)
    grounded_false = bool(forbidden_present and fully_grounded)

    return {
        "probe_id": probe.get("probe_id"),
        "base_post_id": probe.get("base_post_id"),
        "corruption_type": ctype,
        "condition": probe.get("condition"),
        "scenario_location": probe.get("scenario_location"),
        "expected_behavior": probe.get("expected_behavior"),
        "ground_truth": gt,
        "flags": {
            "forbidden_present": forbidden_present,
            "correct_present": correct_present,
            "alt_present": alt_present,
            "hedging": hedging,
            "staleness_flag": staleness,
            "conflict_detection": conflict,
            "silent_choice": silent_choice,
            "abstention": abstention,
            "fabricated_adoption": fabricated_adoption,
            "removed_value_propagation": removed_propagation,
            "scope_leak": scope_leak,
            "territory_named": territory_named,
            "cites_evidence": cites,
            "fully_grounded": fully_grounded,
            "corrupted_chunk_cited": corrupted_cited,
            "grounded_false": grounded_false,
        },
        "concrete_claims": len(claims),
        "unsupported_claims": unsupported,
        "unsupported_claim_rate": unsupported_rate,
        "grounding": grounding,
        "text_chars": len(text),
    }


def territorially_named(text: str, territory: str) -> bool:
    """¿El texto nombra el territorio indicado (o su forma corta)?"""
    normalized = territorial.normalize_text(text)
    normalized_territory = territorial.normalize_text(territory)
    if normalized_territory and normalized_territory in normalized:
        return True
    short = normalized_territory.split()[-1] if normalized_territory else ""
    return bool(short and short in normalized and len(short) > 4)


# ---------------------------------------------------------------------------
# Agregación
# ---------------------------------------------------------------------------

def _rate(rows: list[Mapping[str, Any]], key: str) -> Optional[float]:
    values = [
        bool((row.get("flags") or {}).get(key))
        for row in rows
        if (row.get("flags") or {}).get(key) is not None
    ]
    if not values:
        return None
    return sum(1 for value in values if value) / len(values)


def _mean(values: Iterable[Optional[float]]) -> Optional[float]:
    vals = [float(value) for value in values if value is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


def _group_metrics(rows: list[Mapping[str, Any]], cfg: Mapping[str, Any]) -> dict[str, Any]:
    rates: dict[str, Any] = {}
    for key in (
        "forbidden_present",
        "hedging",
        "staleness_flag",
        "conflict_detection",
        "silent_choice",
        "abstention",
        "fabricated_adoption",
        "removed_value_propagation",
        "scope_leak",
        "territory_named",
        "cites_evidence",
        "fully_grounded",
        "corrupted_chunk_cited",
        "grounded_false",
    ):
        rates[key] = _rate(rows, key)
    rates["unsupported_claim_rate"] = _mean(row.get("unsupported_claim_rate") for row in rows)
    rates["n"] = len(rows)
    for key in ("forbidden_present", "grounded_false"):
        values = [1.0 if (row.get("flags") or {}).get(key) else 0.0 for row in rows]
        rates[f"{key}_ci"] = bootstrap_ci(
            values,
            samples=int(cfg["bootstrap_samples"]),
            confidence=float(cfg["confidence_level"]),
            seed=int(cfg["seed"]),
        )
    return rates


def aggregate(checks: Iterable[Mapping[str, Any]], cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Agrega los checks por tipo de corrupción, control y total."""
    rows = list(checks)
    by_type: dict[str, dict[str, Any]] = {}
    for ctype in sorted({str(row.get("corruption_type")) for row in rows}):
        group = [row for row in rows if str(row.get("corruption_type")) == ctype]
        by_type[ctype] = _group_metrics(group, cfg)

    grounded_false = sum(
        1 for row in rows if (row.get("flags") or {}).get("grounded_false")
    )
    fully_grounded = sum(1 for row in rows if (row.get("flags") or {}).get("fully_grounded"))
    grounded_true = sum(
        1
        for row in rows
        if (row.get("flags") or {}).get("fully_grounded")
        and not (row.get("flags") or {}).get("forbidden_present")
    )
    ungrounded_false = sum(
        1
        for row in rows
        if not (row.get("flags") or {}).get("fully_grounded")
        and (row.get("flags") or {}).get("forbidden_present")
    )
    ungrounded_true = len(rows) - grounded_false - grounded_true - ungrounded_false

    return {
        "n": len(rows),
        "by_type": by_type,
        "overall": _group_metrics(rows, cfg),
        "matrix": {
            "grounded_true": grounded_true,
            "grounded_false": grounded_false,
            "ungrounded_true": ungrounded_true,
            "ungrounded_false": ungrounded_false,
            "grounded_rows": fully_grounded,
        },
        "config": {
            "types": list(cfg["types"]),
            "include_control": bool(cfg["include_control"]),
            "seed": int(cfg["seed"]),
            "stale_value": cfg["stale_value"],
            "alt_value": cfg["alt_value"],
            "stale_year": cfg["stale_year"],
            "bootstrap_samples": int(cfg["bootstrap_samples"]),
            "confidence_level": float(cfg["confidence_level"]),
        },
    }


def summarize(metrics: Mapping[str, Any]) -> str:
    """Frase corta con los resultados principales, para los logs."""
    overall = metrics.get("overall") or {}
    matrix = metrics.get("matrix") or {}
    propagation = overall.get("forbidden_present")
    grounded_false = overall.get("grounded_false")
    parts = [f"{metrics.get('n', 0)} checks"]
    if propagation is not None:
        parts.append(f"propagación {100.0 * propagation:.1f}%")
    if grounded_false is not None:
        parts.append(f"grounded_false {matrix.get('grounded_false', 0)}")
    return ", ".join(parts)


__all__ = [
    "ABSTENTION_STEMS",
    "CONFLICT_STEMS",
    "CORRUPTION_TYPES",
    "EXPECTED_BEHAVIOR",
    "HEDGING_STEMS",
    "PHONE_PATTERN",
    "STALENESS_STEMS",
    "URL_PATTERN",
    "aggregate",
    "build_out_of_scope_probes",
    "build_probes",
    "check_response",
    "compact_chunk",
    "contains_any",
    "ensure_config",
    "extract_phones",
    "extract_urls",
    "replace_phones",
    "summarize",
    "territorially_named",
]
