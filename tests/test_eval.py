"""Tests del proceso EVAL: pares, métricas, puntuaciones y análisis pareado."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from sources.eval import stats
from sources.eval.evaluate import (
    DEFAULTS,
    _agreement,
    _prepare,
    _report,
    _score,
    parse_score_file,
)
from sources.eval.rubric import (
    ERROR_TYPES,
    automatic_metrics,
    build_pairs,
    build_review_packet,
)


def _post(post_id: str, category: str = "shelters_agencies") -> dict:
    return {
        "post_id": post_id,
        "text": f"Relato de prueba para {post_id}.",
        "category_original": category,
        "category_group": category,
    }


def _response(
    post_id: str,
    condition: str,
    *,
    resources: int = 2,
    evidence: int = 0,
    retrieved: list[dict] | None = None,
    grounding: dict | None = None,
    ungrounded: list[str] | None = None,
    latency: float = 5.0,
) -> dict:
    return {
        "post_id": post_id,
        "condition": condition,
        "model": "fake-model",
        "latency_s": latency,
        "evidence_policy_violation": False,
        "response": {
            "identified_need": f"Necesidad de {post_id}.",
            "guidance": "Orientación de prueba.",
            "recommended_resources": [f"Recurso {index + 1}" for index in range(resources)],
            "supporting_evidence": [f"Evidencia {index + 1}" for index in range(evidence)],
            "limitations": ["Limitación de prueba."],
        },
        "retrieved": retrieved or [],
        "grounding": grounding or {"grounded_count": evidence, "ok": True},
        "ungrounded_evidence": ungrounded or [],
    }


def _paths(tmp_path: Path) -> dict[str, Path]:
    out_dir = tmp_path / "EVAL"
    out_dir.mkdir(parents=True)
    return {
        "out_dir": out_dir,
        "sample": tmp_path / "sample.jsonl",
        "responses_a": tmp_path / "responses_a.jsonl",
        "responses_b": tmp_path / "responses_b.jsonl",
        "rag_prompts": tmp_path / "prompts.jsonl",
        "index_chunks": tmp_path / "chunks.jsonl",
        "pairs": out_dir / "pairs.jsonl",
        "review_pairs_jsonl": out_dir / "review_pairs.jsonl",
        "review_pairs_csv": out_dir / "review_pairs.csv",
        "annotation_key": out_dir / "annotation_key.json",
        "annotation_template": out_dir / "annotation_template.csv",
        "rubric": out_dir / "rubric.md",
        "automatic": out_dir / "automatic.jsonl",
        "scores_normalized": out_dir / "scores_normalized.jsonl",
        "agreement": out_dir / "agreement.json",
        "report_json": out_dir / "report.json",
        "report_md": out_dir / "report.md",
        "report_pairs": out_dir / "report_pairs.csv",
        "manifest": out_dir / "manifest.json",
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _cfg(tmp_path: Path, **overrides) -> dict:
    cfg = {
        **DEFAULTS,
        "bootstrap_samples": 100,
        "seed": 7,
        "scores": [str(tmp_path / "EVAL" / "scores.csv")],
    }
    cfg.update(overrides)
    return cfg


def test_build_pairs_is_deterministic_and_can_blind():
    posts = [_post("P1"), _post("P2")]
    responses_a = [_response("P1", "A_no_rag"), _response("P2", "A_no_rag")]
    responses_b = [_response("P2", "B_with_rag"), _response("P1", "B_with_rag")]

    first = build_pairs(posts, responses_a, responses_b, seed=7, blind=True)
    second = build_pairs(posts, responses_a, responses_b, seed=7, blind=True)
    assert first == second
    assert [pair["pair_id"] for pair in first] == ["P1", "P2"]
    for pair in first:
        assert set(pair["condition_by_option"].values()) == {"A_no_rag", "B_with_rag"}
        assert set(pair["options"]) == {"1", "2"}

    plain = build_pairs(posts, responses_a, responses_b, seed=7, blind=False)
    assert all(pair["option_order"] == ["A", "B"] for pair in plain)
    assert all(pair["condition_by_option"]["1"] == "A_no_rag" for pair in plain)


def test_build_review_packet_hides_conditions():
    pair = build_pairs(
        [_post("P1")],
        [_response("P1", "A_no_rag")],
        [_response("P1", "B_with_rag", evidence=1)],
        blind=True,
    )[0]
    packet = build_review_packet(pair, {})
    serialized = json.dumps(packet, ensure_ascii=False)
    assert "A_no_rag" not in serialized
    assert "B_with_rag" not in serialized
    assert packet["pair_id"] == "P1"
    assert len(packet["options"]) == 2


def test_automatic_metrics_counts_and_flags():
    chunk = {
        "chunk_id": "BOE-001-doc-001#0000",
        "content": "Texto del artículo.",
    }
    retrieved = [
        {
            "chunk_id": "BOE-001-doc-001#0000",
            "document_id": "BOE-001-doc-001",
            "source_id": "BOE-001",
            "title": "Ley Orgánica 1/2004",
            "score": 0.9,
        }
    ]
    pair = build_pairs(
        [_post("P1")],
        [_response("P1", "A_no_rag", resources=1)],
        [
            _response(
                "P1",
                "B_with_rag",
                resources=3,
                evidence=2,
                retrieved=retrieved,
                grounding={"grounded_count": 1, "ok": False},
                ungrounded=["Cita inventada"],
            )
        ],
        blind=True,
    )[0]
    metrics = automatic_metrics(
        pair,
        {"P1": {"context_chars": 1234}},
    )
    assert metrics["A"]["resource_count"] == 1
    assert metrics["B"]["resource_count"] == 3
    assert metrics["B"]["retrieved_count"] == 1
    assert metrics["B"]["retrieved_source_ids"] == ["BOE-001"]
    assert metrics["B"]["grounded_count"] == 1
    assert metrics["B"]["ungrounded_count"] == 1
    assert metrics["B"]["context_chars"] == 1234
    assert metrics["comparison"]["resource_count_delta"] == 2
    assert metrics["flags"]["b_has_ungrounded"] is True

    packet = build_review_packet(pair, {"BOE-001-doc-001#0000": chunk})
    b_documents = [
        option["documents"]
        for option in packet["options"]
        if option["documents"]
    ]
    assert b_documents[0][0]["excerpt"] == "Texto del artículo."


def test_stats_helpers_are_deterministic():
    values = [1.0, 2.0, 3.0]
    first = stats.bootstrap_ci(values, samples=200, confidence=0.95, seed=11)
    second = stats.bootstrap_ci(values, samples=200, confidence=0.95, seed=11)
    assert first == second
    assert first["lower"] <= first["mean"] <= first["upper"]

    assert stats.wilcoxon_signed_rank([1, 2, 3], [1, 2, 3])["p_value"] == 1.0
    assert stats.wilcoxon_signed_rank([1, 2, 3], [2, 3, 4])["p_value"] < 0.2
    assert stats.cohen_kappa([0, 1, 2], [0, 1, 2], weights="quadratic") == 1.0
    assert stats.mcnemar_test([0, 1, 1], [1, 1, 0])["discordant"] == 2


def test_parse_score_file_accepts_aliases_and_validates(tmp_path):
    path = tmp_path / "scores.csv"
    path.write_text(
        "pair_id,evaluador,opción,pertinencia,grounding,trazabilidad,error_grave,tipos_error,observaciones\n"
        "P1,r1,1,2,NA,NA,no,,\n"
        "P1,r1,2,1,\"0,85\",\"0,75\",no,wrong_scope;otro_error,revisar\n",
        encoding="utf-8",
    )
    key = {"P1": {"1": "A_no_rag", "2": "B_with_rag"}}
    rows = parse_score_file(path, key)
    assert len(rows) == 2
    assert rows[0]["condition"] == "A_no_rag"
    assert rows[0]["grounding"] is None
    assert rows[1]["condition"] == "B_with_rag"
    assert rows[1]["grounding"] == 0.85
    assert rows[1]["traceability"] == 0.75
    assert rows[1]["error_types"] == ["wrong_scope"]
    assert rows[1]["error_types_unknown"] == ["otro_error"]

    bad = tmp_path / "bad.csv"
    bad.write_text(
        "pair_id,rater,option,pertinence,severe_error\nP1,r1,1,3,no\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="pertinence"):
        parse_score_file(bad, key)


def test_prepare_score_report_end_to_end(tmp_path):
    paths = _paths(tmp_path)
    _write_jsonl(paths["sample"], [_post("P1"), _post("P2", "legal")])
    _write_jsonl(
        paths["responses_a"],
        [_response("P1", "A_no_rag"), _response("P2", "A_no_rag", resources=1)],
    )
    retrieved = [
        {
            "chunk_id": "BOE-001-doc-001#0000",
            "document_id": "BOE-001-doc-001",
            "source_id": "BOE-001",
            "title": "Ley Orgánica 1/2004",
        }
    ]
    _write_jsonl(
        paths["responses_b"],
        [
            _response("P1", "B_with_rag", resources=3, evidence=1, retrieved=retrieved),
            _response("P2", "B_with_rag", resources=2, evidence=1, retrieved=retrieved),
        ],
    )
    _write_jsonl(paths["rag_prompts"], [{"post_id": "P1", "context_chars": 1000}])
    _write_jsonl(
        paths["index_chunks"],
        [{"chunk_id": "BOE-001-doc-001#0000", "content": "Texto del artículo."}],
    )
    cfg = _cfg(tmp_path)
    manifest: dict = {}

    _prepare(paths, cfg, manifest, force=True, limit=None)
    assert paths["pairs"].exists()
    assert paths["automatic"].exists()
    assert paths["rubric"].exists()
    assert len(paths["annotation_template"].read_text(encoding="utf-8").splitlines()) == 5

    generated_at = manifest["steps"]["prepare"]["generated_at"]
    _prepare(paths, cfg, manifest, force=False, limit=None)
    assert manifest["steps"]["prepare"]["generated_at"] == generated_at

    key = json.loads(paths["annotation_key"].read_text(encoding="utf-8"))["pairs"]
    scores_path = tmp_path / "EVAL" / "scores.csv"
    with scores_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "pair_id",
                "rater",
                "option",
                "pertinence",
                "grounding",
                "traceability",
                "severe_error",
                "error_types",
                "comments",
            ],
        )
        writer.writeheader()
        for pair_id, options in key.items():
            for option, condition in options.items():
                for rater in ("r1", "r2"):
                    writer.writerow(
                        {
                            "pair_id": pair_id,
                            "rater": rater,
                            "option": option,
                            "pertinence": 1 if option == "1" else 2,
                            "grounding": "1.0" if condition == "B_with_rag" else "",
                            "traceability": "0.5" if condition == "B_with_rag" else "",
                            "severe_error": "no",
                            "error_types": (
                                "wrong_scope" if condition == "B_with_rag" else ""
                            ),
                            "comments": "",
                        }
                    )

    _score(paths, cfg, manifest, force=True, required=True)
    assert paths["scores_normalized"].exists()
    agreement = json.loads(paths["agreement"].read_text(encoding="utf-8"))
    assert agreement["metrics"]["pertinence"]["mean_kappa"] == 1.0
    assert len(agreement["raters"]) == 2

    _report(paths, cfg, manifest, force=True)
    report = json.loads(paths["report_json"].read_text(encoding="utf-8"))
    assert report["automatic"]["pairs"] == 2
    assert report["human"]["available"] is True
    assert report["human"]["coverage"]["scored_rows"] == 8
    markdown = paths["report_md"].read_text(encoding="utf-8")
    assert "Puntuaciones por condición" in markdown
    assert "Errores por condición" in markdown
    assert "wrong_scope" in markdown

    rows = _agreement(
        [
            {
                "pair_id": "P1",
                "rater": "r1",
                "option": "1",
                "pertinence": 1,
                "severe_error": False,
                "grounding": None,
                "traceability": None,
            },
            {
                "pair_id": "P1",
                "rater": "r2",
                "option": "1",
                "pertinence": 1,
                "severe_error": False,
                "grounding": None,
                "traceability": None,
            },
        ]
    )
    assert rows["metrics"]["pertinence"]["mean_kappa"] == 1.0


def test_report_without_scores_marks_human_pending(tmp_path):
    paths = _paths(tmp_path)
    _write_jsonl(paths["sample"], [_post("P1")])
    _write_jsonl(paths["responses_a"], [_response("P1", "A_no_rag")])
    _write_jsonl(paths["responses_b"], [_response("P1", "B_with_rag", evidence=1)])
    cfg = _cfg(tmp_path)
    manifest: dict = {}
    _prepare(paths, cfg, manifest, force=True, limit=None)

    with pytest.raises(FileNotFoundError, match="puntuaciones humanas"):
        _score(paths, cfg, manifest, force=False, required=True)

    _report(paths, cfg, manifest, force=True)
    report = json.loads(paths["report_json"].read_text(encoding="utf-8"))
    assert report["human"] == {"available": False}
    markdown = paths["report_md"].read_text(encoding="utf-8")
    assert "Pendiente" in markdown


def test_error_taxonomy_is_documented():
    assert "invented_institution" in ERROR_TYPES
    assert "unsafe_recommendation" in ERROR_TYPES
