"""Tests del proceso INGEST (parseo, categorías y muestreo)."""
from __future__ import annotations

import pytest

from sources.ingest.categories import (
    CATEGORY_ORIGINAL,
    CORE_GROUPS,
    group_for,
)
from sources.ingest.hf_dataset import (
    DEFAULT_DELIMITER,
    DEFAULT_PREFIX,
    build_posts,
    parse_instruction_row,
    summarize_posts,
)
from sources.ingest.sampler import stratified_sample


def _row(post: str, label: str) -> dict:
    return {"train": f"{DEFAULT_PREFIX}{post}{DEFAULT_DELIMITER}{label}", "text": ""}


def test_parse_instruction_row_extracts_post_and_label():
    post, label = parse_instruction_row(
        f"{DEFAULT_PREFIX}I need help with a restraining order.{DEFAULT_DELIMITER}Legal"
    )
    assert post == "I need help with a restraining order."
    assert label == "Legal"


def test_parse_instruction_row_rejects_bad_template():
    with pytest.raises(ValueError, match="instrucción esperada"):
        parse_instruction_row("esto no es una fila del dataset")


def test_every_native_label_has_a_group():
    for label in CATEGORY_ORIGINAL:
        assert group_for(label) in CORE_GROUPS + ("other",)


def test_unknown_label_fails_loudly():
    with pytest.raises(ValueError, match="Etiqueta desconocida"):
        group_for("Categoría inventada")


def test_build_posts_flags_short_and_duplicate():
    long_text = "A" * 200
    rows = [
        _row(long_text, "Legal"),
        _row("corto", "Legal"),
        _row(long_text, "Legal"),
    ]
    posts = build_posts(rows, min_chars=100)

    assert [post["post_id"] for post in posts] == ["HF0000", "HF0001", "HF0002"]
    assert posts[0]["qc"]["ok"] is True
    assert posts[1]["qc"]["ok"] is False
    assert "too_short" in posts[1]["qc"]["flags"]
    assert posts[2]["qc"]["ok"] is False
    assert "duplicate" in posts[2]["qc"]["flags"]
    assert posts[2]["qc"]["duplicate_of"] == "HF0000"

    qc = summarize_posts(posts)
    assert qc["total"] == 3
    assert qc["ok"] == 1
    assert qc["excluded"] == 2


def test_stratified_sample_is_deterministic_and_balanced():
    posts = []
    for group in CORE_GROUPS:
        for i in range(10):
            posts.append(
                {
                    "post_id": f"{group}-{i:02d}",
                    "category_group": group,
                    "qc": {"ok": True},
                }
            )

    strata = {group: 2 for group in CORE_GROUPS}
    first, report = stratified_sample(posts, strata, seed=42)
    second, _ = stratified_sample(posts, strata, seed=42)

    assert [p["post_id"] for p in first] == [p["post_id"] for p in second]
    assert len(first) == 16
    assert set(report) == set(CORE_GROUPS)
    assert all(info["selected"] == 2 for info in report.values())


def test_stratified_sample_fails_when_stratum_is_insufficient():
    posts = [
        {"post_id": "HF0000", "category_group": "legal", "qc": {"ok": True}},
    ]
    with pytest.raises(ValueError, match="se piden 7"):
        stratified_sample(posts, {"legal": 7}, seed=1)
