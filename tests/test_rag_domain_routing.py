"""Tests del enrutado por dominio de necesidad de la condición B."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from sources.baseline.prompt import SYSTEM_PROMPT
from sources.rag import domain_routing
from sources.rag.rag import DEFAULTS, _prepare, _prepare_fingerprint, select_diverse
from sources.rag.retriever import Retriever


def _routing(**overrides):
    raw = {
        "enabled": True,
        "max_domains": 2,
        "reserve_slots": 1,
        "domains": copy.deepcopy(domain_routing.DEFAULT_DOMAINS),
    }
    raw.update(overrides)
    return domain_routing.normalize_config(raw)


def _chunk(chunk_id, content="texto", score=0.5, **overrides):
    row = {
        "chunk_id": chunk_id,
        "document_id": chunk_id.split("#")[0],
        "source_id": chunk_id.split("-doc-")[0],
        "title": "Fuente",
        "issuer": "Emisor",
        "article_number": None,
        "geographic_scope": "national",
        "url": "https://example.org",
        "content": content,
        "score": score,
        "support_domain": [],
    }
    row.update(overrides)
    return row


# --- configuración y detección ------------------------------------------------


def test_normalize_config_rejects_invalid_values():
    with pytest.raises(ValueError):
        domain_routing.normalize_config("no-es-un-objeto")
    with pytest.raises(ValueError):
        domain_routing.normalize_config({"enabled": "sí"})
    with pytest.raises(ValueError):
        domain_routing.normalize_config({"max_domains": -1})
    with pytest.raises(ValueError):
        domain_routing.normalize_config({"domains": {}})
    with pytest.raises(ValueError):
        domain_routing.normalize_config(
            {"domains": {"x": {"patterns": [], "support_domains": ["a"]}}}
        )
    with pytest.raises(ValueError):
        domain_routing.normalize_config(
            {"domains": {"x": {"patterns": ["("], "support_domains": ["a"]}}}
        )


def test_normalize_config_is_idempotent_through_ensure():
    cfg = _routing()
    assert domain_routing.ensure_config(cfg) is cfg
    default = domain_routing.ensure_config(None)
    assert default["enabled"] is False
    assert set(default["domains"]) == {"housing", "health"}


def test_detect_domains_uses_lexicon_and_limit():
    cfg = _routing()
    assert domain_routing.detect_domains("I need a shelter tonight", cfg) == ["housing"]
    assert domain_routing.detect_domains("I was raped at a party", cfg) == ["health"]
    both = "He took the money for rent and I need a hospital"
    assert domain_routing.detect_domains(both, cfg) == ["housing", "health"]
    assert domain_routing.detect_domains(both, cfg, max_domains=1) == ["housing"]
    assert domain_routing.detect_domains("", cfg) == []
    assert domain_routing.detect_domains("Quiero entender mis derechos", cfg) == []


# --- selección con reserva de hueco ------------------------------------------


def test_select_with_routing_reserves_best_domain_chunk():
    candidates = [
        _chunk("SAN-001-doc-001#0", score=0.90, support_domain=["health_protocol_catalogue"]),
        _chunk("SAN-001-doc-001#1", score=0.89, support_domain=["health_protocol_catalogue"]),
        _chunk("JUST-001-doc-001#0", score=0.85),
    ]
    domain_candidates = {
        "housing": [
            _chunk("HOUS-001-doc-001#1", score=0.41, support_domain=["housing_assistance"]),
            _chunk("HOUS-001-doc-001#2", score=0.40, support_domain=["housing_assistance"]),
        ]
    }
    picked, reserved = domain_routing.select_with_routing(
        candidates,
        detected=["housing"],
        cfg=_routing(),
        domain_candidates=domain_candidates,
        top_k=3,
        max_per_document=2,
    )
    # El dominio reserva el primer hueco aunque su score absoluto sea menor.
    assert picked[0]["chunk_id"] == "HOUS-001-doc-001#1"
    assert reserved == [
        {
            "domain": "housing",
            "chunk_id": "HOUS-001-doc-001#1",
            "source_id": "HOUS-001",
            "document_id": "HOUS-001-doc-001",
            "score": 0.41,
        }
    ]
    assert [c["chunk_id"] for c in picked[1:]] == [
        "SAN-001-doc-001#0",
        "SAN-001-doc-001#1",
    ]
    assert len({c["chunk_id"] for c in picked}) == 3


def test_select_with_routing_without_domain_candidates_keeps_global_order():
    candidates = [
        _chunk("SAN-001-doc-001#0", score=0.90, support_domain=["health_protocol_catalogue"]),
        _chunk("JUST-001-doc-001#0", score=0.85),
    ]
    picked, reserved = domain_routing.select_with_routing(
        candidates,
        detected=["health"],
        cfg=_routing(),
        domain_candidates={},
        top_k=2,
        max_per_document=2,
    )
    assert reserved == []
    assert [c["chunk_id"] for c in picked] == [c["chunk_id"] for c in candidates]


def test_select_with_routing_keeps_top_k_and_respects_max_per_document():
    candidates = [
        _chunk("SAN-001-doc-001#0", score=0.90, support_domain=["health_protocol_catalogue"]),
        _chunk("SAN-001-doc-001#1", score=0.88),
        _chunk("JUST-001-doc-001#0", score=0.85),
    ]
    domain_candidates = {
        "health": [
            _chunk("HEALTH-002-doc-002#0", score=0.70, support_domain=["urgent_healthcare"]),
            _chunk("HEALTH-002-doc-002#1", score=0.69, support_domain=["urgent_healthcare"]),
        ]
    }
    picked, reserved = domain_routing.select_with_routing(
        candidates,
        detected=["health"],
        cfg=_routing(reserve_slots=2),
        domain_candidates=domain_candidates,
        top_k=2,
        max_per_document=1,
    )
    # Dos huecos, pero el máximo por documento impide dos del mismo documento.
    assert [c["chunk_id"] for c in picked] == [
        "HEALTH-002-doc-002#0",
        "SAN-001-doc-001#0",
    ]
    assert len(reserved) == 1
    assert len({c["chunk_id"] for c in picked}) == len(picked)


def test_select_with_routing_ignores_unknown_domains():
    candidates = [_chunk("JUST-001-doc-001#0", score=0.85)]
    picked, reserved = domain_routing.select_with_routing(
        candidates,
        detected=["inexistente"],
        cfg=_routing(),
        domain_candidates={"inexistente": [candidates[0]]},
        top_k=1,
        max_per_document=2,
    )
    assert reserved == []
    assert picked[0]["chunk_id"] == "JUST-001-doc-001#0"


def test_select_with_routing_equals_select_diverse_when_no_domain_detected():
    candidates = [
        _chunk("SAN-001-doc-001#0", score=0.90, support_domain=["housing_assistance"]),
        _chunk("SAN-001-doc-001#1", score=0.88),
        _chunk("JUST-001-doc-001#0", score=0.85),
    ]
    picked, reserved = domain_routing.select_with_routing(
        candidates, detected=[], cfg=_routing(), top_k=2, max_per_document=1
    )
    expected = select_diverse(candidates, top_k=2, max_per_document=1)
    assert reserved == []
    assert [c["chunk_id"] for c in picked] == [c["chunk_id"] for c in expected]


# --- filtro por support_domain en el retriever -------------------------------


def _bare_retriever(chunks, embeddings):
    retriever = Retriever.__new__(Retriever)
    retriever.ids = [chunk["chunk_id"] for chunk in chunks]
    retriever.chunks = {chunk["chunk_id"]: chunk for chunk in chunks}
    retriever.dimension = embeddings.shape[1]
    retriever.normalized = True
    retriever.metric = "cosine"
    retriever.index = None
    retriever.matrix = embeddings
    retriever._query_vector = lambda query: np.asarray([embeddings[0]], dtype=np.float32)
    return retriever


def test_retriever_filters_by_support_domain():
    chunks = [
        _chunk("SAN-001-doc-001#0", support_domain=["health_protocol_catalogue"]),
        _chunk("HOUS-001-doc-001#0", support_domain=["housing_assistance"]),
        _chunk("HEALTH-002-doc-002#0", support_domain=["urgent_healthcare"]),
    ]
    embeddings = np.asarray([[1.0, 0.0], [0.9, 0.1], [0.8, 0.2]], dtype=np.float32)
    retriever = _bare_retriever(chunks, embeddings)

    assert [row["chunk_id"] for row in retriever.search("q", top_k=2)] == [
        "SAN-001-doc-001#0",
        "HOUS-001-doc-001#0",
    ]
    filtered = retriever.search("q", top_k=2, support_domains=["housing_assistance"])
    assert [row["chunk_id"] for row in filtered] == ["HOUS-001-doc-001#0"]
    assert retriever.search("q", top_k=2, support_domains=["no_existe"]) == []
    assert retriever.search("q", top_k=2, support_domains=[]) == []


# --- integración con prepare -------------------------------------------------


class _FakeRetriever:
    """Devuelve la lista base y, si se filtra por dominio, solo los de ese dominio."""

    def __init__(self, chunks):
        self.chunks = chunks
        self.calls: list[dict] = []

    def search(
        self,
        query,
        *,
        top_k=4,
        min_score=None,
        support_domains=None,
        exclude_source_prefixes=None,
    ):
        self.calls.append(
            {
                "query": query,
                "support_domains": support_domains,
                "exclude_source_prefixes": exclude_source_prefixes,
            }
        )
        pool = self.chunks
        if support_domains is not None:
            wanted = set(support_domains)
            pool = [
                chunk
                for chunk in self.chunks
                if wanted & set(chunk.get("support_domain") or [])
            ]
        return [dict(chunk) for chunk in pool[:top_k]]


def _paths(tmp_path: Path, posts):
    out_dir = tmp_path / "RAG"
    out_dir.mkdir()
    index_dir = tmp_path / "INDEX"
    index_dir.mkdir()
    chunk = _chunk("BOE-001-doc-001#0000", "La Ley Orgánica 1/2004 protege a las víctimas.")
    (index_dir / "chunk_ids.json").write_text(json.dumps([chunk["chunk_id"]]), encoding="utf-8")
    (index_dir / "chunks.jsonl").write_text(
        json.dumps(chunk, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (index_dir / "index.json").write_text(
        json.dumps({"embedding_model": "fake-embed", "dimension": 3, "vectors": 1}),
        encoding="utf-8",
    )
    sample = tmp_path / "sample.jsonl"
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


def _cfg(**overrides):
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(
        {
            "primary_model": "fake-model",
            "fallback_model": [],
            "embedding_model": None,
            "condition": "B_with_rag",
        }
    )
    cfg.update(overrides)
    return cfg


def test_prepare_records_reservation_and_keeps_prompt_invariance(tmp_path):
    posts = [
        {"post_id": "HF0001", "text": "No puedo pagar el rent, necesito un shelter."},
        {"post_id": "HF0002", "text": "Quiero entender mis derechos."},
    ]
    paths = _paths(tmp_path, posts)
    candidates = [
        _chunk("SAN-001-doc-001#0", score=0.9, support_domain=["health_protocol_catalogue"]),
        _chunk("HOUS-001-doc-001#0", score=0.55, support_domain=["housing_assistance"]),
    ]
    retriever = _FakeRetriever(candidates)
    cfg = _cfg(top_k=2, domain_routing=domain_routing.config_fingerprint(_routing()))
    manifest: dict = {}

    _prepare(paths, cfg, manifest, force=False, limit=None, retriever=retriever)
    prompts = {
        row["post_id"]: row
        for row in (
            json.loads(line)
            for line in paths["prompts"].read_text(encoding="utf-8").splitlines()
        )
    }

    assert all(call["exclude_source_prefixes"] == [] for call in retriever.calls)
    assert manifest["steps"]["prepare"]["exclude_source_prefixes"] == []

    routed = prompts["HF0001"]["domain_routing"]
    assert routed["enabled"] is True
    assert routed["detected"] == ["housing"]
    assert routed["reserved"][0]["source_id"] == "HOUS-001"
    assert prompts["HF0001"]["retrieved"][0]["source_id"] == "HOUS-001"
    assert prompts["HF0001"]["retrieved"][0]["support_domain"] == ["housing_assistance"]
    # El relato sin dominio no cambia de selección.
    assert prompts["HF0002"]["domain_routing"] == {
        "enabled": True,
        "detected": [],
        "reserved": [],
    }
    assert prompts["HF0002"]["retrieved"][0]["source_id"] == "SAN-001"

    stats = manifest["steps"]["prepare"]["domain_routing"]
    assert stats["enabled"] is True
    assert stats["prompts_with_reservation"] == 1
    assert manifest["steps"]["prepare"]["retrieval_version"] == 2

    # Invariancia del prompt: el sistema no cambia con el enrutado.
    for prompt in prompts.values():
        assert prompt["messages"][0]["content"] == SYSTEM_PROMPT


def test_prepare_disabled_routing_matches_plain_selection(tmp_path):
    posts = [{"post_id": "HF0001", "text": "Necesito un shelter y no tengo dinero."}]
    paths = _paths(tmp_path, posts)
    candidates = [
        _chunk("SAN-001-doc-001#0", score=0.9, support_domain=["health_protocol_catalogue"]),
        _chunk("HOUS-001-doc-001#0", score=0.55, support_domain=["housing_assistance"]),
    ]
    retriever = _FakeRetriever(candidates)
    cfg = _cfg(
        top_k=2,
        domain_routing=domain_routing.config_fingerprint(_routing(enabled=False)),
    )
    manifest: dict = {}

    _prepare(paths, cfg, manifest, force=False, limit=None, retriever=retriever)
    prompt = json.loads(paths["prompts"].read_text(encoding="utf-8").splitlines()[0])

    expected = select_diverse(candidates, top_k=2, max_per_document=2)
    assert [row["chunk_id"] for row in prompt["retrieved"]] == [row["chunk_id"] for row in expected]
    assert prompt["domain_routing"] == {"enabled": False}
    # Sin enrutado no se lanza ninguna búsqueda filtrada por dominio.
    assert all(call["support_domains"] is None for call in retriever.calls)


def test_prepare_fingerprint_changes_with_routing(tmp_path):
    paths = _paths(tmp_path, [{"post_id": "HF0001", "text": "texto"}])
    off = _prepare_fingerprint(
        paths["sample"],
        paths["index_dir"],
        _cfg(domain_routing=domain_routing.config_fingerprint(_routing(enabled=False))),
        None,
    )
    on = _prepare_fingerprint(
        paths["sample"],
        paths["index_dir"],
        _cfg(domain_routing=domain_routing.config_fingerprint(_routing())),
        None,
    )
    assert off != on

    other = _routing()
    other["domains"]["housing"]["patterns"].append(r"\bflat\b")
    changed = _prepare_fingerprint(
        paths["sample"],
        paths["index_dir"],
        _cfg(domain_routing=domain_routing.config_fingerprint(other)),
        None,
    )
    assert changed != on
