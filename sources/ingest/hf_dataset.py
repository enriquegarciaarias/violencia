"""Descarga y parseo del dataset de Hugging Face.

El dataset viene en formato de instrucción (dos plantillas equivalentes):

- ``train``: ``###Human: <instrucción><post>###Assistant:<etiqueta>``
- ``text``:  ``<s>[INST] <instrucción><post>[/INST] <etiqueta> </s>``

Para el experimento solo interesan el **post** y la **etiqueta**; la plantilla
de instrucción se descarta. Se parsea la columna ``train`` porque es la que
delimita de forma inequívoca el final del post (``###Assistant:``).
"""
from __future__ import annotations

import hashlib
import shutil
from collections import Counter
from pathlib import Path
from statistics import mean, median
from typing import Any, Iterable, Mapping, Optional

from sources.common.common import logger, writeLog
from sources.common.paths import ensure_dir
from sources.common.provenance import sha256_file
from sources.ingest.categories import group_for

# Instrucción exacta que precede al post en la columna ``train``. Termina en
# "content" y el post comienza inmediatamente después, sin separador.
DEFAULT_PREFIX = (
    "###Human: Please extract the information support need from the following "
    "content, which means what kind of information support the people need "
    "based on your understanding of the content"
)
DEFAULT_DELIMITER = "###Assistant:"

DEFAULT_TEXT_COLUMN = "train"


def sha256_text(text: str) -> str:
    """SHA-256 de un texto UTF-8."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_instruction_row(
    text: str,
    *,
    prefix: str = DEFAULT_PREFIX,
    delimiter: str = DEFAULT_DELIMITER,
) -> tuple[str, str]:
    """Extrae ``(post, etiqueta)`` de una fila en formato de instrucción.

    Args:
        text: contenido de la columna ``train``.
        prefix: instrucción que precede al post.
        delimiter: marca que separa el post de la etiqueta.

    Returns:
        Tupla ``(post, etiqueta)`` ya recortados.

    Raises:
        ValueError: si la fila no sigue el formato esperado o falta el post o
            la etiqueta.
    """
    text = str(text).strip()
    if not text.startswith(prefix):
        raise ValueError(
            "La fila no empieza por la instrucción esperada; "
            f"primeros 80 caracteres: {text[:80]!r}"
        )

    idx = text.rfind(delimiter)
    if idx < len(prefix):
        raise ValueError(
            f"No se encontró el delimitador {delimiter!r} después de la instrucción."
        )

    post = text[len(prefix):idx].strip()
    label = text[idx + len(delimiter):].strip()

    if not post:
        raise ValueError("El post extraído está vacío.")
    if not label:
        raise ValueError("La etiqueta extraída está vacía.")

    return post, label


def download_parquet(
    dataset_id: str,
    revision: Optional[str],
    dest_dir: Path,
    *,
    filename: Optional[str] = None,
) -> dict:
    """Descarga el Parquet original del dataset y lo copia a ``dest_dir``.

    Se usa ``huggingface_hub`` para conservar el fichero exacto de la revisión
    fijada; ``datasets.load_dataset`` lo reutilizará desde su caché.

    Returns:
        dict con ``repo_file``, ``path``, ``sha256`` y ``size_bytes``.
    """
    from huggingface_hub import HfApi, hf_hub_download

    api = HfApi()
    if filename is None:
        files = api.list_repo_files(
            repo_id=dataset_id, revision=revision, repo_type="dataset"
        )
        candidates = sorted(f for f in files if f.endswith(".parquet"))
        if not candidates:
            raise FileNotFoundError(
                f"No hay ficheros Parquet en {dataset_id}@{revision}."
            )
        filename = candidates[0]

    src = Path(
        hf_hub_download(
            repo_id=dataset_id,
            filename=filename,
            revision=revision,
            repo_type="dataset",
        )
    )
    dest = ensure_dir(dest_dir) / src.name
    if not dest.exists() or sha256_file(dest) != sha256_file(src):
        shutil.copy2(src, dest)
        writeLog("info", logger, f"📥 Copiado Parquet a {dest}")

    return {
        "repo_file": filename,
        "path": str(dest),
        "sha256": sha256_file(dest),
        "size_bytes": dest.stat().st_size,
    }


def load_hf_split(
    dataset_id: str,
    revision: Optional[str],
    split: str = "train",
):
    """Carga un split del dataset con ``datasets.load_dataset``.

    La importación es diferida para que los tests de parseo y muestreo no
    necesiten la librería ``datasets``.
    """
    from datasets import load_dataset

    return load_dataset(dataset_id, revision=revision, split=split)


def build_posts(
    rows: Iterable[Mapping[str, Any]],
    *,
    prefix: str = DEFAULT_PREFIX,
    delimiter: str = DEFAULT_DELIMITER,
    text_column: str = DEFAULT_TEXT_COLUMN,
    min_chars: int = 100,
    max_chars: Optional[int] = 12000,
    dataset_id: Optional[str] = None,
    revision: Optional[str] = None,
    split: Optional[str] = None,
) -> list[dict]:
    """Convierte las filas del dataset en registros de post auditables.

    Cada registro conserva el texto original, la etiqueta nativa, el grupo de
    muestreo, un hash del texto y un bloque ``qc``. No se descarta nada en
    silencio: los problemas se marcan con ``qc.ok = False`` y ``qc.flags``.

    ``very_long`` es solo un aviso (no excluye): los posts largos caben en el
    contexto de Qwen3 y la decisión de truncar corresponde al paso de
    generación, no a la ingesta.
    """
    posts: list[dict] = []
    first_seen: dict[str, str] = {}

    for idx, row in enumerate(rows):
        raw = row.get(text_column)
        if raw is None:
            raw = row.get("text", "")
        post, label = parse_instruction_row(
            raw, prefix=prefix, delimiter=delimiter
        )

        post_id = f"HF{idx:04d}"
        digest = sha256_text(post)
        group = group_for(label)

        flags: list[str] = []
        if len(post) < min_chars:
            flags.append("too_short")
        if max_chars is not None and len(post) > max_chars:
            flags.append("very_long")

        duplicate_of = first_seen.get(digest)
        if duplicate_of is not None:
            flags.append("duplicate")
        else:
            first_seen[digest] = post_id

        excluded = any(flag in {"too_short", "duplicate"} for flag in flags)

        posts.append(
            {
                "post_id": post_id,
                "text": post,
                "text_sha256": digest,
                "chars": len(post),
                "category_original": label,
                "category_group": group,
                "qc": {
                    "ok": not excluded,
                    "flags": flags,
                    "duplicate_of": duplicate_of,
                },
                "source": {
                    "dataset_id": dataset_id,
                    "revision": revision,
                    "split": split,
                    "column": text_column,
                    "row_idx": idx,
                },
            }
        )

    return posts


def _char_stats(posts: list[dict]) -> dict:
    values = sorted(post["chars"] for post in posts)
    if not values:
        return {}
    return {
        "min": values[0],
        "p25": values[len(values) // 4],
        "median": values[len(values) // 2],
        "mean": round(mean(values), 1),
        "p75": values[(3 * len(values)) // 4],
        "max": values[-1],
    }


def summarize_posts(posts: list[dict]) -> dict:
    """Resumen de QC y distribuciones para ``qc.json``."""
    ok = [post for post in posts if post["qc"]["ok"]]
    flags = Counter(flag for post in posts for flag in post["qc"]["flags"])

    def _counts(items: Iterable[dict], key: str) -> dict:
        return dict(sorted(Counter(item[key] for item in items).items()))

    return {
        "total": len(posts),
        "ok": len(ok),
        "excluded": len(posts) - len(ok),
        "flags": dict(sorted(flags.items())),
        "by_category_original": _counts(posts, "category_original"),
        "by_category_original_ok": _counts(ok, "category_original"),
        "by_category_group": _counts(posts, "category_group"),
        "by_category_group_ok": _counts(ok, "category_group"),
        "chars_all": _char_stats(posts),
        "chars_ok": _char_stats(ok),
        "excluded_posts": [
            {
                "post_id": post["post_id"],
                "chars": post["chars"],
                "flags": post["qc"]["flags"],
                "category_original": post["category_original"],
            }
            for post in posts
            if not post["qc"]["ok"]
        ],
    }


__all__ = [
    "DEFAULT_PREFIX",
    "DEFAULT_DELIMITER",
    "DEFAULT_TEXT_COLUMN",
    "sha256_text",
    "parse_instruction_row",
    "download_parquet",
    "load_hf_split",
    "build_posts",
    "summarize_posts",
]
