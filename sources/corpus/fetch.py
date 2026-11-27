"""Descarga HTTP con reintentos, límite de tamaño y guardado atómico."""
from __future__ import annotations

import hashlib
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from sources.common.paths import ensure_dir
from sources.common.provenance import utc_now


class FetchError(RuntimeError):
    """Error controlado durante la descarga de una fuente."""


ALLOWED_CONTENT_TYPES = {
    "text/html",
    "application/xhtml+xml",
    "application/pdf",
    "text/plain",
    "application/xml",
    "text/xml",
}

_RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


def infer_content_type(url: str, header_value: str | None) -> str:
    """Deduce el tipo de contenido a partir de la cabecera y la URL."""
    content_type = (header_value or "").split(";", 1)[0].strip().lower()
    if content_type in ALLOWED_CONTENT_TYPES:
        return content_type

    path = urlparse(url).path.lower()
    if path.endswith(".pdf"):
        return "application/pdf"
    if path.endswith((".html", ".htm")):
        return "text/html"
    if path.endswith((".xhtml", ".xht")):
        return "application/xhtml+xml"
    if path.endswith((".xml",)):
        return "application/xml"
    if path.endswith((".txt",)):
        return "text/plain"
    return content_type or "application/octet-stream"


def extension_for_content_type(content_type: str) -> str:
    """Extensión de fichero coherente con el tipo de contenido."""
    return {
        "text/html": ".html",
        "application/xhtml+xml": ".xhtml",
        "application/pdf": ".pdf",
        "text/plain": ".txt",
        "application/xml": ".xml",
        "text/xml": ".xml",
    }.get(content_type, ".bin")


def sha256_bytes(data: bytes) -> str:
    """SHA-256 de un bloque de bytes."""
    return hashlib.sha256(data).hexdigest()


def _atomic_write_bytes(path: Path, data: bytes) -> Path:
    """Escribe bytes de forma atómica."""
    path = Path(path)
    ensure_dir(path.parent)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return path


def _charset_from_headers(headers: Any) -> str | None:
    """Devuelve solo el charset declarado explícitamente.

    No se usa ``response.encoding`` porque ``requests`` puede asignar
    ``ISO-8859-1`` por defecto a ``text/html`` sin charset, lo que produciría
    mojibake en páginas UTF-8. Sin charset explícito se deja que
    ``charset-normalizer`` detecte la codificación.
    """
    content_type = str(headers.get("Content-Type", "") or "")
    match = re.search(r"charset\s*=\s*[\"']?([^\s;\"']+)", content_type, re.I)
    return match.group(1) if match else None


def _selected_headers(response: requests.Response) -> dict[str, str]:
    names = (
        "content-type",
        "content-length",
        "last-modified",
        "etag",
        "server",
        "content-language",
    )
    return {
        name: response.headers.get(name, "")
        for name in names
        if response.headers.get(name)
    }


def fetch_url(
    session: requests.Session,
    url: str,
    dest_dir: Path,
    *,
    timeout: float = 30.0,
    max_retries: int = 2,
    backoff_seconds: float = 2.0,
    max_bytes: int = 20_000_000,
    user_agent: str = "violencia-corpus/0.1",
) -> dict[str, Any]:
    """Descarga ``url`` y guarda el cuerpo en ``dest_dir``.

    Reintenta errores de red y respuestas 5xx/429. No reintenta 4xx salvo 408,
    425 y 429. El tamaño máximo se comprueba mientras se lee el cuerpo.
    """
    dest_dir = Path(dest_dir)
    ensure_dir(dest_dir)
    headers = {
        "User-Agent": user_agent,
        "Accept": (
            "text/html,application/xhtml+xml,application/pdf,"
            "text/plain,application/xml,text/xml;q=0.9,*/*;q=0.8"
        ),
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.5",
    }

    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            with session.get(
                url,
                headers=headers,
                timeout=timeout,
                stream=True,
                allow_redirects=True,
            ) as response:
                if response.status_code in _RETRY_STATUS and attempt < max_retries:
                    wait = backoff_seconds * (attempt + 1)
                    time.sleep(max(0.0, wait))
                    continue
                if response.status_code >= 400:
                    raise FetchError(
                        f"HTTP {response.status_code} al descargar {url}"
                    )

                content_type = infer_content_type(
                    response.url or url,
                    response.headers.get("Content-Type"),
                )
                if content_type not in ALLOWED_CONTENT_TYPES:
                    raise FetchError(
                        f"Tipo de contenido no permitido ({content_type}) en {response.url}"
                    )

                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise FetchError(
                            f"La respuesta supera max_bytes={max_bytes}: {response.url}"
                        )
                    chunks.append(chunk)
                body = b"".join(chunks)

                extension = extension_for_content_type(content_type)
                raw_path = dest_dir / f"source{extension}"
                _atomic_write_bytes(raw_path, body)

                return {
                    "source_url": url,
                    "final_url": response.url,
                    "http_status": response.status_code,
                    "content_type": content_type,
                    "encoding": _charset_from_headers(response.headers),
                    "raw_path": str(raw_path),
                    "raw_sha256": sha256_bytes(body),
                    "size_bytes": len(body),
                    "fetched_at": utc_now(),
                    "headers": _selected_headers(response),
                }
        except FetchError:
            raise
        except requests.RequestException as exc:
            last_error = exc
            if attempt < max_retries:
                wait = backoff_seconds * (attempt + 1)
                time.sleep(max(0.0, wait))
                continue
            raise FetchError(f"Error de red al descargar {url}: {exc}") from exc

    raise FetchError(f"No se pudo descargar {url}: {last_error}")


__all__ = [
    "ALLOWED_CONTENT_TYPES",
    "FetchError",
    "extension_for_content_type",
    "fetch_url",
    "infer_content_type",
    "sha256_bytes",
]
