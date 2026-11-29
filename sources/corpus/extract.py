"""Extracción de texto y enlaces de documentos del corpus.

El módulo evita depender de librerías externas para HTML: usa
``html.parser`` de la biblioteca estándar. Para PDF intenta, por este orden:

1. ``pymupdf`` (``fitz``), si está instalado;
2. el binario del sistema ``pdftotext``;
3. error explícito de extracción.

El resultado es un diccionario con ``text``, ``title``, ``h1``, ``links`` y
``extraction_method``. No interpreta el contenido: solo lo limpia y conserva
los enlaces para detectar documentos hijos.
"""
from __future__ import annotations

import html as html_lib
import re
import subprocess
import warnings
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse


class ExtractionError(RuntimeError):
    """Error al extraer texto de un documento descargado."""


_SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "svg",
    "template",
    "iframe",
    "object",
}

_BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "br",
    "dd",
    "div",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "ul",
}


class _HTMLTextExtractor(HTMLParser):
    """Extrae texto visible, título, h1 y enlaces de un HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._head_depth = 0
        self._title_depth = 0
        self._h1_depth = 0
        self._text_parts: list[str] = []
        self._title_parts: list[str] = []
        self._h1_parts: list[str] = []
        self._links: list[dict[str, str]] = []
        self._current_link: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag == "head":
            self._head_depth += 1
            return
        if tag == "title":
            self._title_depth += 1
        if tag == "h1":
            self._h1_depth += 1
        if tag in _BLOCK_TAGS:
            self._text_parts.append("\n")
        if tag == "a":
            attributes = dict(attrs)
            href = (attributes.get("href") or "").strip()
            if href:
                self._current_link = {"href": href, "text": []}

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if tag == "head":
            if self._head_depth:
                self._head_depth -= 1
            return
        if tag == "title" and self._title_depth:
            self._title_depth -= 1
        if tag == "h1" and self._h1_depth:
            self._h1_depth -= 1
        if tag == "a" and self._current_link is not None:
            text = _clean_inline(" ".join(self._current_link["text"]))
            self._links.append({"href": self._current_link["href"], "text": text})
            self._current_link = None
        if tag in _BLOCK_TAGS:
            self._text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._head_depth:
            if self._title_depth:
                self._title_parts.append(data)
            # No se incluye el texto de <head> en el cuerpo.
            return
        if self._title_depth:
            self._title_parts.append(data)
        if self._h1_depth:
            self._h1_parts.append(data)
        if self._current_link is not None:
            self._current_link["text"].append(data)
        self._text_parts.append(data)

    def close(self) -> None:
        super().close()
        if self._current_link is not None:
            text = _clean_inline(" ".join(self._current_link["text"]))
            self._links.append({"href": self._current_link["href"], "text": text})
            self._current_link = None


def _clean_inline(text: str) -> str:
    """Normaliza espacios sin destruir el contenido."""
    text = html_lib.unescape(text or "")
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _clean_text(text: str) -> str:
    """Limpia un texto conservando párrafos y saltos útiles."""
    text = html_lib.unescape(text or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\xa0", " ")
    # Elimina controles que no aportan nada al texto.
    text = "".join(
        char for char in text
        if char in {"\n", "\t"} or ord(char) >= 32
    )
    lines = [
        re.sub(r"[ \t\f\v]+", " ", line).strip()
        for line in text.split("\n")
    ]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


_SCHEME_NO_SLASHES = re.compile(r"^(https?):(?=[^/])", re.IGNORECASE)
_SCHEME_ONE_SLASH = re.compile(r"^(https?):/(?=[^/])", re.IGNORECASE)
_BARE_HOST = re.compile(r"^(www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+)(?=[/?#]|$)", re.IGNORECASE)


def _repair_href(href: str) -> str:
    """Corrige esquemas mal formados que ``urljoin`` resolvería como ruta.

    ``href="https:www.boe.es/..."`` (sin ``//``) hace que ``urljoin`` devuelva
    ``https://<host-base>/.../www.boe.es/...``: una URL inexistente **dentro**
    del dominio institucional, marcada además como ``same_domain``. Es el mismo
    tipo de fallo que el proyecto intenta evitar (recurso que parece oficial y
    no existe), así que se repara antes de resolver el enlace.
    """
    href = href.replace("\\", "/")
    href = _SCHEME_NO_SLASHES.sub(r"\1://", href)
    href = _SCHEME_ONE_SLASH.sub(r"\1://", href)
    href = _BARE_HOST.sub(r"https://\1", href)
    return href


def _normalize_links(links: list[dict[str, str]], base_url: str) -> list[dict[str, Any]]:
    """Convierte enlaces relativos en absolutos y deduplica."""
    base_host = urlparse(base_url).hostname
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for link in links:
        href = _repair_href(html_lib.unescape((link.get("href") or "").strip()))
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        absolute = urljoin(base_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            continue
        key = absolute.split("#", 1)[0]
        if key in seen:
            continue
        seen.add(key)
        result.append(
            {
                "url": key,
                "text": _clean_inline(link.get("text", "")),
                "same_domain": bool(base_host and parsed.hostname == base_host),
            }
        )
    return result


def decode_bytes(data: bytes, encoding: str | None = None) -> str:
    """Decodifica bytes intentando el charset declarado y UTF-8.

    ``charset-normalizer`` viene con ``requests``; si no está disponible, se
    usa UTF-8 con reemplazo para no perder el documento completo.
    """
    if encoding:
        try:
            return data.decode(encoding, errors="replace")
        except LookupError:
            pass
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(data).best()
        if best is not None:
            return str(best)
    except Exception:
        pass
    return data.decode("utf-8", errors="replace")


def _extract_main_text(markup: str, base_url: str) -> str | None:
    """Intenta extraer el contenido principal con trafilatura.

    Trafilatura elimina menús, cabeceras y pies de página. Si no está
    instalado o no devuelve texto, se usa el parser de la biblioteca estándar.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import trafilatura  # type: ignore
    except Exception:
        return None

    try:
        extracted = trafilatura.extract(
            markup,
            url=base_url,
            include_links=False,
            include_tables=True,
            favor_recall=True,
            output_format="txt",
        )
    except Exception:
        return None
    return _clean_text(extracted) if extracted else None


def _extract_main_region(markup: str) -> str | None:
    """Extrae el mayor contenedor principal reconocible (si existe).

    Es útil para páginas legales o institucionales donde trafilatura puede
    perder encabezados como ``Artículo 1``. Usa ``lxml`` (dependencia de
    trafilatura) y, si no está disponible, devuelve ``None``.
    """
    try:
        from lxml import html as lxml_html  # type: ignore
    except Exception:
        return None

    try:
        tree = lxml_html.fromstring(markup)
    except Exception:
        return None

    xpaths = (
        "//*[@id='contenido']",
        "//*[@id='content']",
        "//*[@id='main']",
        "//*[@id='principal']",
        "//*[@role='main']",
        "//main",
        "//article",
        "//*[contains(concat(' ', normalize-space(@class), ' '), ' contenido ')]",
        "//*[contains(concat(' ', normalize-space(@class), ' '), ' content ')]",
        "//*[contains(concat(' ', normalize-space(@class), ' '), ' documento ')]",
    )
    candidates: list[tuple[int, Any]] = []
    for xpath in xpaths:
        try:
            nodes = tree.xpath(xpath)
        except Exception:
            continue
        for node in nodes:
            try:
                text = node.text_content()
            except Exception:
                continue
            if len(text.strip()) >= 200:
                candidates.append((len(text.strip()), node))
    if not candidates:
        return None

    _, node = max(candidates, key=lambda item: item[0])
    try:
        region_markup = lxml_html.tostring(node, encoding="unicode")
    except Exception:
        return None

    parser = _HTMLTextExtractor()
    try:
        parser.feed(region_markup)
        parser.close()
    except Exception:
        return None
    return _clean_text("".join(parser._text_parts))


def extract_html(markup: str, base_url: str) -> dict[str, Any]:
    """Extrae texto y enlaces de un HTML."""
    parser = _HTMLTextExtractor()
    try:
        parser.feed(markup)
        parser.close()
    except Exception as exc:  # pragma: no cover - HTML muy mal formado
        raise ExtractionError(f"HTML no procesable: {exc}") from exc

    fallback_text = _clean_text("".join(parser._text_parts))
    region_text = _extract_main_region(markup)
    main_text = _extract_main_text(markup, base_url)
    if region_text and len(region_text) >= 200:
        text = region_text
        method = "main_region+html.parser"
    elif main_text and (len(main_text) >= 200 or len(fallback_text) < 200):
        text = main_text
        method = "trafilatura+html.parser"
    else:
        text = fallback_text
        method = "html.parser"

    title = _clean_inline(" ".join(parser._title_parts))
    h1 = _clean_inline(" ".join(parser._h1_parts))
    return {
        "text": text,
        "title": title,
        "h1": h1,
        "links": _normalize_links(parser._links, base_url),
        "extraction_method": method,
    }


def _first_line(text: str, limit: int = 240) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def _extract_pdf_with_pymupdf(path: Path) -> dict[str, Any] | None:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:
        try:
            import fitz  # type: ignore
        except Exception:
            return None

    try:
        document = fitz.open(str(path))
        pages = [page.get_text("text") for page in document]
        document.close()
    except Exception as exc:
        raise ExtractionError(f"PDF no procesable con pymupdf: {exc}") from exc

    text = _clean_text("\n\n".join(pages))
    return {
        "text": text,
        "title": _first_line(text),
        "h1": "",
        "links": [],
        "extraction_method": "pymupdf",
        "pages": len(pages),
    }


def _extract_pdf_with_pdftotext(path: Path) -> dict[str, Any]:
    try:
        process = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ExtractionError(
            "No hay extractor PDF disponible: instala pymupdf o el binario pdftotext."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ExtractionError("La extracción PDF superó el tiempo máximo.") from exc

    if process.returncode != 0:
        detail = (process.stderr or "").strip()[:500]
        raise ExtractionError(f"pdftotext falló (código {process.returncode}): {detail}")

    raw_text = process.stdout or ""
    pages = raw_text.count("\f") + 1 if raw_text.strip() else 0
    text = _clean_text(raw_text.replace("\f", "\n"))
    return {
        "text": text,
        "title": _first_line(text),
        "h1": "",
        "links": [],
        "extraction_method": "pdftotext",
        "pages": pages,
    }


def extract_pdf(path: Path) -> dict[str, Any]:
    """Extrae texto de un PDF con pymupdf o pdftotext."""
    result = _extract_pdf_with_pymupdf(path)
    if result is not None and result.get("text"):
        return result
    try:
        fallback = _extract_pdf_with_pdftotext(path)
        return fallback
    except ExtractionError:
        if result is not None:
            return result
        raise


def extract_raw(
    path: Path,
    content_type: str,
    base_url: str,
    *,
    encoding: str | None = None,
) -> dict[str, Any]:
    """Extrae texto de un fichero descargado según su tipo de contenido."""
    path = Path(path)
    if not path.is_file():
        raise ExtractionError(f"No existe el fichero: {path}")

    content_type = (content_type or "").split(";", 1)[0].strip().lower()
    suffix = path.suffix.lower()
    if content_type == "application/pdf" or suffix == ".pdf":
        return extract_pdf(path)

    data = path.read_bytes()
    text = decode_bytes(data, encoding)
    if content_type in {"text/html", "application/xhtml+xml", "application/xml", "text/xml"}:
        return extract_html(text, base_url)
    if content_type.startswith("text/") or not content_type:
        cleaned = _clean_text(text)
        return {
            "text": cleaned,
            "title": _first_line(cleaned),
            "h1": "",
            "links": [],
            "extraction_method": "text",
        }
    raise ExtractionError(f"Tipo de contenido no soportado para extracción: {content_type}")


__all__ = [
    "ExtractionError",
    "decode_bytes",
    "extract_html",
    "extract_pdf",
    "extract_raw",
]
