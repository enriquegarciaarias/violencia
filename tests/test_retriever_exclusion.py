"""Tests del filtro por prefijo de fuente en el recuperador."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from sources.rag.retriever import Retriever


def _chunk(chunk_id: str, source_id: str, support_domain: list[str]) -> dict:
    return {
        "chunk_id": chunk_id,
        "source_id": source_id,
        "document_id": f"{source_id}-doc-001",
        "support_domain": support_domain,
        "content": f"texto de {source_id}",
        "token_count": 3,
    }


def _retriever(tmp_path: Path) -> Retriever:
    index_dir = tmp_path / "INDEX"
    index_dir.mkdir()
    chunks = [
        _chunk("BOE-001-doc-001#0000", "BOE-001", ["legal_framework"]),
        _chunk("AND-001-doc-001#0000", "AND-001", ["housing_assistance"]),
        _chunk("CAT-001-doc-001#0000", "CAT-001", ["urgent_healthcare"]),
    ]
    (index_dir / "index.json").write_text(
        json.dumps(
            {
                "embedding_model": "fake-embed",
                "dimension": 2,
                "normalized": True,
                "metric": "cosine",
            }
        ),
        encoding="utf-8",
    )
    (index_dir / "chunk_ids.json").write_text(
        json.dumps([row["chunk_id"] for row in chunks]), encoding="utf-8"
    )
    (index_dir / "chunks.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in chunks),
        encoding="utf-8",
    )
    np.save(
        index_dir / "embeddings.npy",
        np.asarray([[1.0, 0.0], [0.9, 0.1], [0.8, 0.2]], dtype=np.float32),
    )
    retriever = Retriever(index_dir)
    retriever._query_vector = lambda query: np.asarray([[1.0, 0.0]], dtype=np.float32)  # type: ignore[method-assign]
    return retriever


def test_search_excludes_source_prefixes(tmp_path: Path):
    retriever = _retriever(tmp_path)

    results = retriever.search(
        "necesito ayuda", top_k=3, exclude_source_prefixes=["AND-", "CAT-"]
    )

    assert [row["source_id"] for row in results] == ["BOE-001"]


def test_search_exclusion_combines_with_support_domains(tmp_path: Path):
    retriever = _retriever(tmp_path)

    results = retriever.search(
        "necesito ayuda",
        top_k=3,
        support_domains=["urgent_healthcare"],
        exclude_source_prefixes=["CAT-"],
    )

    assert results == []
