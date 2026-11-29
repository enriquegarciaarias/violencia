"""Tests del proceso CORPUS: selección, extracción y cola de revisión."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from sources.corpus.corpus import (
    DEFAULTS,
    _append_extra_urls,
    _build_document,
    _child_candidates,
    _index_eligible,
    _resolve_child_entries,
    _resolve_duplicates,
    _resolve_extra_sources,
    _run_extract,
    _run_queue,
    _run_review,
    build_review_decisions,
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
        _record(
            "CHILD",
            content_status="needs_child_extraction",
            index_policy="index_child_documents_only",
        ),
        _record("THIRD", corpus_tier="complementary_third_sector"),
        _record("ALIAS", index_policy="alias_only"),
    ]
    selected = select_sources(records, _cfg())
    assert {row["source_id"] for row in selected} == {"P0", "CHILD"}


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


def test_extract_html_repairs_scheme_without_slashes():
    """``href="https:www.x"`` no debe convertirse en una URL del dominio base."""
    markup = '<a href="https:www.boe.es/buscar/act.php?id=BOE-A-1997-11304">BOE</a>'
    result = extract_html(markup, "https://web.guardiacivil.es/es/tramites/denuncias/index.html")
    urls = [link["url"] for link in result["links"]]
    assert urls == ["https://www.boe.es/buscar/act.php?id=BOE-A-1997-11304"]
    assert result["links"][0]["same_domain"] is False


def test_extract_html_repairs_single_slash_scheme_and_bare_host():
    markup = (
        '<a href="https:/www.boe.es/a">uno</a>'
        '<a href="http:www.example.org/b">dos</a>'
        '<a href="www.ejemplo.es/c">tres</a>'
    )
    result = extract_html(markup, "https://example.org/base/")
    urls = sorted(link["url"] for link in result["links"])
    assert urls == [
        "http://www.example.org/b",
        "https://www.boe.es/a",
        "https://www.ejemplo.es/c",
    ]
    assert all(link["same_domain"] is False for link in result["links"])


def test_extract_html_drops_links_without_host():
    markup = '<a href="http:">sin host</a><a href="/ok">relativo</a>'
    result = extract_html(markup, "https://example.org/base/")
    assert [link["url"] for link in result["links"]] == ["https://example.org/ok"]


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


def test_build_review_decisions_preloads_pending_and_keeps_decisions():
    documents = [
        {
            "document_id": "A-1",
            "source_id": "A",
            "title": "A",
            "content": "texto",
            "content_chars": 5,
            "content_status": "needs_content_review",
            "review_required_before_ingest": True,
            "review_flags": ["short_content"],
        },
        {
            "document_id": "B-1",
            "source_id": "B",
            "title": "B",
            "content": "texto",
            "content_chars": 5,
            "content_status": "verified_content",
            "review_required_before_ingest": False,
            "review_flags": [],
        },
    ]
    previous = [
        {
            "document_id": "B-1",
            "decision": "verified",
            "include_children": [],
            "notes": "ok",
        }
    ]
    items = build_review_decisions(documents, previous)

    by_id = {item["document_id"]: item for item in items}
    assert by_id["A-1"]["decision"] == "pending"
    assert by_id["B-1"]["decision"] == "verified"
    assert by_id["B-1"]["notes"] == "ok"
    # La worklist es compacta: el detalle vive en review_queue/documents.
    removable = {
        "priority",
        "document_kind",
        "parent_document_id",
        "content_status",
        "content_chars",
        "suggested_checks",
        "child_candidates",
        "content_preview",
        "decision_source",
        "decided_by",
        "decided_at",
    }
    assert not (set(by_id["A-1"]) & removable)
    assert "source_url" in by_id["A-1"]
    assert "include_children" in by_id["A-1"]
    assert "notes" in by_id["A-1"]


def test_run_queue_keeps_queue_readonly_and_worklist_human(tmp_path):
    paths = _review_paths(tmp_path)
    documents = [
        {
            "document_id": "A-1",
            "source_id": "A",
            "title": "A",
            "content": "texto",
            "content_chars": 5,
            "content_status": "needs_content_review",
            "review_required_before_ingest": True,
            "review_flags": ["short_content"],
        },
        {
            "document_id": "B-1",
            "source_id": "B",
            "title": "B",
            "content": "texto",
            "content_chars": 5,
            "content_status": "verified_content",
            "review_required_before_ingest": False,
            "review_flags": [],
        },
    ]
    paths["documents"].write_text(
        "".join(json.dumps(row) + "\n" for row in documents), encoding="utf-8"
    )
    paths["review_decisions"].write_text(
        json.dumps(
            {
                "document_id": "B-1",
                "decision": "verified",
                "include_children": [],
                "notes": "decisión previa",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    manifest = {}
    _run_queue(paths, manifest, force=False)

    queue = [
        json.loads(line)
        for line in paths["review_queue"].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    decisions = [
        json.loads(line)
        for line in paths["review_decisions"].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [row["document_id"] for row in queue] == ["A-1"]
    assert all("decision" not in row for row in queue)
    assert {row["document_id"]: row["decision"] for row in decisions} == {
        "A-1": "pending",
        "B-1": "verified",
    }
    assert next(row for row in decisions if row["document_id"] == "B-1")["notes"] == "decisión previa"
    assert manifest["steps"]["queue"]["queue"] == 1
    assert manifest["steps"]["queue"]["pending"] == 1


def test_index_eligible_accepts_verified_pages_and_rejects_policy():
    base = {
        "content_status": "verified_content",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "content": "contenido",
    }
    # ``verified`` significa que el contenido entra: no se descarta por tipo.
    assert _index_eligible({**base, "document_kind": "html_page"}) is True
    assert _index_eligible({**base, "document_kind": "directory_page"}) is True
    assert _index_eligible({**base, "document_kind": "pdf_document"}) is True
    # Lo que sí bloquea es la política, el tier o la falta de contenido.
    assert _index_eligible({**base, "index_policy": "index_child_documents_only"}) is False
    assert _index_eligible({**base, "corpus_tier": "complementary_third_sector"}) is False
    assert _index_eligible({**base, "content": "   "}) is False
    assert _index_eligible({**base, "content_status": "needs_content_review"}) is False


def test_review_queue_lists_ranked_child_candidates():
    document = {
        "document_id": "IG-003-doc-001",
        "source_id": "IG-003",
        "title": "Guía de derechos",
        "content": "texto",
        "content_chars": 5,
        "review_required_before_ingest": True,
        "review_flags": ["pdf_child_links_detected"],
        "child_links": [
            {"url": "https://example.org/seccion", "text": "Sección", "same_domain": True},
            {"url": "https://example.org/guia.pdf", "text": "Guía PDF", "same_domain": True},
            {"url": "https://example.org/guia-2.pdf", "text": "Guía 2 PDF", "same_domain": True},
        ],
    }
    queue = build_review_queue([document])
    candidates = queue[0]["child_candidates"]
    # Primero los PDF, luego el resto; referencias estables c1, c2, c3.
    assert [item["ref"] for item in candidates] == ["c1", "c2", "c3"]
    assert candidates[0]["url"] == "https://example.org/guia.pdf"
    assert candidates[0]["pdf"] is True
    assert candidates[2]["pdf"] is False


def test_resolve_child_entries_accepts_refs_urls_and_objects():
    document = {"child_links": [{"url": "https://example.org/a.pdf", "text": "A"}]}
    assert _resolve_child_entries(document, ["c1"])[0]["url"] == "https://example.org/a.pdf"
    assert _resolve_child_entries(document, "https://example.org/b.pdf")[0]["url"] == (
        "https://example.org/b.pdf"
    )
    assert _resolve_child_entries(document, [{"ref": "c1"}])[0]["url"] == (
        "https://example.org/a.pdf"
    )
    # Duplicados y vacíos no generan hijos repetidos.
    assert len(_resolve_child_entries(document, ["c1", "c1"])) == 1
    assert _resolve_child_entries(document, None) == []
    try:
        _resolve_child_entries(document, ["c9"])
    except ValueError as exc:
        assert "c9" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Se esperaba ValueError")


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


def test_run_review_materializes_children_and_inherits_decision(tmp_path, monkeypatch):
    paths = {
        "out_dir": tmp_path,
        "raw_dir": tmp_path / "raw",
        "documents": tmp_path / "documents.jsonl",
        "review_decisions": tmp_path / "review_decisions.jsonl",
        "review_errors": tmp_path / "review_errors.jsonl",
        "review_queue": tmp_path / "review_queue.jsonl",
    }
    document = {
        "document_id": "IG-003-doc-001",
        "source_id": "IG-003",
        "title": "Guía de derechos",
        "document_kind": "directory_page",
        "document_level": None,
        "content": "menú y presentación",
        "content_chars": 20,
        "content_status": "needs_child_extraction",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "geographic_scope": "national",
        "review_required_before_ingest": True,
        "review_flags": ["pdf_child_links_detected"],
        "child_links": [
            {
                "url": "https://example.org/GUIA-DERECHOS_espanol_2024.pdf",
                "text": "Guía de derechos",
                "same_domain": True,
            }
        ],
    }
    decision = {
        "document_id": "IG-003-doc-001",
        "decision": "verified",
        "include_children": ["c1"],
        "notes": "Página correcta; el contenido está en el PDF.",
    }
    paths["documents"].write_text(
        json.dumps(document, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    paths["review_decisions"].write_text(
        json.dumps(decision, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    def fake_fetch(session, url, dest_dir, **kwargs):
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        raw = dest_dir / "source.pdf"
        raw.write_bytes(b"%PDF-1.4 simulado")
        return {
            "source_url": url,
            "final_url": url,
            "http_status": 200,
            "content_type": "application/pdf",
            "encoding": None,
            "raw_path": str(raw),
            "raw_sha256": "simulado",
            "size_bytes": 18,
            "fetched_at": "2026-11-28T00:00:00Z",
            "headers": {},
        }

    def fake_extract(path, content_type, base_url, encoding=None):
        return {
            "text": "derecho a la asistencia jurídica gratuita. " * 30,
            "title": "Guía de los derechos",
            "h1": "",
            "links": [],
            "extraction_method": "pymupdf",
            "pages": 40,
        }

    monkeypatch.setattr("sources.corpus.corpus.fetch_url", fake_fetch)
    monkeypatch.setattr("sources.corpus.corpus.extract_raw", fake_extract)

    def read_documents():
        return {
            row["document_id"]: row
            for row in (
                json.loads(line)
                for line in paths["documents"].read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        }

    manifest = {}
    _run_review(paths, manifest, force=False, cfg=_cfg())

    reviewed = read_documents()
    assert set(reviewed) == {"IG-003-doc-001", "IG-003-doc-002"}
    parent = reviewed["IG-003-doc-001"]
    child = reviewed["IG-003-doc-002"]
    assert parent["content_status"] == "verified_content"
    assert parent["index_eligible"] is True
    assert child["document_kind"] == "pdf_document"
    assert child["document_level"] == "child"
    assert child["parent_document_id"] == "IG-003-doc-001"
    assert child["document_url"] == "https://example.org/GUIA-DERECHOS_espanol_2024.pdf"
    assert child["content_status"] == "verified_content"
    assert child["decision_inherited_from"] == "IG-003-doc-001"
    assert child["index_eligible"] is True
    assert child["geographic_scope"] == "national"
    assert manifest["steps"]["review"]["children_created"] == 1
    assert manifest["steps"]["review"]["inherited"] == 1
    assert manifest["steps"]["review"]["index_eligible"] == ["IG-003-doc-001", "IG-003-doc-002"]
    # Con un hijo materializado ya no avisa de «directorio sin hijos».
    assert manifest["steps"]["review"]["warnings"] == []

    # Segunda pasada: reutiliza el hijo, no lo duplica.
    _run_review(paths, manifest, force=False, cfg=_cfg())
    assert set(read_documents()) == {"IG-003-doc-001", "IG-003-doc-002"}
    assert manifest["steps"]["review"]["children_created"] == 0

    # ``index_parent: false``: se aprueba la página pero no se indexa su texto.
    decision["index_parent"] = False
    paths["review_decisions"].write_text(
        json.dumps(decision, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    _run_review(paths, manifest, force=False, cfg=_cfg())
    reviewed = read_documents()
    assert reviewed["IG-003-doc-001"]["content_status"] == "verified_content"
    assert reviewed["IG-003-doc-001"]["index_eligible"] is False
    assert reviewed["IG-003-doc-001"]["index_scope"] == "children_only"
    assert reviewed["IG-003-doc-002"]["index_eligible"] is True
    assert manifest["steps"]["review"]["warnings"] == []


def test_run_review_warns_when_directory_verified_without_children(tmp_path):
    paths = {
        "documents": tmp_path / "documents.jsonl",
        "review_decisions": tmp_path / "review_decisions.jsonl",
        "review_errors": tmp_path / "review_errors.jsonl",
        "review_queue": tmp_path / "review_queue.jsonl",
    }
    document = {
        "document_id": "CM-001-doc-001",
        "source_id": "CM-001",
        "document_kind": "directory_page",
        "content": "directorio de centros",
        "content_status": "needs_content_review",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "review_required_before_ingest": True,
        "review_flags": ["directory_or_catalogue"],
    }
    paths["documents"].write_text(json.dumps(document) + "\n", encoding="utf-8")
    paths["review_decisions"].write_text(
        json.dumps({"document_id": "CM-001-doc-001", "decision": "verified"}) + "\n",
        encoding="utf-8",
    )
    manifest = {}
    _run_review(paths, manifest, force=False, cfg=_cfg())
    warnings = manifest["steps"]["review"]["warnings"]
    assert len(warnings) == 1
    assert "include_children" in warnings[0]["warning"]


def _fake_child_fetchers(monkeypatch, links_by_url=None):
    links_by_url = links_by_url or {}

    def fake_fetch(session, url, dest_dir, **kwargs):
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        raw = dest_dir / "source.html"
        raw.write_text("<html><body>hijo</body></html>", encoding="utf-8")
        return {
            "source_url": url,
            "final_url": url,
            "http_status": 200,
            "content_type": "text/html",
            "encoding": "utf-8",
            "raw_path": str(raw),
            "raw_sha256": "simulado",
            "size_bytes": 10,
            "fetched_at": "2026-11-28T00:00:00Z",
            "headers": {},
        }

    def fake_extract(path, content_type, base_url, encoding=None):
        return {
            "text": f"contenido extraído de {base_url}. " * 20,
            "title": "Hijo",
            "h1": "",
            "links": links_by_url.get(base_url, []),
            "extraction_method": "html.parser",
            "pages": None,
        }

    monkeypatch.setattr("sources.corpus.corpus.fetch_url", fake_fetch)
    monkeypatch.setattr("sources.corpus.corpus.extract_raw", fake_extract)


def _review_paths(tmp_path):
    return {
        "out_dir": tmp_path,
        "raw_dir": tmp_path / "raw",
        "documents": tmp_path / "documents.jsonl",
        "review_decisions": tmp_path / "review_decisions.jsonl",
        "review_errors": tmp_path / "review_errors.jsonl",
        "review_queue": tmp_path / "review_queue.jsonl",
    }


def _read_reviewed(paths):
    return {
        row["document_id"]: row
        for row in (
            json.loads(line)
            for line in paths["documents"].read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }


def test_run_review_applies_only_human_decisions_and_refreshes_queue(tmp_path):
    paths = _review_paths(tmp_path)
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
            "document_kind": "html_page",
            "content": "contenido suficiente",
            "content_chars": 20,
            "content_status": "needs_content_review",
            "index_policy": "index_after_content_review",
            "corpus_tier": "institutional_primary",
            "review_required_before_ingest": True,
            "review_flags": [],
        },
    ]
    items = [
        {"document_id": "A-1", "decision": "verified", "include_children": []},
        {"document_id": "B-1", "decision": "pending", "include_children": []},
    ]
    paths["documents"].write_text(
        "".join(json.dumps(row) + "\n" for row in documents), encoding="utf-8"
    )
    paths["review_decisions"].write_text(
        "".join(json.dumps(row) + "\n" for row in items), encoding="utf-8"
    )

    manifest = {}
    _run_review(paths, manifest, force=False, cfg=_cfg())

    reviewed = _read_reviewed(paths)
    assert reviewed["A-1"]["content_status"] == "verified_content"
    assert reviewed["B-1"]["content_status"] == "needs_content_review"
    assert manifest["steps"]["review"]["pending"] == 1
    decisions_after = [
        json.loads(line)
        for line in paths["review_decisions"].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert {row["document_id"]: row["decision"] for row in decisions_after} == {
        "A-1": "verified",
        "B-1": "pending",
    }
    queue_after = [
        json.loads(line)
        for line in paths["review_queue"].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [row["document_id"] for row in queue_after] == ["B-1"]


def test_run_review_nests_children_regardless_of_decision_order(tmp_path, monkeypatch):
    paths = _review_paths(tmp_path)
    parent = {
        "document_id": "IG-009-doc-001",
        "source_id": "IG-009",
        "title": "Padre",
        "document_kind": "html_page",
        "content": "contenido del padre",
        "content_status": "needs_content_review",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "review_required_before_ingest": True,
        "review_flags": [],
        "links": [{"url": "https://example.org/pagina1.html", "text": "Página 1", "same_domain": True}],
    }
    # La decisión del hijo va ANTES que la del padre: debe resolverse igual.
    decisions = [
        {"document_id": "IG-009-doc-002", "decision": "verified", "include_children": ["c1"]},
        {"document_id": "IG-009-doc-001", "decision": "verified", "include_children": ["c1"]},
    ]
    paths["documents"].write_text(json.dumps(parent) + "\n", encoding="utf-8")
    paths["review_decisions"].write_text(
        "".join(json.dumps(row) + "\n" for row in decisions), encoding="utf-8"
    )
    _fake_child_fetchers(
        monkeypatch,
        {
            "https://example.org/pagina1.html": [
                {"url": "https://example.org/pagina2.html", "text": "Página 2", "same_domain": True}
            ]
        },
    )

    manifest = {}
    _run_review(paths, manifest, force=False, cfg=_cfg(max_child_depth=3))

    reviewed = _read_reviewed(paths)
    assert set(reviewed) == {"IG-009-doc-001", "IG-009-doc-002", "IG-009-doc-003"}
    grandchild = reviewed["IG-009-doc-003"]
    assert grandchild["parent_document_id"] == "IG-009-doc-002"
    assert grandchild["root_document_id"] == "IG-009-doc-001"
    assert grandchild["document_url"] == "https://example.org/pagina2.html"
    # Herencia en cadena: nieto -> hijo -> padre verificado.
    assert grandchild["content_status"] == "verified_content"
    assert grandchild["index_eligible"] is True
    assert manifest["steps"]["review"]["children_created"] == 2
    assert manifest["steps"]["review"]["errors"] == 0


def test_run_review_stops_at_max_child_depth(tmp_path, monkeypatch):
    paths = _review_paths(tmp_path)
    parent = {
        "document_id": "IG-010-doc-001",
        "source_id": "IG-010",
        "title": "Padre",
        "document_kind": "html_page",
        "content": "contenido",
        "content_status": "needs_content_review",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "review_required_before_ingest": True,
        "review_flags": [],
    }
    decisions = [
        {"document_id": "IG-010-doc-001", "decision": "verified", "include_children": ["c1"]},
        {"document_id": "IG-010-doc-002", "decision": "verified", "include_children": ["c1"]},
    ]
    paths["documents"].write_text(json.dumps(parent) + "\n", encoding="utf-8")
    paths["review_decisions"].write_text(
        "".join(json.dumps(row) + "\n" for row in decisions), encoding="utf-8"
    )
    _fake_child_fetchers(
        monkeypatch,
        {
            "https://example.org/n1.html": [
                {"url": "https://example.org/n2.html", "text": "N2", "same_domain": True}
            ]
        },
    )

    # El padre apunta a n1 (c1) y el hijo a n2: con profundidad 2, n2 se bloquea.
    parent["links"] = [{"url": "https://example.org/n1.html", "text": "N1", "same_domain": True}]
    paths["documents"].write_text(json.dumps(parent) + "\n", encoding="utf-8")

    manifest = {}
    _run_review(paths, manifest, force=False, cfg=_cfg(max_child_depth=2))

    reviewed = _read_reviewed(paths)
    assert set(reviewed) == {"IG-010-doc-001", "IG-010-doc-002"}
    assert manifest["steps"]["review"]["errors"] >= 1
    depth_errors = [
        row for row in (
            json.loads(line)
            for line in paths["review_errors"].read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if "profundidad" in str(row.get("error", ""))
    ]
    assert depth_errors


def test_child_candidates_of_a_child_only_use_same_domain_links():
    child = {
        "document_id": "IG-011-doc-002",
        "child_links": [],
        "links": [
            {"url": "https://example.org/interno", "text": "Interno", "same_domain": True},
            {"url": "https://externo.org/fuera", "text": "Externo", "same_domain": False},
        ],
    }
    candidates = _child_candidates(child)
    assert [item["url"] for item in candidates] == ["https://example.org/interno"]


def test_resolve_extra_sources_builds_synthetic_sources(tmp_path):
    paths = {
        "extra_sources": tmp_path / "extra_sources.jsonl",
        "sources_extra": tmp_path / "sources_extra.jsonl",
    }
    records = [
        {
            "source_id": "BOE-001",
            "source_url": "https://www.boe.es/eli/es/lo/2004/12/28/1/con",
            "corpus_tier": "institutional_primary",
        }
    ]
    entries = [
        {"url": "https://www.boe.es/buscar/act.php?id=BOE-A-2022-14630"},
        {"url": "https://ongs.example.org/recurso", "notes": "Tercer sector"},
        {"url": "https://www.boe.es/eli/es/lo/2004/12/28/1/con"},
        {"url": "no-es-una-url"},
        {"url": "https://ongs.example.org/recurso"},
    ]
    paths["extra_sources"].write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in entries),
        encoding="utf-8",
    )

    resolved, info = _resolve_extra_sources(paths, _cfg(), records)

    assert [row["source_id"] for row in resolved] == ["WEB-001", "WEB-002"]
    assert [row["corpus_tier"] for row in resolved] == [
        "institutional_primary",
        "complementary_third_sector",
    ]
    assert all(row["origin"] == "manual_intake" for row in resolved)
    assert all(row["acquisition_status"] == "manual_intake" for row in resolved)
    assert all(row["content_status"] == "needs_content_review" for row in resolved)
    assert all(row["geographic_scope"] == "unknown_verify" for row in resolved)
    assert all(row["priority"] == "P1" for row in resolved)
    assert info["resolved"] == 2
    assert len(info["ignored"]) == 3
    # El resultado resuelto queda persistido para el resto de pasos.
    persisted = [json.loads(line) for line in paths["sources_extra"].read_text().splitlines()]
    assert [row["source_id"] for row in persisted] == ["WEB-001", "WEB-002"]


def test_resolve_extra_sources_keeps_assigned_ids(tmp_path):
    paths = {
        "extra_sources": tmp_path / "extra_sources.jsonl",
        "sources_extra": tmp_path / "sources_extra.jsonl",
    }
    entries = [
        {"url": "https://a.example.org/uno"},
        {"url": "https://a.example.org/dos"},
    ]
    paths["extra_sources"].write_text(
        "".join(json.dumps(row) + "\n" for row in entries), encoding="utf-8"
    )
    resolved, _ = _resolve_extra_sources(paths, _cfg(), [])
    assert [row["source_id"] for row in resolved] == ["WEB-001", "WEB-002"]

    # Se borra la primera entrada: la segunda conserva su identificador.
    paths["extra_sources"].write_text(json.dumps(entries[1]) + "\n", encoding="utf-8")
    resolved, info = _resolve_extra_sources(paths, _cfg(), [])
    assert [row["source_id"] for row in resolved] == ["WEB-002"]
    assert info["resolved"] == 1


def test_resolve_extra_sources_ignores_urls_already_in_corpus(tmp_path):
    paths = {
        "extra_sources": tmp_path / "extra_sources.jsonl",
        "sources_extra": tmp_path / "sources_extra.jsonl",
        "documents": tmp_path / "documents.jsonl",
    }
    paths["documents"].write_text(
        json.dumps(
            {
                "document_id": "IG-003-doc-002",
                "document_url": "https://example.org/guia.pdf",
                "final_url": "https://example.org/guia.pdf",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    records = [
        {
            "source_id": "BOE-001",
            "source_url": "https://www.boe.es/eli/es/lo/2004/12/28/1/con",
            "corpus_tier": "institutional_primary",
        }
    ]
    entries = [
        # Variantes de algo ya descargado como hijo.
        {"url": "http://example.org/guia.pdf"},
        {"url": "https://example.org/guia.pdf#pagina=3"},
        # Variante con barra final de una fuente del manifiesto.
        {"url": "https://www.boe.es/eli/es/lo/2004/12/28/1/con/"},
        # Esta sí es nueva.
        {"url": "https://example.org/nueva"},
    ]
    paths["extra_sources"].write_text(
        "".join(json.dumps(row) + "\n" for row in entries), encoding="utf-8"
    )

    resolved, info = _resolve_extra_sources(paths, _cfg(), records)

    assert [row["source_url"] for row in resolved] == ["https://example.org/nueva"]
    assert [row["source_id"] for row in resolved] == ["WEB-001"]
    assert len(info["ignored"]) == 3
    assert any("documento: IG-003-doc-002" in item["reason"] for item in info["ignored"])
    assert any("manifiesto: BOE-001" in item["reason"] for item in info["ignored"])


def test_append_extra_urls_deduplicates(tmp_path):
    path = tmp_path / "extra_sources.jsonl"
    assert _append_extra_urls(path, ["https://a.example.org/x"]) == 1
    assert _append_extra_urls(path, ["https://a.example.org/x", "https://b.example.org/y"]) == 1
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert [row["url"] for row in rows] == [
        "https://a.example.org/x",
        "https://b.example.org/y",
    ]


def test_unknown_scope_adds_scope_unverified_flag():
    source = _record("WEB-001", geographic_scope="unknown_verify")
    fetch_row = {"content_type": "text/html", "raw_path": "/tmp/x.html"}
    extracted = {"text": "x" * 500, "title": "Nueva", "links": [], "extraction_method": "html.parser"}
    document = _build_document(source, fetch_row, extracted, _cfg())
    assert "scope_unverified" in document["review_flags"]
    assert "regional_or_local_scope" not in document["review_flags"]


def test_run_extract_drops_a_document_when_its_source_is_retired(tmp_path):
    """Retirar una fuente de `sources.jsonl` debe rehacer documents.jsonl."""
    raw = tmp_path / "source.html"
    raw.write_text(
        "<html><body><article><h1>Título</h1><p>"
        + "Texto de prueba suficiente para la extracción. " * 40
        + "</p></article></body></html>",
        encoding="utf-8",
    )
    paths = {
        "sources": tmp_path / "sources.jsonl",
        "fetch": tmp_path / "fetch.jsonl",
        "documents": tmp_path / "documents.jsonl",
        "failed": tmp_path / "failed.jsonl",
    }
    sources = [_record("WEB-001"), _record("WEB-002")]
    fetch_rows = [
        {
            "source_id": source["source_id"],
            "source_url": source["source_url"],
            "final_url": source["source_url"],
            "http_status": 200,
            "content_type": "text/html",
            "encoding": "utf-8",
            "raw_path": str(raw),
            "raw_file": f"raw/{source['source_id']}/source.html",
            "raw_sha256": "simulado",
            "size_bytes": raw.stat().st_size,
            "fetched_at": "2026-11-28T00:00:00Z",
            "headers": {},
        }
        for source in sources
    ]
    paths["sources"].write_text(
        "".join(json.dumps(row) + "\n" for row in sources), encoding="utf-8"
    )
    paths["fetch"].write_text(
        "".join(json.dumps(row) + "\n" for row in fetch_rows), encoding="utf-8"
    )
    manifest: dict = {}

    def run() -> list[dict]:
        _run_extract(
            paths,
            _cfg(),
            manifest,
            source_manifest_path=tmp_path / "manifiesto.json",
            source_manifest_sha256="manifiesto",
            force=False,
        )
        return [
            json.loads(line)
            for line in paths["documents"].read_text().splitlines()
            if line.strip()
        ]

    assert [row["source_id"] for row in run()] == ["WEB-001", "WEB-002"]

    # Se retira WEB-001: sin --force, el fingerprint debe detectar el cambio.
    paths["sources"].write_text(json.dumps(sources[1]) + "\n", encoding="utf-8")
    assert [row["source_id"] for row in run()] == ["WEB-002"]


def _duplicate_doc(
    document_id: str,
    source_id: str,
    content: str,
    *,
    status: str = "verified_content",
    priority: str = "P0",
    parent_document_id: str | None = None,
) -> dict:
    import hashlib

    document = {
        "document_id": document_id,
        "source_id": source_id,
        "title": document_id,
        "content": content,
        "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "content_chars": len(content),
        "content_status": status,
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "priority": priority,
        "origin": "manual_intake" if source_id.startswith("WEB-") else "manifest",
        "review_flags": [],
        "index_eligible": status == "verified_content",
    }
    if parent_document_id:
        document["parent_document_id"] = parent_document_id
    return document


def test_resolve_duplicates_keeps_the_manifest_source():
    content = "Artículo primero. La violencia de género comprende todo acto. " * 60
    manifest = _duplicate_doc("BOE-001-doc-001", "BOE-001", content)
    manual = _duplicate_doc("WEB-001-doc-001", "WEB-001", content)

    records = _resolve_duplicates([manual, manifest])

    assert manual["duplicate_of"] == "BOE-001-doc-001"
    assert manual["duplicate_similarity"] == 1.0
    assert manual["index_eligible"] is False
    assert "duplicate_content" in manual["review_flags"]
    assert "duplicate_of" not in manifest
    assert manifest["index_eligible"] is True
    assert [row["document_id"] for row in records] == ["WEB-001-doc-001"]
    assert records[0]["action"] == "not_indexed"


def test_resolve_duplicates_accepts_near_duplicates_below_exact_hash():
    base = " ".join(
        f"Artículo {index}: la administración garantiza la asistencia integral "
        "y el acompañamiento a las víctimas."
        for index in range(80)
    )
    near = base + " Añadido menor de cabecera y pie de página."
    first = _duplicate_doc("BOE-001-doc-001", "BOE-001", base)
    second = _duplicate_doc("WEB-001-doc-001", "WEB-001", near)

    records = _resolve_duplicates([first, second])

    assert len(records) == 1
    assert records[0]["similarity"] < 1.0
    assert records[0]["similarity"] >= 0.9


def test_resolve_duplicates_clears_marks_when_content_changes():
    content = "Contenido repetido de la guía institucional. " * 60
    first = _duplicate_doc("AAA-001-doc-001", "AAA-001", content)
    second = _duplicate_doc("BBB-001-doc-001", "BBB-001", content)

    _resolve_duplicates([first, second])
    assert second["duplicate_of"] == "AAA-001-doc-001"

    second["content"] = "Texto distinto sobre otra materia completamente diferente. " * 60
    second["content_sha256"] = ""
    records = _resolve_duplicates([first, second])

    assert "duplicate_of" not in second
    assert records == []


def test_index_eligible_rejects_a_duplicate_document():
    document = _duplicate_doc("WEB-001-doc-001", "WEB-001", "x" * 800)
    document["duplicate_of"] = "BOE-001-doc-001"
    assert _index_eligible(document) is False


def test_run_review_does_not_materialize_a_duplicate_child(tmp_path, monkeypatch):
    paths = _review_paths(tmp_path)
    paths["duplicates"] = tmp_path / "duplicates.jsonl"
    url = "https://example.org/repetido.html"
    repeated = f"contenido extraído de {url}. " * 20
    existing = _duplicate_doc("BOE-001-doc-001", "BOE-001", repeated)
    parent = {
        "document_id": "IG-020-doc-001",
        "source_id": "IG-020",
        "title": "Padre",
        "document_kind": "html_page",
        "content": "contenido breve del padre",
        "content_status": "needs_content_review",
        "index_policy": "index_after_content_review",
        "corpus_tier": "institutional_primary",
        "priority": "P0",
        "review_flags": [],
        "review_required_before_ingest": True,
    }
    paths["documents"].write_text(
        json.dumps(existing) + "\n" + json.dumps(parent) + "\n", encoding="utf-8"
    )
    paths["review_decisions"].write_text(
        json.dumps(
            {
                "document_id": "IG-020-doc-001",
                "decision": "verified",
                "include_children": [url],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    _fake_child_fetchers(monkeypatch)

    manifest: dict = {}
    _run_review(paths, manifest, force=False, cfg=_cfg())

    reviewed = _read_reviewed(paths)
    assert set(reviewed) == {"BOE-001-doc-001", "IG-020-doc-001"}
    step = manifest["steps"]["review"]
    assert step["children_created"] == 0
    assert step["duplicates"]["found"] == 1
    assert step["duplicates"]["not_materialized"] == 1
    records = [
        json.loads(line)
        for line in paths["duplicates"].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert records[0]["action"] == "not_materialized"
    assert records[0]["duplicate_of"] == "BOE-001-doc-001"


def test_resolve_extra_sources_does_not_flag_its_own_document(tmp_path):
    paths = {
        "extra_sources": tmp_path / "extra_sources.jsonl",
        "sources_extra": tmp_path / "sources_extra.jsonl",
        "documents": tmp_path / "documents.jsonl",
    }
    url = "https://example.org/observatorio/"
    paths["extra_sources"].write_text(json.dumps({"url": url}) + "\n", encoding="utf-8")
    paths["documents"].write_text(
        json.dumps(
            {
                "document_id": "WEB-001-doc-001",
                "source_id": "WEB-001",
                "document_url": url,
                "final_url": url,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    resolved, info = _resolve_extra_sources(paths, _cfg(), [])

    assert [row["source_id"] for row in resolved] == ["WEB-001"]
    assert info["ignored"] == []
