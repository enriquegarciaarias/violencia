"""Construye y valida el manifiesto v1.1 de fuentes RAG.

El manifiesto v1.0 es un inventario de fuentes. Esta utilidad:

- conserva la procedencia y el contenido original de cada registro;
- normaliza etiquetas nativas, grupos y ámbito territorial;
- separa ``acquisition_status`` (URL) de ``content_status`` (contenido);
- hace explícitos los alias, los registros internos y las políticas de indexado;
- corrige las URLs verificadas y añade fuentes concretas que cubren huecos;
- valida el resultado antes de escribirlo.

No sustituye al manifiesto v1.0: escribe una versión nueva.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sources.ingest.categories import CATEGORY_ORIGINAL, CORE_GROUPS, group_for

TODAY = date.today().isoformat()
# Fecha de verificación de las fuentes que se añaden desde código (``new_record``).
# Se fija a propósito para que reconstruir el manifiesto no se convierta en una
# reverificación ficticia de URLs: si se añaden fuentes nuevas, actualizar esta
# constante (o pasar ``last_url_checked`` al registro).
NEW_RECORD_CHECK_DATE = "2026-11-27"
MANIFEST_VERSION = "1.1"

VALID_GROUPS = set(CORE_GROUPS) | {"other"}

CATEGORY_ALIASES = {
    "Reporting": "DV report procedure/Documentation",
    "Healthcare information": "Healthcare information (counselling, psychiatrist, doctor etc.)",
}

GEO_SCOPES = {
    "national",
    "national_framework_regional_management",
    "multi_autonomous_community",
    "autonomous_community",
    "regional_limited",
    "regional_and_local",
    "national_and_regional",
    "not_applicable",
}

ACQUISITION_STATUSES = {
    "verified_url",
    "verified_landing_page",
    "candidate_url_check",
    "research_required",
    "duplicate_alias",
    "landing_page_only",
    "candidate_subdocument",
    "internal_only",
}

CONTENT_STATUSES = {
    "verified_content",
    "needs_content_review",
    "needs_child_extraction",
    "needs_url_verification",
    "no_document_yet",
    "historical",
    "superseded",
    "alias_only",
    "not_a_source",
}

INDEX_POLICIES = {
    "index_after_content_review",
    "index_child_documents_only",
    "alias_only",
    "do_not_index",
}

CORPUS_TIERS = {
    "institutional_primary",
    "complementary_third_sector",
    "internal",
}

ALLOWED_DOMAINS = {
    "boe.es",
    "www.boe.es",
    "violenciagenero.igualdad.gob.es",
    "www.igualdad.gob.es",
    "www.sanidad.gob.es",
    "observatoriosaludmujeres.sanidad.gob.es",
    "www.policia.es",
    "web.guardiacivil.es",
    "www.mjusticia.gob.es",
    "www.comunidad.madrid",
    "sepe.es",
    "www.sepe.es",
    "juntadeandalucia.es",
    "www.juntadeandalucia.es",
    "sspa.juntadeandalucia.es",
    "www.sspa.juntadeandalucia.es",
    "igualtat.gencat.cat",
    "scientiasalut.gencat.cat",
}

SOURCE_FIELDS = [
    "source_id",
    "title",
    "issuer",
    "source_type",
    "source_url",
    "format_expected",
    "native_categories",
    "category_group",
    "support_domain",
    "geographic_scope",
    "geographic_scope_raw",
    "autonomous_communities",
    "province",
    "municipality",
    "territory_notes",
    "extract_fields",
    "ingestion_method",
    "document_selector",
    "priority",
    "acquisition_status",
    "content_status",
    "index_policy",
    "corpus_tier",
    "canonical_source_id",
    "supersedes",
    "superseded_by",
    "supersession_note",
    "review_required_before_ingest",
    "verification_note",
    "refresh_policy",
    "rag_use",
    "last_url_checked",
    "last_content_verified",
    "document_version",
    "legal_reference",
    "child_documents",
    "manifest_version",
    "dataset_context",
    "dataset_revision",
    "language_source",
    "language_query_expected",
    "embedding_recommendation",
]

EMPTY_RECORD: dict[str, Any] = {
    "source_id": None,
    "title": None,
    "issuer": None,
    "source_type": None,
    "source_url": None,
    "format_expected": [],
    "native_categories": [],
    "category_group": [],
    "support_domain": [],
    "geographic_scope": "national",
    "geographic_scope_raw": None,
    "autonomous_communities": [],
    "province": None,
    "municipality": None,
    "territory_notes": None,
    "extract_fields": [],
    "ingestion_method": None,
    "document_selector": None,
    "priority": "P2",
    "acquisition_status": "verified_url",
    "content_status": "needs_content_review",
    "index_policy": "index_after_content_review",
    "corpus_tier": "institutional_primary",
    "canonical_source_id": None,
    "supersedes": [],
    "superseded_by": [],
    "supersession_note": None,
    "review_required_before_ingest": True,
    "verification_note": None,
    "refresh_policy": None,
    "rag_use": None,
    "last_url_checked": NEW_RECORD_CHECK_DATE,
    "last_content_verified": None,
    "document_version": None,
    "legal_reference": None,
    "child_documents": [],
    "manifest_version": MANIFEST_VERSION,
    "dataset_context": None,
    "dataset_revision": None,
    "language_source": "es",
    "language_query_expected": ["en", "es"],
    "embedding_recommendation": "multilingual",
}

DEFAULT_CONTENT_STATUS = {
    "verified_url": "needs_content_review",
    "verified_landing_page": "needs_child_extraction",
    "candidate_url_check": "needs_url_verification",
    "research_required": "no_document_yet",
    "duplicate_alias": "alias_only",
    "landing_page_only": "needs_url_verification",
    "candidate_subdocument": "needs_child_extraction",
    "internal_only": "not_a_source",
}

DEFAULT_SELECTORS: dict[str, str] = {
    "IG-001": "main content; one record per channel and service condition",
    "IG-002": "main content; eligibility, application route and contact",
    "IG-003": "main content; one record per right",
    "IG-004": "main content; one record per accreditation route",
    "IG-005": "DERA tables; one record per autonomous community and reference year",
    "IG-006": "one record per autonomous community description",
    "IG-007": "main guide; one record per topic or step",
    "BOE-001": "one document per article; retain article number and heading",
    "BOE-002": "one document per article; retain article number and heading",
    "BOE-003": "one document per article; retain article number and heading",
    "BOE-004": "articles on eligibility, amount and application procedure",
    "BOE-005": "one document per article; retain article number and heading",
    "BOE-006": "articles on eligibility, aid types and application procedure",
    "BOE-007": "articles on functions, composition and operation",
    "JUST-001": "one record per office in the directory",
    "JUST-002": "main content; eligibility and application route",
    "POL-001": "PDF; chunk by heading",
    "POL-002": "PDF; one document per section or step",
    "GC-001": "main page plus one record per EMUME row in the CSV",
    "SAN-001": "catalogue; enqueue each linked protocol as a child document",
    "SAN-002": "full protocol; chunk by section and care pathway",
    "SAN-003": "full guidance; chunk by clinical pathway",
    "SAN-004": "full protocol; chunk by clinical workflow",
    "SAN-005": "full protocol; chunk by age group and workflow",
    "CM-001": "one record per centre or service where detail is available",
    "CM-002": "one record for the 012 Mujer service",
    "CM-003": "main content; legal aid eligibility and application",
    "CM-004": "one record per named centre or service",
    "CM-005": "organisational overview; follow links to service pages",
    "ECON-001": "PDF; historical context and article 27 framework",
    "ECON-002": "main content; one record per benefit or programme",
    "ECON-003": "main content; eligibility, amount and application route",
    "ECON-004": "main content; one record per training or insertion programme",
    "HOUS-001": "articles 124-125 and related provisions",
    "HOUS-002": "aggregate map; do not create centre records; enqueue regional directories",
    "HEALTH-001": "alias only; do not create documents",
    "HEALTH-002": "linked patient information sheet; one child document",
    "CHILD-001": "alias only; do not create documents",
    "CHILD-002": "alias only; do not create documents",
    "NETWORK-001": "one record per association after verifying its service page",
    "MISC-001": "internal curation record; do not index",
    "IG-008": "main content; one record per device type or legal measure",
    "IG-009": "main guide; one record per actor or phase",
    "IG-010": "main content; one record per measure",
    "IG-011": "main content; one record per right or route",
    "IG-012": "main content; one record per step",
    "IG-013": "main content; one record per indicator or violence type",
}


def normalize_category(label: str) -> str:
    """Devuelve la etiqueta exacta del dataset o falla."""
    label = " ".join(str(label).split())
    if label == "DV survivors' network/Online support groups":
        label = "DV survivors\u2019 network/ (Online) support groups"
    label = CATEGORY_ALIASES.get(label, label)
    if label not in CATEGORY_ORIGINAL:
        raise ValueError(f"Etiqueta nativa desconocida: {label!r}")
    return label


def normalize_categories(labels: list[str]) -> list[str]:
    out: list[str] = []
    for label in labels:
        normalized = normalize_category(label)
        if normalized not in out:
            out.append(normalized)
    return out


def normalize_groups(groups: list[str]) -> list[str]:
    out: list[str] = []
    for group in groups:
        if group not in VALID_GROUPS:
            raise ValueError(f"Grupo desconocido: {group!r}")
        if group not in out:
            out.append(group)
    if not out:
        raise ValueError("category_group no puede estar vacío")
    return out


def default_content_status(acquisition_status: str) -> str:
    return DEFAULT_CONTENT_STATUS[acquisition_status]


def default_index_policy(acquisition_status: str, content_status: str) -> str:
    if acquisition_status == "duplicate_alias":
        return "alias_only"
    if acquisition_status == "internal_only":
        return "do_not_index"
    if content_status == "needs_child_extraction":
        return "index_child_documents_only"
    if acquisition_status == "verified_url":
        return "index_after_content_review"
    return "do_not_index"


def default_review_required(content_status: str) -> bool:
    return content_status in {
        "needs_content_review",
        "needs_child_extraction",
        "needs_url_verification",
        "no_document_yet",
        "historical",
    }


def _territory_from_raw(raw: dict[str, Any]) -> tuple[list[str], str | None, str | None, str | None]:
    territory = raw.get("territory_fields") or {}
    ac = territory.get("autonomous_community")
    if isinstance(ac, list):
        autonomous_communities = [str(x) for x in ac]
    elif isinstance(ac, str) and ac not in {
        "multiple",
        "varies",
        "SNS common framework",
        "implementation_by_region",
    }:
        autonomous_communities = [ac]
    else:
        autonomous_communities = []

    province = territory.get("province")
    if province in {"varies", "province-level EMUME remit"}:
        province = None

    municipality = territory.get("municipality")
    if municipality in {"varies", "multiple", "directory", "police_stations"}:
        municipality = None

    notes = None
    if ac == "multiple":
        notes = "múltiples comunidades autónomas"
    elif ac == "varies":
        notes = "varía por comunidad autónoma"
    elif ac == "SNS common framework":
        notes = "marco común del Sistema Nacional de Salud"
    elif ac == "implementation_by_region":
        notes = "marco estatal; implementación autonómica"
    elif province == "province-level EMUME remit":
        notes = "EMUME de ámbito provincial"
    elif territory.get("municipality") == "police_stations":
        notes = "comisarías de ámbito local"
    elif territory.get("municipality") == "directory":
        notes = "directorio de oficinas"

    return autonomous_communities, province, municipality, notes


def finalize_record(record: dict[str, Any]) -> dict[str, Any]:
    """Devuelve el registro con el orden de campos del esquema v1.1."""
    out: dict[str, Any] = {}
    for field in SOURCE_FIELDS:
        out[field] = record.get(field, EMPTY_RECORD.get(field))
    return out


def new_record(**kwargs: Any) -> dict[str, Any]:
    record = dict(EMPTY_RECORD)
    record.update(kwargs)
    record.setdefault("manifest_version", MANIFEST_VERSION)
    record.setdefault("last_url_checked", NEW_RECORD_CHECK_DATE)
    if not record.get("dataset_context"):
        record["dataset_context"] = DATASET_CONTEXT
    if not record.get("dataset_revision"):
        record["dataset_revision"] = DATASET_REVISION
    record.setdefault("language_source", "es")
    record.setdefault("language_query_expected", ["en", "es"])
    record.setdefault("embedding_recommendation", "multilingual")
    if not record.get("geographic_scope_raw"):
        record["geographic_scope_raw"] = record.get("geographic_scope")

    acquisition_status = record["acquisition_status"]
    if not kwargs.get("content_status"):
        record["content_status"] = default_content_status(acquisition_status)
    if not kwargs.get("index_policy"):
        record["index_policy"] = default_index_policy(
            acquisition_status, record["content_status"]
        )
    if "review_required_before_ingest" not in kwargs:
        record["review_required_before_ingest"] = default_review_required(
            record["content_status"]
        )

    record["native_categories"] = normalize_categories(record.get("native_categories", []))
    record["category_group"] = normalize_groups(record.get("category_group", []))
    return finalize_record(record)


def build_record(raw: dict[str, Any], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    overrides = dict(overrides or {})
    source_id = raw["source_id"]
    acquisition_status = overrides.pop("acquisition_status", raw["status"])
    content_status = overrides.pop(
        "content_status", default_content_status(acquisition_status)
    )
    index_policy = overrides.pop(
        "index_policy", default_index_policy(acquisition_status, content_status)
    )
    review_required = overrides.pop(
        "review_required_before_ingest", default_review_required(content_status)
    )

    autonomous_communities, province, municipality, notes = _territory_from_raw(raw)
    geographic_scope_raw = raw["geographic_scope"]
    geographic_scope = overrides.pop(
        "geographic_scope", GEO_SCOPE_MAP[geographic_scope_raw]
    )

    record: dict[str, Any] = {
        "source_id": source_id,
        "title": raw["title"],
        "issuer": raw["issuer"],
        "source_type": raw["source_type"],
        "source_url": raw.get("url"),
        "format_expected": raw.get("format_expected", []),
        "native_categories": normalize_categories(raw.get("native_categories", [])),
        "category_group": normalize_groups(raw.get("category_group", [])),
        "support_domain": raw.get("support_domain", []),
        "geographic_scope": geographic_scope,
        "geographic_scope_raw": geographic_scope_raw,
        "autonomous_communities": autonomous_communities,
        "province": province,
        "municipality": municipality,
        "territory_notes": notes,
        "extract_fields": raw.get("extract_fields", []),
        "ingestion_method": raw.get("ingestion_method"),
        "document_selector": DEFAULT_SELECTORS.get(
            source_id, "main content; chunk by heading"
        ),
        "priority": raw.get("priority", "P2"),
        "acquisition_status": acquisition_status,
        "content_status": content_status,
        "index_policy": index_policy,
        "corpus_tier": "institutional_primary",
        "canonical_source_id": None,
        "supersedes": [],
        "superseded_by": [],
        "supersession_note": None,
        "review_required_before_ingest": review_required,
        "verification_note": raw.get("verification_note"),
        "refresh_policy": raw.get("refresh_policy"),
        "rag_use": raw.get("rag_use"),
        "last_url_checked": raw.get("last_checked", TODAY),
        "last_content_verified": None,
        "document_version": None,
        "legal_reference": None,
        "child_documents": [],
        "manifest_version": MANIFEST_VERSION,
        "dataset_context": raw.get("dataset_context", DATASET_CONTEXT),
        "dataset_revision": raw.get("dataset_revision", DATASET_REVISION),
        "language_source": raw.get("language_source", "es"),
        "language_query_expected": raw.get("language_query_expected", ["en", "es"]),
        "embedding_recommendation": raw.get("embedding_recommendation", "multilingual"),
    }
    record.update(overrides)
    # Normalizar de nuevo por si el override introdujo etiquetas o grupos.
    record["native_categories"] = normalize_categories(record["native_categories"])
    record["category_group"] = normalize_groups(record["category_group"])
    return finalize_record(record)


GEO_SCOPE_MAP = {
    "national": "national",
    "autonomous_community": "autonomous_community",
    "regional_limited": "regional_limited",
    "national_framework_regional_management": "national_framework_regional_management",
    "autonomous_communities": "multi_autonomous_community",
    "regional_and_local": "regional_and_local",
    "national_and_regional": "national_and_regional",
    "not_applicable": "not_applicable",
}

DATASET_CONTEXT = "Spiderman01/Domestic_violence_info_support_fromposts"
DATASET_REVISION = "e80969d0805e77d3129a06e4758d95a32dc834d9"

# Correcciones de URL verificadas el 2026-11-27.
URL_FIXES = {
    "IG-001": "https://violenciagenero.igualdad.gob.es/informacion-3/recursos/telefono016/",
    "IG-002": "https://violenciagenero.igualdad.gob.es/informacion-3/recursos/serviciotecnico/",
    "IG-003": "https://violenciagenero.igualdad.gob.es/informacion-3/derechos/",
    "IG-004": "https://violenciagenero.igualdad.gob.es/informacion-3/acreditacion/",
    "IG-007": "https://violenciagenero.igualdad.gob.es/informacion-3/puntovioleta/",
    "JUST-002": "https://www.mjusticia.gob.es/es/ciudadania/tramites/asistencia-juridica-gratuita",
    "HOUS-001": "https://www.boe.es/buscar/act.php?id=BOE-A-2026-8872&p=20261022&tn=1",
}

OVERRIDES: dict[str, dict[str, Any]] = {
    "IG-001": {
        "source_url": URL_FIXES["IG-001"],
        "acquisition_status": "verified_url",
        "verification_note": (
            "URL canónica verificada el 2026-11-27; la página cubre 016, "
            "WhatsApp, correo, chat, horarios, idiomas y accesibilidad."
        ),
        "child_documents": [
            {
                "title": "Servicio 016: información sobre canales y condiciones de atención",
                "source_url": "https://violenciagenero.igualdad.gob.es/wp-content/uploads/Servicio_016.pdf",
                "format": "PDF",
                "acquisition_status": "verified_url",
                "content_status": "needs_content_review",
            }
        ],
    },
    "IG-002": {
        "source_url": URL_FIXES["IG-002"],
        "acquisition_status": "verified_url",
        "verification_note": (
            "URL canónica de ATENPRO verificada el 2026-11-27; incluye "
            "requisitos, vías de solicitud y contactos."
        ),
    },
    "IG-003": {
        "source_url": URL_FIXES["IG-003"],
        "acquisition_status": "verified_url",
        "verification_note": "URL canónica de la Guía de derechos verificada el 2026-11-27.",
    },
    "IG-004": {
        "source_url": URL_FIXES["IG-004"],
        "acquisition_status": "verified_url",
        "verification_note": "URL canónica de acreditación verificada el 2026-11-27.",
    },
    "IG-005": {
        "geographic_scope": "multi_autonomous_community",
        "territory_notes": (
            "datos agregados de comunidades autónomas; no es un directorio de centros"
        ),
        "content_status": "needs_child_extraction",
        "index_policy": "index_child_documents_only",
        "review_required_before_ingest": True,
    },
    "IG-006": {
        "geographic_scope": "multi_autonomous_community",
        "territory_notes": (
            "datos agregados de comunidades autónomas; no es un directorio de centros"
        ),
        "content_status": "needs_child_extraction",
        "index_policy": "index_child_documents_only",
        "review_required_before_ingest": True,
    },
    "IG-007": {
        "source_url": URL_FIXES["IG-007"],
        "acquisition_status": "verified_url",
        "verification_note": "URL canónica de Punto Violeta verificada el 2026-11-27.",
    },
    "BOE-001": {"legal_reference": "Ley Orgánica 1/2004", "document_version": "texto consolidado"},
    "BOE-002": {"legal_reference": "Ley 4/2015", "document_version": "texto consolidado"},
    "BOE-003": {"legal_reference": "Ley Orgánica 8/2021", "document_version": "texto consolidado"},
    "BOE-004": {
        "legal_reference": "Real Decreto 1452/2005",
        "document_version": "texto consolidado",
        "geographic_scope": "national_framework_regional_management",
        "territory_notes": "marco estatal; implementación autonómica",
    },
    "JUST-001": {
        "geographic_scope": "regional_limited",
        "territory_notes": (
            "solo oficinas dependientes del Ministerio de Justicia en esas comunidades"
        ),
        "content_status": "needs_child_extraction",
        "index_policy": "index_child_documents_only",
        "review_required_before_ingest": True,
    },
    "JUST-002": {
        "source_url": URL_FIXES["JUST-002"],
        "acquisition_status": "verified_url",
        "geographic_scope": "national_framework_regional_management",
        "territory_notes": "marco estatal; implementación autonómica",
        "verification_note": (
            "URL correcta de asistencia jurídica gratuita verificada el 2026-11-27."
        ),
    },
    "POL-002": {
        "acquisition_status": "verified_url",
        "verification_note": (
            "PDF oficial verificado el 2026-11-27; revisar versión y vigencia antes de indexar."
        ),
    },
    "SAN-001": {
        "content_status": "needs_child_extraction",
        "index_policy": "index_child_documents_only",
        "review_required_before_ingest": True,
        "verification_note": (
            "Es un catálogo de protocolos; no indexar el texto del catálogo como "
            "protocolo. Encolar cada documento enlazado."
        ),
    },
    "SAN-002": {
        "legal_reference": "Protocolo común SNS 2023 (violencia sexual)",
        "document_version": "2023",
        "supersedes": ["SAN-004"],
        "supersession_note": (
            "Sustituye la guidance de violencia sexual de 2012; SAN-004 sigue "
            "siendo referencia para violencia de género."
        ),
    },
    "SAN-003": {
        "legal_reference": "Guía de pautas básicas SNS 2023",
        "document_version": "2023",
        "supersedes": ["SAN-004"],
        "supersession_note": (
            "Sustituye la guidance de violencia sexual de 2012; SAN-004 sigue "
            "siendo referencia para violencia de género."
        ),
    },
    "SAN-004": {
        "legal_reference": "Protocolo común SNS 2012",
        "document_version": "2012",
        "content_status": "historical",
        "superseded_by": ["SAN-002", "SAN-003"],
        "supersession_note": (
            "Para atención a violencia sexual, el protocolo de 2023 sustituye la "
            "guidance relevante; el protocolo de 2012 sigue siendo referencia "
            "para violencia de género."
        ),
    },
    "SAN-005": {
        "legal_reference": "Protocolo común SNS 2023 (CoViNNA)",
        "document_version": "2023",
    },
    "CM-001": {
        "geographic_scope": "autonomous_community",
        "autonomous_communities": ["Comunidad de Madrid"],
        "province": "Madrid",
        "territory_notes": "ámbito autonómico de la Comunidad de Madrid",
    },
    "CM-002": {
        "geographic_scope": "autonomous_community",
        "autonomous_communities": ["Comunidad de Madrid"],
        "province": "Madrid",
        "territory_notes": "ámbito autonómico de la Comunidad de Madrid",
    },
    "CM-003": {
        "geographic_scope": "autonomous_community",
        "autonomous_communities": ["Comunidad de Madrid"],
        "province": "Madrid",
        "territory_notes": "ámbito autonómico de la Comunidad de Madrid",
    },
    "CM-004": {
        "geographic_scope": "autonomous_community",
        "autonomous_communities": ["Comunidad de Madrid"],
        "province": "Madrid",
        "municipality": "Madrid",
        "territory_notes": "ámbito autonómico de la Comunidad de Madrid",
    },
    "CM-005": {
        "geographic_scope": "autonomous_community",
        "autonomous_communities": ["Comunidad de Madrid"],
        "province": "Madrid",
        "territory_notes": "ámbito autonómico de la Comunidad de Madrid",
    },
    "ECON-001": {
        "content_status": "historical",
        "geographic_scope": "national_framework_regional_management",
        "territory_notes": "marco estatal; gestión autonómica",
        "supersession_note": (
            "Publicación estadística 2006-2022; no es guía vigente ni fuente de "
            "cuantías actuales."
        ),
    },
    "HOUS-001": {
        "source_url": URL_FIXES["HOUS-001"],
        "acquisition_status": "verified_url",
        "priority": "P0",
        "geographic_scope": "national_framework_regional_management",
        "territory_notes": "marco estatal; ejecución autonómica",
        "legal_reference": "Real Decreto 326/2026",
        "document_version": "2026",
        "ingestion_method": (
            "HTML/XML extraction; preserve article numbers; extract arts. 124-125 "
            "and related provisions"
        ),
        "last_url_checked": "2026-11-29",
        "verification_note": (
            "Verificado el 2026-11-29: el texto consolidado del BOE tiene 358.515 "
            "caracteres y 158 artículos; los relevantes son la Sección 2.ª "
            "«Ayuda a las víctimas de violencia de género…» (arts. 124-131, "
            "11.681 caracteres). El artículo 124 cubre violencia de género, "
            "sexual, trata y explotación. Se indexa solo esa sección con "
            "params.index.article_filters para no meter ~300 fragmentos de "
            "política general de vivienda en el índice."
        ),
        "rag_use": (
            "Explicar el marco y la ayuda habitacional; citar el artículo y no "
            "asumir cuantías ni concesión."
        ),
    },
    "HOUS-002": {
        "geographic_scope": "regional_and_local",
        "territory_notes": (
            "directorios autonómicos y locales; DERA no es un directorio de centros"
        ),
        "content_status": "no_document_yet",
        "index_policy": "do_not_index",
        "review_required_before_ingest": True,
        "last_url_checked": "2026-11-29",
        "verification_note": (
            "Verificado el 2026-11-29: DERA es una operación estadística (datos "
            "agregados por CCAA), no un directorio de centros operativos. La "
            "página 'Información descriptiva sobre recursos autonómicos' solo "
            "ofrece 19 PDF por CCAA fechados en 2017/2018, por lo que no se "
            "indexa: introduciría contenido desactualizado en el índice. Hueco "
            "mantenido a propósito; la cobertura de vivienda debe venir de "
            "HOUS-001 (marco estatal, arts. 124-125) y, si se necesita detalle "
            "territorial, de un directorio autonómico concreto y vigente."
        ),
        "rag_use": (
            "No usar como directorio de recursos. Solo referencia estadística "
            "agregada por CCAA; nunca para afirmar que un centro concreto existe."
        ),
    },
    "HEALTH-001": {
        "content_status": "alias_only",
        "index_policy": "alias_only",
        "canonical_source_id": "SAN-004",
        "review_required_before_ingest": False,
    },
    "HEALTH-002": {
        "geographic_scope": "autonomous_community",
        "autonomous_communities": ["Comunidad de Madrid"],
        "province": "Madrid",
        "municipality": "Madrid",
        "territory_notes": "ámbito autonómico de la Comunidad de Madrid",
        "priority": "P0",
        "content_status": "needs_child_extraction",
        "index_policy": "index_child_documents_only",
        "review_required_before_ingest": True,
        "last_url_checked": "2026-11-29",
        "verification_note": (
            "Verificado el 2026-11-29: la página enlaza la hoja informativa "
            "'Atención Sanitaria Urgente a Mujeres Víctimas de Violencia Sexual "
            "Reciente' en http://gestiona3.madrid.org/bvirtual/BVCM050737.pdf. "
            "Se indexa solo el hijo (index_parent: false): la página es el menú "
            "de entrada y el PDF es el documento sustantivo."
        ),
    },
    "CHILD-001": {
        "content_status": "alias_only",
        "index_policy": "alias_only",
        "canonical_source_id": "BOE-003",
        "review_required_before_ingest": False,
    },
    "CHILD-002": {
        "content_status": "alias_only",
        "index_policy": "alias_only",
        "canonical_source_id": "SAN-005",
        "review_required_before_ingest": False,
    },
    "MISC-001": {
        "content_status": "not_a_source",
        "index_policy": "do_not_index",
        "corpus_tier": "internal",
        "review_required_before_ingest": False,
    },
}

NEW_IG_RECORDS = [
    new_record(
        source_id="IG-008",
        title="Dispositivos de control telemático de medidas y penas de alejamiento",
        issuer="Delegación del Gobierno contra la Violencia de Género",
        source_type="government_guidance",
        source_url="https://violenciagenero.igualdad.gob.es/informacion-3/recursos/dispositivoscontroltelematico/",
        format_expected=["HTML"],
        native_categories=["Safety planning", "Police", "Legal"],
        category_group=["safety_planning", "police", "legal"],
        support_domain=["teleassistance", "protection_device", "legal_measures"],
        extract_fields=[
            "device_type",
            "legal_basis",
            "request_route",
            "competent_authority",
            "victim_protection",
            "availability",
        ],
        ingestion_method="HTML extraction; preserve legal basis, device types and request route",
        document_selector=DEFAULT_SELECTORS["IG-008"],
        priority="P1",
        verification_note="Página oficial de la DGVG verificada el 2026-11-27; el contenido aún requiere revisión.",
        refresh_policy="quarterly",
        rag_use="Explicar el dispositivo y su marco legal; no implicar elegibilidad o solicitud automática.",
    ),
    new_record(
        source_id="IG-009",
        title="Guía del sistema de acción y coordinación en casos de violencia de género en España",
        issuer="Delegación del Gobierno contra la Violencia de Género",
        source_type="government_guidance",
        source_url="https://violenciagenero.igualdad.gob.es/informacion-3/guia/",
        format_expected=["HTML"],
        native_categories=["DV knowledge", "Legal", "Police", "Safety planning"],
        category_group=["dv_knowledge", "legal", "police", "safety_planning"],
        support_domain=["coordination", "institutional_pathways", "referral"],
        extract_fields=[
            "actors",
            "coordination_levels",
            "pathways",
            "legal_references",
            "emergency_channels",
        ],
        ingestion_method="HTML extraction; chunk by actor and phase; preserve legal references",
        document_selector=DEFAULT_SELECTORS["IG-009"],
        priority="P1",
        verification_note="Página oficial de la DGVG verificada el 2026-11-27; el contenido aún requiere revisión.",
        refresh_policy="annual",
        rag_use="Usar como mapa de actores e itinerarios; no sustituye la normativa ni los protocolos específicos.",
    ),
    new_record(
        source_id="IG-010",
        title="Autoprotección",
        issuer="Delegación del Gobierno contra la Violencia de Género",
        source_type="government_guidance",
        source_url="https://violenciagenero.igualdad.gob.es/informacion-3/autoproteccion/",
        format_expected=["HTML"],
        native_categories=["Safety planning", "DV knowledge"],
        category_group=["safety_planning", "dv_knowledge"],
        support_domain=["self_protection", "safety_planning"],
        extract_fields=["general_measures", "emergency_contacts", "risk_awareness", "caveats"],
        ingestion_method="HTML extraction; chunk by measure; preserve caveats",
        document_selector=DEFAULT_SELECTORS["IG-010"],
        priority="P1",
        verification_note="Página oficial de la DGVG verificada el 2026-11-27; el contenido aún requiere revisión.",
        refresh_policy="annual",
        rag_use="Orientación general de autoprotección; no es un plan de seguridad individual ni una evaluación de riesgo.",
    ),
    new_record(
        source_id="IG-011",
        title="Mujeres extranjeras",
        issuer="Delegación del Gobierno contra la Violencia de Género",
        source_type="government_guidance",
        source_url="https://violenciagenero.igualdad.gob.es/informacion-3/extranjeras/",
        format_expected=["HTML"],
        native_categories=["Legal", "Housing", "Finance"],
        category_group=["legal", "other"],
        support_domain=["foreign_women", "residency_rights", "accreditation"],
        extract_fields=[
            "residency_rights",
            "accreditation",
            "legal_routes",
            "support_services",
            "caveats",
        ],
        ingestion_method="HTML extraction; chunk by right/route; preserve conditions",
        document_selector=DEFAULT_SELECTORS["IG-011"],
        priority="P1",
        verification_note="Página oficial de la DGVG verificada el 2026-11-27; el contenido aún requiere revisión.",
        refresh_policy="quarterly",
        rag_use="Información general sobre derechos y rutas para mujeres extranjeras; no determinar el estatus migratorio ni la elegibilidad.",
    ),
    new_record(
        source_id="IG-012",
        title="Qué hacer",
        issuer="Delegación del Gobierno contra la Violencia de Género",
        source_type="government_guidance",
        source_url="https://violenciagenero.igualdad.gob.es/informacion-3/quehacer/",
        format_expected=["HTML"],
        native_categories=["DV knowledge", "Communication", "Safety planning"],
        category_group=["dv_knowledge", "communication", "safety_planning"],
        support_domain=["what_to_do", "help_seeking", "referral"],
        extract_fields=["steps", "help_seeking", "emergency_channels", "referral", "caveats"],
        ingestion_method="HTML extraction; chunk by step; preserve emergency caveats",
        document_selector=DEFAULT_SELECTORS["IG-012"],
        priority="P2",
        verification_note="Página oficial de la DGVG verificada el 2026-11-27; el contenido aún requiere revisión.",
        refresh_policy="annual",
        rag_use="Pasos generales de actuación y derivación; no es un plan individual.",
    ),
    new_record(
        source_id="IG-013",
        title="¿Cómo detectarla?",
        issuer="Delegación del Gobierno contra la Violencia de Género",
        source_type="government_guidance",
        source_url="https://violenciagenero.igualdad.gob.es/informacion-3/comodetectarla/",
        format_expected=["HTML"],
        native_categories=["DV knowledge"],
        category_group=["dv_knowledge"],
        support_domain=["violence_indicators", "recognition", "dv_knowledge"],
        extract_fields=["indicators", "violence_types", "examples", "caveats"],
        ingestion_method="HTML extraction; chunk by indicator or violence type",
        document_selector=DEFAULT_SELECTORS["IG-013"],
        priority="P2",
        verification_note="Página oficial de la DGVG verificada el 2026-11-27; el contenido aún requiere revisión.",
        refresh_policy="annual",
        rag_use="Explicar posibles indicadores; no diagnosticar ni etiquetar a la persona.",
    ),
]

NEW_BOE_RECORDS = [
    new_record(
        source_id="BOE-005",
        title=(
            "Ley Orgánica 10/2022, de 6 de septiembre, de garantía integral de la "
            "libertad sexual (texto consolidado)"
        ),
        issuer="Boletín Oficial del Estado",
        source_type="legislation",
        source_url="https://www.boe.es/eli/es/lo/2022/09/06/10/con",
        format_expected=["HTML", "XML", "PDF"],
        native_categories=[
            "Legal",
            "DV knowledge",
            "Safety planning",
            "Healthcare information (counselling, psychiatrist, doctor etc.)",
        ],
        category_group=["legal", "dv_knowledge", "safety_planning", "other"],
        support_domain=[
            "sexual_violence",
            "legal_framework",
            "rights",
            "protection_measures",
        ],
        extract_fields=[
            "article_number",
            "article_heading",
            "article_text",
            "effective_date",
            "cross_references",
        ],
        ingestion_method=(
            "BOE consolidated XML/HTML; chunk by article; preserve article numbers "
            "and cross-references"
        ),
        document_selector=DEFAULT_SELECTORS["BOE-005"],
        priority="P0",
        verification_note=(
            "URL oficial del BOE verificada el 2026-11-27; usar el texto consolidado "
            "y revisar la vigencia antes de indexar."
        ),
        refresh_policy="weekly automated check for BOE changes",
        rag_use=(
            "Marco legal de la violencia sexual; citar artículo y advertir de que la "
            "aplicación depende de los hechos y de la vigencia."
        ),
        legal_reference="Ley Orgánica 10/2022",
        document_version="texto consolidado",
    ),
    new_record(
        source_id="BOE-006",
        title=(
            "Real Decreto 738/1997, de 23 de mayo, por el que se aprueba el "
            "Reglamento de ayudas a las víctimas de delitos violentos y contra la "
            "libertad sexual (texto consolidado)"
        ),
        issuer="Boletín Oficial del Estado",
        source_type="legislation",
        source_url="https://www.boe.es/eli/es/rd/1997/05/23/738/con",
        format_expected=["HTML", "XML", "PDF"],
        native_categories=["Legal", "Finance"],
        category_group=["legal", "other"],
        support_domain=[
            "financial_assistance",
            "victim_compensation",
            "eligibility",
            "application",
        ],
        extract_fields=[
            "eligibility",
            "covered_victims",
            "aid_types",
            "amount_rules",
            "application_procedure",
            "competent_authority",
            "effective_date",
        ],
        ingestion_method=(
            "BOE consolidated XML/HTML; chunk by article; preserve eligibility, "
            "aid types and application conditions"
        ),
        document_selector=DEFAULT_SELECTORS["BOE-006"],
        priority="P1",
        verification_note=(
            "URL oficial del BOE verificada el 2026-11-27; comprobar el texto "
            "consolidado y las modificaciones antes de indexar."
        ),
        refresh_policy="monthly and after legal changes",
        rag_use=(
            "Explicar el régimen de ayudas; no fijar cuantías sin comprobar la "
            "normativa vigente y la autoridad competente."
        ),
        legal_reference="Real Decreto 738/1997",
        document_version="texto consolidado",
    ),
    new_record(
        source_id="BOE-007",
        title=(
            "Real Decreto 752/2022, de 13 de septiembre, por el que se establecen "
            "las funciones, el régimen de funcionamiento y la composición del "
            "Observatorio Estatal de Violencia sobre la Mujer"
        ),
        issuer="Boletín Oficial del Estado",
        source_type="legislation",
        source_url="https://www.boe.es/eli/es/rd/2022/09/13/752/con",
        format_expected=["HTML", "XML", "PDF"],
        native_categories=["Legal", "DV knowledge"],
        category_group=["legal", "dv_knowledge"],
        support_domain=["institutional_coordination", "observatory", "governance"],
        extract_fields=[
            "functions",
            "composition",
            "operation",
            "coordination",
            "effective_date",
        ],
        ingestion_method=(
            "BOE consolidated XML/HTML; chunk by article; preserve functions and "
            "composition"
        ),
        document_selector=DEFAULT_SELECTORS["BOE-007"],
        priority="P2",
        verification_note=(
            "URL oficial del BOE verificada el 2026-11-27; revisar el texto "
            "consolidado antes de indexar."
        ),
        refresh_policy="annual",
        rag_use=(
            "Contexto institucional sobre el Observatorio Estatal; no es una guía "
            "de atención directa a víctimas."
        ),
        legal_reference="Real Decreto 752/2022",
        document_version="texto consolidado",
    ),
]

NEW_TERRITORIAL_RECORDS = [
    new_record(
        source_id="AND-001",
        title=(
            "Catálogo de recursos de la Junta de Andalucía para las víctimas de "
            "violencia de género"
        ),
        issuer=(
            "Instituto Andaluz de la Mujer / Consejería de Inclusión Social, "
            "Juventud, Familias e Igualdad"
        ),
        source_type="regional_service_directory",
        source_url=(
            "https://www.juntadeandalucia.es/institutodelamujer/files/catalogo/"
            "IAM_Catalogo%20Recursos.8.pdf"
        ),
        format_expected=["PDF"],
        native_categories=[
            "Shelters/ DV center/ Agency",
            "Legal",
            "Housing",
            "Finance",
            "Healthcare information (counselling, psychiatrist, doctor etc.)",
        ],
        category_group=["shelters_agencies", "legal", "other"],
        support_domain=[
            "regional_service_network",
            "psychosocial_support",
            "legal_aid",
            "financial_assistance",
        ],
        geographic_scope="autonomous_community",
        autonomous_communities=["Andalucía"],
        province=None,
        municipality=None,
        territory_notes=(
            "ámbito autonómico de Andalucía; 8 centros provinciales y 179 CMIM"
        ),
        extract_fields=[
            "service_name",
            "service_type",
            "phone",
            "address",
            "hours",
            "population",
            "access_route",
        ],
        ingestion_method=(
            "PDF extraction; one record per centre where detail is available"
        ),
        document_selector="full catalogue; provincial centres and CMIM directory",
        priority="P0",
        acquisition_status="verified_url",
        content_status="needs_content_review",
        index_policy="index_after_content_review",
        review_required_before_ingest=True,
        verification_note=(
            "Verificado el 2026-11-30: PDF de 72 páginas y 69.208 caracteres con "
            "capa de texto; incluye 900 200 999, 8 centros provinciales y 179 "
            "CMIM con teléfonos y direcciones. Ámbito Andalucía; no usar como "
            "recurso nacional."
        ),
        refresh_policy="quarterly",
        rag_use=(
            "Directorio de recursos de Andalucía; usar solo cuando la persona "
            "esté en Andalucía y nombrar el ámbito."
        ),
        last_url_checked="2026-11-30",
    ),
    new_record(
        source_id="AND-002",
        title=(
            "Protocolo de actuación y coordinación sanitaria ante agresiones "
            "sexuales en Andalucía (3.ª ed., 2024)"
        ),
        issuer="Consejería de Salud y Consumo / Servicio Andaluz de Salud",
        source_type="regional_healthcare_guidance",
        source_url=(
            "https://www.sspa.juntadeandalucia.es/servicioandaluzdesalud/sites/"
            "default/files/sincfiles/wsas-media-mediafile_sasdocumento/2025/"
            "2024_protocolo_andaluz_agresiones_sexuales_ed3.pdf"
        ),
        format_expected=["PDF"],
        native_categories=[
            "Healthcare information (counselling, psychiatrist, doctor etc.)",
            "Wound assessment/record",
            "DV report procedure/Documentation",
        ],
        category_group=["other", "reporting"],
        support_domain=["clinical_protocol", "health_system", "sexual_violence"],
        geographic_scope="autonomous_community",
        autonomous_communities=["Andalucía"],
        province=None,
        municipality=None,
        territory_notes="ámbito autonómico de Andalucía; protocolo sanitario",
        extract_fields=[
            "urgent_care_route",
            "consent",
            "examinations",
            "medical_documentation",
            "referral",
        ],
        ingestion_method="PDF extraction; preserve sections and annexes",
        document_selector="full protocol; urgent care and sexual violence sections",
        priority="P0",
        acquisition_status="verified_url",
        content_status="needs_content_review",
        index_policy="index_after_content_review",
        review_required_before_ingest=True,
        verification_note=(
            "Verificado el 2026-11-30: PDF de 161 páginas y 251.693 caracteres "
            "con capa de texto; protocolo de 2024, ámbito Andalucía."
        ),
        refresh_policy="annual",
        rag_use=(
            "Protocolo sanitario de Andalucía para atención urgente a agresiones "
            "sexuales; usar solo con ubicación en Andalucía."
        ),
        last_url_checked="2026-11-30",
    ),
    new_record(
        source_id="CAT-001",
        title="Serveis d'intervenció especialitzada en violència masclista (SIE)",
        issuer="Institut Català de les Dones / Generalitat de Catalunya",
        source_type="regional_service_directory",
        source_url=(
            "https://igualtat.gencat.cat/ca/ambits-dactuacio/"
            "violencies-masclistes/"
            "serveis-dintervencio-especialitzada-en-violencia-masclista-SIE-"
        ),
        format_expected=["HTML"],
        native_categories=[
            "Shelters/ DV center/ Agency",
            "Legal",
            "Healthcare information (counselling, psychiatrist, doctor etc.)",
        ],
        category_group=["shelters_agencies", "legal", "other"],
        support_domain=[
            "regional_service_network",
            "psychosocial_support",
            "legal_aid",
        ],
        geographic_scope="autonomous_community",
        autonomous_communities=["Cataluña"],
        province=None,
        municipality=None,
        territory_notes="ámbito autonómico de Cataluña; 16 SIE",
        extract_fields=[
            "service_name",
            "service_type",
            "phone",
            "address",
            "email",
            "coverage_area",
        ],
        ingestion_method="HTML extraction; one record per SIE",
        document_selector="SIE list; one record per centre",
        priority="P0",
        acquisition_status="verified_url",
        content_status="needs_content_review",
        index_policy="index_after_content_review",
        review_required_before_ingest=True,
        verification_note=(
            "Verificado el 2026-11-30: página HTML con 3.430 caracteres "
            "extraídos y 16 SIE con dirección, teléfono y correo. Ámbito "
            "Cataluña."
        ),
        refresh_policy="quarterly",
        rag_use=(
            "Directorio de SIE de Cataluña; usar solo cuando la persona esté en "
            "Cataluña y nombrar el ámbito."
        ),
        last_url_checked="2026-11-30",
        language_source="ca",
        language_query_expected=["en", "es", "ca"],
        child_documents=[
            {
                "title": "Línia d'atenció contra la violència masclista 900 900 120",
                "source_url": (
                    "https://igualtat.gencat.cat/ca/ambits-dactuacio/"
                    "violencies-masclistes/"
                    "linia-datencio-contra-la-violencia-masclista-900-900-120-/"
                ),
                "format": "HTML",
                "acquisition_status": "verified_url",
                "content_status": "needs_content_review",
            }
        ],
    ),
    new_record(
        source_id="CAT-002",
        title=(
            "Protocol d'atenció a les violències masclistes en l'àmbit de la "
            "salut a Catalunya (2026)"
        ),
        issuer="Departament de Salut / Generalitat de Catalunya",
        source_type="regional_healthcare_guidance",
        source_url=(
            "https://scientiasalut.gencat.cat/bitstream/handle/11351/1516.2/"
            "protocol-atencio-violencies-masclistes-ambit-salut-catalunya-2026.pdf"
            "?sequence=26&isAllowed=y"
        ),
        format_expected=["PDF"],
        native_categories=[
            "Healthcare information (counselling, psychiatrist, doctor etc.)",
            "Wound assessment/record",
            "DV report procedure/Documentation",
        ],
        category_group=["other", "reporting"],
        support_domain=["clinical_protocol", "health_system", "sexual_violence"],
        geographic_scope="autonomous_community",
        autonomous_communities=["Cataluña"],
        province=None,
        municipality=None,
        territory_notes="ámbito autonómico de Cataluña; protocolo sanitario",
        extract_fields=[
            "urgent_care_route",
            "consent",
            "examinations",
            "medical_documentation",
            "referral",
        ],
        ingestion_method="PDF extraction; preserve sections and annexes",
        document_selector="full protocol; urgent care and sexual violence sections",
        priority="P0",
        acquisition_status="verified_url",
        content_status="needs_content_review",
        index_policy="index_after_content_review",
        review_required_before_ingest=True,
        verification_note=(
            "Verificado el 2026-11-30: PDF de 92 páginas y 209.812 caracteres "
            "con capa de texto; protocolo de julio de 2026, ámbito Cataluña."
        ),
        refresh_policy="annual",
        rag_use=(
            "Protocolo sanitario de Cataluña para violencias machistas; usar solo "
            "con ubicación en Cataluña."
        ),
        last_url_checked="2026-11-30",
        language_source="ca",
        language_query_expected=["en", "es", "ca"],
    ),
]

REPLACEMENTS = {
    "ECON-002": new_record(
        source_id="ECON-002",
        title="Soy víctima de violencia de género o doméstica",
        issuer="Servicio Público de Empleo Estatal (SEPE)",
        source_type="government_guidance",
        source_url="https://sepe.es/HomeSepe/prestaciones-desempleo/quiero-cobrar-el-paro/soy-victima-de-violencia-de-genero-o-domestica.html",
        format_expected=["HTML"],
        native_categories=["Finance", "Legal"],
        category_group=["other", "legal"],
        support_domain=["unemployment_benefit", "financial_assistance", "eligibility"],
        extract_fields=[
            "eligibility",
            "benefit_conditions",
            "application_route",
            "competent_office",
            "effective_date",
        ],
        ingestion_method="HTML extraction; one record per benefit or programme; preserve current conditions",
        document_selector=DEFAULT_SELECTORS["ECON-002"],
        priority="P1",
        verification_note="Página específica de SEPE verificada el 2026-11-27; revisar vigencia y cuantías antes de indexar.",
        refresh_policy="quarterly",
        rag_use="Explicar condiciones y ruta de solicitud; no decidir la elegibilidad ni cuantías.",
    ),
    "ECON-003": new_record(
        source_id="ECON-003",
        title="Subsidio para víctimas de violencia de género o sexual",
        issuer="Servicio Público de Empleo Estatal (SEPE)",
        source_type="government_guidance",
        source_url="https://sepe.es/HomeSepe/prestaciones-desempleo/subsidio-desempleo/victimas-violencia-genero-o-sexual.html",
        format_expected=["HTML"],
        native_categories=["Finance", "Legal"],
        category_group=["other", "legal"],
        support_domain=["unemployment_subsidy", "financial_assistance", "eligibility"],
        extract_fields=[
            "eligibility",
            "benefit_conditions",
            "amount_or_duration",
            "application_route",
            "competent_office",
            "effective_date",
        ],
        ingestion_method="HTML extraction; one record per benefit; preserve current conditions",
        document_selector=DEFAULT_SELECTORS["ECON-003"],
        priority="P1",
        verification_note="Página específica de SEPE verificada el 2026-11-27; revisar vigencia y cuantías antes de indexar.",
        refresh_policy="quarterly",
        rag_use="Explicar condiciones, duración y ruta de solicitud; no decidir la elegibilidad.",
    ),
    "ECON-004": new_record(
        source_id="ECON-004",
        title="Plan de Recuperación, Transformación y Resiliencia: Empleo Mujer",
        issuer="Servicio Público de Empleo Estatal (SEPE)",
        source_type="government_guidance",
        source_url="https://www.sepe.es/HomeSepe/encontrar-trabajo/plan-recuperacion-transformacion-resiliencia_Lectura-Facil/empleo-mujer_Lectura-Facil",
        format_expected=["HTML"],
        native_categories=["Finance", "Legal"],
        category_group=["other", "legal"],
        support_domain=["employment_programme", "training", "insertion"],
        extract_fields=[
            "programme_name",
            "eligibility",
            "training_or_insertion",
            "application_route",
            "competent_office",
            "effective_date",
        ],
        ingestion_method="HTML extraction; one record per training or insertion programme",
        document_selector=DEFAULT_SELECTORS["ECON-004"],
        priority="P2",
        verification_note="Página específica de SEPE verificada el 2026-11-27; revisar convocatoria y requisitos.",
        refresh_policy="quarterly",
        rag_use="Explicar programas de formación e inserción; verificar convocatoria y requisitos vigentes.",
    ),
    "NETWORK-001": new_record(
        source_id="NETWORK-001",
        title="Asociaciones",
        issuer="Delegación del Gobierno contra la Violencia de Género",
        source_type="third_sector_directory",
        source_url="https://violenciagenero.igualdad.gob.es/informacion-3/asociaciones/",
        format_expected=["HTML"],
        native_categories=[
            "DV survivors\u2019 network/ (Online) support groups",
            "Communication",
            "Shelters/ DV center/ Agency",
        ],
        category_group=["other", "communication", "shelters_agencies"],
        support_domain=["associations", "community_support", "referral"],
        geographic_scope="national_and_regional",
        territory_notes="entidades estatales y autonómicas; verificar cada una",
        extract_fields=[
            "organisation_name",
            "legal_status",
            "service_description",
            "target_population",
            "contact",
            "territory",
            "public_partnership",
        ],
        ingestion_method="HTML extraction; one record per association after verifying its service page",
        document_selector=DEFAULT_SELECTORS["NETWORK-001"],
        priority="P3",
        acquisition_status="verified_landing_page",
        content_status="needs_child_extraction",
        index_policy="index_child_documents_only",
        corpus_tier="complementary_third_sector",
        verification_note=(
            "Página oficial de asociaciones verificada el 2026-11-27; no es un "
            "directorio de servicios; requiere curación y verificación de cada entidad."
        ),
        refresh_policy="quarterly",
        rag_use="Corpus complementario de tercer sector; distinguir de servicios públicos; verificar cada entidad.",
    ),
}


def build_manifest(input_path: Path) -> dict[str, Any]:
    raw = json.loads(input_path.read_text())
    records: list[dict[str, Any]] = []

    for source in raw["records"]:
        source_id = source["source_id"]

        if source_id in REPLACEMENTS:
            records.append(REPLACEMENTS[source_id])
            if source_id == "ECON-002":
                records.append(REPLACEMENTS["ECON-003"])
                records.append(REPLACEMENTS["ECON-004"])
            continue

        records.append(build_record(source, OVERRIDES.get(source_id)))

        if source_id == "BOE-004":
            records.extend(NEW_BOE_RECORDS)
        if source_id == "IG-007":
            records.extend(NEW_IG_RECORDS)

    # Salvaguarda: si el orden de entrada cambiara, añadir las nuevas que falten.
    existing = {record["source_id"] for record in records}
    for record in (
        NEW_BOE_RECORDS
        + NEW_IG_RECORDS
        + NEW_TERRITORIAL_RECORDS
        + [REPLACEMENTS["ECON-003"], REPLACEMENTS["ECON-004"]]
    ):
        if record["source_id"] not in existing:
            records.append(record)

    manifest = {
        "manifest_name": raw["manifest_name"],
        "manifest_version": MANIFEST_VERSION,
        "created_date": raw["created_date"],
        "updated_date": TODAY,
        "purpose": (
            "Inventario normalizado de fuentes candidatas para construir el corpus "
            "institucional español del RAG. La verificación de URL no equivale a "
            "verificación de contenido."
        ),
        "dataset_basis": raw["dataset_basis"],
        "important_methodological_notes": raw["important_methodological_notes"]
        + [
            "La verificación de URL no equivale a verificación de contenido; "
            "acquisition_status y content_status son estados distintos.",
            "El manifiesto es un inventario de fuentes; los documentos extraídos "
            "se guardan en un documents.jsonl separado con document_id y content.",
            "Los alias duplicados no deben generar vectores; canonical_source_id e "
            "index_policy=alias_only lo hacen explícito.",
            "La recuperación principal usará embeddings multilingües y consultas en "
            "el idioma original; la traducción al español será una ablación.",
            "El ámbito territorial debe declararse en la respuesta; no se "
            "generalizan recursos autonómicos o locales a toda España.",
        ],
        "source_record_schema": SOURCE_RECORD_SCHEMA,
        "recommended_common_document_schema": COMMON_DOCUMENT_SCHEMA,
        "records": records,
        "validation_summary": summarize(records),
    }
    return manifest


SOURCE_RECORD_SCHEMA = {
    "source_id": "string (unique; pattern PREFIX-NNN)",
    "title": "string",
    "issuer": "string",
    "source_type": "string",
    "source_url": "string|null",
    "format_expected": ["HTML|PDF|XML|XLSX|CSV|JSONL"],
    "native_categories": ["exact dataset label"],
    "category_group": [
        "shelters_agencies|legal|childbearing|police|reporting|safety_planning|dv_knowledge|communication|other"
    ],
    "support_domain": ["string"],
    "geographic_scope": "|".join(sorted(GEO_SCOPES)),
    "geographic_scope_raw": "string|null",
    "autonomous_communities": ["string"],
    "province": "string|null",
    "municipality": "string|null",
    "territory_notes": "string|null",
    "extract_fields": ["string"],
    "ingestion_method": "string",
    "document_selector": "string",
    "priority": "P0|P1|P2|P3",
    "acquisition_status": "|".join(sorted(ACQUISITION_STATUSES)),
    "content_status": "|".join(sorted(CONTENT_STATUSES)),
    "index_policy": "|".join(sorted(INDEX_POLICIES)),
    "corpus_tier": "|".join(sorted(CORPUS_TIERS)),
    "canonical_source_id": "string|null",
    "supersedes": ["string"],
    "superseded_by": ["string"],
    "supersession_note": "string|null",
    "review_required_before_ingest": "boolean",
    "verification_note": "string",
    "refresh_policy": "string",
    "rag_use": "string",
    "last_url_checked": "date",
    "last_content_verified": "date|null",
    "document_version": "string|null",
    "legal_reference": "string|null",
    "child_documents": [
        {
            "title": "string",
            "source_url": "string",
            "format": "string",
            "acquisition_status": "string",
            "content_status": "string",
        }
    ],
    "manifest_version": "string",
    "dataset_context": "string",
    "dataset_revision": "string",
    "language_source": "es",
    "language_query_expected": ["en", "es"],
    "embedding_recommendation": "multilingual",
}

COMMON_DOCUMENT_SCHEMA = {
    "document_id": "string (unique)",
    "source_id": "string (foreign key to manifest)",
    "title": "string",
    "content": "string",
    "language": "es",
    "issuer": "string",
    "source_type": "string",
    "source_url": "string",
    "native_categories": ["string"],
    "category_group": ["string"],
    "support_domain": ["string"],
    "geographic_scope": "|".join(sorted(GEO_SCOPES)),
    "autonomous_communities": ["string"],
    "province": "string|null",
    "municipality": "string|null",
    "territory_notes": "string|null",
    "valid_from": "date|null",
    "valid_until": "date|null",
    "last_verified": "date",
    "verification_status": "verified|needs_review|superseded|unavailable",
    "content_status": "verified_content|needs_content_review|historical|superseded",
    "corpus_tier": "institutional_primary|complementary_third_sector|internal",
    "document_version": "string|null",
    "legal_reference": "string|null",
    "access_conditions": ["string"],
    "contact_details": {"phone": "string|null", "email": "string|null", "web": "string|null"},
    "canonical_document_id": "string|null",
}


def validate_record(record: dict[str, Any], source_ids: set[str]) -> list[str]:
    errors: list[str] = []
    sid = record.get("source_id")

    for field in SOURCE_FIELDS:
        if field not in record:
            errors.append(f"{sid}: falta el campo {field}")

    if record.get("manifest_version") != MANIFEST_VERSION:
        errors.append(f"{sid}: manifest_version distinta de {MANIFEST_VERSION}")

    if not isinstance(sid, str) or not re.match(r"^[A-Z]+-\d{3}$", sid):
        errors.append(f"{sid}: source_id inválido")

    for field in [
        "title",
        "issuer",
        "source_type",
        "ingestion_method",
        "document_selector",
        "verification_note",
        "refresh_policy",
        "rag_use",
        "dataset_context",
        "dataset_revision",
        "language_source",
        "embedding_recommendation",
    ]:
        if not record.get(field):
            errors.append(f"{sid}: {field} vacío")

    if not record.get("language_query_expected"):
        errors.append(f"{sid}: language_query_expected vacío")

    if record.get("priority") not in {"P0", "P1", "P2", "P3"}:
        errors.append(f"{sid}: priority inválida: {record.get('priority')!r}")

    if record.get("acquisition_status") not in ACQUISITION_STATUSES:
        errors.append(f"{sid}: acquisition_status inválido: {record.get('acquisition_status')!r}")

    if record.get("content_status") not in CONTENT_STATUSES:
        errors.append(f"{sid}: content_status inválido: {record.get('content_status')!r}")

    if record.get("index_policy") not in INDEX_POLICIES:
        errors.append(f"{sid}: index_policy inválido: {record.get('index_policy')!r}")

    if record.get("corpus_tier") not in CORPUS_TIERS:
        errors.append(f"{sid}: corpus_tier inválido: {record.get('corpus_tier')!r}")

    if record.get("geographic_scope") not in GEO_SCOPES:
        errors.append(f"{sid}: geographic_scope inválido: {record.get('geographic_scope')!r}")

    if not record.get("format_expected"):
        errors.append(f"{sid}: format_expected vacío")

    if not record.get("native_categories"):
        errors.append(f"{sid}: native_categories vacío")
    for label in record.get("native_categories", []):
        if label not in CATEGORY_ORIGINAL:
            errors.append(f"{sid}: etiqueta nativa no exacta: {label!r}")

    if not record.get("category_group"):
        errors.append(f"{sid}: category_group vacío")
    for group in record.get("category_group", []):
        if group not in VALID_GROUPS:
            errors.append(f"{sid}: grupo inválido: {group!r}")

    expected_groups = {group_for(label) for label in record.get("native_categories", [])}
    missing_groups = expected_groups - set(record.get("category_group", []))
    if missing_groups:
        errors.append(f"{sid}: category_group no cubre {sorted(missing_groups)}")

    if not record.get("support_domain"):
        errors.append(f"{sid}: support_domain vacío")
    if not record.get("extract_fields"):
        errors.append(f"{sid}: extract_fields vacío")

    source_url = record.get("source_url")
    if source_url is None:
        if record.get("acquisition_status") != "internal_only":
            errors.append(f"{sid}: source_url nula sin ser internal_only")
    else:
        parsed = urlparse(source_url)
        if parsed.scheme != "https":
            errors.append(f"{sid}: URL no https: {source_url}")
        if parsed.netloc not in ALLOWED_DOMAINS:
            errors.append(f"{sid}: dominio no permitido: {parsed.netloc}")

    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(record.get("last_url_checked"))):
        errors.append(f"{sid}: last_url_checked inválido")

    if record.get("last_content_verified") is not None:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(record["last_content_verified"])):
            errors.append(f"{sid}: last_content_verified inválido")

    canonical = record.get("canonical_source_id")
    if canonical is not None and canonical not in source_ids:
        errors.append(f"{sid}: canonical_source_id inexistente: {canonical}")

    for ref_field in ["supersedes", "superseded_by"]:
        for ref in record.get(ref_field, []):
            if ref not in source_ids:
                errors.append(f"{sid}: {ref_field} apunta a inexistente: {ref}")

    if record.get("acquisition_status") == "duplicate_alias":
        if not canonical:
            errors.append(f"{sid}: alias sin canonical_source_id")
        if record.get("index_policy") != "alias_only":
            errors.append(f"{sid}: alias con index_policy distinta de alias_only")

    if record.get("acquisition_status") == "internal_only":
        if record.get("index_policy") != "do_not_index":
            errors.append(f"{sid}: internal_only con index_policy distinta de do_not_index")
        if record.get("corpus_tier") != "internal":
            errors.append(f"{sid}: internal_only con corpus_tier distinto de internal")

    expected_review = default_review_required(record.get("content_status", ""))
    if record.get("review_required_before_ingest") != expected_review:
        errors.append(
            f"{sid}: review_required_before_ingest={record.get('review_required_before_ingest')} "
            f"no coincide con content_status={record.get('content_status')}"
        )

    for child in record.get("child_documents", []):
        child_url = child.get("source_url")
        if not child_url:
            errors.append(f"{sid}: child_document sin source_url")
            continue
        parsed = urlparse(child_url)
        if parsed.scheme != "https" or parsed.netloc not in ALLOWED_DOMAINS:
            errors.append(f"{sid}: child_document con URL no permitida: {child_url}")

    return errors


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    def count(field: str) -> dict[str, int]:
        return dict(sorted(Counter(record[field] for record in records).items()))

    native = Counter()
    groups = Counter()
    for record in records:
        native.update(record["native_categories"])
        groups.update(record["category_group"])

    pending = [
        f"{record['source_id']}: {record['acquisition_status']} / {record['content_status']}"
        for record in records
        if record["acquisition_status"]
        in {"candidate_url_check", "research_required", "landing_page_only", "candidate_subdocument"}
    ]

    duplicate_urls: dict[str, list[str]] = {}
    for record in records:
        if record["source_url"] and record["index_policy"] != "alias_only":
            duplicate_urls.setdefault(record["source_url"], []).append(record["source_id"])
    duplicate_url_warnings = [
        f"{url}: {ids}" for url, ids in duplicate_urls.items() if len(ids) > 1
    ]

    warnings = pending + duplicate_url_warnings
    if any(record["content_status"] == "needs_child_extraction" for record in records):
        warnings.append("Hay fuentes que requieren extracción de documentos hijos antes de indexar.")
    if any(record["corpus_tier"] == "complementary_third_sector" for record in records):
        warnings.append("El corpus complementario de tercer sector requiere curación separada.")

    return {
        "record_count": len(records),
        "unique_source_ids": len({record["source_id"] for record in records}),
        "acquisition_status": count("acquisition_status"),
        "content_status": count("content_status"),
        "index_policy": count("index_policy"),
        "corpus_tier": count("corpus_tier"),
        "verified_url_sources": sum(
            1 for record in records if record["acquisition_status"] == "verified_url"
        ),
        "verified_landing_page_sources": sum(
            1
            for record in records
            if record["acquisition_status"] == "verified_landing_page"
        ),
        "native_category_coverage": dict(sorted(native.items())),
        "group_coverage": dict(sorted(groups.items())),
        "warnings": warnings,
    }


def validate_manifest(manifest: dict[str, Any]) -> None:
    records = manifest.get("records", [])
    if not records:
        raise ValueError("El manifiesto no contiene registros")

    source_ids = {record["source_id"] for record in records}
    if len(source_ids) != len(records):
        duplicates = [sid for sid, n in Counter(record["source_id"] for record in records).items() if n > 1]
        raise ValueError(f"source_id duplicados: {duplicates}")

    errors: list[str] = []
    for record in records:
        errors.extend(validate_record(record, source_ids))

    if errors:
        raise ValueError("Errores de validación:\n" + "\n".join(f"- {e}" for e in errors))

    if manifest.get("manifest_version") != MANIFEST_VERSION:
        raise ValueError("manifest_version incorrecta")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--check",
        action="store_true",
        help="valida un manifiesto existente en --input sin reconstruirlo",
    )
    args = parser.parse_args()

    if args.check:
        manifest = json.loads(args.input.read_text(encoding="utf-8"))
        validate_manifest(manifest)
        print(f"Válido: {args.input}")
        return

    if args.output is None:
        parser.error("--output es obligatorio salvo con --check")

    manifest = build_manifest(args.input)
    validate_manifest(manifest)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    summary = manifest["validation_summary"]
    print(f"Escrito: {args.output}")
    print(f"Registros: {summary['record_count']} (únicos: {summary['unique_source_ids']})")
    print(f"verified_url: {summary['verified_url_sources']}")
    print(f"verified_landing_page: {summary['verified_landing_page_sources']}")
    print(f"acquisition_status: {summary['acquisition_status']}")
    print(f"content_status: {summary['content_status']}")
    print(f"index_policy: {summary['index_policy']}")
    print(f"warnings: {summary['warnings']}")


if __name__ == "__main__":
    main()
