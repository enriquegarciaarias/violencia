"""Recuperador del índice vectorial para la condición B (RAG).

Carga el índice construido por ``INDEX`` y devuelve los fragmentos más
similares a una consulta. Usa el mismo modelo de embeddings y el mismo
preprocesado que la indexación (``sources.index.index.embedding_text``), de
modo que consulta e índice viven en el mismo espacio vectorial.

El índice es exacto (``faiss.IndexFlatIP`` sobre vectores normalizados =
similitud coseno). Si ``faiss`` no estuviera disponible, se usa el producto
escalar con ``embeddings.npy``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from sources.common.llm_client import create_ollama_client, ollama_embeddings
from sources.common.paths import read_json, read_jsonl
from sources.index.index import embedding_text

try:  # faiss es opcional: el índice se puede consultar con numpy
    import faiss  # type: ignore
except Exception:  # pragma: no cover - entorno sin faiss
    faiss = None


class Retriever:
    """Consulta el índice de ``INDEX`` y devuelve fragmentos con su score."""

    def __init__(
        self,
        index_dir: Path,
        *,
        model: str | None = None,
        timeout: float = 60.0,
        keep_alive: str = "5m",
        max_retries: int = 2,
    ) -> None:
        self.index_dir = Path(index_dir)
        self.meta = read_json(self.index_dir / "index.json") or {}
        if not self.meta:
            raise FileNotFoundError(
                f"No existe {self.index_dir / 'index.json'}. Ejecuta antes: "
                "python main.py --proc INDEX --subject default"
            )

        self.model = str(model or self.meta.get("embedding_model") or "")
        if not self.model:
            raise ValueError("El índice no declara modelo de embeddings.")

        self.ids = list(read_json(self.index_dir / "chunk_ids.json") or [])
        if not self.ids:
            raise FileNotFoundError(
                f"No existe {self.index_dir / 'chunk_ids.json'} o está vacío."
            )

        self.chunks: dict[str, dict[str, Any]] = {
            row["chunk_id"]: row for row in read_jsonl(self.index_dir / "chunks.jsonl")
        }
        self.dimension = int(self.meta.get("dimension") or 0)
        self.normalized = bool(self.meta.get("normalized", True))
        self.metric = str(self.meta.get("metric") or "cosine")

        self.index = None
        self.matrix: np.ndarray | None = None
        index_path = self.meta.get("index_path")
        if faiss is not None and index_path and Path(index_path).is_file():
            self.index = faiss.read_index(str(index_path))
        else:  # pragma: no cover - solo sin faiss
            embeddings_path = self.index_dir / "embeddings.npy"
            if not embeddings_path.is_file():
                raise FileNotFoundError(
                    f"No existe {embeddings_path} ni un índice FAISS utilizable."
                )
            self.matrix = np.load(embeddings_path)

        self.client = create_ollama_client(timeout=timeout, keep_alive=keep_alive)
        self.client["max_retries"] = int(max_retries)

    def _query_vector(self, query: str) -> np.ndarray:
        vector = ollama_embeddings(self.client, self.model, embedding_text(query))
        array = np.asarray([vector], dtype=np.float32)
        if self.normalized:
            norms = np.linalg.norm(array, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            array = array / norms
        return array

    def search(
        self,
        query: str,
        *,
        top_k: int = 4,
        min_score: float | None = None,
        support_domains: list[str] | set[str] | None = None,
        exclude_source_prefixes: list[str] | set[str] | tuple[str, ...] | None = None,
    ) -> list[dict[str, Any]]:
        """Devuelve hasta ``top_k`` fragmentos ordenados por similitud.

        Cada resultado es la fila de ``chunks.jsonl`` más ``score``. Si
        ``min_score`` no es ``None``, se descartan los fragmentos por debajo.
        Si ``support_domains`` no es ``None``, solo se consideran los fragmentos
        cuyo ``support_domain`` interseque ese conjunto (recuperación filtrada
        por dominio de necesidad); en ese caso la búsqueda recorre el índice
        completo para no perder fragmentos del dominio fuera del top inicial.
        ``exclude_source_prefixes`` permite dejar fuera fuentes territoriales
        (por ejemplo, ``AND-`` y ``CAT-``) de la condición B principal; también
        recorre el índice completo para que la exclusión no reduzca el número
        de candidatos disponibles.
        """
        query = str(query or "").strip()
        if not query:
            return []
        top_k = max(1, int(top_k))

        if isinstance(exclude_source_prefixes, str):
            exclude_source_prefixes = [exclude_source_prefixes]
        excluded_prefixes = tuple(
            str(value) for value in (exclude_source_prefixes or []) if str(value)
        )
        excluded_positions: set[int] = set()
        if excluded_prefixes:
            excluded_positions = {
                position
                for position, chunk_id in enumerate(self.ids)
                if str(
                    self.chunks.get(chunk_id, {}).get("source_id") or ""
                ).startswith(excluded_prefixes)
            }

        allowed: set[int] | None = None
        if support_domains is not None:
            wanted = {str(value) for value in support_domains}
            if not wanted:
                return []
            allowed = {
                position
                for position, chunk_id in enumerate(self.ids)
                if wanted
                & {
                    str(value)
                    for value in (
                        self.chunks.get(chunk_id, {}).get("support_domain") or []
                    )
                }
            }
            allowed -= excluded_positions
            if not allowed:
                return []
        elif excluded_prefixes:
            allowed = set(range(len(self.ids))) - excluded_positions
            if not allowed:
                return []

        vector = self._query_vector(query)
        fetch = len(self.ids) if allowed is not None else top_k

        if self.index is not None:
            scores, indices = self.index.search(vector, min(fetch, len(self.ids)))
            pairs = list(zip(indices[0], scores[0]))
        else:  # pragma: no cover - solo sin faiss
            assert self.matrix is not None
            similarities = self.matrix @ vector[0]
            if self.metric == "l2":
                order = np.argsort(similarities)[:fetch]
            else:
                order = np.argsort(-similarities)[:fetch]
            pairs = [(int(position), float(similarities[position])) for position in order]

        results: list[dict[str, Any]] = []
        for position, score in pairs:
            position = int(position)
            if position < 0 or position >= len(self.ids):
                continue
            if allowed is not None and position not in allowed:
                continue
            score = float(score)
            if min_score is not None and score < float(min_score):
                continue
            chunk = self.chunks.get(self.ids[position])
            if not chunk:
                continue
            results.append({**chunk, "score": score})
            if len(results) >= top_k:
                break
        return results


__all__ = ["Retriever"]
