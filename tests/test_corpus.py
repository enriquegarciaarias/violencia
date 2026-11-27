"""Tests del proceso CORPUS: selección, extracción y cola de revisión."""
from __future__ import annotations

import copy
import json

from sources.corpus.corpus import (
    DEFAULTS,
    _build_document,
    _index_eligible,
    _run_review,
    build_review_queue,
    select_sources,
)
from sources.corpus.extract import extract_html
from sources.corpus.fetch import _charset_from_headers


def _record(source_id: str, **overrides):
    record = {
        "source_id": source_id,
        "title": f"Fuente {source_id}",
        "issuer": "Institución",
        "source_type": "government_guidance",
        "source_url": f"https://example.org/{source_id}",
        "priority": "P0",
        "content_status": "needs_content_review",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "geographic_scope": "national",
        "document_selector": "main content",
        "review_required_before_ingest": True,
        "native_categories": ["Legal"],
        "category_group": ["legal"],
        "support_domain": ["legal_information"],
    }
    record.update(overrides)
    return record


def _cfg(**overrides):
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(overrides)
    return cfg


def test_select_sources_uses_priority_status_policy_and_tier():
    records = [
        _record("P0"),
        _record("P1", priority="P1"),
        _record("CHILD", content_status="needs_child_extraction"),
        _record("THIRD", corpus_tier="complementary_third_sector"),
        _record("ALIAS", index_policy="alias_only"),
    ]
    selected = select_sources(records, _cfg())
    assert [row["source_id"] for row in selected] == ["P0"]


def test_select_sources_explicit_ids_win_and_limit_applies():
    records = [_record("A"), _record("B", priority="P1"), _record("C")]
    selected = select_sources(
        records,
        _cfg(source_ids=["C", "B"], limit=1),
    )
    assert [row["source_id"] for row in selected] == ["C"]


def test_select_sources_rejects_unknown_explicit_id():
    records = [_record("A")]
    try:
        select_sources(records, _cfg(source_ids=["MISSING"]))
    except ValueError as exc:
        assert "MISSING" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Se esperaba ValueError")


def test_charset_from_headers_only_uses_explicit_charset():
    assert _charset_from_headers({"Content-Type": "text/html; charset=utf-8"}) == "utf-8"
    assert _charset_from_headers({"Content-Type": "text/html"}) is None
    assert _charset_from_headers({}) is None


def test_extract_html_removes_head_and_scripts_and_absolutizes_links():
    markup = """
    <html>
      <head>
        <title> Título de prueba </title>
        <script>no debe aparecer</script>
      </head>
      <body>
        <h1>Encabezado</h1>
        <p>Hola <a href="/recurso"> recurso </a>.</p>
        <a href="https://otro.example/x">externo</a>
      </body>
    </html>
    """
    result = extract_html(markup, "https://example.org/base")
    assert "no debe aparecer" not in result["text"]
    assert "Título de prueba" not in result["text"]
    assert "Hola" in result["text"]
    assert result["title"] == "Título de prueba"
    assert result["h1"] == "Encabezado"
    links = {link["url"]: link for link in result["links"]}
    assert "https://example.org/recurso" in links
    assert links["https://example.org/recurso"]["same_domain"] is True
    assert links["https://otro.example/x"]["same_domain"] is False


def test_build_document_preserves_document_title_and_review_state():
    source = _record("IG-001")
    fetch_row = {
        "content_type": "text/html",
        "encoding": "utf-8",
        "raw_path": "/tmp/source.html",
        "raw_file": "raw/IG-001/source.html",
        "raw_sha256": "abc",
        "http_status": 200,
        "final_url": "https://example.org/IG-001",
        "fetched_at": "2026-11-27T00:00:00Z",
    }
    extracted = {
        "text": "Texto corto",
        "title": "Título extraído",
        "h1": "H1",
        "links": [],
        "extraction_method": "html.parser",
    }
    document = _build_document(source, fetch_row, extracted, _cfg(min_content_chars=200))
    assert document["title"] == "Título extraído"
    assert document["source_title"] == "Fuente IG-001"
    assert document["content_status"] == "needs_content_review"
    assert document["index_eligible"] is False
    assert document["review_required_before_ingest"] is True
    assert "short_content" in document["review_flags"]


def test_build_document_marks_parent_pages_and_regional_scope():
    source = _record(
        "JUST-001",
        content_status="needs_child_extraction",
        index_policy="index_child_documents_only",
        source_type="government_service_directory",
        geographic_scope="regional_limited",
    )
    fetch_row = {
        "content_type": "text/html",
        "raw_path": "/tmp/source.html",
        "raw_file": "raw/JUST-001/source.html",
        "fetched_at": "2026-11-27T00:00:00Z",
    }
    extracted = {
        "text": "x" * 500,
        "title": "Directorio",
        "links": [{"url": "https://example.org/office", "text": "Oficina", "same_domain": True}],
        "extraction_method": "html.parser",
    }
    document = _build_document(source, fetch_row, extracted, _cfg())
    assert document["document_kind"] == "parent_page"
    assert document["content_status"] == "needs_child_extraction"
    assert "needs_child_extraction" in document["review_flags"]
    assert "regional_or_local_scope" in document["review_flags"]
    assert document["child_links"]


def test_build_document_flags_pdf_child_links():
    source = _record("SAN-002")
    fetch_row = {
        "content_type": "text/html",
        "raw_path": "/tmp/source.html",
        "raw_file": "raw/SAN-002/source.html",
        "fetched_at": "2026-11-27T00:00:00Z",
    }
    extracted = {
        "text": "x" * 500,
        "title": "Protocolo",
        "links": [
            {
                "url": "https://example.org/protocolo.pdf",
                "text": "Protocolo completo",
                "same_domain": True,
            }
        ],
        "extraction_method": "html.parser",
    }
    document = _build_document(source, fetch_row, extracted, _cfg())
    assert "pdf_child_links_detected" in document["review_flags"]
    assert document["child_links"][0]["url"] == "https://example.org/protocolo.pdf"


def test_build_review_queue_only_includes_pending_documents():
    pending = {
        "document_id": "A-1",
        "source_id": "A",
        "title": "A",
        "content": "texto",
        "content_chars": 5,
        "review_required_before_ingest": True,
        "review_flags": ["short_content"],
    }
    verified = {
        "document_id": "B-1",
        "source_id": "B",
        "title": "B",
        "content": "texto",
        "review_required_before_ingest": False,
    }
    queue = build_review_queue([pending, verified])
    assert len(queue) == 1
    assert queue[0]["document_id"] == "A-1"
    assert queue[0]["suggested_checks"]


def test_index_eligible_rejects_directory_pages():
    base = {
        "content_status": "verified_content",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "content": "contenido",
    }
    assert _index_eligible({**base, "document_kind": "html_page"}) is True
    assert _index_eligible({**base, "document_kind": "directory_page"}) is False
    assert _index_eligible({**base, "document_kind": "landing_page"}) is False


def test_run_review_applies_verified_and_rejected(tmp_path):
    paths = {
        "documents": tmp_path / "documents.jsonl",
        "review_decisions": tmp_path / "review_decisions.jsonl",
        "review_errors": tmp_path / "review_errors.jsonl",
        "review_queue": tmp_path / "review_queue.jsonl",
    }
    documents = [
        {
            "document_id": "A-1",
            "source_id": "A",
            "title": "A",
            "document_kind": "html_page",
            "content": "contenido suficiente",
            "content_chars": 20,
            "content_status": "needs_content_review",
            "index_policy": "index_after_content_review",
            "corpus_tier": "institutional_primary",
            "review_required_before_ingest": True,
            "review_flags": [],
        },
        {
            "document_id": "B-1",
            "source_id": "B",
            "title": "B",
            "content": "contenido suficiente",
            "content_chars": 20,
            "content_status": "needs_content_review",
            "index_policy": "index_after_content_review",
            "corpus_tier": "institutional_primary",
            "review_required_before_ingest": True,
            "review_flags": [],
        },
    ]
    decisions = [
        {"document_id": "A-1", "decision": "verified", "notes": "ok"},
        {"document_id": "B-1", "decision": "reject", "notes": "no vigente"},
    ]
    paths["documents"].write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in documents),
        encoding="utf-8",
    )
    paths["review_decisions"].write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in decisions),
        encoding="utf-8",
    )

    manifest = {}
    _run_review(paths, manifest, force=False)

    reviewed = {
        row["document_id"]: row
        for row in (
            json.loads(line)
            for line in paths["documents"].read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    assert reviewed["A-1"]["content_status"] == "verified_content"
    assert reviewed["A-1"]["index_eligible"] is True
    assert reviewed["A-1"]["review_required_before_ingest"] is False
    assert reviewed["B-1"]["content_status"] == "rejected"
    assert reviewed["B-1"]["index_eligible"] is False
    assert manifest["steps"]["review"]["verified"] == 1
    assert manifest["steps"]["review"]["rejected"] == 1
