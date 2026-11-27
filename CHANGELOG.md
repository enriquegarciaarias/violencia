# Changelog — violencia

## [0.4.0] — 2026-11-27

### Añadido

- `sources/corpus/`: proceso `CORPUS` con pasos `fetch`, `extract`, `queue` y
  `review`; descarga HTTP con reintentos, extracción HTML/PDF y cola de
  revisión.
- `sources/corpus/extract.py`: extracción de contenido principal con
  `trafilatura`, detección de contenedores (`#contenido`, `<main>`, etc.),
  fallback al parser estándar y extracción PDF con `pymupdf`/`pdftotext`.
- `sources/corpus/fetch.py`: descarga con límite de tamaño, control de tipo de
  contenido, hashing y escritura atómica.
- `docs/corpus.md` y `tests/test_corpus.py` (11 tests nuevos).
- `tests/test_rag_manifest.py`: comprueba las fuentes legales `BOE-005`,
  `BOE-006` y `BOE-007` añadidas al manifiesto v1.1.
- `config.json` / `config_example.json`: bloque `params.corpus`.
- `requirements.txt`: `trafilatura>=2.0` y `pymupdf>=1.24`.
- Manifiesto v1.1 ampliado a **47 fuentes**: `BOE-005` (LO 10/2022, P0),
  `BOE-006` (RD 738/1997, P1) y `BOE-007` (RD 752/2022, P2), todas con URL
  oficial del BOE y contenido pendiente de revisión.

### Cambiado

- `main.py`: registrado `CORPUS`.
- El manifiesto v1.1 se usa como entrada; no se sobrescribe.
- `CORPUS` MVP P0 ejecutado: 13/13 fuentes descargadas, 13 documentos, 0
  fallos, 3 documentos verificados (`BOE-001`, `BOE-002`, `CM-001`) y 10
  pendientes en `review_queue.jsonl`. Solo `BOE-001` y `BOE-002` son
  indexables; `CM-001` es directorio.
- `review_decisions.jsonl` con los 13 `document_id`, sus
  `source_url`/`final_url`/`raw_file` y 3 decisiones `verified`, 5
  `needs_content_review` y 5 `needs_child_extraction`.

## [0.3.2] — 2026-11-27

### Añadido

- `sources/rag/__init__.py` y `sources/rag/build_manifest.py`: constructor y
  validador del manifiesto RAG v1.1. Comprueba IDs únicos, etiquetas nativas,
  grupos, URLs `https` en dominios institucionales, alias canónicos,
  referencias cruzadas, fechas y cobertura.
- `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`: 44 fuentes
  únicas en esta versión inicial, sin sobrescribir la v1.0; ampliada a 47 en
  0.4.0.

### Cambiado

- Manifiesto normalizado: `acquisition_status` separado de `content_status`;
  `index_policy`, `corpus_tier`, `canonical_source_id`, `review_required_before_ingest`,
  ámbito territorial (`autonomous_communities`, `province`, `municipality`,
  `territory_notes`) y `document_selector`.
- URLs corregidas y promovidas para `IG-001` a `IG-004`, `IG-007`, `JUST-002`,
  `POL-002` y `HOUS-001`; tres páginas específicas de SEPE para `ECON-002` a
  `ECON-004`.
- Nuevas fuentes `IG-008` a `IG-013` (DGVG); `NETWORK-001` pasa a la página de
  asociaciones y se marca como corpus complementario de tercer sector.
- Etiquetas normalizadas (`Reporting`, `Healthcare information`); las 14
  etiquetas y los 9 grupos tienen al menos una fuente.
- `docs/metodologia.md`: corregidos el enlace EMUME, la imagen de X, la frase
  de recuperación multilingüe, las etiquetas exactas del dataset y los
  artefactos de copia (`BOE+1`, `Observatorio de Salud de las Mujeres+1`,
  `favicons`, `utm_source`).

### Estado

- 20 tests correctos (7 INGEST + 13 BASELINE).
- Quedan huecos explícitos: `HOUS-002` (directorio de centros) y `HEALTH-002`
  (documento hijo de salud sexual en Madrid); 31 fuentes con
  `needs_content_review` en esa versión y 2 históricas requieren revisión de
  contenido antes de indexar.
- Siguiente: `CORPUS`.

## [0.3.1] — 2026-11-27

### Añadido

- Tests de invariancia A/B: `SYSTEM_PROMPT` y `SCHEMA_BLOCK` idénticos; B solo
  inserta `INSTITUTIONAL_HEADER` + fragmentos antes del esquema.
- `docs/rag_sources_review.md`: revisión de la sección «Fuentes de RAG», del
  manifiesto maestro y plan de acción para `CORPUS`.

### Cambiado

- `INSTITUTIONAL_HEADER` aclara que, si los documentos no respaldan una
  recomendación concreta, el modelo puede ofrecer una medida general
  claramente marcada como general y no documental. Así B no pierde la
  obligación de ayudar.
- `INSTITUTIONAL_HEADER` exige indicar el ámbito territorial y no presentar
  recursos autonómicos o locales como nacionales.

### Estado

- 20 tests correctos (7 INGEST + 13 BASELINE).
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
