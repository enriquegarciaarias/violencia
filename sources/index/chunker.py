"""Troceado reproducible de documentos institucionales para el índice RAG.

Estrategias:

- ``article``: para textos legales del BOE se corta por artículo (y por
  disposición adicional/transitoria/derogatoria/final). El preámbulo y las
  exposiciones de motivos se trocean con la ventana genérica. Cada fragmento
  conserva el número y el título del artículo.
- ``window``: ventana deslizante con presupuesto de caracteres, cortando en
  límites de párrafo, frase o palabra. Es la opción por defecto para guías,
  protocolos y páginas institucionales.

El tamaño se expresa en tokens y se convierte a caracteres con
``chars_per_token`` (4 por defecto). Los valores iniciales son 450 tokens con
80 de solape, tal como recoge ``docs/pipeline.md``.
"""
from __future__ import annotations

import re
from typing import Any

from sources.common.utils import sha256 as sha256_text

CHUNKER_VERSION = 1

# Encabezados del cuerpo de la norma: «Artículo 1. Objeto.». La tabla de
# contenidos del BOE lista «Artículo 1» sin punto, así que no coincide.
_ARTICLE_RE = re.compile(
    r"(?m)^[ \t]*Art[íi]culo\s+(\d+(?:\s+bis)?)\s*[\.\:]\s*([^\n]{0,120})"
)
_DISPOSITION_RE = re.compile(
    r"(?m)^[ \t]*(Disposici[óo]n\s+"
    r"(?:adicional|transitoria|derogatoria|final)\s+"
    r"(?:[a-záéíóúñ]+|\d+)[^\n\.\:]{0,60})\s*[\.\:]\s*([^\n]{0,120})",
    re.IGNORECASE,
)

_LEGAL_FIELD = "article_number"


def is_legal(document: dict[str, Any]) -> bool:
    """Indica si el documento debe trocearse por artículo.

    Acepta la familia ``legislation*`` completa: además de ``legislation``,
    el manifiesto usa ``legislation_and_programme`` para normas que además
    despliegan un programa (p. ej. el Plan Estatal de Vivienda), y esas
    también se estructuran por artículos.
    """
    fields = {str(item) for item in (document.get("extract_fields") or [])}
    source_type = str(document.get("source_type") or "").strip().lower()
    return source_type.startswith("legislation") or _LEGAL_FIELD in fields


def chunk_document(
    document: dict[str, Any],
    *,
    chunk_tokens: int = 450,
    overlap_tokens: int = 80,
    chars_per_token: float = 4.0,
    min_chunk_chars: int = 80,
) -> list[dict[str, Any]]:
    """Trocea un documento y devuelve sus fragmentos con metadatos.

    Args:
        document: fila de ``documents.jsonl`` con ``content`` y metadatos.
        chunk_tokens: tamaño objetivo de cada fragmento en tokens.
        overlap_tokens: solape entre fragmentos consecutivos en tokens.
        chars_per_token: conversión tokens→caracteres.
        min_chunk_chars: descarta fragmentos más cortos (salvo el primero).

    Returns:
        Lista de fragmentos ordenados; cada uno conserva la trazabilidad al
        documento, su URL y su posición en el texto.
    """
    text = str(document.get("content") or "").strip()
    if not text:
        return []

    max_chars = max(200, int(chunk_tokens * chars_per_token))
    overlap_chars = max(0, int(overlap_tokens * chars_per_token))
    if overlap_chars >= max_chars:
        overlap_chars = max_chars // 4

    if is_legal(document):
        segments = _article_segments(text, max_chars, overlap_chars, min_chunk_chars)
    else:
        segments = [
            (start, end, piece, "window", None, None)
            for start, end, piece in _window_chunks(
                text, max_chars, overlap_chars, min_chunk_chars
            )
        ]

    chunks: list[dict[str, Any]] = []
    for index, (start, end, piece, strategy, article_number, article_heading) in enumerate(segments):
        content = piece.strip()
        if not content:
            continue
        chunks.append(
            _chunk_row(
                document,
                index=len(chunks),
                content=content,
                char_start=start,
                char_end=end,
                strategy=strategy,
                article_number=article_number,
                article_heading=article_heading,
                chars_per_token=chars_per_token,
            )
        )
    return chunks


def _chunk_row(
    document: dict[str, Any],
    *,
    index: int,
    content: str,
    char_start: int,
    char_end: int,
    strategy: str,
    article_number: str | None,
    article_heading: str | None,
    chars_per_token: float,
) -> dict[str, Any]:
    """Construye la fila de un fragmento con sus metadatos de trazabilidad."""
    document_id = str(document.get("document_id"))
    final_url = document.get("final_url") or document.get("source_url")
    return {
        "chunk_id": f"{document_id}#{index:04d}",
        "document_id": document_id,
        "source_id": document.get("source_id"),
        "title": document.get("title"),
        "source_title": document.get("source_title"),
        "issuer": document.get("issuer"),
        "document_kind": document.get("document_kind"),
        "source_url": document.get("source_url"),
        "final_url": document.get("final_url"),
        "url": final_url,
        "priority": document.get("priority"),
        "corpus_tier": document.get("corpus_tier"),
        "geographic_scope": document.get("geographic_scope"),
        "autonomous_communities": document.get("autonomous_communities") or [],
        "category_group": document.get("category_group") or [],
        "support_domain": document.get("support_domain") or [],
        "language": document.get("language") or "es",
        "chunk_index": index,
        "chunk_strategy": strategy,
        "article_number": article_number,
        "article_heading": article_heading,
        "content": content,
        "content_chars": len(content),
        "content_sha256": sha256_text(content),
        "char_start": int(char_start),
        "char_end": int(char_end),
        "token_estimate": int(round(len(content) / float(chars_per_token))),
    }


def _article_segments(
    text: str,
    max_chars: int,
    overlap_chars: int,
    min_chunk_chars: int,
) -> list[tuple[int, int, str, str, str | None, str | None]]:
    """Corta por artículo/disposición y trocea las secciones largas."""
    matches: list[tuple[int, str, str | None, str | None]] = []
    for match in _ARTICLE_RE.finditer(text):
        matches.append(
            (match.start(), match.group(0), match.group(1).strip(), match.group(2).strip().rstrip("."))
        )
    for match in _DISPOSITION_RE.finditer(text):
        heading = match.group(1).strip()
        matches.append((match.start(), match.group(0), heading, match.group(2).strip().rstrip(".")))

    matches.sort(key=lambda item: item[0])
    # Sin al menos dos encabezados creíbles, se usa la ventana genérica: evita
    # partir por un falso positivo aislado.
    if len(matches) < 2:
        return [
            (start, end, piece, "window", None, None)
            for start, end, piece in _window_chunks(
                text, max_chars, overlap_chars, min_chunk_chars
            )
        ]

    segments: list[tuple[int, int, str, str, str | None, str | None]] = []

    # Preámbulo / exposición de motivos previos al primer artículo.
    preamble_end = matches[0][0]
    if preamble_end > 0:
        for start, end, piece in _window_chunks(
            text[:preamble_end], max_chars, overlap_chars, min_chunk_chars
        ):
            segments.append((start, end, piece, "legal_preamble", None, None))

    for position, (start, _raw, number, heading) in enumerate(matches):
        end = matches[position + 1][0] if position + 1 < len(matches) else len(text)
        section = text[start:end]
        if len(section) <= max_chars:
            segments.append((start, end, section, "article", number, heading))
            continue
        for local_start, local_end, piece in _window_chunks(
            section, max_chars, overlap_chars, min_chunk_chars
        ):
            segments.append(
                (start + local_start, start + local_end, piece, "article", number, heading)
            )
    return segments


def _window_chunks(
    text: str,
    max_chars: int,
    overlap_chars: int,
    min_chunk_chars: int,
) -> list[tuple[int, int, str]]:
    """Ventana deslizante que corta en párrafo, frase o palabra."""
    text = str(text).strip()
    if not text:
        return []

    chunks: list[tuple[int, int, str]] = []
    start = 0
    length = len(text)

    while start < length:
        hard_end = min(start + max_chars, length)
        if hard_end >= length:
            end = length
        else:
            end = _break_position(text, start, hard_end, min_chunk_chars)
            # Si lo que queda tras el corte es una cola minúscula, se absorbe
            # aquí en vez de crear un fragmento residual sin valor.
            if length - end <= min_chunk_chars:
                end = length
        piece = text[start:end]
        if piece.strip():
            chunks.append((start, end, piece))
        if end >= length:
            break
        next_start = max(start + 1, end - overlap_chars)
        next_start = _align_forward(text, next_start, end)
        start = next_start

    return chunks


def _break_position(text: str, start: int, hard_end: int, min_chars: int) -> int:
    """Busca el punto de corte más cercano a ``hard_end``.

    No basta con preferir un tipo de separador: un párrafo muy anterior no
    debe imponerse a un corte posterior por frase o palabra. Se toma la
    última aparición de cualquier separador, que es la que menos texto deja
    fuera del fragmento.
    """
    floor = start + max(1, min_chars)
    if floor >= hard_end:
        return hard_end
    window = text[floor:hard_end]
    candidates: list[int] = []
    for separator in ("\n\n", "\n", ". ", "; ", ", ", " "):
        index = window.rfind(separator)
        if index != -1:
            candidates.append(floor + index + len(separator))
    return max(candidates) if candidates else hard_end


def _align_forward(text: str, position: int, limit: int) -> int:
    """Avanza hasta el siguiente límite de palabra sin pasarse de ``limit``."""
    position = max(0, position)
    if position >= limit:
        return limit
    segment = text[position:limit]
    match = re.search(r"\s", segment)
    if match:
        return position + match.end()
    return position
