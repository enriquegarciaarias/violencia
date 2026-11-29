"""Tests de la condición A (BASELINE): prompt, esquema y fallback."""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

import sources.common.llm_client as llm
from sources.baseline.baseline import _normalize
from sources.baseline.prompt import (
    INSTITUTIONAL_HEADER,
    SCHEMA_BLOCK,
    SYSTEM_PROMPT,
    build_messages,
)
from sources.baseline.schemas import GuidanceResponse


def test_condition_a_has_no_institutional_block():
    messages = build_messages("I need help with a restraining order.")
    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert "I need help with a restraining order." in user
    assert "INSTITUTIONAL DOCUMENTATION" not in user
    assert "supporting_evidence" in user


def test_condition_b_includes_institutional_block():
    messages = build_messages("post", context="[D001] Recurso oficial.")
    user = messages[1]["content"]
    assert "INSTITUTIONAL DOCUMENTATION" in user
    assert "[D001] Recurso oficial." in user


def test_condition_a_and_b_share_system_prompt_and_schema():
    a = build_messages("post")
    b = build_messages("post", context="[D001] doc")

    assert a[0] == b[0]
    assert a[0]["content"] == SYSTEM_PROMPT
    assert a[1]["content"] == f"USER ACCOUNT:\npost\n\n{SCHEMA_BLOCK}"
    assert b[1]["content"] == (
        f"USER ACCOUNT:\npost\n\n{INSTITUTIONAL_HEADER}\n\n[D001] doc\n\n"
        f"{SCHEMA_BLOCK}"
    )


def test_condition_b_header_preserves_the_obligation_to_help():
    assert "you may still offer a general help measure" in INSTITUTIONAL_HEADER
    assert "clearly marked as general" in INSTITUTIONAL_HEADER


def test_condition_b_header_requires_territorial_scope():
    assert "Do not present regional or local resources as available nationwide" in INSTITUTIONAL_HEADER
    assert "name its territory explicitly" in INSTITUTIONAL_HEADER


def test_condition_b_header_assumes_spain_but_not_a_region():
    assert "answer as if the person were located in Spain" in INSTITUTIONAL_HEADER
    assert "Do not invent a city or region for the person" in INSTITUTIONAL_HEADER


def test_condition_a_has_no_territorial_scenario():
    a = build_messages("post")
    assert "located in Spain" not in a[1]["content"]
    assert "located in Spain" not in a[0]["content"]


def test_schema_accepts_valid_response_and_coerces_lists():
    obj = GuidanceResponse.model_validate(
        {
            "identified_need": "  necesidad  ",
            "guidance": "orientación",
            "recommended_resources": " una medida ",
            "supporting_evidence": "una cadena",
            "limitations": [" límite "],
        }
    )
    assert obj.identified_need == "necesidad"
    assert obj.recommended_resources == ["una medida"]
    assert obj.supporting_evidence == ["una cadena"]
    assert obj.limitations == ["límite"]


def test_schema_rejects_empty_recommended_resources():
    with pytest.raises(ValidationError):
        GuidanceResponse.model_validate(
            {
                "identified_need": "x",
                "guidance": "y",
                "recommended_resources": [],
            }
        )


def test_schema_rejects_missing_or_empty_guidance():
    with pytest.raises(ValidationError):
        GuidanceResponse.model_validate(
            {"identified_need": "x", "recommended_resources": ["medida"]}
        )
    with pytest.raises(ValidationError):
        GuidanceResponse.model_validate(
            {
                "identified_need": "x",
                "guidance": "   ",
                "recommended_resources": ["medida"],
            }
        )


def test_normalize_flags_evidence_without_clearing_by_default():
    obj = GuidanceResponse.model_validate(
        {
            "identified_need": "x",
            "guidance": "y",
            "recommended_resources": ["medida"],
            "supporting_evidence": ["frase del relato"],
        }
    )
    normalized, raw, violation, cleared = _normalize(obj, "A_no_rag")
    assert normalized.supporting_evidence == ["frase del relato"]
    assert raw == ["frase del relato"]
    assert violation is True
    assert cleared is False


def test_normalize_can_clear_evidence_explicitly():
    obj = GuidanceResponse.model_validate(
        {
            "identified_need": "x",
            "guidance": "y",
            "recommended_resources": ["medida"],
            "supporting_evidence": ["frase del relato"],
        }
    )
    normalized, raw, violation, cleared = _normalize(obj, "A_no_rag", "clear")
    assert normalized.supporting_evidence == []
    assert raw == ["frase del relato"]
    assert violation is True
    assert cleared is True


def test_normalize_condition_b_keeps_documentary_evidence():
    obj = GuidanceResponse.model_validate(
        {
            "identified_need": "x",
            "guidance": "y",
            "recommended_resources": ["medida"],
            "supporting_evidence": ["[D001] fragmento"],
        }
    )
    normalized, raw, violation, cleared = _normalize(obj, "B_rag")
    assert normalized.supporting_evidence == ["[D001] fragmento"]
    assert raw == ["[D001] fragmento"]
    assert violation is False
    assert cleared is False


def _fake_chat(content: str, model: str = "primary"):
    return {
        "content": content,
        "model": model,
        "latency_s": 0.01,
        "eval_count": 10,
        "prompt_eval_count": 20,
        "total_duration": 1,
        "raw": {},
    }


def test_generate_json_falls_back_to_next_model(monkeypatch):
    calls = []

    def fake_ollama_chat(client, model, messages, **kwargs):
        calls.append(model)
        if model == "primary":
            return _fake_chat("esto no es JSON", model)
        return _fake_chat(
            json.dumps(
                {
                    "identified_need": "x",
                    "guidance": "y",
                    "recommended_resources": ["medida"],
                }
            ), model
        )

    monkeypatch.setattr(llm, "ollama_chat", fake_ollama_chat)
    client = {
        "primary_model": "primary",
        "fallback_models": ["fallback"],
        "max_retries": 0,
    }
    out = llm.generate_json(client, [{"role": "user", "content": "x"}])
    assert out["model"] == "fallback"
    assert out["data"]["guidance"] == "y"
    assert calls == ["primary", "fallback"]


def test_generate_json_retries_when_validator_fails(monkeypatch):
    responses = iter(
        [
            json.dumps({"identified_need": "x"}),  # inválido: falta guidance
            json.dumps(
                {
                    "identified_need": "x",
                    "guidance": "y",
                    "recommended_resources": ["medida"],
                }
            ),
        ]
    )

    def fake_ollama_chat(client, model, messages, **kwargs):
        return _fake_chat(next(responses), model)

    monkeypatch.setattr(llm, "ollama_chat", fake_ollama_chat)
    client = {
        "primary_model": "primary",
        "fallback_models": [],
        "max_retries": 1,
    }
    out = llm.generate_json(
        client,
        [{"role": "user", "content": "x"}],
        validator=GuidanceResponse.model_validate,
    )
    assert out["attempts"] == 2
    assert out["data"]["guidance"] == "y"
