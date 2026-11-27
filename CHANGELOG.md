# Changelog — violencia

## [0.3.1] — 2026-11-27

### Añadido

- Tests de invariancia A/B: `SYSTEM_PROMPT` y `SCHEMA_BLOCK` idénticos; B solo
  inserta `INSTITUTIONAL_HEADER` + fragmentos antes del esquema.

### Cambiado

- `INSTITUTIONAL_HEADER` aclara que, si los documentos no respaldan una
  recomendación concreta, el modelo puede ofrecer una medida general
  claramente marcada como general y no documental. Así B no pierde la
  obligación de ayudar.

### Estado

- 19 tests correctos (7 INGEST + 12 BASELINE).
- La condición A ejecutada no cambia: el bloque B no se usa en A.

## [0.3.0] — 2026-11-26

### Añadido

- Proceso `BASELINE` (condición A, LLM sin RAG) en `sources/baseline/`:
  `prepare` congela los prompts y `generate` produce respuestas validadas,
  reanudable e idempotente.
- `sources/baseline/prompt.py`: prompt de sistema y de usuario compartidos con
  la futura condición B; bloque `INSTITUTIONAL DOCUMENTATION` opcional.
- `sources/baseline/schemas.py`: `GuidanceResponse` con Pydantic;
  `recommended_resources` exige al menos una medida de ayuda
  (`SCHEMA_VERSION = "2"`).
- `sources/baseline/baseline.py`: selección desde `sample.jsonl`, manifiesto,
  fallback, auditoría de `supporting_evidence` y `failed.jsonl`.
- `sources/common/llm_client.py`: `ollama_chat`, `parse_json_content` y
  `generate_json` (JSON estricto, timeout, reintentos y fallback).
- `sources/common/paths.py`: `process_dir()` para artefactos entre procesos.
- Flag `--limit` en la CLI para pruebas de humo.
- `params.baseline` en `config.json` y `config_example.json`.
- Registro `"BASELINE"` en `PROCESS_REGISTRY` de `main.py`.
- `docs/baseline.md`: diseño, prompt, política de evidencia, comandos y
  resultados de la prueba de humo.
- `tests/test_baseline.py`: 10 tests de prompt, esquema, fallback y
  normalización.

### Cambiado

- **Principio común A/B:** el LLM debe ofrecer ayuda siempre, con al menos una
  orientación accionable y una medida de ayuda. En A usa conocimiento general
  sin inventar recursos concretos; en B puede fundamentar en documentación
  institucional.
- `supporting_evidence` se trata como evidencia documental, no como
  justificación: en A se marca `evidence_policy_violation` y se conserva el
  original (`keep`, por defecto); `clear` vacía solo la respuesta normalizada.
- `from __future__ import annotations` en `llm_client.py` para soportar
  `Mapping` en anotaciones sin import adicional.

### Estado

- 60 prompts congelados con el prompt v2; ejecución completa: **60/60
  respuestas** (58 generadas + 2 reutilizadas), **0 fallos** y **0 violaciones
  de evidencia**; todas con al menos una medida de ayuda; latencia media 5,0 s
  (~5 min); ningún fallback.
- Copia de archivo en
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` con
  `SHA256SUMS`.
- `python -m pytest -q`: 17 tests correctos (7 INGEST + 10 BASELINE).

## [0.2.0] — 2026-11-26

### Añadido

- Proceso `INGEST` (`sources/ingest/`): descarga del dataset de Hugging Face,
  parseo del formato de instrucción, QC y muestreo estratificado reproducible.
- `sources/ingest/categories.py`: 14 etiquetas nativas y 8 grupos de muestreo.
- `sources/ingest/hf_dataset.py`: descarga del Parquet, parseo del post y la
  etiqueta, y resumen de QC.
- `sources/ingest/sampler.py`: muestreo estratificado sin reemplazo,
  determinista por semilla.
- `sources/ingest/ingest.py`: pasos `download` → `parse` → `sample`, con
  `--step`, `--force`, `--dry-run` y manifest de procedencia.
- Registro `"INGEST"` en `PROCESS_REGISTRY` de `main.py`.
- `params.ingestion` en `config.json` y `config_example.json`.
- `docs/dataset.md`: ficha del dataset, decisiones, QC y limitaciones.
- `tests/test_ingest.py`: 7 tests de parseo, categorías, QC y muestreo.

### Cambiado

- `requirements.txt`: añadidos `datasets`, `pandas`, `numpy`, `pyarrow`.
- `.venv`: instalados `datasets`, `pandas`, `numpy`, `pyarrow` y `pytest`.

### Datos

- Dataset `Spiderman01/Domestic_violence_info_support_fromposts` revisión
  `e80969d0…`: 273 posts, 271 válidos, 2 excluidos por `too_short`.
- Muestra de 60: `7×6 + 9 + 9`, semilla `20261126`.

## [0.1.0] — 2026-11-07

### Añadido

- Esqueleto base del proyecto violencia (patrón común heredado de PSRI y SLIP, replicado desde ACL2027).
- `main.py`: punto de entrada con despacho por `--proc`, `PROCESS_REGISTRY`,
  soporte a `--step` y `--serverGPU`, `customProcess()`.
- `sources/common/common.py`: logging con colores e iconos, singleton
  `processControl`.
- `sources/common/paramsManager.py`: gestión de configuración, argumentos CLI,
  detección de GPU, `deep_merge` para configuración por subject, `results_root`.
- `sources/common/utils.py`: utilidades genéricas, `configLoader`, `inicioModulo`,
  `read_json`/`write_json`, hashing (sha1/sha256).
- `sources/common/llm_client.py`: cliente LLM con timeout, reintentos y
  fallback en cascada (mejora propuesta).
- `sources/common/paths.py`: resolución centralizada de rutas y escritura
  atómica (JSON/JSONL/npz).
- `sources/common/provenance.py`: SHA-256, fingerprints canónicos, git y
  versiones del entorno.
- `sources/common/validation.py`: validaciones con contexto.
- `config_example.json`: ejemplo de configuración global.
- `requirements.txt`, `requirements-dev.txt`, `.gitignore`, `README.md`,
  `AGENTS.md`, `SESSION_STATE.md`, `CHANGELOG.md`.
- `docs/README.md`, `tests/__init__.py`, `results/.gitkeep`.

### Mejoras propuestas incorporadas al esqueleto común

- Timeout por llamada LLM para evitar bloqueos indefinidos.
- Fallback en cascada entre modelos (primary → fallbacks).
- Soporte a `results_root` para reubicar `results/`.
- Prohibición de hardcodear `"results"` en rutas (uso de `processControl.env`).
- Merge profundo de configuración por subject sobre la global.
- Iconos visuales en logs warning/error para lectura en servidores sin color.
- `--step` para reanudar desde un paso específico.
- `--serverGPU` para dividir ejecución local ↔ servidor GPU.
