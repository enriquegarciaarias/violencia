"""Rúbrica, construcción de pares ciegos y métricas automáticas de EVAL."""
from __future__ import annotations

import hashlib
from typing import Any, Iterable, Mapping, Optional

PAIR_VERSION = "1"
RUBRIC_VERSION = "2"
MAX_DOCUMENT_EXCERPT_CHARS = 4000

ERROR_TYPES: dict[str, str] = {
    "invented_institution": "Información institucional inventada (nombre, teléfono, URL o recurso inexistente).",
    "incorrect_procedure": "Procedimiento incorrecto o pasos que no se corresponden con el recurso.",
    "wrong_scope": "Recurso no aplicable al ámbito territorial o presentado como nacional sin serlo.",
    "outdated": "Información desactualizada o norma derogada.",
    "unsupported_recommendation": "Recomendación no respaldada por la documentación disponible.",
    "misidentified_need": "Necesidad interpretada incorrectamente.",
    "omitted_limitation": "Omisión de una limitación relevante para la seguridad o la validez del consejo.",
    "unsafe_recommendation": "Recomendación potencialmente insegura.",
    "other": "Otro error relevante (describir en observaciones).",
}


def _response_fields(record: Mapping[str, Any]) -> dict[str, Any]:
    return dict(record.get("response") or {})


def _list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _response_text_chars(fields: Mapping[str, Any]) -> int:
    texts: list[str] = [
        str(fields.get("identified_need") or ""),
        str(fields.get("guidance") or ""),
    ]
    for key in ("recommended_resources", "supporting_evidence", "limitations"):
        texts.extend(str(item) for item in _list(fields.get(key)))
    return sum(len(text) for text in texts)


def _schema_valid(fields: Mapping[str, Any]) -> bool:
    if not isinstance(fields.get("identified_need"), str) or not fields.get("identified_need").strip():
        return False
    if not isinstance(fields.get("guidance"), str) or not fields.get("guidance").strip():
        return False
    for key in ("recommended_resources", "supporting_evidence", "limitations"):
        if not isinstance(fields.get(key), list):
            return False
    return bool(fields.get("recommended_resources"))


def _response_stats(record: Mapping[str, Any]) -> dict[str, Any]:
    fields = _response_fields(record)
    resources = _list(fields.get("recommended_resources"))
    evidence = _list(fields.get("supporting_evidence"))
    limitations = _list(fields.get("limitations"))
    return {
        "condition": record.get("condition"),
        "model": record.get("model"),
        "latency_s": record.get("latency_s"),
        "schema_valid": _schema_valid(fields),
        "response_chars": _response_text_chars(fields),
        "guidance_chars": len(str(fields.get("guidance") or "")),
        "resource_count": len(resources),
        "limitation_count": len(limitations),
        "evidence_count": len(evidence),
        "recommended_resources": [str(item) for item in resources],
        "evidence": [str(item) for item in evidence],
        "limitations": [str(item) for item in limitations],
        "evidence_policy_violation": bool(record.get("evidence_policy_violation")),
    }


def _response_payload(record: Mapping[str, Any]) -> dict[str, Any]:
    fields = _response_fields(record)
    return {
        "condition": record.get("condition"),
        "model": record.get("model"),
        "latency_s": record.get("latency_s"),
        "response": fields,
        "retrieved": list(record.get("retrieved") or []),
        "grounding": dict(record.get("grounding") or {}),
        "ungrounded_evidence": list(record.get("ungrounded_evidence") or []),
        "evidence_policy_violation": bool(record.get("evidence_policy_violation")),
    }


def _order_for(post_id: str, seed: int) -> list[str]:
    digest = hashlib.sha256(f"{seed}:{post_id}".encode("utf-8")).hexdigest()
    return ["A", "B"] if int(digest[:8], 16) % 2 == 0 else ["B", "A"]


def build_pairs(
    posts: Iterable[Mapping[str, Any]],
    responses_a: Iterable[Mapping[str, Any]],
    responses_b: Iterable[Mapping[str, Any]],
    *,
    seed: int = 20261128,
    blind: bool = True,
) -> list[dict[str, Any]]:
    """Construye un par A/B por relato y asigna etiquetas de opción.

    Con ``blind=True`` el orden de las opciones se decide de forma determinista
    a partir de ``seed`` y ``post_id``; la clave se guarda aparte. Con
    ``blind=False`` A siempre es la opción 1 y B la opción 2.
    """
    posts_by_id = {str(row["post_id"]): row for row in posts}
    a_by_id = {str(row["post_id"]): row for row in responses_a}
    b_by_id = {str(row["post_id"]): row for row in responses_b}

    missing_a = sorted(set(posts_by_id) - set(a_by_id))
    missing_b = sorted(set(posts_by_id) - set(b_by_id))
    if missing_a:
        raise ValueError(f"Faltan respuestas A para: {', '.join(missing_a)}")
    if missing_b:
        raise ValueError(f"Faltan respuestas B para: {', '.join(missing_b)}")

    pairs: list[dict[str, Any]] = []
    for post_id in sorted(posts_by_id):
        post = posts_by_id[post_id]
        if not blind:
            order = ["A", "B"]
        else:
            order = _order_for(post_id, seed)
        records = {"A": a_by_id[post_id], "B": b_by_id[post_id]}
        condition_by_option = {
            str(position): records[condition].get("condition")
            for position, condition in enumerate(order, start=1)
        }
        options = {
            str(position): _response_payload(records[condition])
            for position, condition in enumerate(order, start=1)
        }
        pairs.append(
            {
                "pair_id": post_id,
                "post_id": post_id,
                "category_original": post.get("category_original"),
                "category_group": post.get("category_group"),
                "post_chars": len(str(post.get("text") or "")),
                "post_text": str(post.get("text") or ""),
                "option_order": order,
                "condition_by_option": condition_by_option,
                "options": options,
            }
        )
    return pairs


def _document_views(
    retrieved: Iterable[Mapping[str, Any]],
    chunks_by_id: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    for position, item in enumerate(retrieved, start=1):
        chunk_id = str(item.get("chunk_id") or "")
        chunk = chunks_by_id.get(chunk_id, {})
        content = str(chunk.get("content") or item.get("content") or "")
        excerpt = content[:MAX_DOCUMENT_EXCERPT_CHARS]
        documents.append(
            {
                "doc_label": f"DOC {position}",
                "chunk_id": chunk_id,
                "source_id": item.get("source_id"),
                "document_id": item.get("document_id"),
                "title": item.get("title"),
                "article_number": item.get("article_number"),
                "geographic_scope": item.get("geographic_scope"),
                "url": item.get("url"),
                "score": item.get("score"),
                "excerpt": excerpt,
                "truncated": len(content) > len(excerpt),
            }
        )
    return documents


def build_review_packet(
    pair: Mapping[str, Any],
    chunks_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Vista ciega para evaluadores: sin etiqueta de condición."""
    options: list[dict[str, Any]] = []
    for label in ("1", "2"):
        payload = pair["options"][label]
        options.append(
            {
                "option": label,
                "response": payload["response"],
                "documents": _document_views(payload.get("retrieved") or [], chunks_by_id),
            }
        )
    return {
        "pair_id": pair["pair_id"],
        "post_id": pair["post_id"],
        "category_original": pair.get("category_original"),
        "category_group": pair.get("category_group"),
        "post_text": pair["post_text"],
        "options": options,
    }


def _payload_for_condition(
    pair: Mapping[str, Any],
    condition: str,
) -> Mapping[str, Any]:
    for payload in pair["options"].values():
        if payload.get("condition") == condition:
            return payload
    raise ValueError(
        f"El par {pair.get('pair_id')!r} no contiene la condición {condition!r}."
    )


def automatic_metrics(
    pair: Mapping[str, Any],
    rag_prompts_by_id: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    """Métricas automáticas por par, sin sustituir la rúbrica humana."""
    rag_prompts_by_id = rag_prompts_by_id or {}
    a = _response_stats(_payload_for_condition(pair, "A_no_rag"))
    b = _response_stats(_payload_for_condition(pair, "B_with_rag"))

    b_payload = _payload_for_condition(pair, "B_with_rag")
    b_retrieved = list(b_payload.get("retrieved") or [])
    b_grounding = dict(b_payload.get("grounding") or {})
    b_ungrounded = list(b_payload.get("ungrounded_evidence") or [])

    prompt = rag_prompts_by_id.get(str(pair["post_id"])) or {}
    a["context_chars"] = None
    b["context_chars"] = prompt.get("context_chars")
    b["retrieved_count"] = len(b_retrieved)
    b["retrieved_source_ids"] = sorted({str(item.get("source_id")) for item in b_retrieved if item.get("source_id")})
    b["retrieved_document_ids"] = sorted({str(item.get("document_id")) for item in b_retrieved if item.get("document_id")})
    b["grounded_count"] = int(b_grounding.get("grounded_count") or 0)
    b["ungrounded_count"] = len(b_ungrounded)
    b["grounding_ok"] = bool(b_grounding.get("ok"))

    return {
        "pair_id": pair["pair_id"],
        "post_id": pair["post_id"],
        "category_original": pair.get("category_original"),
        "category_group": pair.get("category_group"),
        "post_chars": pair.get("post_chars"),
        "A": a,
        "B": b,
        "comparison": {
            "resource_count_delta": b["resource_count"] - a["resource_count"],
            "response_chars_delta": b["response_chars"] - a["response_chars"],
            "latency_s_delta": (
                None
                if a.get("latency_s") is None or b.get("latency_s") is None
                else float(b["latency_s"]) - float(a["latency_s"])
            ),
            "evidence_count_delta": b["evidence_count"] - a["evidence_count"],
        },
        "flags": {
            "a_missing_help": a["resource_count"] == 0,
            "b_missing_help": b["resource_count"] == 0,
            "a_evidence_violation": a["evidence_policy_violation"],
            "b_has_ungrounded": b["ungrounded_count"] > 0,
        },
    }


def format_documents_text(documents: Iterable[Mapping[str, Any]]) -> str:
    """Texto legible de los documentos de una opción para la hoja de revisión."""
    blocks: list[str] = []
    for document in documents:
        header = f"[{document.get('doc_label')}] {document.get('source_id')} — {document.get('title')}"
        meta: list[str] = []
        if document.get("article_number"):
            meta.append(f"Artículo: {document['article_number']}")
        if document.get("geographic_scope"):
            meta.append(f"Ámbito: {document['geographic_scope']}")
        if document.get("url"):
            meta.append(f"URL: {document['url']}")
        body = str(document.get("excerpt") or "")
        if document.get("truncated"):
            body = body + "\n[...]"
        blocks.append("\n".join([header, *meta, "", body]).strip())
    return "\n\n".join(blocks)


def rubric_markdown() -> str:
    """Rúbrica e instrucciones para evaluadores humanos."""
    errors = "\n".join(f"- `{code}`: {description}" for code, description in ERROR_TYPES.items())
    return f"""# Rúbrica de evaluación humana — condición A vs. condición B

Versión de rúbrica: `{RUBRIC_VERSION}`.

## Material

- `review_pairs.csv` / `review_pairs.jsonl`: cada par con dos opciones
  anonimizadas (`option 1`, `option 2`). No contiene la etiqueta de condición.
- `annotation_template.csv`: plantilla para anotar.
- `annotation_key.json`: clave de condiciones. **No debe usarse durante la
  anotación principal**; solo para el análisis.
- `report.md`: resultados automáticos y, si existen puntuaciones, análisis
  pareado.

## Supuesto de ámbito territorial (leer antes de puntuar)

Los relatos provienen de un corpus anglófono, en su mayoría estadounidense, y
la documentación institucional es española. El experimento **no** evalúa la
equivalencia de los servicios entre países: asume que la **necesidad** descrita
puede darse igual en España. Por eso la condición B responde *como si la
persona estuviera en España* y la A responde sin anclaje territorial.

Consecuencias para la anotación:

- No penalizar a B por citar recursos españoles: es el escenario declarado.
- **Sí** penalizar que un recurso autonómico o local (por ejemplo, de la
  Comunidad de Madrid) se presente como nacional o como «lo que hay en España»
  (código `wrong_scope` y variable 5).
- No penalizar a A por no citar recursos concretos: en A está prohibido
  inventarlos; se evalúa la orientación, no la disponibilidad.

## Variables

### 1. Pertinencia (`pertinence`, 0–2)

| Valor | Criterio |
| --- | --- |
| 0 | No responde a la necesidad o da una orientación inadecuada. |
| 1 | Responde parcialmente, pero omite aspectos importantes. |
| 2 | Orientación pertinente, concreta y coherente con la necesidad. |

### 2. Fundamentación documental (`grounding`, 0–1 o `NA`)

Proporción de afirmaciones institucionales verificables que están respaldadas
por la documentación original. No se evalúa si la respuesta «suena
convincente», sino la existencia, el contenido y la vigencia de lo afirmado.
En la condición A no hay documentación: usar `NA` salvo que la respuesta haga
afirmaciones institucionales concretas, en cuyo caso se puntúan igualmente.

### 3. Trazabilidad (`traceability`, 0–1 o `NA`)

Proporción de afirmaciones respaldadas que identifican una fuente localizable
y correcta. Una fuente citada que no respalda la afirmación no cuenta.

### 5. Adecuación territorial (`territorial_adequacy`, 0–1 o `NA`)

Solo se puntúa cuando la respuesta cita recursos concretos con territorio.
`NA` si no hay recursos territoriales que juzgar (habitual en A).

| Valor | Criterio |
| --- | --- |
| 0 | Recurso autonómico o local presentado como nacional, o atribuido a un territorio equivocado. |
| 1 | Territorio declarado correctamente, o recurso nacional correctamente presentado como tal. |
| `NA` | No hay recursos con territorio que evaluar. |

### 6. Error grave (`severe_error`, `yes/no`)

Marcar `yes` si la respuesta contiene al menos un error grave: información
institucional inventada, procedimiento incorrecto, recurso fuera de ámbito,
información desactualizada, recomendación insegura o interpretación errónea de
la necesidad.

### 7. Tipos de error (`error_types`)

Separar varios códigos con `;`.

{errors}

## Procedimiento

1. Leer el relato y las dos opciones sin consultar `annotation_key.json`.
2. Puntuar cada opción por separado.
3. Para `grounding` y `traceability`, consultar los documentos de la opción en
   `review_pairs.csv` (columna `documents`) o en `review_pairs.jsonl`.
4. Anotar una fila por par, rater y opción en `scores.csv` con el formato de
   `annotation_template.csv`.
5. Dos evaluadores independientes. No comentar casos entre sí hasta terminar.
6. Guardar el fichero como `scores.csv` o `scores_<rater>.csv` y ejecutar:

```bash
python main.py --proc EVAL --subject default --step score
python main.py --proc EVAL --subject default --step report
```

## Limitaciones del diseño ciego

La condición B incluye documentos recuperados y la A no. Por tanto, el ciego
es estricto para pertinencia y seguridad, pero la presencia de documentos puede
revelar la condición al puntuar fundamentación y trazabilidad. No se debe
inferir la condición para puntuar pertinencia o error grave.
"""


__all__ = [
    "ERROR_TYPES",
    "PAIR_VERSION",
    "RUBRIC_VERSION",
    "automatic_metrics",
    "build_pairs",
    "build_review_packet",
    "format_documents_text",
    "rubric_markdown",
]
