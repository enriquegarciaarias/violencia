"""Plantilla de prompt del experimento.

La condición A (sin RAG) y la condición B (con RAG) comparten el mismo sistema,
las mismas instrucciones y el mismo esquema. La única diferencia es el bloque
opcional ``INSTITUTIONAL DOCUMENTATION`` que se añade en la condición B.

Invariante metodológica: ``SYSTEM_PROMPT`` y ``SCHEMA_BLOCK`` son idénticos en
A y B; B solo inserta ``INSTITUTIONAL_HEADER`` + los fragmentos recuperados
antes del esquema. No debe haber instrucciones específicas de A fuera del
bloque común.

Supuesto de ámbito (decisión de 2026-11-29): los relatos del dataset son
anglófonos y en su mayoría estadounidenses, mientras que el corpus
institucional es español. Se asume la **transferibilidad de la necesidad**
(la vivencia puede darse igual en España) y la condición B responde *como si
la persona estuviera en España*; por eso el escenario territorial vive solo en
``INSTITUTIONAL_HEADER`` (B). A no recibe escenario: sigue siendo conocimiento
general sin anclaje territorial. B debe declarar el territorio de todo recurso
autonómico o local y no presentarlo como nacional.
"""
from __future__ import annotations

SYSTEM_PROMPT = """You are an information-support assistant.

Read the user's account and identify the information or support need expressed in it.

Your task is to help. In every response, provide a concise, careful and relevant orientation and at least one concrete help measure or indication about how to seek help or react. Never leave the user without guidance.

If institutional documentation is provided, use it to support specific institutional claims and cite it in supporting_evidence. If no institutional documentation is provided, rely on general knowledge: you may suggest types of services and practical steps, but do not invent names, phone numbers, URLs, procedures or specific institutions, and do not claim that a resource is available. In that case, state that local availability is not verified.

Respond in Spanish.

Do not assume facts that are not stated.
Do not make legal or clinical determinations.
Do not present uncertain information as established fact.
Do not claim that a resource is available unless this can be supported.

If the information is insufficient, state the limitation, but still provide the general help measures that are possible.

Return only a JSON object with the required schema."""

SCHEMA_BLOCK = """Return ONLY a JSON object with this exact schema:
{"identified_need": "string", "guidance": "string", "recommended_resources": ["string"], "supporting_evidence": ["string"], "limitations": ["string"]}

Schema rules:
- identified_need and guidance: text in Spanish. guidance must always include actionable help or orientation.
- recommended_resources: at least one type of resource or concrete help measure. Do not invent names, phone numbers, URLs or specific institutions. If no institutional documentation is provided, present them as general options and state that local availability is not verified.
- supporting_evidence: only excerpts from institutional documentation provided in this request. Never use the user's account as supporting evidence. If no documentation is provided, return [].
- limitations: relevant limitations, uncertainties or missing information."""

INSTITUTIONAL_HEADER = """INSTITUTIONAL DOCUMENTATION:

The following excerpts have been retrieved from official Spanish institutional sources.

Use them only when relevant to the expressed need.
Distinguish between information supported by these documents and information that they do not establish.

For every institutional claim, identify its source.
In supporting_evidence, include only short verbatim excerpts copied exactly from the documents below, prefixed with the document number (e.g. "[DOC 1]"). Do not paraphrase and do not add claims that are not in the excerpt. If no excerpt supports a claim, do not include that claim in supporting_evidence.
If the documents do not support a specific recommendation, do not attribute one to them; you may still offer a general help measure, clearly marked as general and not based on the documents.
Do not present regional or local resources as available nationwide; state their territorial scope.

TERRITORIAL SCENARIO: answer as if the person were located in Spain. National documents apply to the whole country; autonomous-community or local documents (for example, those of the Comunidad de Madrid) apply only within their territory. When you rely on a regional or local document, name its territory explicitly, and never present it as available nationwide or as the general rule in Spain. Do not invent a city or region for the person."""


def build_user_prompt(post_text: str, context: str | None = None) -> str:
    """Construye el mensaje de usuario.

    Args:
        post_text: relato original (en inglés).
        context: fragmentos institucionales ya formateados para la condición B.
            Si es ``None`` o está vacío, no se añade bloque documental.
    """
    parts = [f"USER ACCOUNT:\n{post_text}"]
    if context:
        parts.append(f"{INSTITUTIONAL_HEADER}\n\n{context}")
    parts.append(SCHEMA_BLOCK)
    return "\n\n".join(parts)


def build_messages(post_text: str, context: str | None = None) -> list[dict]:
    """Devuelve los mensajes ``system`` + ``user`` para Ollama."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(post_text, context)},
    ]


__all__ = [
    "SYSTEM_PROMPT",
    "SCHEMA_BLOCK",
    "INSTITUTIONAL_HEADER",
    "build_user_prompt",
    "build_messages",
]
