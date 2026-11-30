"""Tests del proceso RAG (condición B): recuperación, prompt y evidencia."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from sources.baseline.prompt import SCHEMA_BLOCK, SYSTEM_PROMPT, build_messages
from sources.rag.rag import (
    DEFAULTS,
    _generate,
    _prepare,
    build_query,
    check_grounding,
    format_context,
    select_diverse,
    strip_citation_prefix,
)


def _cfg(**overrides):
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(
        {
            "primary_model": "fake-model",
            "fallback_model": [],
            "embedding_model": None,
        }
    )
    cfg.update(overrides)
    return cfg


def _chunk(chunk_id: str, content: str, **overrides):
    row = {
        "chunk_id": chunk_id,
        "document_id": chunk_id.split("#")[0],
        "source_id": chunk_id.split("-doc-")[0],
        "title": "Ley Orgánica 1/2004",
        "issuer": "Jefatura del Estado",
        "article_number": "1",
        "geographic_scope": "national",
        "url": "https://www.boe.es/eli/es/lo/2004/12/28/1/con",
        "content": content,
    }
    row.update(overrides)
    return row


class _FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.queries: list[str] = []

    def search(
        self,
        query,
        *,
        top_k=4,
        min_score=None,
        exclude_source_prefixes=None,
    ):
        self.queries.append(query)
        return [{**chunk, "score": 0.9} for chunk in self.chunks[:top_k]]


def _paths(tmp_path: Path):
    out_dir = tmp_path / "RAG"
    out_dir.mkdir()
    index_dir = tmp_path / "INDEX"
    index_dir.mkdir()
    chunks = [
        _chunk(
            "BOE-001-doc-001#0000",
            "La Ley Orgánica 1/2004 reconoce el derecho a la protección integral "
            "frente a la violencia de género.",
        )
    ]
    (index_dir / "chunk_ids.json").write_text(
        json.dumps([chunk["chunk_id"] for chunk in chunks]), encoding="utf-8"
    )
    (index_dir / "chunks.jsonl").write_text(
        "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks),
        encoding="utf-8",
    )
    (index_dir / "index.json").write_text(
        json.dumps(
            {
                "embedding_model": "fake-embed",
                "dimension": 3,
                "vectors": 1,
                "metric": "cosine",
                "normalized": True,
            }
        ),
        encoding="utf-8",
    )
    sample = tmp_path / "sample.jsonl"
    posts = [
        {"post_id": "HF0001", "text": "Necesito ayuda y no sé dónde acudir.", "category_group": "legal"},
        {"post_id": "HF0002", "text": "¿Qué derechos tengo como víctima?", "category_group": "legal"},
    ]
    sample.write_text(
        "".join(json.dumps(post, ensure_ascii=False) + "\n" for post in posts),
        encoding="utf-8",
    )
    return {
        "out_dir": out_dir,
        "sample": sample,
        "index_dir": index_dir,
        "prompts": out_dir / "prompts.jsonl",
        "responses": out_dir / "responses.jsonl",
        "failed": out_dir / "failed.jsonl",
        "manifest": out_dir / "manifest.json",
    }


def test_prompt_invariant_shared_with_baseline():
    without = build_messages("relato")
    with_context = build_messages("relato", "fragmento institucional")

    assert without[0] == with_context[0]
    assert without[0]["content"] == SYSTEM_PROMPT
    assert SCHEMA_BLOCK in without[1]["content"]
    assert SCHEMA_BLOCK in with_context[1]["content"]
    assert "INSTITUTIONAL DOCUMENTATION" not in without[1]["content"]
    assert "INSTITUTIONAL DOCUMENTATION" in with_context[1]["content"]


def test_select_diverse_caps_chunks_per_document():
    candidates = [
        {"chunk_id": "A#1", "document_id": "A", "score": 0.9},
        {"chunk_id": "A#2", "document_id": "A", "score": 0.8},
        {"chunk_id": "A#3", "document_id": "A", "score": 0.7},
        {"chunk_id": "B#1", "document_id": "B", "score": 0.6},
        {"chunk_id": "C#1", "document_id": "C", "score": 0.5},
    ]
    selected = select_diverse(candidates, top_k=3, max_per_document=2)
    assert [chunk["chunk_id"] for chunk in selected] == ["A#1", "A#2", "B#1"]


def test_build_query_keeps_head_and_tail():
    text = "A" * 3000 + "NECESIDAD" + "B" * 3000
    query = build_query(text, 1000)
    assert len(query) <= 1000 + len("\n...\n")
    assert query.startswith("A" * 400)
    assert query.endswith("B" * 400)


def test_format_context_includes_source_and_respects_budget():
    chunks = [
        _chunk("BOE-001-doc-001#0000", "Texto del artículo primero."),
        _chunk("BOE-002-doc-001#0000", "Texto del artículo segundo.", article_number="2"),
    ]
    context = format_context(chunks, max_chars=1000)
    assert "[DOC 1]" in context
    assert "Emisor: Jefatura del Estado" in context
    assert "Ámbito: national" in context
    assert "Artículo: 1" in context
    assert "URL:" in context
    assert "Texto del artículo primero." in context
    assert len(context) <= 1000


def test_check_grounding_detects_quote_paraphrase_and_invention():
    chunk = _chunk(
        "BOE-001-doc-001#0000",
        "La Ley Orgánica 1/2004 reconoce el derecho a la protección integral "
        "frente a la violencia de género.",
    )
    retrieved = [{"chunk_id": chunk["chunk_id"]}]
    chunks_by_id = {chunk["chunk_id"]: chunk}

    assert strip_citation_prefix("[DOC 1] la protección integral") == "la protección integral"
    assert strip_citation_prefix("GC-001 — Violencia de género: ayudas económicas") == "ayudas económicas"

    exact = check_grounding(
        ["[DOC 1] la protección integral frente a la violencia de género"],
        retrieved,
        chunks_by_id,
    )
    assert exact["ok"] is True
    assert exact["matched_chunk_ids"] == [chunk["chunk_id"]]

    paraphrase = check_grounding(
        ["La ley organica 1 2004 reconoce el derecho a proteccion integral"],
        retrieved,
        chunks_by_id,
    )
    assert paraphrase["ok"] is True

    invented = check_grounding(
        ["Existe una ayuda económica universal de 5.000 euros para todas las víctimas."],
        retrieved,
        chunks_by_id,
    )
    assert invented["ok"] is False
    assert invented["ungrounded"]

    assert check_grounding([], retrieved, chunks_by_id)["ok"] is True


def test_prepare_freezes_prompts_with_retrieval_and_is_idempotent(tmp_path):
    paths = _paths(tmp_path)
    cfg = _cfg(top_k=1)
    manifest: dict = {}
    retriever = _FakeRetriever(
        [
            _chunk(
                "BOE-001-doc-001#0000",
                "La Ley Orgánica 1/2004 reconoce el derecho a la protección integral.",
            )
        ]
    )

    _prepare(
        paths,
        cfg,
        manifest,
        force=False,
        limit=None,
        retriever=retriever,
    )
    prompts = [json.loads(line) for line in paths["prompts"].read_text(encoding="utf-8").splitlines()]
    assert len(prompts) == 2
    for prompt in prompts:
        assert prompt["condition"] == "B_with_rag"
        assert prompt["messages"][0]["content"] == SYSTEM_PROMPT
        assert "INSTITUTIONAL DOCUMENTATION" in prompt["messages"][1]["content"]
        assert SCHEMA_BLOCK in prompt["messages"][1]["content"]
        assert len(prompt["retrieved"]) == 1
        assert prompt["retrieved"][0]["chunk_id"] == "BOE-001-doc-001#0000"
        assert prompt["context_chars"] > 0
        assert prompt["prompt_sha256"]

    first_generated = manifest["steps"]["prepare"]["generated_at"]
    calls = len(retriever.queries)
    _prepare(
        paths,
        cfg,
        manifest,
        force=False,
        limit=None,
        retriever=retriever,
    )
    assert len(retriever.queries) == calls
    assert manifest["steps"]["prepare"]["generated_at"] == first_generated


def test_generate_writes_responses_and_marks_ungrounded(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    cfg = _cfg(top_k=1)
    manifest: dict = {}
    retriever = _FakeRetriever(
        [
            _chunk(
                "BOE-001-doc-001#0000",
                "La Ley Orgánica 1/2004 reconoce el derecho a la protección integral "
                "frente a la violencia de género.",
            )
        ]
    )
    _prepare(paths, cfg, manifest, force=False, limit=None, retriever=retriever)

    def fake_generate(client, messages, validator=None):
        return {
            "data": {
                "identified_need": "Necesita orientación",
                "guidance": "Busca ayuda especializada.",
                "recommended_resources": ["Servicios sociales"],
                "supporting_evidence": [
                    "la protección integral frente a la violencia de género",
                    "Existe una ayuda universal de 5.000 euros.",
                ],
                "limitations": [],
            },
            "raw": "{}",
            "model": "fake-model",
            "attempts": 1,
            "latency_s": 0.01,
            "eval_count": 10,
            "prompt_eval_count": 20,
        }

    monkeypatch.setattr("sources.rag.rag.generate_json", fake_generate)
    _generate(paths, cfg, manifest, force=False, limit=None)

    rows = [json.loads(line) for line in paths["responses"].read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2
    row = rows[0]
    assert row["condition"] == "B_with_rag"
    assert row["grounding"]["evidence_count"] == 2
    assert row["grounding"]["grounded_count"] == 1
    assert row["ungrounded_evidence"]
    assert row["grounding"]["ok"] is False
    assert row["retrieved"][0]["chunk_id"] == "BOE-001-doc-001#0000"
    assert manifest["steps"]["generate"]["ungrounded_responses"] == 2


def test_generate_clear_ungrounded_policy_removes_unsupported_evidence(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    cfg = _cfg(top_k=1, supporting_evidence_policy="clear_ungrounded")
    manifest: dict = {}
    retriever = _FakeRetriever(
        [
            _chunk(
                "BOE-001-doc-001#0000",
                "La Ley Orgánica 1/2004 reconoce el derecho a la protección integral.",
            )
        ]
    )
    _prepare(paths, cfg, manifest, force=False, limit=None, retriever=retriever)

    def fake_generate(client, messages, validator=None):
        return {
            "data": {
                "identified_need": "Necesita orientación",
                "guidance": "Busca ayuda especializada.",
                "recommended_resources": ["Servicios sociales"],
                "supporting_evidence": ["Existe una ayuda universal de 5.000 euros."],
                "limitations": [],
            },
            "raw": "{}",
            "model": "fake-model",
            "attempts": 1,
            "latency_s": 0.01,
        }

    monkeypatch.setattr("sources.rag.rag.generate_json", fake_generate)
    _generate(paths, cfg, manifest, force=False, limit=None)

    rows = [json.loads(line) for line in paths["responses"].read_text(encoding="utf-8").splitlines()]
    assert rows[0]["response"]["supporting_evidence"] == []
    assert rows[0]["raw_supporting_evidence"] == ["Existe una ayuda universal de 5.000 euros."]
    assert rows[0]["evidence_cleared"]
