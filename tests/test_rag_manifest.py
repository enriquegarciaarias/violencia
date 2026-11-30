"""Tests de las fuentes legales añadidas al manifiesto RAG v1.1."""

from __future__ import annotations

from sources.rag.build_manifest import NEW_BOE_RECORDS, NEW_TERRITORIAL_RECORDS


def test_new_boe_records_cover_missing_legal_sources():
    by_id = {record["source_id"]: record for record in NEW_BOE_RECORDS}

    assert set(by_id) == {"BOE-005", "BOE-006", "BOE-007"}

    expected = {
        "BOE-005": "https://www.boe.es/eli/es/lo/2022/09/06/10/con",
        "BOE-006": "https://www.boe.es/eli/es/rd/1997/05/23/738/con",
        "BOE-007": "https://www.boe.es/eli/es/rd/2022/09/13/752/con",
    }
    for source_id, url in expected.items():
        record = by_id[source_id]
        assert record["source_url"] == url
        assert record["source_type"] == "legislation"
        assert record["acquisition_status"] == "verified_url"
        assert record["content_status"] == "needs_content_review"
        assert record["review_required_before_ingest"] is True
        assert record["geographic_scope"] == "national"


def test_new_boe_records_priorities():
    priorities = {record["source_id"]: record["priority"] for record in NEW_BOE_RECORDS}

    assert priorities == {"BOE-005": "P0", "BOE-006": "P1", "BOE-007": "P2"}


def test_new_territorial_records_cover_two_communities():
    by_id = {record["source_id"]: record for record in NEW_TERRITORIAL_RECORDS}

    assert set(by_id) == {"AND-001", "AND-002", "CAT-001", "CAT-002"}

    expected = {
        "AND-001": "Andalucía",
        "AND-002": "Andalucía",
        "CAT-001": "Cataluña",
        "CAT-002": "Cataluña",
    }
    for source_id, community in expected.items():
        record = by_id[source_id]
        assert record["autonomous_communities"] == [community]
        assert record["geographic_scope"] == "autonomous_community"
        assert record["priority"] == "P0"
        assert record["acquisition_status"] == "verified_url"
        assert record["content_status"] == "needs_content_review"
        assert record["index_policy"] == "index_after_content_review"
        assert record["review_required_before_ingest"] is True


def test_territorial_records_do_not_enter_routed_domains():
    routed = {
        "urgent_healthcare",
        "injury_documentation",
        "housing_assistance",
        "emergency_accommodation",
    }
    for record in NEW_TERRITORIAL_RECORDS:
        assert not (set(record["support_domain"]) & routed), record["source_id"]


def test_cat001_declares_hotline_child():
    by_id = {record["source_id"]: record for record in NEW_TERRITORIAL_RECORDS}
    children = by_id["CAT-001"]["child_documents"]

    assert len(children) == 1
    assert children[0]["source_url"].endswith(
        "linia-datencio-contra-la-violencia-masclista-900-900-120-/"
    )
    assert children[0]["content_status"] == "needs_content_review"
