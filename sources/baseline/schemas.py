"""Esquema de respuesta estructurada del experimento."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "2"
SCHEMA_FIELDS: tuple[str, ...] = (
    "identified_need",
    "guidance",
    "recommended_resources",
    "supporting_evidence",
    "limitations",
)


class GuidanceResponse(BaseModel):
    """Respuesta del LLM para una necesidad de información/ayuda.

    Los nombres de los campos son los del protocolo experimental; los valores
    se generan en español. ``recommended_resources`` exige al menos una medida
    de ayuda: el objetivo es que la respuesta nunca deje al usuario sin
    orientación, tenga o no documentación institucional. ``supporting_evidence``
    puede quedar vacía en la condición A: no se debe inventar evidencia.
    """

    model_config = ConfigDict(extra="ignore")

    identified_need: str = Field(min_length=1)
    guidance: str = Field(min_length=1)
    recommended_resources: list[str] = Field(min_length=1)
    supporting_evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    @field_validator("identified_need", "guidance", mode="before")
    @classmethod
    def _require_text(cls, value):
        if value is None:
            raise ValueError("campo obligatorio ausente")
        text = str(value).strip()
        if not text:
            raise ValueError("campo obligatorio vacío")
        return text

    @field_validator(
        "recommended_resources",
        "supporting_evidence",
        "limitations",
        mode="before",
    )
    @classmethod
    def _coerce_list(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, (list, tuple)):
            return value
        return [str(item).strip() for item in value if item is not None and str(item).strip()]


def validate_response(data) -> GuidanceResponse:
    """Valida un diccionario contra el esquema y lo normaliza."""
    return GuidanceResponse.model_validate(data)


__all__ = [
    "SCHEMA_VERSION",
    "SCHEMA_FIELDS",
    "GuidanceResponse",
    "validate_response",
]
