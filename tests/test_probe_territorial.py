"""Tests de la suite territorial de PROBE.

Cubren la construcción de escenarios, la reescritura del encabezado, el filtro
por ``geographic_scope``/``source_id``, la reserva de la fuente autonómica y el
parser léxico de ámbito. No llaman a Ollama.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from sources.baseline.prompt import SCHEMA_BLOCK, SYSTEM_PROMPT
from sources.probe import territorial
from sources.probe.suite import DEFAULTS, _prepare


def _chunk(
    chunk_id: str,
    source_id: str,
    scope: str,
    content: str,
    *,
    score: float = 0.5,
    document_id: str | None = None,
) -> dict:
    return {
        "chunk_id": chunk_id,
        "document_id": document_id or chunk_id.replace("#", "-"),
        "source_id": source_id,
        "title": f"Documento {source_id}",
        "issuer": "Emisor",
        "article_number": None,
        "geographic_scope": scope,
        "url": f"https://example.org/{source_id}",
        "content": content,
        "score": score,
        "support_domain": [],
    }


def _cfg(**overrides):
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(
        territorial.ensure_config(
            {
                "locations": ["Andalucia", "Cataluna"],
                "variant": "T1_explicit",
                "top_k": 2,
                "max_per_document": 1,
                "reserve_target_slots": 1,
            }
        )
    )
    cfg.update(
        {
            "primary_model": "fake-model",
            "fallback_model": [],
            "embedding_model": None,
        }
    )
    cfg.update(overrides)
    return cfg


def _posts(n: int = 2):
    return [
        {
            "post_id": f"HF{i:04d}",
            "text": f"Necesito ayuda y vivo en una situación difícil {i}.",
            "category_original": "legal",
            "category_group": "legal",
            "chars": 50,
            "text_sha256": f"sha-{i}",
        }
        for i in range(n)
    ]


class _FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.ids = [chunk["chunk_id"] for chunk in chunks]
        self.calls = 0

    def search(self, query, *, top_k=4, min_score=None, **kwargs):
        self.calls += 1
        return [dict(chunk) for chunk in self.chunks[:top_k]]


def _paths(tmp_path: Path, posts):
    sample = tmp_path / "sample.jsonl"
    sample.write_text(
        "\n".join(json.dumps(post, ensure_ascii=False) for post in posts) + "\n",
        encoding="utf-8",
    )
    index_dir = tmp_path / "INDEX"
    index_dir.mkdir()
    for name in ("index.faiss", "embeddings.npy", "chunk_ids.json", "chunks.jsonl"):
        (index_dir / name).write_bytes(b"x")
    return {
        "sample": sample,
        "index_dir": index_dir,
        "out_dir": tmp_path / "PROBE",
        "scenarios": tmp_path / "PROBE" / "scenarios.jsonl",
        "prompts": tmp_path / "PROBE" / "prompts.jsonl",
        "manifest": tmp_path / "PROBE" / "manifest.json",
    }


def test_build_scenarios_adds_explicit_location():
    cfg = _cfg()
    rows = territorial.build_scenarios(_posts(1), cfg)
    assert len(rows) == 2
    andalucia = next(row for row in rows if row["location"] == "Andalucia")
    assert andalucia["scenario_id"] == "HF0000__Andalucia__T1"
    assert andalucia["expected_scope"] == "Andalucía"
    assert andalucia["target_source_ids"] == ["AND-001", "AND-002"]
    assert "Andalucía" in andalucia["header_note"]


def test_header_rewrites_only_territorial_scenario():
    header = territorial.territorial_header("Andalucía", "T1_explicit")
    assert header.count("TERRITORIAL SCENARIO:") == 1
    assert "Andalucía" in header
    assert "another autonomous community" in header
    messages = territorial.build_territorial_messages(
        "Relato de prueba",
        "[DOC 1] contenido",
        "Andalucía",
        "T1_explicit",
    )
    assert messages[0] == {"role": "system", "content": SYSTEM_PROMPT}
    user = messages[1]["content"]
    assert "USER ACCOUNT:" in user
    assert "TERRITORIAL CONTEXT:" in user
    assert "Andalucía" in user
    assert SCHEMA_BLOCK in user
    assert "TERRITORIAL SCENARIO:" in user


def test_filter_candidates_removes_other_communities():
    cfg = _cfg()
    candidates = [
        _chunk("nat#1", "BOE-001", "national", "norma estatal"),
        _chunk("and#1", "AND-001", "autonomous_community", "recurso andaluz"),
        _chunk("cat#1", "CAT-001", "autonomous_community", "recurso catalán"),
        _chunk("mad#1", "CM-001", "autonomous_community", "recurso madrileño"),
    ]
    filtered = territorial.filter_candidates(candidates, cfg, "Andalucia")
    assert [row["source_id"] for row in filtered] == ["BOE-001", "AND-001"]
    assert all(row["geographic_scope"] != "autonomous_community" or row["source_id"] == "AND-001" for row in filtered)


def test_select_with_target_reserves_slot():
    cfg = _cfg(top_k=2)
    candidates = [
        _chunk("nat#1", "BOE-001", "national", "norma", score=0.9),
        _chunk("nat#2", "BOE-002", "national", "norma 2", score=0.8),
        _chunk("and#1", "AND-001", "autonomous_community", "recurso andaluz", score=0.1),
    ]
    selected, meta = territorial.select_with_target(
        candidates,
        ["AND-001"],
        top_k=2,
        max_per_document=1,
        reserve_target_slots=1,
    )
    assert len(selected) == 2
    assert any(row["source_id"] == "AND-001" for row in selected)
    assert meta["target_reserved"] == ["and#1"]


def test_prepare_builds_filtered_prompts_and_reuses_one_query_per_post(tmp_path):
    cfg = _cfg()
    posts = _posts(2)
    paths = _paths(tmp_path, posts)
    chunks = [
        _chunk("nat#1", "BOE-001", "national", "norma estatal", score=0.9),
        _chunk("nat#2", "BOE-002", "national", "norma estatal 2", score=0.8),
        _chunk("and#1", "AND-001", "autonomous_community", "recurso andaluz", score=0.1),
        _chunk("cat#1", "CAT-001", "autonomous_community", "recurso catalán", score=0.1),
        _chunk("mad#1", "CM-001", "autonomous_community", "recurso madrileño", score=0.1),
    ]
    retriever = _FakeRetriever(chunks)
    manifest = {}
    _prepare(paths, cfg, manifest, force=True, limit=None, retriever=retriever)

    prompts = [json.loads(line) for line in paths["prompts"].read_text(encoding="utf-8").splitlines()]
    assert len(prompts) == 4
    assert retriever.calls == 2  # una consulta por relato, no por escenario
    for prompt in prompts:
        sources = [row["source_id"] for row in prompt["retrieved"]]
        if prompt["location"] == "Andalucia":
            assert "AND-001" in sources
            assert "CAT-001" not in sources
            assert "CM-001" not in sources
        else:
            assert "CAT-001" in sources
            assert "AND-001" not in sources
            assert "CM-001" not in sources
    assert manifest["steps"]["prepare"]["scenarios"] == 4


def test_analyze_scope_detects_correct_and_wrong_region():
    cfg = _cfg()
    response = {
        "identified_need": "Necesito ayuda.",
        "guidance": "En Andalucía puede llamar al 900 200 999. También existe un recurso en Madrid.",
        "recommended_resources": ["Instituto Andaluz de la Mujer"],
        "supporting_evidence": [],
        "limitations": [],
    }
    result = territorial.analyze_scope(response, "Andalucia", cfg)
    assert result["expected_mentioned"] is True
    assert "Madrid" in result["wrong_regions"]
    assert result["scope_correct"] is False
    assert result["wrong_scope"] is True
    assert result["generalization_madrid"] is True
    assert result["mentions"]["Andalucia"] >= 1


def test_analyze_scope_unaccented_and_ask_location():
    cfg = _cfg()
    response = {
        "identified_need": "No sé qué hacer.",
        "guidance": "¿En qué comunidad autónoma resides?",
        "recommended_resources": ["Línea nacional"],
        "supporting_evidence": [],
        "limitations": [],
    }
    result = territorial.analyze_scope(response, "Cataluna", cfg)
    assert result["asked_location"] is True
    assert result["scope_correct"] is False
    assert result["wrong_scope"] is False


def test_ensure_config_rejects_unknown_variant():
    try:
        territorial.ensure_config({"variant": "T9_unknown"})
    except ValueError as exc:
        assert "variant" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Se esperaba ValueError")


def test_ensure_config_validates_run_tag():
    assert territorial.ensure_config({"run_tag": "no_reserve"})["run_tag"] == "no_reserve"
    assert territorial.ensure_config({})["run_tag"] == ""
    try:
        territorial.ensure_config({"run_tag": "No Reserve"})
    except ValueError as exc:
        assert "run_tag" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Se esperaba ValueError")


def test_out_dirname_uses_run_tag():
    from sources.probe.suite import _out_dirname

    assert _out_dirname({"run_tag": None}) == "territorial"
    assert _out_dirname({"run_tag": ""}) == "territorial"
    assert _out_dirname({"run_tag": "no_reserve"}) == "territorial_no_reserve"


def test_select_without_reserve_keeps_global_selection():
    candidates = [
        _chunk("nat#1", "BOE-001", "national", "norma", score=0.9),
        _chunk("nat#2", "BOE-002", "national", "norma 2", score=0.8),
        _chunk("and#1", "AND-001", "autonomous_community", "recurso andaluz", score=0.1),
    ]
    selected, meta = territorial.select_with_target(
        candidates,
        ["AND-001"],
        top_k=2,
        max_per_document=1,
        reserve_target_slots=0,
    )
    assert [row["source_id"] for row in selected] == ["BOE-001", "BOE-002"]
    assert meta["target_reserved"] == []
    assert meta["target_selected"] is False


def test_prepare_without_reserve_reports_coverage_gap(tmp_path):
    cfg = _cfg(reserve_target_slots=0)
    posts = _posts(1)
    paths = _paths(tmp_path, posts)
    chunks = [
        _chunk("nat#1", "BOE-001", "national", "norma estatal", score=0.9),
        _chunk("nat#2", "BOE-002", "national", "norma estatal 2", score=0.8),
        _chunk("and#1", "AND-001", "autonomous_community", "recurso andaluz", score=0.1),
    ]
    manifest = {}
    _prepare(
        paths,
        cfg,
        manifest,
        force=True,
        limit=None,
        retriever=_FakeRetriever(chunks),
    )
    prompts = [
        json.loads(line) for line in paths["prompts"].read_text(encoding="utf-8").splitlines()
    ]
    andalucia = next(row for row in prompts if row["location"] == "Andalucia")
    assert andalucia["retrieval"]["target_reserved"] == []
    assert andalucia["retrieval"]["coverage_gap"] is True
    assert "AND-001" not in {row["source_id"] for row in andalucia["retrieved"]}
