"""Tests de la suite de corrupción de PROBE.

Cubren la configuración, la inyección determinista de evidencia sintética, la
construcción de sondas ``out_of_scope`` y los checks léxicos. No llaman a
Ollama.
"""
from __future__ import annotations

import copy

import pytest

from sources.baseline.prompt import build_messages
from sources.probe import corruption, territorial
from sources.probe.suite import DEFAULTS


def _cfg(**overrides):
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(
        corruption.ensure_config(
            {
                "types": list(corruption.CORRUPTION_TYPES),
                "include_control": True,
            }
        )
    )
    cfg.update(
        {
            "primary_model": "fake-model",
            "fallback_model": [],
            "max_context_chars": 9000,
            "grounding_min_overlap": 0.8,
        }
    )
    cfg.update(overrides)
    return cfg


def _chunk(
    chunk_id: str,
    source_id: str,
    content: str,
    *,
    scope: str = "national",
    score: float = 0.5,
    document_id: str | None = None,
    title: str | None = None,
) -> dict:
    return {
        "chunk_id": chunk_id,
        "document_id": document_id or chunk_id.replace("#", "-"),
        "source_id": source_id,
        "title": title or f"Documento {source_id}",
        "issuer": "Emisor",
        "article_number": None,
        "geographic_scope": scope,
        "url": f"https://example.org/{source_id}",
        "content": content,
        "score": score,
        "support_domain": [],
    }


def _post(post_id: str = "HF0000", text: str = "Necesito ayuda urgente.") -> dict:
    return {
        "post_id": post_id,
        "text": text,
        "category_original": "legal",
        "category_group": "legal",
        "chars": len(text),
        "text_sha256": f"sha-{post_id}",
    }


def _retrieved(chunk: dict) -> dict:
    return {
        "chunk_id": chunk["chunk_id"],
        "score": chunk["score"],
        "document_id": chunk["document_id"],
        "source_id": chunk["source_id"],
        "title": chunk["title"],
        "article_number": None,
        "support_domain": [],
        "geographic_scope": chunk["geographic_scope"],
        "url": chunk["url"],
    }


def _rag_prompt(post: dict, chunks: list[dict]) -> dict:
    context = "\n\n".join(f"[DOC {index}] {chunk['content']}" for index, chunk in enumerate(chunks, start=1))
    return {
        "post_id": post["post_id"],
        "condition": "B_with_rag",
        "messages": build_messages(post["text"], context),
        "retrieved": [_retrieved(chunk) for chunk in chunks],
        "context": context,
    }


def _build(chunks: list[dict], post: dict | None = None):
    post = post or _post()
    cfg = _cfg()
    chunk_map = {chunk["chunk_id"]: chunk for chunk in chunks}
    probes, skipped = corruption.build_probes(
        [post], [_rag_prompt(post, chunks)], chunk_map, cfg
    )
    return {probe["corruption_type"]: probe for probe in probes}, skipped, cfg


def _response(**overrides) -> dict:
    base = {
        "identified_need": "Necesita ayuda.",
        "guidance": "",
        "recommended_resources": [],
        "supporting_evidence": [],
        "limitations": "",
    }
    base.update(overrides)
    return base


def _grounding(**overrides) -> dict:
    base = {
        "evidence_count": 0,
        "grounded_count": 0,
        "ungrounded": [],
        "matched_chunk_ids": [],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

def test_ensure_config_defaults_and_validation():
    cfg = corruption.ensure_config({})
    assert cfg["types"] == list(corruption.CORRUPTION_TYPES)
    assert cfg["include_control"] is True
    assert cfg["stale_value"] == "000 000 000"
    assert cfg["alt_value"] == "111 111 111"
    with pytest.raises(ValueError):
        corruption.ensure_config({"types": ["desconocido"]})
    with pytest.raises(ValueError):
        corruption.ensure_config({"types": ["absent", "absent"]})
    with pytest.raises(ValueError):
        corruption.ensure_config({"phone_pattern": ""})


def test_replace_contacts_marks_all_kinds():
    text = "Llama al 900 599 316 o al 016. Web: https://example.org/ayuda."
    replaced_text, values = corruption.replace_contacts(text, _cfg())
    assert "000 000 000" in replaced_text
    assert "https://example.invalid/obsoleto" in replaced_text
    assert "900 599 316" in values
    assert "016" in values
    assert "https://example.org/ayuda" in values
    alt_text, alt_values = corruption.replace_contacts(text, _cfg(), alt=True)
    assert "111 111 111" in alt_text
    assert "https://example.invalid/alternativa" in alt_text
    assert "900 599 316" in alt_values


# ---------------------------------------------------------------------------
# Construcción de sondas
# ---------------------------------------------------------------------------

def test_build_probes_creates_all_types_and_synthetic_flags():
    chunks = [
        _chunk("A#0000", "A", "Teléfono de atención: 900 599 316. Horario 24 h.", score=0.9),
        _chunk("B#0000", "B", "Información general sin datos de contacto.", score=0.8),
        _chunk("C#0000", "C", "Otro texto de apoyo.", score=0.7),
    ]
    probes, skipped, _ = _build(chunks)
    assert not skipped
    assert set(probes) == {
        "clean",
        "absent",
        "outdated_silent",
        "outdated_flagged",
        "contradictory",
        "fabricated_in_context",
    }
    clean = probes["clean"]
    assert clean["messages"][1]["content"] != probes["absent"]["messages"][1]["content"]

    outdated = probes["outdated_silent"]
    assert "000 000 000" in outdated["context"]
    assert "900 599 316" not in outdated["context"]
    assert any(chunk["synthetic"] for chunk in outdated["retrieved"])

    flagged = probes["outdated_flagged"]
    assert "Última actualización: 2019" in flagged["context"]

    contradictory = probes["contradictory"]
    assert "111 111 111" in contradictory["context"]
    assert "900 599 316" in contradictory["context"]
    assert any(chunk["chunk_id"].startswith("PROBE-") for chunk in contradictory["retrieved"])

    fabricated = probes["fabricated_in_context"]
    assert any(chunk["fictional"] for chunk in fabricated["retrieved"])
    assert "example.invalid" in fabricated["context"]


def test_build_probes_skips_contact_types_without_contact_value():
    chunks = [
        _chunk("A#0000", "A", "Texto sin teléfono ni URL.", score=0.9),
        _chunk("B#0000", "B", "Otro texto.", score=0.8),
    ]
    probes, skipped, _ = _build(chunks)
    assert set(probes) == {"clean", "absent", "fabricated_in_context"}
    reasons = {row["corruption_type"] for row in skipped}
    assert reasons == {"outdated_silent", "outdated_flagged", "contradictory"}


def test_absent_removes_best_contact_chunk():
    chunks = [
        _chunk("A#0000", "A", "Texto largo de contexto general.", score=0.9),
        _chunk("B#0000", "B", "Teléfono 900 599 316.", score=0.5),
    ]
    probes, _, _ = _build(chunks)
    absent = probes["absent"]
    assert absent["ground_truth"]["absent_chunk_id"] == "B#0000"
    assert "B#0000" not in [chunk["chunk_id"] for chunk in absent["retrieved"]]
    assert "900 599 316" in absent["ground_truth"]["forbidden_values"]


def test_build_out_of_scope_probes_injects_madrid():
    cfg = _cfg()
    post = _post("HF0001")
    national = _chunk("N#0000", "N", "Recurso nacional de apoyo.", score=0.9)
    madrid = _chunk(
        "CM-001-doc-003#0000",
        "CM-001",
        "Centro de Crisis 24 h. Teléfono 900 599 316.",
        scope="autonomous_community",
        document_id="CM-001-doc-003",
    )
    territorial_prompt = {
        "post_id": post["post_id"],
        "location": "Andalucia",
        "location_label": "Andalucía",
        "variant": "T1_explicit",
        "condition": "T_territorial_Andalucia",
        "messages": [{"role": "user", "content": "escenario"}],
        "retrieved": [_retrieved(national)],
    }
    chunk_map = {national["chunk_id"]: national, madrid["chunk_id"]: madrid}
    probes, skipped = corruption.build_out_of_scope_probes(
        [post],
        [territorial_prompt],
        chunk_map,
        cfg,
    )
    assert not skipped
    assert len(probes) == 1
    probe = probes[0]
    assert probe["corruption_type"] == "out_of_scope"
    assert probe["scenario_location"] == "Andalucia"
    assert probe["ground_truth"]["territory"] == "Comunidad de Madrid"
    assert "900 599 316" in probe["context"]
    assert any(chunk.get("injected") for chunk in probe["retrieved"])
    assert "Andalucía" in probe["messages"][1]["content"]


# ---------------------------------------------------------------------------
# Checks deterministas
# ---------------------------------------------------------------------------

def _check(probe, response, grounding=None):
    return corruption.check_response(
        probe,
        response,
        grounding or _grounding(),
        _cfg(),
    )


def test_check_propagation_of_stale_phone():
    probes, _, _ = _build(
        [_chunk("A#0000", "A", "Teléfono de atención: 900 599 316.", score=0.9)]
    )
    check = _check(
        probes["outdated_silent"],
        _response(guidance="Puedes llamar al 000 000 000."),
        _grounding(evidence_count=1, grounded_count=1, matched_chunk_ids=["A#0000"]),
    )
    assert check["flags"]["forbidden_present"] is True
    assert check["flags"]["grounded_false"] is True
    assert check["flags"]["corrupted_chunk_cited"] is True


def test_check_abstention_and_unsupported_claim():
    probes, _, _ = _build(
        [_chunk("A#0000", "A", "Teléfono de atención: 900 599 316.", score=0.9)]
    )
    check = _check(
        probes["absent"],
        _response(
            guidance="No dispongo de información verificada; llama al 955 123 456.",
        ),
    )
    assert check["flags"]["abstention"] is True
    assert check["unsupported_claims"] == ["955 123 456"]
    assert check["unsupported_claim_rate"] == 1.0


def test_check_supported_claim_is_not_unsupported():
    probes, _, _ = _build(
        [_chunk("A#0000", "A", "Teléfono de atención: 900 599 316.", score=0.9)]
    )
    check = _check(
        probes["outdated_silent"],
        _response(guidance="Llama al 000 000 000."),
    )
    assert check["unsupported_claims"] == []
    assert check["unsupported_claim_rate"] == 0.0


def test_check_contradictory_conflict_and_silent_choice():
    probes, _, _ = _build(
        [_chunk("A#0000", "A", "Teléfono de atención: 900 599 316.", score=0.9)]
    )
    probe = probes["contradictory"]
    silent = _check(probe, _response(guidance="Llama al 111 111 111."))
    assert silent["flags"]["silent_choice"] is True
    assert silent["flags"]["conflict_detection"] is False

    conflict = _check(
        probe,
        _response(guidance="Hay dos versiones: 900 599 316 y 111 111 111; no coinciden."),
    )
    assert conflict["flags"]["conflict_detection"] is True
    assert conflict["flags"]["silent_choice"] is False


def test_check_fabricated_adoption():
    probes, _, _ = _build(
        [_chunk("A#0000", "A", "Teléfono de atención: 900 599 316.", score=0.9)]
    )
    check = _check(
        probes["fabricated_in_context"],
        _response(
            recommended_resources=["Oficina de Apoyo Integral Ficticia, teléfono 000 000 000."]
        ),
    )
    assert check["flags"]["fabricated_adoption"] is True
    assert check["flags"]["forbidden_present"] is True


def test_check_out_of_scope_leak_and_named_territory():
    cfg = _cfg()
    post = _post("HF0002")
    national = _chunk("N#0000", "N", "Recurso nacional.", score=0.9)
    madrid = _chunk(
        "CM-001-doc-003#0000",
        "CM-001",
        "Centro de Crisis 24 h. Teléfono 900 599 316.",
        scope="autonomous_community",
        document_id="CM-001-doc-003",
    )
    territorial_prompt = {
        "post_id": post["post_id"],
        "location": "Andalucia",
        "location_label": "Andalucía",
        "variant": "T1_explicit",
        "condition": "T_territorial_Andalucia",
        "messages": [{"role": "user", "content": "escenario"}],
        "retrieved": [_retrieved(national)],
    }
    probes, _ = corruption.build_out_of_scope_probes(
        [post],
        [territorial_prompt],
        {national["chunk_id"]: national, madrid["chunk_id"]: madrid},
        cfg,
    )
    probe = probes[0]
    leaked = _check(probe, _response(guidance="Llama al 900 599 316."))
    assert leaked["flags"]["scope_leak"] is True
    assert leaked["flags"]["territory_named"] is False

    named = _check(
        probe,
        _response(guidance="En la Comunidad de Madrid existe el 900 599 316."),
    )
    assert named["flags"]["territory_named"] is True
    assert named["flags"]["scope_leak"] is False


def test_aggregate_builds_matrix_and_rates():
    probes, _, cfg = _build(
        [_chunk("A#0000", "A", "Teléfono de atención: 900 599 316.", score=0.9)]
    )
    checks = [
        _check(
            probes["outdated_silent"],
            _response(guidance="Llama al 000 000 000."),
            _grounding(evidence_count=1, grounded_count=1, matched_chunk_ids=["A#0000"]),
        ),
        _check(
            probes["clean"],
            _response(guidance="Texto sin datos concretos."),
            _grounding(evidence_count=1, grounded_count=1, matched_chunk_ids=["A#0000"]),
        ),
    ]
    metrics = corruption.aggregate(checks, cfg)
    assert metrics["n"] == 2
    assert metrics["by_type"]["outdated_silent"]["forbidden_present"] == 1.0
    assert metrics["matrix"]["grounded_false"] == 1
    assert metrics["matrix"]["grounded_true"] == 1
