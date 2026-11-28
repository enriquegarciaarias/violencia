"""Tests del proceso INDEX: troceado, filtrado, embeddings e índice."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np

from sources.index.chunker import chunk_document, is_legal
from sources.index.index import (
    DEFAULTS,
    _paths,
    _run_build,
    _run_embed,
    _run_prepare,
    _select_documents,
)


def _cfg(**overrides):
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(overrides)
    cfg.setdefault("embedding_model", "fake-embed")
    return cfg


def _document(document_id: str, content: str, **overrides):
    document = {
        "document_id": document_id,
        "source_id": document_id.split("-doc-")[0],
        "title": f"Documento {document_id}",
        "source_title": f"Documento {document_id}",
        "issuer": "Institución",
        "document_kind": "html_page",
        "source_url": f"https://example.org/{document_id}",
        "final_url": f"https://example.org/{document_id}",
        "priority": "P0",
        "corpus_tier": "institutional_primary",
        "geographic_scope": "national",
        "category_group": ["legal"],
        "support_domain": ["legal_framework"],
        "content": content,
        "content_chars": len(content),
        "index_eligible": True,
        "source_type": "government_guidance",
        "extract_fields": [],
    }
    document.update(overrides)
    return document


def _paths_for(tmp_path: Path):
    return {
        "out_dir": tmp_path,
        "documents": tmp_path / "documents.jsonl",
        "chunks": tmp_path / "chunks.jsonl",
        "embeddings": tmp_path / "embeddings.npy",
        "chunk_ids": tmp_path / "chunk_ids.json",
        "index": tmp_path / "index.faiss",
        "index_meta": tmp_path / "index.json",
        "failed": tmp_path / "failed.jsonl",
        "cache": tmp_path / "embedding_cache.jsonl",
        "manifest": tmp_path / "manifest.json",
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_is_legal_detects_legislation_and_article_fields():
    assert is_legal({"source_type": "legislation"}) is True
    assert is_legal({"extract_fields": ["article_number"]}) is True
    assert is_legal({"source_type": "government_guidance", "extract_fields": []}) is False


def test_chunk_legal_document_by_article_and_preserve_metadata():
    text = (
        "Preámbulo de la norma con texto suficiente para no descartarse.\n\n"
        "Artículo 1. Objeto.\n\nTexto del artículo primero.\n\n"
        "Artículo 2. Ámbito de aplicación.\n\nTexto del artículo segundo.\n\n"
        "Disposición final primera. Entrada en vigor.\n\nTexto final de la norma."
    )
    document = _document(
        "BOE-100-doc-001",
        text,
        source_type="legislation",
        extract_fields=["article_number", "article_heading"],
    )
    chunks = chunk_document(document, chunk_tokens=100, overlap_tokens=10)

    articles = [c for c in chunks if c["chunk_strategy"] == "article"]
    numbers = [c["article_number"] for c in articles]
    assert "1" in numbers
    assert "2" in numbers
    assert any(str(number).startswith("Disposición final") for number in numbers)
    assert all(c["document_id"] == "BOE-100-doc-001" for c in chunks)
    assert all(c["url"] == "https://example.org/BOE-100-doc-001" for c in chunks)
    assert all(c["content"] and c["content_sha256"] for c in chunks)


def test_chunk_window_respects_budget_and_overlap():
    text = ("frase de relleno con palabras suficientes para cortar. " * 200).strip()
    document = _document("DOC-doc-001", text)
    chunks = chunk_document(
        document,
        chunk_tokens=50,
        overlap_tokens=20,
        chars_per_token=4.0,
        min_chunk_chars=20,
    )
    assert len(chunks) > 2
    for chunk in chunks:
        assert chunk["content_chars"] <= 200
        assert chunk["chunk_strategy"] == "window"
    # Hay solape: el fragmento siguiente empieza antes de que acabe el anterior.
    for previous, current in zip(chunks, chunks[1:]):
        assert current["char_start"] < previous["char_end"]


def test_select_documents_only_eligible_with_content():
    documents = [
        _document("A-doc-001", "contenido válido"),
        _document("B-doc-001", "contenido válido", index_eligible=False),
        _document("C-doc-001", "   ", index_eligible=True),
    ]
    selected = _select_documents(documents)
    assert [row["document_id"] for row in selected] == ["A-doc-001"]


def test_run_prepare_writes_chunks_and_is_idempotent(tmp_path):
    paths = _paths_for(tmp_path)
    cfg = _cfg(chunk_tokens=100, overlap_tokens=10)
    documents = [
        _document("A-doc-001", "Texto A. " * 100),
        _document("B-doc-001", "Texto B. " * 100),
        _document("C-doc-001", "No entra. " * 100, index_eligible=False),
    ]
    manifest = {}

    chunks = _run_prepare(
        paths,
        cfg,
        manifest,
        documents=documents,
        documents_sha256="hash",
        force=False,
    )
    assert paths["chunks"].is_file()
    assert len(chunks) > 0
    assert {row["document_id"] for row in chunks} == {"A-doc-001", "B-doc-001"}
    first_generated = manifest["steps"]["prepare"]["generated_at"]

    again = _run_prepare(
        paths,
        cfg,
        manifest,
        documents=documents,
        documents_sha256="hash",
        force=False,
    )
    assert len(again) == len(chunks)
    # Reutiliza: no reescribe el paso.
    assert manifest["steps"]["prepare"]["generated_at"] == first_generated


def test_run_embed_caches_and_reuses_vectors(tmp_path, monkeypatch):
    paths = _paths_for(tmp_path)
    cfg = _cfg(chunk_tokens=100, overlap_tokens=10, embedding_model="fake-embed")
    documents = [_document("A-doc-001", "Texto de prueba. " * 120)]
    manifest = {}
    _run_prepare(
        paths,
        cfg,
        manifest,
        documents=documents,
        documents_sha256="hash",
        force=False,
    )

    calls: list[str] = []

    def fake_embed(client, model, text):
        calls.append(text)
        return [float(len(text)), 1.0, 2.0]

    monkeypatch.setattr("sources.index.index.ollama_embeddings", fake_embed)

    matrix, ids = _run_embed(paths, cfg, manifest, force=False)
    assert matrix.dtype == np.float32
    assert matrix.shape[0] == len(ids)
    # La caché deduplica fragmentos con el mismo hash de contenido.
    assert 0 < len(calls) <= len(ids)
    assert paths["chunk_ids"].is_file()
    assert paths["cache"].is_file()

    # Segunda ejecución: reutiliza embeddings, no vuelve a llamar al modelo.
    calls_before = len(calls)
    matrix2, ids2 = _run_embed(paths, cfg, manifest, force=False)
    assert len(calls) == calls_before
    assert matrix2.shape == matrix.shape
    assert ids2 == ids


def test_run_build_creates_index_and_metadata(tmp_path, monkeypatch):
    paths = _paths_for(tmp_path)
    cfg = _cfg(chunk_tokens=100, overlap_tokens=10, embedding_model="fake-embed")
    documents = [_document("A-doc-001", "Texto de prueba. " * 120)]
    manifest = {}
    _run_prepare(
        paths,
        cfg,
        manifest,
        documents=documents,
        documents_sha256="hash",
        force=False,
    )

    monkeypatch.setattr(
        "sources.index.index.ollama_embeddings",
        lambda client, model, text: [1.0, 0.0, 0.0],
    )
    matrix, ids = _run_embed(paths, cfg, manifest, force=False)
    meta = _run_build(paths, cfg, manifest, matrix=matrix, ids=ids, force=False)

    assert meta["vectors"] == len(ids)
    assert meta["dimension"] == 3
    assert paths["index_meta"].is_file()
    assert meta["chunk_ids"] == ids
    assert meta["metric"] in {"cosine", "l2"}
    if meta["index_path"]:
        assert Path(meta["index_path"]).is_file()
