"""Taxonomía nativa del dataset y agrupación para el muestreo.

El dataset ``Spiderman01/Domestic_violence_info_support_fromposts`` usa 14
etiquetas de necesidad de apoyo informativo. El experimento conserva la
etiqueta original (``category_original``) y añade una agrupación de 8 grupos
(``category_group``) para estratificar la muestra de 60 posts.

La agrupación **no** pretende reproducir la taxonomía de Guan et al.: Guan es
una referencia bibliográfica (trabajo previo), no la fuente de datos. Los 8
grupos son simplemente las necesidades con masa suficiente para estratificar;
las 6 etiquetas restantes se conservan en el corpus auditado bajo ``other`` y
quedan fuera de la muestra principal.
"""
from __future__ import annotations

# Etiquetas exactas tal y como aparecen en el dataset (14).
CATEGORY_ORIGINAL: tuple[str, ...] = (
    "Shelters/ DV center/ Agency",
    "Legal",
    "Childbearing",
    "Police",
    "Wound assessment/record",
    "DV report procedure/Documentation",
    "Safety planning",
    "Finance",
    "Housing",
    "Healthcare information (counselling, psychiatrist, doctor etc.)",
    "DV survivors’ network/ (Online) support groups",
    "DV knowledge",
    "Communication",
    "Miscellaneous (Other)",
)

# Grupos usados para estratificar la muestra (8 núcleo + other).
CORE_GROUPS: tuple[str, ...] = (
    "shelters_agencies",
    "legal",
    "childbearing",
    "police",
    "reporting",
    "safety_planning",
    "dv_knowledge",
    "communication",
)

_ALL_GROUPS: tuple[str, ...] = CORE_GROUPS + ("other",)

_GROUP_BY_LABEL: dict[str, str] = {
    "Shelters/ DV center/ Agency": "shelters_agencies",
    "Legal": "legal",
    "Childbearing": "childbearing",
    "Police": "police",
    "DV report procedure/Documentation": "reporting",
    "Safety planning": "safety_planning",
    "DV knowledge": "dv_knowledge",
    "Communication": "communication",
    # Etiquetas con muy pocos casos: se conservan, pero no se estratifican.
    "Wound assessment/record": "other",
    "Finance": "other",
    "Housing": "other",
    "Healthcare information (counselling, psychiatrist, doctor etc.)": "other",
    "DV survivors’ network/ (Online) support groups": "other",
    "Miscellaneous (Other)": "other",
}


def _key(label: str) -> str:
    """Normaliza espacios y apóstrofos para comparar etiquetas."""
    return " ".join(str(label).split()).replace("’", "'")


_KEY_GROUP: dict[str, str] = {_key(label): group for label, group in _GROUP_BY_LABEL.items()}


def group_for(label: str) -> str:
    """Devuelve el grupo de muestreo de una etiqueta nativa.

    Raises:
        ValueError: si la etiqueta no pertenece a la taxonomía esperada. Se
            prefiere fallar a agrupar silenciosamente una etiqueta nueva.
    """
    key = _key(label)
    try:
        return _KEY_GROUP[key]
    except KeyError as exc:
        raise ValueError(
            f"Etiqueta desconocida: {label!r}. Etiquetas válidas: "
            f"{sorted(_GROUP_BY_LABEL)}"
        ) from exc


def is_core(group: str) -> bool:
    """Indica si un grupo forma parte de los 8 grupos estratificables."""
    return group in CORE_GROUPS


__all__ = [
    "CATEGORY_ORIGINAL",
    "CORE_GROUPS",
    "_ALL_GROUPS",
    "group_for",
    "is_core",
]
