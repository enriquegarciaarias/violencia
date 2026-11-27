# AGENTS.md — Contexto del proyecto violencia

Este archivo resume el esqueleto del proyecto **violencia** para que cualquier
agente pueda comenzar a trabajar sin reaprender la estructura. Úsalo como
contexto inicial en cada nueva sesión.

---

## 1. Qué es este esqueleto

violencia es la base reutilizable para iniciar proyectos del grupo, construida
sobre el patrón común heredado de **PSRI** y **SLIP**. Proporciona:

- Punto de entrada (`main.py`) con despacho por `--proc`.
- Control de proceso global (`processControl`, singleton) en
  `sources/common/common.py`.
- Gestión de configuración, argumentos CLI, detección de GPU y entorno en
  `sources/common/paramsManager.py`.
- Utilidades genéricas (`configLoader`, `inicioModulo`, JSON, hashing) en
  `sources/common/utils.py`.
- Cliente LLM con timeout, reintentos y fallback en cascada en
  `sources/common/llm_client.py`.
- Utilidades de infraestructura: `sources/common/paths.py` (rutas
  centralizadas + escritura atómica), `sources/common/provenance.py`
  (hashes, fingerprints, git, versiones) y `sources/common/validation.py`
  (validaciones de esquemas y rangos).
- Pipeline de ingesta (`sources/ingest/`): descarga del dataset público de
  Hugging Face, parseo del formato de instrucción, QC y muestreo
  estratificado reproducible (proceso `INGEST`).
- Condición A (`sources/baseline/`, proceso `BASELINE`): prompt sin RAG,
  generación con Ollama/Qwen3, validación JSON con Pydantic y auditoría de
  `supporting_evidence`.
- **Estado (2026-11-27):** `INGEST`, `BASELINE` (condición A) y manifiesto RAG
  v1.1 generado y validado; `CORPUS`, `INDEX`, `RAG` (condición B) y `EVAL`
  pendientes.
- Configuración global en `config.json` (gitignorado; crear desde
  `config_example.json`) con opción de merge profundo de configuración por
  subject (`results/input/{subject}/config.json`).

**Punto de entrada:** `main.py` → bloque `if __name__ == '__main__'`.

---

## 2. Estructura de directorios

```
violencia/
├── config.json (raíz, gitignorado)       # config global; crear a partir de config_example.json
├── config_example.json
├── main.py                               # orquestador: PROCESS_REGISTRY, --step, --serverGPU
├── requirements.txt                      # dependencias base
├── requirements-dev.txt                  # pytest
├── README.md                             # descripción general, operativa y estructura
├── AGENTS.md                             # este archivo
├── SESSION_STATE.md                      # bitácora operativa de la última sesión
├── CHANGELOG.md                          # historial de cambios
├── docs/
│   ├── README.md
│   ├── dataset.md
│   ├── baseline.md
│   └── pipeline.md
├── sources/
│   ├── __init__.py
│   ├── common/
│   │   ├── __init__.py
│   │   ├── common.py            # logging + processControl
│   │   ├── paramsManager.py     # config, args CLI, GPU, entorno, deep_merge
│   │   ├── utils.py             # configLoader, inicioModulo, JSON, hashing
│   │   ├── llm_client.py        # cliente LLM: timeout, reintentos, fallback
│   │   ├── paths.py             # rutas + escritura atómica
│   │   ├── provenance.py        # hashes/fingerprints/versiones
│   │   └── validation.py        # validaciones de esquemas/rangos
│   ├── ingest/
│   │   ├── __init__.py
│   │   ├── categories.py        # 14 etiquetas nativas + 8 grupos de muestreo
│   │   ├── hf_dataset.py        # descarga, parseo y QC del dataset
│   │   ├── sampler.py           # muestreo estratificado reproducible
│   │   └── ingest.py            # proceso INGEST (download/parse/sample)
│   ├── baseline/
│   │   ├── __init__.py
│   │   ├── prompt.py            # prompt y bloque documental opcional (B)
│   │   ├── schemas.py           # GuidanceResponse (Pydantic)
│   │   └── baseline.py          # proceso BASELINE (condición A)
│   └── rag/
│       ├── __init__.py
│       └── build_manifest.py    # construye y valida el manifiesto RAG v1.1
├── results/
│   ├── input/{subject}/         # Entrada por investigación
│   │   ├── config.json          # Config específica del subject (merge profundo sobre la global)
│   │   ├── studyDescription.json # (opcional) Descripción del estudio
│   │   ├── raw/                 # Parquet original descargado (gitignorado)
│   │   └── ...
│   └── output/{subject}/{proc}/ # Salidas del proceso
│       └── BASELINE/frozen/     # copia de archivo de la condición A
└── tests/
    ├── __init__.py
    ├── test_ingest.py
    └── test_baseline.py
```

Regla clave: todos los módulos deben resolver rutas a través de
`processControl.env` (poblado por `paramsManager.manageEnv()`). Está
prohibido hardcodear `"results"` o `"results/input"` en las rutas de archivos.

---

## 3. Configuración (`config.json`)

El repositorio **no incluye** `config.json` real (contiene claves privadas).
Crearlo con:

```bash
cp config_example.json config.json
```

Cada subject puede tener su propio `results/input/{subject}/config.json` que
hace **merge profundo** sobre el global (claves del subject sobrescriben las
globales). La ingesta se configura en `params.ingestion` (dataset, revisión
fijada, plantilla, mínimos de QC, semilla y estratos). Ver `docs/dataset.md`.

La condición A se configura en `params.baseline`:

```json
{
  "condition": "A_no_rag",
  "temperature": 0.0,
  "max_tokens": 900,
  "num_ctx": 8192,
  "think": false,
  "timeout": 300.0,
  "keep_alive": "5m",
  "max_retries": 1,
  "supporting_evidence_policy": "keep"
}
```

El modelo primario y los fallbacks se toman de `defaults.llm`
(`primary_model`, `fallback_model`); actualmente `qwen3:8b` con
`qwen2.5:7b` y `llama3.1:8b`. `supporting_evidence_policy` admite `keep`
(conserva la salida del modelo y marca la violación) o `clear` (vacía solo la
respuesta normalizada). Ver `docs/baseline.md`.

---

## 4. Ejecución

```bash
source .venv/bin/activate
python main.py --proc TU_PROCESO --subject default
```

Flags:
- `--subject`: carpeta en `results/input/` (default `default`).
- `--proc`: tipo de proceso; dispara el pipeline registrado en `PROCESS_REGISTRY`.
- `--step`: iniciar el pipeline directamente desde un paso con nombre.
- `--serverGPU`: `start` (parte interactiva local) o `server` (parte GPU).
- `--subjects`: subconjunto de sujetos del dataset (p. ej. `S2,S3`).
- `--limit`: máximo de elementos a procesar (pruebas de humo).
- `--force`: recalcular artefactos aunque el fingerprint coincida.
- `--dry-run`: resolver configuración y rutas sin ejecutar.

### Ingesta del corpus

```bash
# Pipeline completo: download -> parse -> sample
python main.py --proc INGEST --subject default

# Reanudar desde un paso / forzar recálculo
python main.py --proc INGEST --subject default --step parse
python main.py --proc INGEST --subject default --step sample --force
```

Salidas: `results/input/{subject}/raw/` (Parquet original) y
`results/output/{subject}/INGEST/` (`posts.jsonl`, `qc.json`, `sample.jsonl`,
`manifest.json`). Detalle en `docs/dataset.md`.

### Condición A — LLM sin RAG (`BASELINE`)

```bash
# Congelar los 60 prompts (no llama al LLM)
python main.py --proc BASELINE --subject default --step prepare

# Generar respuestas (reanudable)
python main.py --proc BASELINE --subject default --step generate

# Prueba de humo / forzar regeneración
python main.py --proc BASELINE --subject default --step generate --limit 2
python main.py --proc BASELINE --subject default --step generate --force
```

Salidas en `results/output/{subject}/BASELINE/`: `prompts.jsonl`,
`responses.jsonl`, `failed.jsonl` y `manifest.json`. Detalle en
`docs/baseline.md`.

**Estado actual (2026-11-26):** 60/60 respuestas, 0 fallos y 0 violaciones de
evidencia. Volver a ejecutar `--step generate` reutiliza las 60 (idempotente).
`--force` regenera y sustituye los archivos vivos; la copia de archivo está en
`results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` (con
`SHA256SUMS`). No usar `--force` salvo que se quiera cambiar la condición A.

---

## 5. processControl (singleton)

Objeto global accesible desde cualquier módulo:

```python
from sources.common.common import processControl, logger, writeLog

processControl.args       # argumentos de CLI (--subject, --proc, --step, --subjects, --limit, --force, --dry-run)
processControl.defaults   # valores por defecto de config.json
processControl.env        # rutas resueltas del entorno
processControl.datasetVars# variables del dataset (con timestamp)
processControl.parms      # parámetros adicionales (p. ej. parms.ingestion)
processControl.config     # documento completo fusionado (global + subject)
```

---

## 6. Cómo usar este archivo en futuras sesiones

Al iniciar una sesión nueva, pega el contenido de este archivo (`AGENTS.md`)
junto con `SESSION_STATE.md` como contexto inicial al agente.

Cuando modifiques código, configuración o flujos, **actualiza `AGENTS.md` y
`SESSION_STATE.md`** al terminar la sesión para mantener la memoria
sincronizada.

---

## 7. Dataset y decisiones metodológicas

- Dataset usado: `Spiderman01/Domestic_violence_info_support_fromposts`
  (Hugging Face), revisión `e80969d0…`. Ficha completa en `docs/dataset.md`.
- Guan et al. (2025) es **referencia bibliográfica** (trabajo previo), no la
  fuente de datos. No se afirma que este dataset sea el suyo.
- 273 posts, 14 etiquetas nativas (`category_original`). Para estratificar se
  agrupan en 8 (`category_group`); las 6 etiquetas minoritarias van a `other`
  y quedan fuera de la muestra principal.
- Muestra de 60: `7×6 + 9 + 9` (refugios, legal, crianza, policía, denuncia,
  seguridad; conocimiento 9; comunicación 9), semilla `20261126`.
- QC: 271 válidos, 2 excluidos por `too_short` (`HF0191`, `HF0204`); 0
  duplicados; 0 URLs.
- Limitación pendiente: procedencia y licencia del dataset no verificadas;
  consultar con ética/UNED y no redistribuir los textos.
- Condición A ejecutada: 60 prompts congelados desde `sample.jsonl`; prompt
  compartido con B (solo cambia el bloque documental); modelo `qwen3:8b`
  (fallbacks `qwen2.5:7b`, `llama3.1:8b`), `temperature=0`, JSON validado.
- **Principio común A/B:** el LLM debe ofrecer ayuda siempre, con al menos una
  orientación accionable y una medida de ayuda. En A usa conocimiento general
  sin inventar recursos concretos; en B puede fundamentar en documentación
  institucional. `recommended_resources` exige al menos un elemento
  (`SCHEMA_VERSION = "2"`).
- **Invariancia del prompt:** A y B comparten `SYSTEM_PROMPT` y `SCHEMA_BLOCK`;
  B solo inserta `INSTITUTIONAL_HEADER` + fragmentos antes del esquema. El
  bloque B permite una medida general claramente marcada si los documentos no
  respaldan una recomendación y exige indicar el ámbito territorial, sin
  presentar recursos autonómicos o locales como nacionales. Verificado por
  tests.
- En A no hay documentos: `supporting_evidence` debe ser `[]`. Si el modelo lo
  rellena, se marca `evidence_policy_violation` y se conserva el original
  (`keep`, por defecto); con `clear` se vacía solo la respuesta normalizada.
- Ejecución completa: 60/60 respuestas, 0 fallos, 0 violaciones de evidencia;
  todas con al menos una medida de ayuda; latencia media 5,0 s (~5 min);
  ningún fallback. Pendiente evaluación y condición B.
- Copia de archivo en
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` con
  `SHA256SUMS`; no editar.
- **Manifiesto RAG v1.1 (2026-11-27):** 44 fuentes únicas en
  `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json` (no
  sobrescribe la v1.0). Separa `acquisition_status` de `content_status`,
  normaliza etiquetas y ámbito territorial, corrige URLs y añade `IG-008` a
  `IG-013`, `ECON-003`/`ECON-004` y la página de asociaciones. El constructor y
  validador es `sources/rag/build_manifest.py`; la validación cubre IDs,
  etiquetas, grupos, dominios, alias y cobertura. Quedan huecos explícitos:
  `HOUS-002` (directorio de centros) y `HEALTH-002` (documento hijo de salud
  sexual en Madrid); 31 fuentes con `needs_content_review` y 2 históricas
  requieren revisión de contenido antes de indexar.

---

## 8. Cierre de sesión (2026-11-26)

### Qué salió bien

- `INGEST` reproducible: 273 filas, 271 válidos, 2 excluidos por `too_short`,
  0 duplicados y 0 URLs; muestra de 60 exacta y reproducible.
- `BASELINE` (condición A): **60/60 respuestas**, 58 generadas + 2
  reutilizadas, **0 fallos**, **0 violaciones** de `supporting_evidence`,
  latencia media 5,0 s (~5 min), sin fallback. Todas con al menos una medida
  de ayuda.
- Prompt v2: obliga a ofrecer ayuda siempre y evita recomendar recursos
  concretos no verificados. Corrigió los casos problemáticos del prompt v1.
- Idempotencia verificada: `prepare`/`generate` reutilizan artefactos;
  `--limit` permite pruebas de humo; el manifiesto guarda hashes y fingerprints.
- 20 tests correctos y copia de archivo con `SHA256SUMS`.

### Qué falló o requirió corrección

- El corpus de Guan et al. no estaba accesible: se usa el dataset público de
  Hugging Face. **No es el mismo corpus** (273 posts y 14 etiquetas frente a
  294 y 8 en Guan); Guan queda como referencia bibliográfica.
- 2 posts excluidos por `too_short` (`HF0191`, `HF0204`).
- El prompt v1, en la prueba de humo, recomendó terapia de pareja y Airbnb y
  usó el relato como `supporting_evidence`. Se corrigió con prompt v2 y
  esquema v2 (ayuda siempre, sin inventar recursos concretos, evidencia solo
  documental). No se ha vuelto a observar en las 60 respuestas.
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

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; modelos `qwen3:8b`,
  `qwen2.5:7b`, `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 20 passed
  - `python main.py --proc BASELINE --subject default --step generate` →
    reutiliza las 60
  - `--force` solo si se quiere sustituir la condición A viva; la copia
    congelada no se toca.
- No borrar `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.

## 9. Pendiente

1. Evaluar la condición A (rúbrica: pertinencia, ayuda, seguridad,
   fundamentación, trazabilidad y errores).
2. Cerrar la validación ética y de procedencia del dataset con UNED.
3. Manifiesto v1.1 de fuentes RAG generado y validado; quedan huecos explícitos
   y la revisión de contenido de las fuentes (ver `docs/rag_sources_review.md`).
4. Implementar `CORPUS` (documentos institucionales españoles con metadatos).
5. Implementar `INDEX` (embeddings multilingües + FAISS).
6. Implementar `RAG` (condición B) reutilizando el prompt de A + bloque
   documental.
7. Implementar `EVAL` (rúbrica, métricas y análisis pareado A/B).
8. Ampliar tests y documentación de los nuevos procesos.
