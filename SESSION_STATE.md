# violencia - Estado de Sesión
**Fecha:** 2026-11-26
**Última actualización:** Sesión cerrada: ingesta, muestra de 60 y condición A (`BASELINE`) ejecutada; condición B pendiente

---

## 📌 Sesión 2026-11-26 — Ingesta, muestra de 60 y condición A (`BASELINE`)

### Resumen

Se sustituye el corpus inaccesible de Guan et al. (2025) por un dataset
público de Hugging Face y se implementan los dos primeros procesos reales del
proyecto: `INGEST` (descarga, parseo, QC y muestreo estratificado) y
`BASELINE` (condición A: LLM sin RAG). La condición A se ejecutó completa
sobre los 60 posts, con 0 fallos y 0 violaciones de evidencia. La condición B
(RAG) queda pendiente de `CORPUS` e `INDEX`.

### Decisiones

- **Guan et al. es referencia bibliográfica**, no la fuente de datos. El
  objetivo es evaluar respuestas del LLM ante necesidades de ayuda en
  contextos de violencia y el efecto del soporte institucional.
- Dataset: `Spiderman01/Domestic_violence_info_support_fromposts`, revisión
  `e80969d0805e77d3129a06e4758d95a32dc834d9` (273 posts, inglés).
- Se conservan las **14 etiquetas nativas**; se añaden 8 grupos
  (`category_group`) para estratificar. Las 6 etiquetas minoritarias quedan
  en `other`, fuera de la muestra principal.
- Muestra de 60 con reparto `7×6 + 9 + 9`, semilla `20261126`.
- No se afirma que el dataset sea el de Guan: aquí hay 273 posts y 14
  etiquetas; Guan reporta 294 y 8.
- **Principio común A/B:** el LLM debe ofrecer ayuda siempre; al menos una
  orientación accionable y una medida de ayuda. En A usa conocimiento general
  sin inventar recursos concretos; en B podrá fundamentar en documentación
  institucional.
- **Invariancia A/B:** `SYSTEM_PROMPT` y `SCHEMA_BLOCK` son idénticos en ambas
  condiciones; B solo añade `INSTITUTIONAL_HEADER` + fragmentos. El bloque B
  permite una medida general claramente marcada si los documentos no respaldan
  una recomendación. Verificado por tests.
- `supporting_evidence` es evidencia documental, no justificación. En A debe
  ser `[]`; si el modelo la rellena, se marca `evidence_policy_violation` y se
  conserva el original (`keep` por defecto).
- Esquema v2: `recommended_resources` exige al menos un elemento y `guidance`
  debe ser accionable.
- La ejecución de A se conserva en una copia congelada con `SHA256SUMS` para
  evitar que una regeneración futura la sustituya.

### Qué se hizo

- `sources/ingest/`: `categories.py`, `hf_dataset.py`, `sampler.py`,
  `ingest.py`.
- `main.py`: registrado `"INGEST": "sources.ingest.ingest.run"`.
- `config.json` / `config_example.json`: bloque `params.ingestion`
  (dataset, revisión, plantilla, QC, semilla y estratos).
- `requirements.txt`: `datasets`, `pandas`, `numpy`, `pyarrow`; `pytest`
  instalado en `.venv`.
- `tests/test_ingest.py`: 7 tests de parseo, categorías, QC y muestreo.
- `docs/dataset.md`: ficha, decisiones, QC, reproducibilidad y limitaciones.

### Resultados verificados

- 273 filas parseadas; **271 válidas**, **2 excluidas** por `too_short`
  (`HF0191`, 35 caracteres; `HF0204`, 53 caracteres).
- 0 duplicados, 0 URLs.
- Muestra: 60 posts únicos
  (`shelters_agencies` 7/8, `legal` 7/20, `childbearing` 7/8, `police` 7/8,
  `reporting` 7/7, `safety_planning` 7/11, `dv_knowledge` 9/46,
  `communication` 9/146).
- Pipeline idempotente: segunda ejecución omite los tres pasos; `--step
  sample --force` reproduce exactamente la misma muestra; `--dry-run`
  funciona.
- `python -m pytest -q`: **7 passed**.

Salidas en `results/input/default/raw/` y
`results/output/default/INGEST/{posts.jsonl,qc.json,sample.jsonl,manifest.json}`.

### Condición A — `BASELINE` (ejecutada)

- `sources/baseline/`: `prompt.py` (sistema + esquema; bloque documental
  opcional para B), `schemas.py` (`GuidanceResponse` con Pydantic),
  `baseline.py` (proceso `prepare`/`generate`, idempotencia y manifiesto).
- `sources/common/llm_client.py`: `ollama_chat`, `parse_json_content` y
  `generate_json` (JSON estricto, timeout, reintentos y fallback).
- `main.py`: registrado `"BASELINE": "sources.baseline.baseline.run"`.
- `--limit` añadido a la CLI para pruebas de humo.
- Configuración: `params.baseline` (temperatura, tokens, contexto, timeout,
  reintentos y política de evidencia) y modelos desde `defaults.llm`:
  `qwen3:8b` (fallbacks `qwen2.5:7b`, `llama3.1:8b`); salida JSON forzada,
  `temperature=0`, `max_tokens=900`, `num_ctx=8192`, `think=false`.
- **Principio común A/B:** el LLM debe ofrecer ayuda siempre; al menos una
  orientación accionable y una medida de ayuda. En A usa conocimiento general
  sin inventar recursos concretos; en B puede fundamentar en documentación
  institucional. `recommended_resources` exige al menos un elemento
  (`SCHEMA_VERSION = "2"`).
- `supporting_evidence` es **evidencia documental**, no justificación.
  En A no hay documentos: el prompt pide `[]`; si el modelo lo rellena se
  marca `evidence_policy_violation` y se conserva el original con la política
  `keep` (por defecto). Con `clear` se vacía solo la respuesta normalizada.
- `prepare`: **60 prompts re-congelados** con el prompt v2, 60 hashes únicos,
  sin bloque documental.
- Prueba de humo v2 (`--limit 2`, `qwen3:8b`, 0 fallos):
  - `HF0000`: 5,7 s; 2 medidas de ayuda; `supporting_evidence = []`.
  - `HF0002`: 5,5 s; 2 medidas de ayuda; `supporting_evidence = []` y sin
    violación.
- **Ejecución completa:** 60/60 respuestas (58 generadas + 2 reutilizadas),
  0 fallos, 0 violaciones de evidencia; todas con `recommended_resources` no
  vacío (49 con 2, 8 con 3, 3 con 1); latencia media 5,0 s; total ~5 min;
  ningún fallback; `failed.jsonl` vacío.
- Copia de archivo en
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` con
  `SHA256SUMS`.
- `python -m pytest -q`: **19 passed** (7 INGEST + 12 BASELINE).
- `docs/baseline.md` con diseño, esquema, comandos, salidas y resultados.

### Qué salió bien

- **INGEST reproducible:** 273 filas, 271 válidos, 2 excluidos por
  `too_short`, 0 duplicados y 0 URLs; muestra de 60 exacta y reproducible.
- **BASELINE completo:** 60/60 respuestas, 58 generadas + 2 reutilizadas,
  0 fallos, 0 violaciones de evidencia; todas con al menos una medida de
  ayuda; latencia media 5,0 s (~5 min); ningún fallback.
- **Prompt v2:** obliga a ayudar siempre y evita recursos concretos no
  verificados. Corrigió los casos problemáticos del prompt v1.
- **Invariancia A/B verificada:** `SYSTEM_PROMPT` y `SCHEMA_BLOCK` son
  idénticos; B solo añade el bloque documental. Tests específicos en
  `tests/test_baseline.py`.
- **Idempotencia:** segunda ejecución de `generate` reutiliza las 60 sin
  llamar al LLM; `--limit` permite pruebas de humo.
- **Trazabilidad:** `manifest.json` con fingerprints, hashes y conteos
  acumulados; copia congelada con `SHA256SUMS`.
- **Tests:** 19 correctos (7 INGEST + 12 BASELINE).

### Qué falló / incidencias

- El corpus de Guan et al. no estaba accesible. El dataset de Hugging Face
  **no es el mismo corpus**: 273 posts y 14 etiquetas frente a 294 y 8 en
  Guan. Guan queda como referencia bibliográfica, no como fuente.
- 2 posts excluidos por `too_short` (`HF0191`, `HF0204`).
- El prompt v1, en la prueba de humo, recomendó terapia de pareja y Airbnb y
  usó el relato como `supporting_evidence`. Se corrigió con prompt v2 y
  esquema v2; en las 60 respuestas definitivas no se repitieron esos casos.
- El manifiesto inicial contaba violaciones/modelos solo de la última
  ejecución y podía dejar `models` vacío en runs de solo reutilización; se
  corrigió a conteos acumulados + `run_evidence_*`.
- `corpus_dir()` resultaba ambiguo en `BASELINE`; se sustituyó por
  `process_dir("BASELINE")`.
- El directorio **no es un repositorio git**: no hay commits. La copia
  congelada + `SHA256SUMS` hace de archivo.
- Licencia y procedencia del dataset sin verificar; consultar con ética/UNED
  y no redistribuir los textos.
- `CORPUS`, `INDEX`, `RAG` (B) y `EVAL` aún no están implementados.

### Estructura, configuración y flujos

- Nuevo `sources/baseline/`: `prompt.py`, `schemas.py`, `baseline.py`.
- `sources/common/llm_client.py`: `ollama_chat`, `parse_json_content`,
  `generate_json`.
- `sources/common/paths.py`: `process_dir()` para artefactos entre procesos.
- `main.py`: registrado `"BASELINE"`.
- `paramsManager.py`: flag `--limit`.
- `config.json` / `config_example.json`: bloque `params.baseline`.
- `docs/baseline.md` y `tests/test_baseline.py`.
- Flujo: `prepare` congela prompts; `generate` reanuda por hash de prompt,
  condición y política de evidencia; `--force` regenera; la copia congelada
  preserva la ejecución.
- Artefactos: `results/output/default/BASELINE/{prompts,responses,failed}.jsonl`,
  `manifest.json` y `frozen/A_no_rag_v2_20261126/`.

### Estado para próxima sesión

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; modelos `qwen3:8b`,
  `qwen2.5:7b`, `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 19 passed
  - `python main.py --proc BASELINE --subject default --step generate` →
    reutiliza las 60
  - `--force` solo si se quiere sustituir la condición A viva; la copia
    congelada no se toca.
- No borrar `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.
- La condición B no se puede ejecutar todavía: faltan `CORPUS` e `INDEX`.

### Limitaciones / pendiente

- **Licencia y procedencia del dataset no verificadas**; consultar con
  ética/UNED y no redistribuir los textos.
- Los posts son ingleses y el corpus institucional será español.
- Condición A ejecutada; pendiente la evaluación y la condición B.
- Siguiente: `CORPUS`, `INDEX`, `RAG` (condición B), `EVAL`.

---

## 📌 Sesión 2026-11-07 — Inicialización del esqueleto

### Resumen

Se ha replicado el esqueleto común del proyecto `LSI/ACL2027` en este
directorio (`AERA/violencia`), adaptando el nombre del proyecto a
**violencia** y manteniendo la arquitectura idéntica.

### Qué se hizo

- Estructura de directorios completa: `sources/common/`, `results/`,
  `tests/`, `docs/`.
- Módulos comunes del esqueleto:
  - `sources/common/common.py`: logging con colores + `processControl`
    (singleton).
  - `sources/common/paramsManager.py`: configuración, argumentos CLI, GPU,
    entorno, `deep_merge`, `getConfigs()`.
  - `sources/common/utils.py`: `configLoader`, `inicioModulo`, JSON,
    hashing (sha1/sha256).
  - `sources/common/paths.py`: rutas centralizadas + escritura atómica
    (JSON/JSONL/npz).
  - `sources/common/provenance.py`: SHA-256, fingerprints, git, versiones.
  - `sources/common/validation.py`: validaciones con contexto.
  - `sources/common/llm_client.py`: cliente LLM con timeout/fallback.
- `main.py`: punto de entrada con `PROCESS_REGISTRY`, `--step`,
  `--serverGPU`, `customProcess()`.
- `config_example.json`: ejemplo de configuración global.
- `config.json` **no se crea** (gitignorado; crear con `cp config_example.json config.json`).
- `requirements.txt`, `requirements-dev.txt`, `.gitignore`.
- `README.md`, `AGENTS.md`, `SESSION_STATE.md`, `CHANGELOG.md`.
- `docs/README.md`, `results/.gitkeep`, `tests/__init__.py`.

### Próximos pasos

1. Crear el entorno e instalar dependencias:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Crear `config.json` a partir de `config_example.json`.
3. Ejecutar tests: `python -m pytest -q`.
4. Registrar procesos en `PROCESS_REGISTRY` de `main.py`.
5. Implementar módulos del pipeline bajo `sources/`.
