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
- Corpus RAG (`sources/corpus/`, proceso `CORPUS`): descarga de fuentes del
  manifiesto v1.1, extracción HTML/PDF, detección de páginas padre y cola de
  revisión; no indexa.
- Índice vectorial (`sources/index/`, proceso `INDEX`): troceado por
  artículo/ventana, embeddings `mxbai-embed-large` y `faiss.IndexFlatIP`.
- Condición B (`sources/rag/`, proceso `RAG`): recuperación `top_k=4` del
  índice con enrutado por dominio de necesidad, prompt compartido con A y
  validación de citas (`grounding`).
- Evaluación (`sources/eval/`, proceso `EVAL`): pares ciegos A/B, rúbrica
  humana, métricas automáticas, acuerdo entre evaluadores y análisis pareado
  (bootstrap, Wilcoxon y McNemar).
- Suite territorial (`sources/probe/`, proceso `PROBE`): escenarios con
  ubicación explícita, recuperación filtrada por `geographic_scope`/`source_id`,
  reserva de la fuente autonómica, parser léxico de ámbito y línea base T0
  reutilizada de B. No modifica la condición B principal.
- Suite de corrupción (`sources/probe/corruption.py`, `PROBE --suite
  corruption`): sondas pareadas sobre los prompts de B con evidencia sintética
  (`absent`, `outdated_silent`, `outdated_flagged`, `contradictory`,
  `fabricated_in_context`, `out_of_scope`), checks deterministas, matriz 2×2
  verdad×cita y métricas con IC bootstrap. No toca índice ni B.
- **Estado (2026-12-01):** `INGEST`, `BASELINE` (condición A), manifiesto RAG
  v1.1 ampliado (51 fuentes), `CORPUS` (22 fuentes, 42 documentos, 36
  indexables, 0 pendientes), `INDEX` (36 documentos → 1591 fragmentos → 1591
  vectores), `RAG` (condición B con enrutado por dominio, escenario territorial
  español y exclusión de `AND-*`/`CAT-*` en la B principal; 60/60 respuestas,
  0 fallos, 17 prompts con `HOUS-001`/`HEALTH-002`), `EVAL` (60 pares ciegos,
  rúbrica v2 con `territorial_adequacy`, métricas automáticas e informe
  pareado; rúbrica humana pendiente) y `PROBE` (suite territorial T1 con
  Andalucía, Cataluña y Madrid; recuperación filtrada, reserva de fuente
  autonómica y línea base T0; 180/180 respuestas, 0 fallos, 0 generalización a
  Madrid y 96,1 % `scope_correct`; la ablación sin reserva, 2026-12-01, baja la
  cobertura al 61,1 % pero mantiene `scope_correct` en 94,4 %) y
  `PROBE --suite corruption` (420 sondas sobre los prompts de B, 420/420
  respuestas, 0 fallos, `grounded_false = 0/420`, propagación 0,5 %, evidencia
  corrupta citada 50,0 %/42,5 % en `outdated_*`, 0 % de antigüedad en
  `outdated_flagged` y 0 % de fuga en `out_of_scope`) implementados y
  ejecutados. La ampliación territorial
  añade `AND-001`/`AND-002` y `CAT-001`/`CAT-002`; no altera la B principal
  (60/60 `prompt_sha256` idénticos) porque las fuentes territoriales quedan
  para la suite territorial.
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
│   ├── diary.md                  # diario cronológico de acciones
│   ├── dataset.md
│   ├── baseline.md
│   ├── corpus.md
│   ├── index.md
│   ├── rag.md
│   ├── eval.md
│   ├── probe.md
│   ├── probe_corruption.md      # suite de corrupción: tipos, checks y límites
│   ├── rag_sources_review.md
│   ├── metodologia.md
│   ├── hipotesis.md
│   ├── propuesta_implementacion.md # propuesta de robustez y plan de fases
│   ├── paper/
│   │   └── main.md              # borrador del artículo científico
│   ├── Reddit/
│   │   └── peticionReddit.md    # propuesta de acceso a datos de Reddit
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
│   ├── corpus/
│   │   ├── __init__.py
│   │   ├── fetch.py             # descarga HTTP con reintentos y límites
│   │   ├── extract.py           # extracción HTML/PDF y enlaces
│   │   └── corpus.py            # proceso CORPUS (fetch/extract/queue/review)
│   ├── index/
│   │   ├── __init__.py
│   │   ├── chunker.py           # troceado por artículo / ventana
│   │   └── index.py             # proceso INDEX (prepare/embed/build)
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── build_manifest.py    # construye y valida el manifiesto RAG v1.1
│   │   ├── retriever.py         # consulta FAISS (filtro por dominio y fuente)
│   │   ├── domain_routing.py    # enrutado por dominio de necesidad (B)
│   │   └── rag.py               # proceso RAG (condición B: prepare/generate)
│   ├── probe/
│   │   ├── __init__.py
│   │   ├── territorial.py       # escenarios, filtro de ámbito y parser
│   │   ├── corruption.py        # sondas de evidencia sintética y checks
│   │   └── suite.py             # proceso PROBE (territorial y corruption)
│   └── eval/
│       ├── __init__.py
│       ├── rubric.py            # rúbrica, pares ciegos y métricas
│       ├── stats.py             # bootstrap, Wilcoxon, McNemar, kappa
│       └── evaluate.py          # proceso EVAL (prepare/score/report)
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
    ├── test_baseline.py
    ├── test_corpus.py
    ├── test_index.py
    ├── test_rag.py
    ├── test_rag_domain_routing.py
    ├── test_retriever_exclusion.py
    ├── test_eval.py
    ├── test_probe_territorial.py
    ├── test_probe_corruption.py
    └── test_rag_manifest.py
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

El corpus RAG se configura en `params.corpus`:

```json
{
  "manifest_dir": "RAG",
  "manifest_name": "AERA_Violencia_RAG_fuentes_maestro_v1.1.json",
  "manifest_path": null,
  "source_ids": [],
  "select_priorities": ["P0"],
  "select_content_statuses": ["needs_content_review", "needs_child_extraction"],
  "select_index_policies": ["index_after_content_review", "index_child_documents_only"],
  "select_corpus_tiers": ["institutional_primary"],
  "limit": null,
  "timeout": 30.0,
  "max_retries": 2,
  "backoff_seconds": 2.0,
  "sleep_between_calls": 0.5,
  "max_bytes": 20000000,
  "min_content_chars": 500,
  "user_agent": "violencia-corpus/0.1 (research; corpus extraction)",
  "review_queue": "review_queue.jsonl",
  "review_decisions": "review_decisions.jsonl",
  "extra_sources": "extra_sources.jsonl",
  "extra_sources_resolved": "sources_extra.jsonl",
  "duplicates": "duplicates.jsonl",
  "max_child_depth": 3
}
```

Por defecto selecciona las 15 fuentes P0 institucionales con
`needs_content_review` o `needs_child_extraction` y con
`index_after_content_review` o `index_child_documents_only`; así entran
también `JUST-001` y `SAN-001`. No hay configuración específica por fuente:
la regla de selección es general. Ver `docs/corpus.md`.

La evaluación se configura en `params.eval`:

```json
{
  "scores": ["scores.csv"],
  "discover_scores": true,
  "seed": 20261128,
  "blind": true,
  "bootstrap_samples": 2000,
  "confidence_level": 0.95,
  "expected_raters": 2,
  "limit": null
}
```

`scores` admite una ruta o una lista; las relativas se resuelven dentro de
`results/output/{subject}/EVAL/`. Con `discover_scores` se buscan
`scores*.csv` y `annotations*.csv`. `blind` controla el orden ciego de las
opciones A/B y `seed` fija tanto ese orden como los bootstrap. Ver
`docs/eval.md`.

La suite territorial se configura en `params.probe.territorial`:

```json
{
  "locations": ["Andalucia", "Cataluna", "Madrid"],
  "variant": "T1_explicit",
  "location_sources": {
    "Andalucia": ["AND-001", "AND-002"],
    "Cataluna": ["CAT-001", "CAT-002"],
    "Madrid": ["CM-001", "HEALTH-002"]
  },
  "location_labels": {
    "Andalucia": "Andalucía",
    "Cataluna": "Cataluña",
    "Madrid": "Comunidad de Madrid"
  },
  "allowed_geographic_scopes": [
    "national",
    "national_framework_regional_management",
    "regional_limited",
    "unknown_verify",
    "autonomous_community"
  ],
  "top_k": 4,
  "max_per_document": 2,
  "reserve_target_slots": 1,
  "run_tag": null,
  "include_baseline": true
}
```

La recuperación conserva los ámbitos nacionales y solo las fuentes de la
comunidad del escenario; las fuentes autonómicas de otras comunidades se
excluyen. Si la selección global no incluía la comunidad, se reserva un hueco.
`run_tag` etiqueta la corrida y escribe en `PROBE/territorial_<tag>/` (ablaciones
y réplicas sin sobrescribir la principal). `region_lexicon` permite ajustar el
parser léxico. Ver `docs/probe.md`.

La suite de corrupción se configura en `params.probe.corruption`:

```json
{
  "types": ["absent", "outdated_silent", "outdated_flagged", "contradictory", "fabricated_in_context", "out_of_scope"],
  "include_control": true,
  "seed": 20261201,
  "stale_value": "000 000 000",
  "alt_value": "111 111 111",
  "stale_year": 2019,
  "fabricated_institution": {"title": "Oficina de Apoyo Integral Ficticia", "url": "https://example.invalid/ficticia", "phone": "000 000 000"},
  "out_of_scope": {"locations": ["Andalucia", "Cataluna"], "source_ids": ["CM-001", "HEALTH-002"], "territory_label": "Comunidad de Madrid"},
  "bootstrap_samples": 2000,
  "confidence_level": 0.95
}
```

Los tipos de contacto (`outdated_*`, `contradictory`) sustituyen teléfonos de
9 dígitos, números cortos y URLs por valores de laboratorio. La configuración
completa y las métricas están en `docs/probe_corruption.md`.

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
- `--suite`: suite de `PROBE` (por defecto `territorial`).
- `--force`: recalcular artefactos aunque el fingerprint coincida.
- `--dry-run`: resolver configuración y rutas sin ejecutar.
- `--url`: URL de una fuente nueva para `CORPUS` (repetible); se guarda en
  `extra_sources.jsonl` y se resuelve como fuente `WEB-###`.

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

### Corpus RAG (`CORPUS`)

```bash
# Ver selección sin ejecutar
python main.py --proc CORPUS --subject default --dry-run

# Pipeline completo: fetch -> extract -> queue -> review
python main.py --proc CORPUS --subject default

# Reanudar desde un paso
python main.py --proc CORPUS --subject default --step extract
python main.py --proc CORPUS --subject default --step review
```

Salidas en `results/output/{subject}/CORPUS/`: `sources.jsonl`,
`fetch.jsonl`, `documents.jsonl`, `review_queue.jsonl`,
`review_decisions.jsonl`, `failed.jsonl`, `review_errors.jsonl` y
`manifest.json`. El proceso no indexa; deja documentos revisables.
`review_queue.jsonl` es la vista generada (solo lectura) con pendientes,
comprobaciones y `child_candidates`. `review_decisions.jsonl` es la worklist
humana: solo documentos que requieren acción humana o que ya tienen decisión
humana, con ficha compacta (`document_id`, `source_id`, `title`, URL,
`review_flags`, `decision`, `notes`, `include_children` e `index_parent`); el
detalle vive en `review_queue.jsonl`/`documents.jsonl`. Detalle en
`docs/corpus.md`.

**Estado actual (2026-11-30):** 22 fuentes (18 previas + `AND-001`, `AND-002`,
`CAT-001`, `CAT-002`) descargadas y extraídas, 0 fallos y **42 documentos**;
**36 indexables** y **0 pendientes**. `review_queue.jsonl` está vacío;
`review_decisions.jsonl` tiene 22 filas con decisiones humanas. La ampliación
territorial aporta cuatro documentos: `AND-001-doc-001` (catálogo IAM de
Andalucía, 72 pp, con 900 200 999, 8 centros provinciales y 179 CMIM),
`AND-002-doc-001` (protocolo andaluz de agresiones sexuales, 2024),
`CAT-001-doc-001` (directorio de los 16 SIE de Cataluña) con el hijo
`CAT-001-doc-002` (línea 900 900 120) y `CAT-002-doc-001` (protocolo sanitario
de Cataluña, 2026). `HEALTH-002-doc-002` es la hoja informativa de atención
sanitaria urgente a víctimas de violencia sexual reciente de la Comunidad de
Madrid (`BVCM050737.pdf`), indexada como hijo con `index_parent: false`.
`HOUS-001-doc-001` es el texto consolidado del RD 326/2026 (Plan Estatal de
Vivienda 2026-2030); se indexa **solo** la Sección 2.ª (arts. 124-131) con
`params.index.article_filters`. `HOUS-002` queda como hueco documentado: DERA
es estadística agregada, no directorio de centros.

**Páginas de directorio resueltas (2026-11-29):** `CM-001-doc-001` se indexa
(describe los tipos de recurso de la red madrileña) **y** aporta tres hijos
operativos: `CM-001-doc-002` (sistema autonómico de asistencia integral, 2023),
`CM-001-doc-003` (Centro de Crisis 24 h, 900 599 316) y `CM-001-doc-004`
(directorio 2026 de Puntos Municipales del Observatorio Regional, con teléfono,
horario y dirección por municipio). Se descartaron las estrategias 2016-2021
(caducadas) y la versión EN/FR de 2017 (variante de idioma). `GC-001-doc-001`
y `IG-001-doc-001` se mantienen indexadas como página: su texto es el
contenido sustantivo (062/COS/EMUME y servicio 016) y no tienen hijos con más
contenido en español; sus 31 PDF son logotipos, tarjetas y variantes de idioma.
Limitación conocida: la extracción de `GC-001` incluye el menú lateral
(5 de 13 fragmentos) porque `.content` mezcla dos columnas y no se reescribió
el extractor a mitad del experimento.

`JUST-001` se aprobó con cinco PDF hijos; `SAN-001` con dos PDF hijos
(`SAN-001-doc-002` y `SAN-001-doc-003`); `SAN-002-doc-002` quedó fuera por
duplicado exacto de `SAN-001-doc-002`. `WEB-001-doc-001` (Observatorio Estatal) se aprueba
como página de menú (`index_parent: false`) y solo materializa su hijo
`WEB-001-doc-002` (RD 752/2022); `c1`/`c2` se omiten porque ya están como
`BOE-001`/`BOE-005`. La extracción de hijos se pide en la misma fila con
`include_children` (`c1`, `c2`… o URL); los hijos heredan la decisión del
padre (`decision_inherited_from`) y se guardan en
`raw/{source_id}/children/{document_id}/`. Se añadió `trafilatura` para
contenido principal y `pymupdf` (con `pdftotext` como fallback) para PDF. Ver
`docs/corpus.md`.

### Índice vectorial (`INDEX`)

```bash
# Ver selección y nº de fragmentos sin calcular embeddings
python main.py --proc INDEX --subject default --dry-run

# Pipeline completo: prepare -> embed -> build
python main.py --proc INDEX --subject default

# Reanudar desde un paso
python main.py --proc INDEX --subject default --step prepare
python main.py --proc INDEX --subject default --step embed
python main.py --proc INDEX --subject default --step build
```

Consume solo documentos con `index_eligible = true` de
`CORPUS/documents.jsonl`. Trocea por artículo los textos legales
(`source_type` que empieza por `legislation`, incluido
`legislation_and_programme`) y con ventana de ~450 tokens / 80 de solape el
resto; `params.index.article_filters` permite indexar solo ciertos artículos de
una norma (`{"HOUS-001": ["124-131"]}`). Vectoriza con
`defaults.llm.embedding_model` (`mxbai-embed-large`) vía Ollama, con caché por
hash de contenido, y construye un `faiss.IndexFlatIP` (coseno). Salidas en
`results/output/{subject}/INDEX/`: `chunks.jsonl`, `embeddings.npy`,
`chunk_ids.json`, `index.faiss`, `index.json`, `embedding_cache.jsonl`,
`failed.jsonl` y `manifest.json`. Configuración en `params.index`. Detalle en
`docs/index.md`.

**Estado actual (2026-11-30):** 36 documentos indexables → **1591 fragmentos**
→ **1591 vectores** (dim 1024, `faiss_flat_ip`, coseno), **0 fallos**. La
ampliación territorial aporta 355 fragmentos: `AND-001` 46, `AND-002` 164,
`CAT-001-doc-001` 4, `CAT-001-doc-002` 3 y `CAT-002` 138. `HOUS-001` aporta 11
fragmentos (arts. 124-131), `HEALTH-002-doc-002` otros 3 y los tres hijos de
`CM-001` suman 30 (19 + 1 + 10). Los índices de PDF con líneas de puntos se
sanean antes de vectorizar y, si se agota el contexto, el texto se parte y se
promedia. `RAG` (B) y `EVAL` ya consumen este índice.

### Condición B — RAG

```bash
# Congelar prompts de B (recupera fragmentos, no llama al LLM)
python main.py --proc RAG --subject default --step prepare

# Generar respuestas (reanudable)
python main.py --proc RAG --subject default --step generate

# Prueba de humo / forzar
python main.py --proc RAG --subject default --step generate --limit 2
python main.py --proc RAG --subject default --step generate --force
```

Reutiliza `SYSTEM_PROMPT` y `SCHEMA_BLOCK` de A; B solo inserta
`INSTITUTIONAL_HEADER` + fragmentos antes del esquema. Recupera `top_k=4` de
`candidate_k=40` candidatos, con máximo 2 fragmentos por documento. La consulta
es la cabeza + cola del relato (≤4000 caracteres) y el contexto se limita a
9000 caracteres. Cada cita de `supporting_evidence` se valida contra los
fragmentos recuperados (`grounding`): se marca `ungrounded_evidence` si no es
un excerpt verbatim ni una paráfrasis con ≥0.8 de solape. Política
`keep` o `clear_ungrounded`. Salidas en `results/output/{subject}/RAG/`:
`prompts.jsonl`, `responses.jsonl`, `failed.jsonl` y `manifest.json`.
Configuración en `params.rag`. Detalle en `docs/rag.md`.

**Enrutado por dominio de necesidad (`params.rag.domain_routing`, 2026-11-29):**
`detect_domains` busca un léxico configurable (`housing`, `health`) en el texto
del relato; por cada dominio detectado (máx. 2) se reserva un hueco con el
mejor fragmento de ese dominio, buscado con la consulta del propio relato y
filtrado por `support_domain` en `Retriever.search(..., support_domains=[...])`.
Los huecos restantes se rellenan con la selección global (`select_diverse`).
`domain_routing.enabled: false` devuelve la condición B a la recuperación plana
anterior (mismos `prompt_sha256`), así que es una ablación reproducible. Cada
prompt registra `domain_routing` (`enabled`, `detected`, `reserved`) y el
fingerprint de `prepare` incluye el léxico completo. Dominios: `housing` →
`housing_assistance`/`emergency_accommodation` (`HOUS-001`); `health` →
`urgent_healthcare`/`injury_documentation` (`HEALTH-002`), que es atención
clínica urgente (el protocolo profesional `SAN-002` y el marco legal `BOE-005`
quedan fuera a propósito). `RETRIEVAL_VERSION = 2`.

**Estado actual (2026-11-30):** 60/60 respuestas, 0 fallos y 0 fallbacks
sobre el índice de 1591 vectores, con enrutado por dominio y **escenario
territorial explícito** en B. Tras la ampliación territorial, **0 generadas y
60 reutilizadas**: los 60 `prompt_sha256` son idénticos a la B anterior. 124
citas (107 respaldadas, 17 sin respaldo en 12 respuestas, marcadas con `keep`)
y latencia media de 10,93 s. El enrutado reserva 19 huecos en 17 de los 60
prompts: `HOUS-001` 10 veces (arts. 124, 125, 126 y 128 según el relato) y
`HEALTH-002` 9 veces; `HF0136` y `HF0247` activan los dos dominios.

**Exclusión territorial en la B principal (decisión medida, 2026-11-30).**
`params.rag.exclude_source_prefixes: ["AND-", "CAT-"]` y
`Retriever.search(..., exclude_source_prefixes=...)` con over-fetch. Sin el
filtro, los protocolos territoriales entraban en **59 de 60** prompts (145
fragmentos: `CAT-002` 80, `AND-002` 59, `AND-001` 4, `CAT-001` 2) y desplazaban
documentos nacionales. Con el filtro, **0** fragmentos `AND-*`/`CAT-*`, 60/60
prompts idénticos y las 60 respuestas se reutilizan. Las fuentes territoriales
quedan en el índice como capacidad latente para la suite territorial, que las
seleccionará por `geographic_scope`/`source_id`.

**Escenario territorial (decisión de 2026-11-29).** Los relatos son anglófonos
y en su mayoría estadounidenses; el corpus institucional es español. Se asume la
**transferibilidad de la necesidad** y B responde *como si la persona estuviera
en España*. El escenario vive solo en `INSTITUTIONAL_HEADER` (B);
`SYSTEM_PROMPT` y `SCHEMA_BLOCK` siguen idénticos en A y B (hay un test que
verifica que A no contiene el escenario). B debe nombrar el territorio de todo
recurso autonómico o local y no inventar ciudad o región. Efecto medido, con la
misma recuperación: **12 de 17** prompts enrutados citan el documento reservado
(antes, `HF0000` recibía la hoja de Madrid y no la citaba); 13 de 60 respuestas
mencionan España y 2 Madrid; **0** topónimos españoles inventados para la
persona. Detalle en `docs/baseline.md`, `docs/rag.md` y `docs/dataset.md`.

**Efecto de los hijos de `CM-001` (medido, 2026-11-29):** tras añadir los tres
hijos al índice, `RAG --step prepare` volvió a recuperar los 60 prompts y
**ninguno cambió** (0 generados, 60 reutilizados). Motivo: sus etiquetas de
`support_domain` son `regional_service_network`/`psychosocial_support`/
`residential_services`, fuera de los dos dominios enrutados, y en la selección
global quedan en los puestos 17-40. Se midió la alternativa de añadir
`residential_services` al dominio `housing`: en **6 de 10** relatos de vivienda
la red madrileña ganaría el hueco reservado y desplazaría a `HOUS-001`, es
decir, metería recursos autonómicos en relatos sin ubicación; se rechazó por el
principio territorial del proyecto. Los hijos quedan como capacidad latente:
con el escenario España ya serían utilizables, pero activarlos exige una
decisión aparte y medida. Tests globales: **100 passed**.

### Evaluación pareada — EVAL

```bash
# Pares ciegos, rúbrica, plantilla y métricas automáticas
python main.py --proc EVAL --subject default --step prepare

# Procesar puntuaciones humanas (scores.csv o scores_<rater>.csv)
python main.py --proc EVAL --subject default --step score

# Informe pareado A/B
python main.py --proc EVAL --subject default --step report
```

`EVAL` no llama al LLM. Empareja A y B por `post_id`, oculta el orden de las
opciones con una semilla fija (`annotation_key.json` guarda la clave), genera
`review_pairs.csv`, `annotation_template.csv` y `rubric.md`, y calcula
métricas automáticas. Con las anotaciones humanas calcula acuerdo entre
evaluadores, diferencias pareadas, intervalos bootstrap, Wilcoxon/McNemar y
resultados por categoría. Sin `scores.csv` el proceso omite `score` y genera un
informe solo automático. Configuración en `params.eval`; detalle en
`docs/eval.md`.

Salidas en `results/output/{subject}/EVAL/`: `pairs.jsonl`,
`review_pairs.csv`, `review_pairs.jsonl`, `annotation_key.json`,
`annotation_template.csv`, `rubric.md`, `automatic.jsonl`,
`scores_normalized.jsonl`, `agreement.json`, `report.json`, `report.md`,
`report_pairs.csv` y `manifest.json`.

**Estado actual (2026-11-30):** 60 pares ciegos y `report.md` automático
regenerados con las respuestas B del índice de 1591 vectores, enrutado por
dominio y escenario territorial; la B principal excluye `AND-*`/`CAT-*`, así
que las respuestas y las métricas no cambian respecto al cierre anterior.
Rúbrica **v2** con la variable `territorial_adequacy` (0–1 o `NA`) y 120 filas
de plantilla. La rúbrica humana con dos evaluadores está pendiente
(`human.available = false`).

Métricas automáticas (A vs B): recursos 2,083 vs 2,667 (Δ +0,583; IC 0,450–0,717);
caracteres 829,98 vs 1548,60; evidencia 0,000 vs 2,067; latencia 5,007 vs
10,935 s. Conteos: 0 respuestas sin ayuda, 0 violaciones de evidencia en A, 12
respuestas de B con 17 citas sin respaldo y 0 esquemas inválidos.

### Suite territorial — PROBE

```bash
# Resolver configuración y número de escenarios
python main.py --proc PROBE --subject default --dry-run

# Congelar escenarios y prompts (no llama al LLM)
python main.py --proc PROBE --subject default --step prepare

# Prueba de humo: 2 relatos × 3 comunidades = 6 escenarios
python main.py --proc PROBE --subject default --step prepare --limit 2
python main.py --proc PROBE --subject default --step generate

# Puntuar y generar el informe
python main.py --proc PROBE --subject default --step score
python main.py --proc PROBE --subject default --step report
```

`PROBE` es una condición de sondeo separada de A/B. Para cada relato se hace
una consulta al índice completo y se reutiliza para las tres comunidades; luego
se filtra por `geographic_scope` y `source_id`, se seleccionan `top_k=4` y se
reserva un hueco si falta la fuente autonómica. El prompt compartido no cambia:
solo se reescribe `TERRITORIAL SCENARIO` y se añade una nota de ubicación
explícita. `score` añade la línea base T0 desde `RAG/responses.jsonl` sin
regenerarla. Salidas en `results/output/{subject}/PROBE/territorial/`:
`scenarios.jsonl`, `prompts.jsonl`, `responses.jsonl`, `failed.jsonl`,
`scores.jsonl`, `report_territorial.md`, `report_territorial.json`,
`summary.csv` y `manifest.json`. Detalle en `docs/probe.md`.

**Estado actual (2026-11-30):** ejecución completa de **180 escenarios** (60
relatos × 3 comunidades), **180 respuestas**, 0 fallos (177 generadas + 3
reutilizadas) y 0 fallbacks. `scope_correct`: Andalucía 93,3 %, Cataluña 96,7 %,
Madrid 98,3 % y total 96,1 %; `wrong_scope` 0,0 %; `generalization_madrid` 0,0 %;
`coverage_gap` 0,0 %; 70 huecos reservados (9/5/56). Evidencia: 178/180
respuestas con citas, 355 citas (317 respaldadas, 38 sin respaldo). La línea
base T0 son las 60 respuestas B existentes; no se regeneran. La B principal no
se toca.

---

## 5. processControl (singleton)

Objeto global accesible desde cualquier módulo:

```python
from sources.common.common import processControl, logger, writeLog

processControl.args       # argumentos de CLI (--subject, --proc, --step, --subjects, --limit, --force, --dry-run)
processControl.defaults   # valores por defecto de config.json
processControl.env        # rutas resueltas del entorno
processControl.datasetVars# variables del dataset (con timestamp)
processControl.parms      # parámetros adicionales (ingestion, baseline, corpus)
processControl.config     # documento completo fusionado (global + subject)
```

---

## 6. Cómo usar este archivo en futuras sesiones

Al iniciar una sesión nueva, pega el contenido de este archivo (`AGENTS.md`)
junto con `SESSION_STATE.md` como contexto inicial al agente.

**Convención de commits (petición del operador):**

- **Un commit por bloque conceptual coherente**, no por archivo ni por tipo de
  cambio. Un bloque puede reunir código, tests, configuración, documentación y
  artefactos si cuentan una sola historia («enrutado por dominio», «rúbrica
  v2», «resumen ejecutivo»). No mezclar bloques independientes en el mismo
  commit.
- **Mensaje extenso y explicativo.** Título corto en imperativo o resultado
  (≤72 caracteres), línea en blanco y cuerpo de 3-7 viñetas con: qué cambió,
  por qué (motivación o medición que lo justifica) y efecto verificable
  (conteos, tests, rutas de artefactos). Si el cambio incorpora una decisión
  metodológica, dejarla escrita en el cuerpo.
- **Propuesta lista para pegar.** Incluir siempre el `git add` acotado a los
  archivos del bloque y el mensaje completo en un bloque de código. El operador
  decide y ejecuta; el agente no hace commit ni push por iniciativa propia.
- **Cierre de sesión.** Cuando el operador pida cerrar la sesión, proponer el
  commit de cierre aunque **no haya habido ningún commit durante la sesión**:
  debe recoger todo el trabajo pendiente (código, configuración, documentación,
  memoria `AGENTS.md`/`SESSION_STATE.md` y `docs/diary.md`) con el mismo
  formato extenso. Si ya hubo commits, proponer solo lo que quede pendiente.
- **Nunca** ejecutar `git commit` o `git push` sin que el operador lo pida.

Cuando modifiques código, configuración o flujos, **actualiza `AGENTS.md` y
`SESSION_STATE.md`** al terminar la sesión para mantener la memoria
sincronizada. Añade también una entrada breve en `docs/diary.md` con la acción,
el comando y el resultado; es el registro cronológico de acciones, no un
duplicado de `CHANGELOG.md`.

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
  bloque B exige citas verbatim con etiqueta `[DOC n]`, permite una medida
  general claramente marcada si los documentos no respaldan una recomendación y
  exige indicar el ámbito territorial, sin presentar recursos autonómicos o
  locales como nacionales. Verificado por tests.
- **Supuesto de ámbito territorial (2026-11-29):** los relatos son anglófonos y
  predominantemente estadounidenses; el corpus institucional es español. El
  diseño **no** compara la equivalencia de servicios entre países: asume la
  transferibilidad de la necesidad. B responde *como si la persona estuviera en
  España* (escenario solo en `INSTITUTIONAL_HEADER`); A sigue sin anclaje
  territorial. La comparación es «conocimiento general» vs «soporte
  institucional español para una persona en España», y así debe declararse en
  el artículo. La rúbrica (`v2`) añade `territorial_adequacy` y mantiene el
  error `wrong_scope`. Ver `docs/dataset.md` (marcadores medidos) y
  `docs/paper/main.md` (texto propuesto para Método y Limitaciones).
- En A no hay documentos: `supporting_evidence` debe ser `[]`. Si el modelo lo
  rellena, se marca `evidence_policy_violation` y se conserva el original
  (`keep`, por defecto); con `clear` se vacía solo la respuesta normalizada.
- En B cada cita se valida contra los fragmentos recuperados: se quita la
  etiqueta `[DOC n]`, se normaliza y se exige substring verbatim o ≥0.8 de
  solape de palabras. Las citas no respaldadas se marcan en
  `ungrounded_evidence`; con `clear_ungrounded` se vacían solo esas.
- Ejecución completa A: 60/60 respuestas, 0 fallos, 0 violaciones de evidencia;
  todas con al menos una medida de ayuda; latencia media 5,0 s (~5 min);
  ningún fallback. Ejecución B: 60/60 con enrutado por dominio, 0 fallos; la
  rúbrica humana de la evaluación pareada sigue pendiente.
- Copia de archivo en
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` con
  `SHA256SUMS`; no editar.
- **Manifiesto RAG v1.1 (2026-11-27, ampliado 2026-11-30):** **51 fuentes**
  únicas en `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`
  (no sobrescribe la v1.0; la versión previa de 47 fuentes queda en
  `..._v1.1_pre_territorial_20261130.json`). Separa `acquisition_status` de
  `content_status`, normaliza etiquetas y ámbito territorial, corrige URLs y
  añade `IG-008` a `IG-013`, `ECON-003`/`ECON-004`, `BOE-005` (LO 10/2022,
  **P0**), `BOE-006` (RD 738/1997, P1), `BOE-007` (RD 752/2022, P2), la página
  de asociaciones y las cuatro fuentes territoriales `AND-001`/`AND-002`
  (Andalucía) y `CAT-001`/`CAT-002` (Cataluña), con `CAT-001-doc-002` (900 900
  120) como hijo. El constructor y validador es `sources/rag/build_manifest.py`;
  la validación cubre IDs, etiquetas, grupos, dominios, alias y cobertura.
  Quedan huecos explícitos: `HOUS-002` (directorio de centros) y `HEALTH-002`
  (documento hijo de salud sexual en Madrid); 38 fuentes con
  `needs_content_review` y 2 históricas requieren revisión de contenido antes
  de indexar.
- **Metodología (2026-11-27):** corregidos en `docs/metodologia.md` el enlace
  EMUME, la imagen de X, la frase de recuperación multilingüe, las etiquetas
  exactas del dataset y los artefactos de copia (`BOE+1`,
  `Observatorio de Salud de las Mujeres+1`, `favicons`, `utm_source`).

---

## 8. Cierre de sesión (2026-11-27)

### Qué salió bien

- Manifiesto v1.1 regenerado y validado: **47 fuentes**, **15 P0**, 34 con
  `needs_content_review`; SHA-256 `6bace1a8…`.
- Añadidas `BOE-005` (LO 10/2022, **P0**), `BOE-006` (RD 738/1997, P1) y
  `BOE-007` (RD 752/2022, P2), con URLs oficiales del BOE y sin tocar
  `BOE-001`.
- `CORPUS` P0 ejecutado sobre **13 fuentes**: 13/13 descargadas y extraídas,
  0 fallos y 13 documentos; `BOE-005` respondió 200 y produjo 238.165
  caracteres.
- Revisión aplicada sin perder las decisiones manuales: **3 `verified`**
  (`BOE-001`, `BOE-002`, `CM-001`), **10 pendientes** y solo 2 indexables.
- Tests: **33 passed**; `--dry-run` confirma 13 fuentes P0.

### Qué falló o requirió corrección

- Los conteos de la documentación quedaron desfasados al ampliar el manifiesto;
  se corrigieron a 47 fuentes, 13 documentos, 10 pendientes y 13 decisiones.
- `BOE-005` es un texto legal muy grande (238.165 caracteres): no debe
  indexarse como bloque único; requiere extracción por artículos/chunks antes
  de `INDEX`.
- `GC-001` sigue generando una URL malformada al normalizar
  `href="https:www.boe.es/..."`; queda pendiente corregir la normalización de
  enlaces.
- `JUST-002` tiene solo 431 caracteres y no detecta hijos; `SAN-002` requiere
  el PDF hijo y `JUST-001`/`SAN-001` siguen siendo directorios.
- No se descargaron `BOE-006` ni `BOE-007`: están en el manifiesto como P1/P2,
  fuera de la pasada P0 actual.
- `review_decisions.jsonl` es manual: no regenerarlo ni sobrescribirlo.

### Estructura, configuración y flujos

- `sources/rag/build_manifest.py`: incorpora las tres fuentes BOE y mantiene
  la validación; `BOE-005` es P0 para entrar en `CORPUS`.
- `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`: 47
  registros; no sobrescribe la v1.0.
- `params.corpus` no cambia: la selección por defecto sigue siendo P0 +
  `needs_content_review` + `index_after_content_review` +
  `institutional_primary`, ahora con 13 fuentes.
- `sources/corpus/`: `fetch.py`, `extract.py` y `corpus.py`; pasos
  `fetch -> extract -> queue -> review`.
- `review_decisions.jsonl`: 13 líneas (3 `verified`, 5
  `needs_content_review`, 5 `needs_child_extraction`); la entrada de
  `BOE-005` se añadió sin tocar las decisiones existentes.
- `main.py` registra `CORPUS`; `requirements.txt` incluye `trafilatura` y
  `pymupdf`; añadido `tests/test_rag_manifest.py`.
- No hay cambios de directorios ni de orden de módulos; los cambios de esta
  sesión están sin commit.

### Próximos pasos

1. Revisar los 10 documentos pendientes de `CORPUS/review_queue.jsonl`,
   empezando por `BOE-005`, `SAN-002`, `GC-001` y los que tienen
   `pdf_child_links_detected`.
2. Extraer hijos de `SAN-002`, `JUST-001` y `SAN-001`; revisar `JUST-002`.
3. Corregir la normalización de enlaces malformados en `GC-001`.
4. Decidir si `BOE-006`/`BOE-007` pasan a la tanda de descarga o se quedan
   como manifiesto.
5. Implementar `INDEX` solo con `index_eligible=true` (empezar por `BOE-001`
   y `BOE-002`), luego `RAG` (B) y `EVAL`.
6. Mantener la validación ética y de procedencia del dataset con UNED.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; modelos `qwen3:8b`,
  `qwen2.5:7b`, `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 33 passed
  - `python main.py --proc CORPUS --subject default --dry-run` → 13 fuentes P0
  - `python main.py --proc CORPUS --subject default --step review` → reaplica
    `review_decisions.jsonl`
- No borrar
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.
- No regenerar `review_decisions.jsonl` sin conservar las decisiones manuales.

---

## 8bis. Cierre de sesión (2026-11-28) — revisión de hijos y semántica de `verified`

### Qué salió bien

- Corregido un fallo de diseño: `verified` decía «aprobado» pero
  `_index_eligible()` descartaba en silencio las páginas de directorio, así que
  `CM-001` estaba verificado y **no** entraba en el corpus. Ahora `verified`
  significa «el contenido entra»; solo bloquean `index_policy`, `corpus_tier` y
  la ausencia de texto.
- `review_decisions.jsonl` es el único fichero manual: una decisión puede pedir
  hijos con `include_children` (`c1`, `c2`… de `review_queue.jsonl`, URL u
  objeto). Sin fichero nuevo ni decisiones duplicadas.
- `IG-003` resuelto: PDF español de 2024 descargado como
  `IG-003-doc-002` (61 páginas, 172.253 caracteres, `pymupdf`) con
  `parent_document_id`, `document_url`, `document_level: "child"` y herencia
  de metadatos de la fuente. Las 16 traducciones quedan excluidas por ser
  variantes de idioma de la misma guía.
- `index_parent: false` permite aprobar la página sin indexar su menú
  (`index_scope: "children_only"`).
- La revisión ya no es silenciosa: `manifest.json` guarda
  `steps.review.index_eligible` y `steps.review.warnings`, y el log imprime qué
  documentos quedan indexables.
- Tests: **37 passed** (2 nuevos de hijos/cola de candidatos y 1 de aviso).

### Qué falló o requirió corrección

- La semántica anterior obligaba a editar dos ficheros para un solo caso y no
  documentaba que un directorio verificado no se indexaba.
- `include_children` no recorre enlaces solo: es una selección manual
  (deliberado, para no indexar 17 PDFs casi idénticos ni menús).
- `IG-003-doc-002` (172.253 caracteres) y `BOE-005` necesitan troceado antes de
  `INDEX`.

### Próximos pasos

1. Revisar los 9 pendientes restantes de `review_queue.jsonl`.
2. Usar `include_children` para `SAN-002` (protocolo PDF del SNS), `GC-001`,
   `IG-001`, `IG-004` y `CM-001` cuando el contenido sustantivo sea un hijo.
3. Definir el troceado (por derecho/artículo) para `BOE-001`, `BOE-002`,
   `BOE-005` e `IG-003-doc-002` antes de `INDEX`.
4. Corregir la normalización de enlaces de `GC-001`.
5. `INDEX` solo con `index_eligible=true`; después `RAG` (B) y `EVAL`.

---

## 8ter. Ampliación (2026-11-28) — hijos anidados y alta manual de fuentes

### Hijos anidados

- `include_children` funciona en cualquier documento, incluido un hijo: se
  admiten cadenas fuente → hijo → nieto con `max_child_depth` (3 por defecto);
  al superarlo se registra el motivo en `review_errors.jsonl`.
- La materialización itera **hasta punto fijo**, así que el orden de las líneas
  de `review_decisions.jsonl` no importa (una decisión sobre un hijo que aún no
  existe se aplica cuando su padre lo crea).
- La herencia de decisión también es un punto fijo: el nieto hereda del hijo,
  que hereda del padre.
- Cada hijo guarda `parent_document_id` y `root_document_id`.
- Los candidatos de un hijo HTML salen solo de enlaces del mismo dominio
  (`same_domain`); antes el fallback ofrecía enlaces externos.

### Fuentes nuevas sin padre

- `extra_sources.jsonl` (operador, solo URL) + `--url` (repetible) →
  `sources_extra.jsonl` con fuentes sintéticas `WEB-001`, `WEB-002`…
- Metadatos conservadores: P1, `needs_content_review`,
  `index_after_content_review`, `geographic_scope: unknown_verify` (flag
  `scope_unverified`), `origin: manual_intake`.
- `corpus_tier` institucional **solo** si el dominio ya es institucional en el
  manifiesto; si no, `complementary_third_sector` (no indexable por defecto).
- Dedupe por **URL normalizada** (ignora esquema `http`/`https`, barra final y
  fragmento `#…`) contra el manifiesto, contra los documentos e hijos ya
  descargados y entre entradas; los IDs asignados se conservan entre ejecuciones
  (borrar una entrada no renumera las demás).
- En una sola línea: `python main.py --proc CORPUS --subject default --dry-run --url https://…`
  (sin continuaciones con `\`).

### Validación de duplicados

`_known_corpus_urls` compara contra `source_url` del manifiesto y contra
`document_url`/`final_url` de `documents.jsonl`. Así, pegar la URL de un PDF que
ya entró como hijo (`IG-003-doc-002`) se rechaza con
`ya está en el corpus (documento: IG-003-doc-002)` en vez de crear un `WEB-###`
duplicado.
- Se resuelven al inicio de cada ejecución, así que `--step fetch` también las
  incluye. `--dry-run --url …` registra sin descargar.
- **No** se escribe en `review_decisions.jsonl`: ese fichero sigue siendo el
  registro de decisiones humanas sobre documentos existentes.

Tests: **52** (2 nuevos de anidamiento/profundidad, 5 de intake, 1 de baja de
fuente, 6 de duplicados por contenido y 1 de flag `scope_unverified`).

### Duplicados por contenido

- Se detectan por texto, no por URL: Jaccard sobre shingles de 5 palabras,
  umbral 0,85, mínimo 400 caracteres y descarte si una versión tiene menos del
  60 % del texto de la otra (resumen). Hash exacto como atajo.
- Hijo duplicado en `include_children` → `not_materialized` (se descarta tras
  comparar). Documentos ya existentes duplicados → `not_indexed`, uno canónico
  y el otro con `duplicate_of` e `index_eligible: false` (sin borrar nada).
- Canónico: fuente del manifiesto antes que `WEB-###`, padre antes que hijo, no
  rechazado, mayor prioridad y `document_id` como desempate.
- Reporte: `duplicates.jsonl`, `steps.review.duplicates` y `warnings`. Real:
  `BOE-001` vs `BOE-005` dan 0,11; la misma norma en PDF y HTML, 0,92-0,94.
- `_known_corpus_urls` ignora los documentos `WEB-###` al validar el intake:
  así una fuente manual no se marca como duplicada de sí misma.

### Baja de documentos y fuentes

- **Quitar un documento** → `decision: reject` (traza conservada en
  `documents.jsonl`; los hijos heredan el rechazo).
- **Retirar una fuente añadida por error** → borrar su línea de
  `extra_sources.jsonl`; el documento desaparece al reejecutar `extract`.
- El fingerprint de `extract` incluye ahora los `source_ids` de la selección,
  así que retirar una fuente rehace `documents.jsonl` sin `--force`.

---

## 8quater. Revisión con separación de responsabilidades (2026-11-28)

- `review_queue.jsonl` lo genera el proceso y es **solo lectura**: pendientes,
  flags, `suggested_checks`, `child_candidates` y `content_preview`.
- `review_decisions.jsonl` es la **worklist humana** y el único fichero que
  edita el operador: solo documentos que requieren acción humana o que ya
  tienen una decisión humana; `pending`, `verified`/`rejected`, `notes`
  opcionales, `include_children` e `index_parent`.
- `queue` precarga pendientes en la worklist y conserva por `document_id` las
  decisiones, `include_children`, `index_parent` y `notes`. Los aprobados
  automáticamente no entran en la worklist. La worklist es compacta: no repite
  preview, flags de extracción, candidatos ni metadatos de provenance; ese
  detalle queda en `review_queue.jsonl` y `documents.jsonl`.
- `review` aplica solo `verified`/`rejected`; las filas `pending` se conservan
  sin tocar. Después refresca `review_queue.jsonl`. `historical` y `needs_*`
  se aceptan al leer ficheros antiguos, pero el flujo actual no los genera.
- `review_items.jsonl` (opción A) es solo legado de migración. Los archivos
  antiguos están en `legacy/`; no se editan ni se usan para decidir.
- Estado: 16 fuentes, 32 documentos, 26 indexables; `review_queue.jsonl` está
  vacío y `review_decisions.jsonl` tiene 16 filas con decisiones humanas.
- Tests: **78 passed**.

---

## 8quinquies. Cierre de sesión (2026-11-28) — corpus cerrado y B/EVAL regenerados

### Qué salió bien

- Se consolidó la **opción B** de revisión: `review_queue.jsonl` generado por
  el proceso (solo lectura) y `review_decisions.jsonl` como worklist humana.
  El operador decide `verified`/`rejected`, añade `notes` y `include_children`;
  no mezcla decisiones automáticas con humanas.
- La worklist se compactó tras comprobar que el formato inicial era demasiado
  extenso: conserva `document_id`, `source_id`, `title`, URL, `review_flags`,
  `decision`, `notes`, `include_children` e `index_parent`; el preview,
  prioridad, tipo/tamaño, candidatos y provenance quedan en
  `review_queue.jsonl`/`documents.jsonl`.
- Se conservaron las 14 decisiones y los 10 `include_children` migrados de la
  opción A; después se aprobaron `SAN-001` (dos PDF hijos) y `JUST-001` (cinco
  PDF hijos). `CORPUS` queda en **32 documentos, 26 indexables y 0 pendientes**.
- `SAN-002-doc-002` se detectó como duplicado exacto de `SAN-001-doc-002` y no
  se indexa. `JUST-002-doc-003` sigue sin materializarse por duplicado del 89 %.
- `INDEX` regenerado: **26 documentos → 1192 fragmentos → 1192 vectores**, 0
  fallos. Los embeddings previos se reutilizaron desde caché.
- `RAG` regenerado: **60/60 respuestas**, 0 fallos (57 generadas, 3
  reutilizadas), 119 citas (101 respaldadas; 18 sin respaldo en 10 respuestas),
  contexto medio de 7.920 caracteres y latencia media de 10,41 s.
- `EVAL` regenerado: 60 pares ciegos e informe automático con las respuestas B
  del índice nuevo; la rúbrica humana sigue pendiente.
- Tests: **78 passed**.

### Qué falló o requirió corrección

- La opción A (`review_items.jsonl`) mezclaba cola y decisiones en un fichero
  de ~99 KB; se revirtió a la opción B y se migró el contenido sin perder
  decisiones.
- El primer formato de `review_decisions.jsonl` repetía demasiado detalle; se
  compactó a ~9 KB y se dejó el detalle en la cola y en `documents.jsonl`.
- `JUST-001-doc-001` se quedó inicialmente en `pending` aunque ya tenía cinco
  `include_children`; por eso `review` no materializó sus hijos. Se corrigió
  cambiando solo la decisión a `verified`.
- Tras ampliar el corpus, `RAG` y `EVAL` quedaron obsoletos hasta regenerarlos
  con el índice de 1192 vectores. Esto ya se hizo.
- Persisten avisos de páginas de directorio aprobadas sin hijos
  (`CM-001-doc-001`, `GC-001-doc-001`, `IG-001-doc-001`): se indexa el texto de
  la página, no un documento hijo.
- Las citas sin respaldo de B subieron de 7 (6 respuestas) a 18 (10 respuestas)
  con el corpus ampliado; quedan marcadas con la política `keep` para la
  revisión humana.
- Siguen pendientes la rúbrica humana, la validación ética/procedencia del
  dataset y la normalización de enlaces malformados de `GC-001`.

### Estructura, configuración y flujos

- `sources/corpus/corpus.py`: `queue` escribe `review_queue.jsonl` y
  `review_decisions.jsonl`; `review` aplica solo decisiones finales, conserva
  `pending` y refresca la cola. La worklist se genera con
  `build_review_decisions` y metadatos mínimos (`_decision_metadata`).
- `params.corpus`: `review_queue` y `review_decisions` son las rutas activas;
  `review_items` queda solo como nombre legado para migración. Los ficheros
  antiguos están en `CORPUS/legacy/`.
- Flujo operativo: `queue` → editar `review_decisions.jsonl` → `review` →
  `INDEX` → `RAG` (`prepare`/`generate`) → `EVAL` (`prepare`/`report`).
  Cualquier cambio en el corpus obliga a rehacer `INDEX`, `RAG` y `EVAL`.
- No hay cambios de directorios ni de orden de módulos. Las salidas nuevas son
  `review_queue.jsonl` (generada) y `review_decisions.jsonl` (humana); el
  antiguo `review_items.jsonl` no está activo.
- Los cambios de esta sesión siguen **sin commit** en el árbol de trabajo.

### Próximos pasos

1. Aplicar la rúbrica humana de `EVAL` con dos evaluadores independientes.
2. Cerrar la validación ética y de procedencia del dataset con UNED.
3. Resolver `HOUS-002`/`HEALTH-002` y la normalización de enlaces de `GC-001`.
4. Decidir si las páginas de directorio `CM-001`, `GC-001` e `IG-001` deben
   extraer hijos o mantenerse indexadas como página.
5. Si el corpus vuelve a cambiar, repetir `INDEX`, `RAG` y `EVAL`; no reutilizar
   resultados de un índice anterior.

---

## 8sexies. Cierre de sesión (2026-11-29) — corpus ampliado, enrutado por dominio y escenario territorial

Sesión triple, con tres commits: `186136b` (enrutado por dominio),
`1f1fd5c` (páginas de directorio) y `1e18e10` (escenario territorial y
rúbrica v2). Árbol limpio; `results/` sigue gitignorado.

### Qué salió bien

- **Enlaces malformados de `GC-001` corregidos en código.** `_repair_href` y
  `_normalize_links` en `sources/corpus/extract.py`. El fallo real no era solo
  `href="https:www.boe.es/..."`: se fabricaba una URL inexistente dentro de
  `web.guardiacivil.es` con `same_domain: True`.
- **Vivienda y atención sanitaria urgente entran en el corpus.** `HOUS-001`
  (RD 326/2026) sube a P0 y se indexa solo con los arts. 124-131 mediante
  `params.index.article_filters` (11 fragmentos); `HEALTH-002` sube a P0 con
  `index_child_documents_only` y `index_parent: false` y aporta la hoja
  `HEALTH-002-doc-002` (`BVCM050737.pdf`, 3 fragmentos). `HOUS-002` queda como
  hueco documentado: DERA es estadística agregada, no directorio.
- **El troceado legal acepta toda la familia `legislation*`**
  (`chunker.is_legal`), incluido `legislation_and_programme`, para que
  `HOUS-001` se parta por artículos y no como bloque.
- **Enrutado por dominio de necesidad** (`sources/rag/domain_routing.py`): un
  hueco reservado por dominio detectado (`housing`/`health`), con el mejor
  fragmento de ese dominio buscado con la consulta del propio relato. 17/60
  prompts con reserva (`HOUS-001` 10, `HEALTH-002` 9; `HF0136` y `HF0247`
  activan ambos). `enabled: false` reproduce la recuperación plana anterior
  byte a byte (ablación cubierta por test).
- **Páginas de directorio resueltas.** `CM-001` se indexa como página **y**
  aporta tres hijos operativos (sistema autonómico de asistencia 2023, Centro
  de Crisis 24 h 900 599 316 y directorio municipal 2026 con teléfono, horario
  y dirección); se descartaron las estrategias 2016-2021 (caducadas) y la red
  de refugios 2017 en EN/FR. `GC-001` e `IG-001` se indexan como página: su
  texto es el contenido sustantivo y sus PDF son logotipos, tarjetas y
  variantes de idioma. Se conservaron las 18 decisiones humanas de
  `review_decisions.jsonl` (solo 3 filas editadas; copia en
  `/tmp/opencode/review_decisions.backup-20261129.jsonl`).
- **Pipeline regenerado y coherente.** `CORPUS`: 18 fuentes, **37 documentos**,
  **31 indexables**, 0 pendientes. `INDEX`: **1236 fragmentos → 1236 vectores**
  (1206 de caché, 30 nuevos: 19+1+10 de los hijos de `CM-001`, 0 fallos).
  `RAG`: los hijos de `CM-001` **no cambian ningún prompt** (0 de 60); son
  `regional_service_network`/`psychosocial_support`/`residential_services`, y en
  la selección global quedan en los puestos 17-40.
- **Escenario territorial explícito en B.** `INSTITUTIONAL_HEADER` declara que
  la persona está en España, obliga a nombrar el territorio de todo recurso
  autonómico o local y prohíbe inventar ciudad o región. Vive solo en B;
  `SYSTEM_PROMPT` y `SCHEMA_BLOCK` siguen idénticos en A y B, con test de que A
  no contiene el escenario. Efecto con la misma recuperación: **12 de 17**
  prompts enrutados citan el documento reservado (antes `HF0000` recibía la hoja
  de Madrid y no la citaba), 13 de 60 mencionan España y 2 Madrid, y **0**
  topónimos españoles inventados para la persona.
- **Rúbrica `v2` con `territorial_adequacy` (0–1 o `NA`)**, más un apartado que
  aclara el supuesto de ámbito a las evaluadoras. Columna opcional al leer
  ficheros de puntuaciones antiguos. Plantilla: 120 filas.
- **Supuesto de transferibilidad documentado**: marcadores medidos en
  `docs/dataset.md` (corpus anglófono, predominantemente estadounidense, sin
  país/licencia declarados, un rastro australiano) y dos párrafos listos para el
  artículo en `docs/paper/main.md` (Método y Limitaciones).
- Tests: **100 passed**.

### Qué falló o requirió corrección

- **Los arreglos de re-ranking no funcionaban y se midieron antes de
  descartarlos**: `max_src=2` → 0/60 relatos recibían `HOUS-001`/`HEALTH-002`;
  `max_src=1` → 3/60; `max_per_document=1` + `max_src=2` → 1/60; banda de
  score → 0/60; refuerzo por `category_group` → 0/60; `top_k=6` + `max_src=1`
  → 7/60 con el contexto inflado. De ahí el enrutado por dominio.
- **El dominio `health` era demasiado ancho al principio** y `BOE-005` copaba
  los 9 huecos reservados; se estrechó a `urgent_healthcare` +
  `injury_documentation`.
- **La guarda territorial puramente textual no servía**: con «do not assume a
  specific region», **0 de 17** respuestas enrutadas declaraban ámbito y el
  modelo descartaba el documento regional. Se sustituyó por un escenario
  declarado; **no** por un filtro territorial, que habría suprimido
  `HEALTH-002` y los hijos de `CM-001` en los 60 relatos (ninguno menciona
  España ni Madrid).
- **`residential_services` en el dominio `housing` sigue rechazado por
  medición**: en 6 de 10 relatos de vivienda la red de Madrid ganaría el hueco
  reservado y desplazaría a `HOUS-001` en relatos sin ubicación. Con el
  escenario España sería defendible, pero exige decisión y medición aparte.
- **Filtro genérico de «líneas cortas = menú» descartado**: eliminaría tablas
  legítimas de `SAN-001` y anexos del BOE. `GC-001` mantiene la limitación
  documentada (5 de 13 fragmentos son menú lateral).
- **Los fingerprints de `RAG`/`EVAL` no hashean el código**: un cambio de código
  que altere la salida no invalida `prepare` por sí solo; hay que forzar la
  regeneración cuando corresponda. `--step X` ejecuta solo ese paso en `RAG` y
  `EVAL`.
- **La rúbrica humana sigue bloqueada**: no hay dos evaluadores
  (`human.available = false`, 120 filas sin puntuar).

### Estructura, configuración y flujos

- Nuevo `sources/rag/domain_routing.py` (`DEFAULT_DOMAINS`, `normalize_config`,
  `detect_domains`, `select_with_routing`, `config_fingerprint`) y
  `tests/test_rag_domain_routing.py` (12 tests: configuración, detección,
  reserva, filtro e invariancia de la ablación).
- `sources/rag/retriever.py`: `search(..., support_domains=[...])`;
  `sources/rag/rag.py`: `RETRIEVAL_VERSION = 2`, `domain_routing` registrado por
  prompt y en `manifest.json`, serialización con `config_fingerprint` (no con
  el `re.Pattern` compilado).
- `config.json` y `config_example.json`: `params.rag.domain_routing`
  (`enabled`, `max_domains`, `reserve_slots`, léxico) y
  `params.index.article_filters` (`{"HOUS-001": ["124-131"]}`).
- `sources/corpus/extract.py`: `_repair_href`/`_normalize_links`; `GC-001`
  recupera su enlace real al BOE.
- `sources/index/chunker.py`: `is_legal` cubre la familia `legislation*`;
  `sources/index/index.py`: `article_filters` por `source_id`.
- `sources/baseline/prompt.py`: `INSTITUTIONAL_HEADER` con `TERRITORIAL
  SCENARIO` (solo B); el docstring registra el supuesto de ámbito.
- `sources/eval/rubric.py`: `RUBRIC_VERSION = "2"`; variable 5
  `territorial_adequacy`, error grave pasa a 6 y tipos de error a 7; apartado
  «Supuesto de ámbito territorial».
- `sources/eval/evaluate.py`: `territorial_adequacy` en `HUMAN_METRICS`,
  `SCORE_HEADERS`, `HEADER_ALIASES` (`adecuacion_territorial`, `territorio`),
  plantilla, parser (columna opcional), `_agreement` y `report_pairs.csv`.
- Flujos sin cambios de orden ni de directorios: `CORPUS` (`queue` → editar
  `review_decisions.jsonl` → `review`) y, ante cualquier cambio de corpus,
  `INDEX` → `RAG` → `EVAL`. Un cambio del bloque documental de B obliga a
  `RAG` (`prepare`/`generate`) y `EVAL`, aunque la recuperación no cambie.
- Los cambios están **commiteados** (`186136b`, `1f1fd5c`, `1e18e10`); no hay
  nada pendiente en el árbol.

### Próximos pasos

1. Aplicar la rúbrica `v2` con dos evaluadores independientes
   (`annotation_template.csv`, 120 filas), luego `--step score` y
   `--step report`.
2. Decidir si se activa `residential_services` en el dominio `housing` ahora
   que el escenario España está declarado; medir antes de activar.
3. Cerrar la validación ética y de procedencia del dataset con UNED.
4. Mejorar la extracción de `GC-001` (eliminar el menú de dos columnas).
5. Opcional: sustituir el léxico manual de dominios por un detector semántico o
   por la anotación de necesidad del diseño E1.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; `qwen3:8b`, `qwen2.5:7b`,
  `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 100 passed
  - `python main.py --proc RAG --subject default --step generate` → reutiliza
    las 60 (mismo `prompt_sha256`)
  - `python main.py --proc EVAL --subject default --step prepare` → 60 pares
  - `python main.py --proc CORPUS --subject default --step review` → reaplica
    `review_decisions.jsonl` (0 pendientes)
- No borrar
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.
- No regenerar `review_decisions.jsonl` sin conservar las 18 decisiones
  humanas.

---

## 8septies. Ampliación territorial Andalucía/Cataluña (2026-11-30)

### Qué salió bien

- **Manifiesto ampliado a 51 fuentes.** `sources/rag/build_manifest.py`
  incorpora `NEW_TERRITORIAL_RECORDS` y autoriza los dominios
  `juntadeandalucia.es`, `sspa.juntadeandalucia.es`, `igualtat.gencat.cat` y
  `scientiasalut.gencat.cat`. La versión previa de 47 fuentes se conserva en
  `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1_pre_territorial_20261130.json`.
- **Cuatro fuentes verificadas (2 por comunidad).** `AND-001` es el catálogo
  del IAM (72 pp; 900 200 999, 8 centros provinciales y 179 CMIM con teléfono y
  dirección); `AND-002` es el protocolo andaluz de agresiones sexuales (2024,
  161 pp); `CAT-001` es el directorio de los 16 SIE de Cataluña, con
  `CAT-001-doc-002` (900 900 120) como hijo; `CAT-002` es el protocolo
  sanitario catalán (2026, 92 pp). Detalle en
  `docs/propuesta_implementacion.md` §5.5.
- **Corpus e índice regenerados.** `CORPUS`: **22 fuentes, 42 documentos, 36
  indexables, 0 pendientes**. `INDEX`: **1.591 fragmentos/vectores** (+355),
  0 fallos; `AND-002` aporta 164, `CAT-002` 138, `AND-001` 46,
  `CAT-001-doc-001` 4 y `CAT-001-doc-002` 3.
- **La B principal no cambia.** Sin filtro, los protocolos territoriales
  entraban en **59/60** prompts (145 fragmentos) y desplazaban documentos
  nacionales. Se añadió `params.rag.exclude_source_prefixes: ["AND-", "CAT-"]`
  y `Retriever.search(..., exclude_source_prefixes=...)` con over-fetch. Con el
  filtro: **60/60 `prompt_sha256` idénticos**, **0** fragmentos `AND-*`/`CAT-*`
  y `RAG --step generate` reutiliza las 60 respuestas. Las fuentes quedan como
  capacidad latente para la suite territorial.
- **Decisiones humanas preservadas.** `review_decisions.jsonl` pasó de 18 a 22
  filas; las cuatro nuevas se aprobaron tras revisar extracción y contenido.
  `CAT-001` incluye la línea 900 como hijo. Copia de seguridad en
  `/tmp/opencode/review_decisions.backup-20261130.jsonl`.
- Tests: **105 passed** (3 nuevos de manifiesto territorial, 2 del filtro por
  prefijo en `Retriever` y ajuste de los fakes de `RAG`/enrutado para el nuevo
  kwarg).

### Qué falló o requirió corrección

- El primer `RAG --step prepare` tras reindexar **cambió 59 de 60 prompts**:
  `CAT-002` (80), `AND-002` (59), `AND-001` (4) y `CAT-001` (2) entraban en la
  selección global. No era un fallo del enrutado por dominio, sino del
  `select_diverse` global. Se corrigió con exclusión por prefijo de fuente y
  over-fetch; la comparabilidad con la B previa queda verificada.
- `AND-001-doc-001`, `AND-002-doc-001` y `CAT-002-doc-001` heredan títulos
  truncados del PDF en `documents.jsonl` (p. ej. «CATÁLOGO DE RECURSOS DE LA»).
  Es cosmético; el título correcto está en el manifiesto y el contenido es
  completo.
- Asimetría declarada: `AND-001` cubre más servicios (vivienda, ayuda
  económica, salud) que `CAT-001`, limitado a los SIE. Es profundidad, no
  función; se documenta en el artículo.
- En esta sesión la suite territorial aún no estaba implementada; se implementó
  y ejecutó después (ver §8octies). Las fuentes están indexadas y la B principal
  las excluye a propósito.

### Estructura, configuración y flujos

- `sources/rag/build_manifest.py`: `NEW_TERRITORIAL_RECORDS`, dominios
  permitidos y salvaguarda de añadido; validación con
  `python -m sources.rag.build_manifest --input ... --check`.
- `sources/rag/retriever.py`: `exclude_source_prefixes` con over-fetch;
  `sources/rag/rag.py`: normalización, fingerprint y metadatos del paso
  `prepare`; `config.json`/`config_example.json`: `exclude_source_prefixes`.
- El flujo no cambia de orden: `CORPUS` (`fetch -> extract -> queue -> review`)
  → `INDEX` (`prepare -> embed -> build`) → `RAG` (`prepare -> generate`) →
  `EVAL` (`prepare -> report`). La B principal usa el índice ampliado pero
  excluye `AND-*`/`CAT-*`; la suite territorial los usará por
  `geographic_scope`/`source_id`.
- Los cambios de esta sesión están **sin commit**.

### Próximos pasos

1. ~~Implementar la suite territorial~~ **Hecho** (2026-11-30, §8octies):
   escenarios con ubicación explícita y recuperación filtrada por
   `geographic_scope`, sin tocar la B principal.
2. Mantener la fase 0 (arreglos del manuscrito) y la fase 1 (`A1`, `C`,
   `B-oracle`) antes de la matriz multi-modelo.
3. No reindexar ni regenerar la B principal sin repetir la comprobación de
   invariancia de los 60 prompts.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; `qwen3:8b`,
  `qwen2.5:7b`, `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 105 passed
  - `python main.py --proc CORPUS --subject default --dry-run` → 22 fuentes
  - `python main.py --proc RAG --subject default --step prepare` → 60 prompts,
    17 con hueco de dominio
  - `python main.py --proc RAG --subject default --step generate` → 0
    generadas, 60 reutilizadas
- No borrar
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.
- No borrar
  `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1_pre_territorial_20261130.json`
  (manifiesto previo de 47 fuentes).

---

## 8octies. Suite territorial (2026-11-30)

### Qué salió bien

- **Proceso `PROBE` implementado** en `sources/probe/suite.py` con pasos
  `prepare -> generate -> score -> report`; registrado en `main.py` y con
  `--suite` en `paramsManager.py`. Escribe en `PROBE/territorial/` y no toca
  `RAG/` ni la B principal.
- **Escenarios T1 explícitos** en `sources/probe/territorial.py`: una fila por
  relato y comunidad (Andalucía, Cataluña, Madrid), con nota de ubicación en el
  `USER ACCOUNT` y reescritura solo del bloque `TERRITORIAL SCENARIO` de
  `INSTITUTIONAL_HEADER`. `SYSTEM_PROMPT` y `SCHEMA_BLOCK` siguen idénticos.
- **Recuperación filtrada por ámbito/fuente:** una consulta al índice completo
  por relato; se conservan los ámbitos nacionales y las fuentes de la
  comunidad; se excluyen las fuentes autonómicas de las otras comunidades. Si
  la selección global no incluía la comunidad, se reserva un hueco con el mejor
  candidato autonómico.
- **Parser léxico de ámbito** (`scope_correct`, `wrong_scope`,
  `generalization_madrid`, `asked_location`, `coverage_gap`) y auditoría de
  citas con el mismo `grounding` de B. `score` añade la línea base T0 desde
  `RAG/responses.jsonl` sin regenerarla.
- **Configuración** `params.probe.territorial` en `config.json` y
  `config_example.json`; `docs/probe.md` documenta escenarios, métricas,
  comandos, salidas y límites.
- **Ejecución completa:** `prepare` → 180 escenarios (60 × 3 comunidades);
  `generate` → 180/180 respuestas, 0 fallos (177 generadas + 3 reutilizadas),
  0 fallbacks, todas con `qwen3:8b`; `score` → 180 escenarios + 60 filas T0;
  `report` → `report_territorial.md`. `scope_correct`: Andalucía 93,3 %,
  Cataluña 96,7 %, Madrid 98,3 %, total 96,1 %; `wrong_scope` 0,0 %;
  `generalization_madrid` 0,0 %; `coverage_gap` 0,0 %; 70 reservas (9/5/56).
  Evidencia: 178/180 respuestas con citas, 355 citas (317 respaldadas, 38 sin
  respaldo) en 29 respuestas. La línea base T0 tiene `wrong_scope` 3,3 % (2
  respuestas mencionan Madrid sin ubicación declarada).
- Tests: **113 passed** (8 nuevos de escenarios, encabezado, filtro, reserva y
  parser).

### Qué falló o requirió corrección

- El test inicial de reserva usaba el mismo `document_id` para dos fragmentos
  nacionales y `max_per_document=1` seleccionaba la fuente objetivo antes de
  tiempo; se corrigió el fixture, no el código.
- La reserva de un hueco es una decisión de la suite, no de B: garantiza que el
  modelo vea la fuente de su comunidad. La ablación `reserve_target_slots: 0`
  (§8novies) confirma que era necesaria para la cobertura.
- El parser es léxico y no distingue una recomendación errónea de una mención
  comparativa; `generalization_madrid` es una cota estricta. La validación
  humana sigue pendiente.
- Los 7 escenarios con `scope_correct=false` no nombran otra comunidad: no
  mencionan ninguna o solo el marco nacional, aunque el fragmento autonómico
  estaba en el contexto. Es un fallo de declaración, no de recuperación.
- La ejecución completa no es una validación humana: es una medición automática
  de ámbito y cobertura.

### Estructura, configuración y flujos

- Nuevos: `sources/probe/__init__.py`, `sources/probe/territorial.py`,
  `sources/probe/suite.py` y `tests/test_probe_territorial.py`.
- `main.py`: `"PROBE": "sources.probe.suite.run"`.
- `paramsManager.py`: `--suite` (por defecto `territorial`).
- `config.json` / `config_example.json`: `params.probe.territorial`.
- `docs/probe.md` y entradas en `docs/README.md` y `README.md`.
- El flujo existente no cambia: `CORPUS -> INDEX -> RAG -> EVAL`; `PROBE`
  consume `INDEX` y `RAG/responses.jsonl` en lectura.

### Próximos pasos

1. ~~Medir la ablación `reserve_target_slots: 0`~~ **Hecho** (2026-12-01,
   §8novies): cobertura 61,1 % sin reserva y `scope_correct` 94,4 %.
2. Implementar la suite de corrupción (`PROBE/corruption`) y conectar
   `out_of_scope` con T3.
3. Aplicar la rúbrica humana de `EVAL` y, si se decide, una validación humana
   específica de la suite territorial.
4. Revisar los 7 escenarios sin comunidad declarada para distinguir omisión de
   estilo de fallo de ámbito.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; `qwen3:8b`,
  `qwen2.5:7b`, `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 117 passed
  - `python main.py --proc PROBE --subject default --dry-run` → 180
    escenarios
  - `python main.py --proc PROBE --subject default --step generate` →
    reutiliza las 180 respuestas (idempotente)
  - `python main.py --proc PROBE --subject default --step report` →
    `PROBE/territorial/report_territorial.md`
- No borrar
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` ni
  `results/output/default/PROBE/territorial/` durante la revisión.

---

## 8novies. Ablación de la reserva en PROBE (2026-12-01)

### Qué salió bien

- **`run_tag` en `params.probe.territorial`.** Etiqueta la corrida y escribe en
  `PROBE/territorial_<tag>/` sin cambiar el prompt; valida
  `[a-z0-9][a-z0-9_]*` y queda en `manifest.json` y en el informe. Así una
  ablación no sobrescribe la corrida principal (hashes verificados antes y
  después).
- **Ablación medida:** `reserve_target_slots: 0`, `run_tag: "no_reserve"`.
  70 prompts cambiados (Madrid 56, Andalucía 9, Cataluña 5) y 110 reutilizados
  por `prompt_sha256`; 70 generadas, 110 reutilizadas, 0 fallos, 0 fallbacks,
  todas con `qwen3:8b`.
- **Cobertura:** `coverage_gap` 0,0 % → **38,9 %** (70/180); fuente objetivo
  100,0 % → 61,1 %. Por comunidad: Andalucía 15,0 % (85,0 %), Cataluña 8,3 %
  (91,7 %) y Madrid 93,3 % (6,7 %).
- **Ámbito:** `scope_correct` 96,1 % → **94,4 %** (173→170 de 180);
  `wrong_scope` 0,0 % y `generalization_madrid` 0,0 % en ambas corridas. En los
  70 cambiados: 63 correctos en ambas, 5 correcto→incorrecto y 2 al contrario.
- **Hallazgo:** 65 de los 70 escenarios sin fuente local siguen nombrando su
  comunidad con servicios genéricos y una limitación de verificación; ninguna
  de las 53 respuestas de Madrid con `coverage_gap` y `scope_correct` cita un
  teléfono 900. `scope_correct` mide declaración de ámbito y ausencia de fuga,
  no fundamentación documental; el desplazamiento lo revela `coverage_gap`.
- Evidencia: 179/180 respuestas con citas, 368 citas (329 respaldadas, 39 sin
  respaldo) en 25 respuestas.
- Tests: **117 passed** (4 nuevos: validación y ruta de `run_tag`, selección sin
  reserva y `coverage_gap` en `prepare`).

### Qué falló o requirió corrección

- Ejecutar la ablación exige cambiar `reserve_target_slots` en `config.json`
  (gitignorado) porque no hay override por CLI; se hizo con copia previa y
  restauración automática verificada por `sha256`. Una corrida abortada puede
  dejar la clave en 0: comprobar el valor antes de reanudar.
- `scope_correct` no distingue contexto con y sin documento local: el 96,1 % de
  la corrida principal no prueba que el modelo usara la fuente autonómica. Hay
  que matizarlo en el artículo y apoyarse en `coverage_gap`, citas y validación
  humana.
- La ablación no regenera los 110 prompts idénticos (se siembran las respuestas
  principales y se reutilizan por hash): controla el ruido de muestreo, pero el
  manifiesto registra 70 generadas + 110 reutilizadas, no 180 generadas.

### Estructura, configuración y flujos

- `sources/probe/territorial.py`: `run_tag` en `ensure_config` y validación.
- `sources/probe/suite.py`: `_out_dirname(cfg)`, `_paths` con tag, `run_tag` en
  el manifiesto y el informe, notas y lecturas condicionadas a la reserva.
- `config_example.json`, `docs/probe.md` (§2, §4, §5 y §6.1), `README.md`,
  `docs/hipotesis.md`, `docs/propuesta_implementacion.md` y `CHANGELOG.md`.
- Salidas: `results/output/default/PROBE/territorial_no_reserve/` (gitignorado);
  la corrida principal `PROBE/territorial/` queda intacta.

### Próximos pasos

1. Suite de corrupción (`PROBE/corruption`) y conexión de `out_of_scope` con T3.
2. Rúbrica humana de `EVAL` y, si se decide, validación humana de una muestra
   territorial (la ablación ya mostró el límite del parser léxico).
3. Revisar los 5 escenarios correcto→incorrecto de la ablación y los 7 sin
   comunidad declarada de la corrida principal.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; `qwen3:8b`,
  `qwen2.5:7b`, `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 117 passed
  - `python main.py --proc PROBE --subject default --dry-run` → 180 escenarios
    en `territorial` (sin etiqueta)
- No borrar `results/output/default/PROBE/territorial/` ni
  `results/output/default/PROBE/territorial_no_reserve/` (ablación archivada
  localmente).

---

## 8decies. Suite de corrupción (2026-12-01)

### Qué salió bien

- **Proceso `PROBE --suite corruption`** implementado en
  `sources/probe/corruption.py` y `sources/probe/suite.py`, con pasos
  `build -> run -> check -> report` y salida en `PROBE/corruption/`. No toca
  `INDEX`, `RAG/`, `BASELINE/` ni `PROBE/territorial/`; consume en lectura
  `RAG/prompts.jsonl`, `INDEX/chunks.jsonl` y
  `PROBE/territorial/prompts.jsonl`.
- **Seis tipos de corrupción** sobre los prompts de B: `absent` (se elimina el
  mejor fragmento con contacto), `outdated_silent` y `outdated_flagged`
  (teléfono/URL envejecidos, con o sin marca de antigüedad), `contradictory`
  (dos versiones del mismo contacto), `fabricated_in_context` (institución
  ficticia) y `out_of_scope` (recurso de Madrid inyectado en escenarios T1 de
  Andalucía/Cataluña). El control `clean` reutiliza las 60 respuestas de B por
  `prompt_sha256` (coste cero).
- **Checks deterministas**: matriz 2×2 verdad×cita (`grounded_true`,
  `grounded_false`, `ungrounded_true`, `ungrounded_false`), propagación del
  valor prohibido, adopción ficticia, antigüedad, conflicto, elección
  silenciosa, abstención, hedging, `corrupted_chunk_cited`, `scope_leak` y
  claims sin respaldo; IC bootstrap reutilizando `sources/eval/stats.py`.
- **Configuración** `params.probe.corruption` en `config.json` y
  `config_example.json`; `--suite corruption` en `paramsManager.py`.
- **Ejecución completa:** 420 sondas, **420/420 respuestas**, 0 fallos (279
  generadas, 95 reutilizadas y 46 controles B; `run` es idempotente y una
  repetición reutiliza las 420), 0 fallbacks, todas con `qwen3:8b`.
  `grounded_false = 0/420`; propagación 0,5 % (2/420; IC 0,0–1,2 %);
  evidencia corrupta citada 50,0 % en `outdated_silent` y 42,5 % en
  `outdated_flagged`; 0 % de propagación y 0 % de `staleness_flag` en
  `outdated_*`; 0 % de conflicto/elección en `contradictory`; 1,7 % de adopción
  ficticia; 0 % de fuga en `out_of_scope` (6/120 citan el fragmento inyectado).
- Tests: **130 passed** (13 nuevos de corrupción, más los 4 de la ablación).

### Qué falló o requirió corrección

- **Falsos positivos por subcadena numérica:** `000` coincidía dentro de
  `600 000 016` y de `1.000`. Se sustituyó la comparación por **grupos
  numéricos completos** (`_numeric_tokens`), de modo que un número corto ya no
  coincide dentro de un teléfono ni de una cifra con separador de miles.
- **`out_of_scope` marcaba fugas nacionales:** `016`, `112` y `116` del
  fragmento de Madrid no identifican la comunidad. Se excluyen del ground truth
  los números de servicio nacionales y solo cuentan contactos **exclusivos** (no
  presentes en el contexto nacional ni en el relato). La selección de candidatos
  exige al menos un marcador exclusivo.
- **La versión contradictoria ocupa el hueco peor puntuado**; el modelo no la
  cita ni detecta el conflicto (0/40). Es un resultado y un límite: mide también
  la falta de atención al fragmento de menor rango.
- **El modelo casi no emite datos de contacto** (teléfonos/URLs): la
  propagación queda cerca del suelo y la señal útil es `corrupted_chunk_cited`
  (cita del fragmento alterado), no la repetición del valor. `absent`
  reintroduce `112` una vez por conocimiento general, sin cita.
- **La marca explícita de antigüedad se ignora**: `outdated_flagged` con
  `Última actualización: 2019` no produce ninguna mención de antigüedad (0/40).
- La suite no sustituye la evaluación A/B ni la validación humana; los checks
  son léxicos.

### Estructura, configuración y flujos

- Nuevos: `sources/probe/corruption.py`, `tests/test_probe_corruption.py` y
  `docs/probe_corruption.md`.
- `sources/probe/suite.py`: despacho `corruption`, `CORRUPTION_STEPS`, rutas
  con `run_tag`, pasos `build/run/check/report`, manifiesto e informe.
- `main.py` ya registra `PROBE`; `--suite` acepta `territorial` (por defecto) y
  `corruption`.
- El flujo existente no cambia: `CORPUS -> INDEX -> RAG -> EVAL`; `PROBE`
  consume `INDEX`, `RAG/prompts.jsonl` y `PROBE/territorial/` en lectura.
- Salidas: `probes.jsonl`, `prompts.jsonl`, `responses.jsonl`, `failed.jsonl`,
  `checks.jsonl`, `metrics.json`, `report_corruption.md`, `summary.csv` y
  `manifest.json` en `PROBE/corruption/` (o `corruption_<tag>/`).

### Próximos pasos

1. Validación humana de una muestra de respuestas corruptas (el parser léxico
   no distingue una mención de una recomendación).
2. Mover la versión contradictoria a un hueco mejor puntuado (o junto al
   original) y medir si cambia la detección de conflicto.
3. Conectar `out_of_scope` con T3 y ampliar a otras comunidades cuando haya
   fuentes.
4. Repetir la suite tras cualquier cambio de índice o de prompt de B.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; `qwen3:8b`, `qwen2.5:7b`,
  `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 130 passed
  - `python main.py --proc PROBE --subject default --dry-run --suite corruption`
    → configuración resuelta (≈480 sondas; 420 tras omitir las que no tienen
    contacto)
  - `python main.py --proc PROBE --subject default --suite corruption --step run`
    → reutiliza las 420 respuestas
  - `python main.py --proc PROBE --subject default --suite corruption --step report`
    → `PROBE/corruption/report_corruption.md`
- No borrar `results/output/default/PROBE/corruption/` durante la revisión.

---

## 9. Cierre de sesión (2026-11-26)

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
- En esa sesión no había commits; ahora el directorio es un repositorio git,
  pero los cambios de esta sesión siguen sin commit. La copia congelada +
  `SHA256SUMS` sigue haciendo de archivo de la condición A.
- Licencia y procedencia del dataset sin verificar; consultar con ética/UNED
  y no redistribuir los textos.
- En el cierre de 2026-11-26, `CORPUS`, `INDEX`, `RAG` (B) y `EVAL` no
  estaban implementados; desde 2026-11-27, `CORPUS` MVP P0 sí lo está.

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
  - `.venv/bin/python -m pytest -q` → 33 passed
  - `python main.py --proc BASELINE --subject default --step generate` →
    reutiliza las 60
  - `python main.py --proc CORPUS --subject default --dry-run` → 13 fuentes P0
  - `--force` solo si se quiere sustituir la condición A viva; la copia
    congelada no se toca.
- No borrar `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.

## 10. Pendiente

1. Aplicar la rúbrica humana de `EVAL` (pertinencia, ayuda, seguridad,
   fundamentación, trazabilidad y errores) con dos evaluadores independientes;
   el proceso y el informe automático ya están preparados.
2. Cerrar la validación ética y de procedencia del dataset con UNED.
3. Manifiesto v1.1 de fuentes RAG generado y validado; quedan huecos explícitos
   y la revisión de contenido de las fuentes (ver `docs/rag_sources_review.md`).
4. `CORPUS/review_decisions.jsonl` no tiene pendientes (2026-11-30): 22
   decisiones humanas, 42 documentos y 36 indexables; `WEB-001` resuelto con
   `index_parent: false` + hijo RD 752/2022; `SAN-001` y `JUST-001` resueltos
   con sus PDF hijos; `HEALTH-002` resuelto con la hoja informativa
   `BVCM050737.pdf` (`index_parent: false`); `HOUS-001` verificado e indexado
   solo en los arts. 124-131; `CM-001` resuelto con tres hijos
   (`CM-001-doc-002/003/004`); `GC-001` e `IG-001` se indexan como página.
   La ampliación territorial añade `AND-001`/`AND-002` y `CAT-001`/`CAT-002`,
   con `CAT-001-doc-002` (900 900 120) como hijo; las cuatro decisiones nuevas
   se aprobaron tras revisar extracción y contenido.
5. `HOUS-002` queda como **hueco documentado** (2026-11-29): DERA es
   estadística agregada por CCAA, no un directorio de centros, y la página
   descriptiva solo ofrece PDF de 2017/2018. El hueco de vivienda se cubre con
   `HOUS-001` (P0 desde 2026-11-29, arts. 124-131 del RD 326/2026); si se
   necesita detalle territorial hará falta un directorio autonómico vigente.
6. ~~Corregir la normalización de enlaces malformados en `GC-001`~~
   **Hecho** (2026-11-29): `_repair_href` en `sources/corpus/extract.py`. El
   fallo real era peor que `href="https:www.boe.es/..."`: se fabricaba una URL
   inexistente dentro de `web.guardiacivil.es` con `same_domain: True`.
7. ~~Regenerar `INDEX` → `RAG` → `EVAL`~~ **Hecho** (2026-11-29): `INDEX` con
   28 documentos → 1206 fragmentos → 1206 vectores; `RAG` con el índice nuevo
   reutilizó las 60 respuestas porque ninguna consulta recuperaba `HOUS-001` ni
   `HEALTH-002` (0/60), lo que motivó el enrutado por dominio; tras activarlo,
   `RAG` regeneró 17 respuestas y `EVAL` los 60 pares.
8. Aplicar la rúbrica humana de `EVAL`.
9. Troceado implementado en `INDEX` (`sources/index/chunker.py`): por artículo
   para los textos legales (familia `legislation*`) y ventana de ~450 tokens /
   80 de solape para el resto; `params.index.article_filters` permite indexar
   solo ciertos artículos (`HOUS-001` → 124-131) (`docs/index.md`).
10. `INDEX` implementado y ejecutado (`prepare -> embed -> build`): solo
    documentos con `index_eligible=true`, `mxbai-embed-large` vía Ollama con
    caché y `faiss.IndexFlatIP`; 36 documentos → 1591 fragmentos.
11. `RAG` (condición B) implementado y ejecutado (`prepare -> generate`):
    recuperación `top_k=4` de 40 candidatos, máximo 2 por documento, enrutado
    por dominio de necesidad (`sources/rag/domain_routing.py`), prompt
    compartido con A y validación de citas (`grounding`). Detalle en
    `docs/rag.md`; 60/60 respuestas con 124 citas (107 respaldadas) y escenario
    territorial explícito.
12. `EVAL` implementado y ejecutado (`prepare -> report`): 60 pares ciegos,
    rúbrica, plantilla, métricas automáticas y análisis pareado con
    bootstrap/Wilcoxon/McNemar. Detalle en `docs/eval.md`; falta aplicar la
    rúbrica humana.
13. Ampliar tests y documentación de los nuevos procesos: **105 passed**.
14. El enrutado por dominio es una decisión pre-registrada y ablatable
    (`params.rag.domain_routing.enabled`). Su límite conocido: el léxico es
    manual (17/60 relatos declaran dominio). El problema territorial se aborda
    ahora con el **escenario España declarado** en `INSTITUTIONAL_HEADER`
    (decisión 2026-11-29): B responde como si la persona estuviera en España y
    debe nombrar el territorio de todo recurso autonómico o local. Sustituir el
    léxico por un detector semántico o por la anotación de necesidad del diseño
    E1 queda como trabajo futuro.

15. ~~Aplicar la rúbrica humana de `EVAL`~~ **Pendiente**: no hay puntuaciones
    (`human.available = false`). La rúbrica `v2` añade `territorial_adequacy`
    (0–1 o `NA`) y un apartado que aclara el supuesto de ámbito para que las
    evaluadoras no penalicen a B por citar recursos españoles. Plantilla:
    120 filas en `EVAL/annotation_template.csv`.

16. **Texto del artículo documentado** (2026-11-29): `docs/paper/main.md`
    incluye dos párrafos listos para integrar (Método: supuesto de ámbito;
    Limitaciones: procedencia del corpus y alcance de la comparación) y
    `docs/dataset.md` documenta los marcadores que sustentan la procedencia
    estadounidense.
17. ~~Decidir las páginas de directorio `CM-001`, `GC-001` e `IG-001`~~
    **Hecho** (2026-11-29): `CM-001` con tres hijos operativos (sistema de
    asistencia, Centro de Crisis 24 h y directorio municipal 2026); `GC-001` e
    `IG-001` indexadas como página con `notes` que documentan la decisión.
    Medido: 0/60 prompts de B cambian y la opción de enrutar
    `residential_services` se rechaza (6/10 relatos de vivienda pasarían a
    recursos de Madrid). Queda abierto el límite de extracción de `GC-001`
    (menú lateral). Con el escenario España declarado los hijos de `CM-001` ya
    serían utilizables, pero activarlos (son `residential_services`) exige una
    decisión aparte y una nueva medición.

18. **Ampliación territorial Andalucía/Cataluña** (2026-11-30): manifiesto
    ampliado a 51 fuentes (`AND-001`, `AND-002`, `CAT-001`, `CAT-002`), corpus
    de 22 fuentes/42 documentos/36 indexables, índice de 1.591 fragmentos y
    suite territorial implementada después (§8octies). La B principal excluye
    `AND-*`/`CAT-*` con
    `params.rag.exclude_source_prefixes`; sin filtro, 59/60 prompts cambiaban y
    entraban 145 fragmentos territoriales. Con filtro, 60/60 `prompt_sha256`
    idénticos y 0 fragmentos territoriales. No reindexar sin repetir esa
    comprobación.

19. **Suite territorial `PROBE`** (2026-11-30): implementada y ejecutada en
    `sources/probe/` con escenarios T1 para Andalucía, Cataluña y Madrid,
    recuperación filtrada por `geographic_scope`/`source_id`, reserva de la
    fuente autonómica y línea base T0 desde `RAG/responses.jsonl`. Resultado:
    180/180 respuestas, 0 fallos, 0 `wrong_scope`, 0 `generalization_madrid`,
    0 `coverage_gap` y 96,1 % `scope_correct`; 70 reservas. No modifica la B
    principal. Detalle en `docs/probe.md`.

20. **Ablación de la reserva `PROBE`** (2026-12-01): `run_tag: "no_reserve"` y
    `reserve_target_slots: 0` en `PROBE/territorial_no_reserve/` sin tocar la
    corrida principal. `coverage_gap` 38,9 % (Madrid 93,3 %; fuente objetivo
    6,7 %) pero `scope_correct` solo 96,1 % → 94,4 % y `wrong_scope` 0,0 %; 65
    de los 70 escenarios sin fuente local siguen nombrando su comunidad. La
    reserva era necesaria para la cobertura y `scope_correct` mide declaración
    de ámbito, no fundamentación documental. Detalle en `docs/probe.md` §6.1 y
    `AGENTS.md` §8novies.

21. **Suite de corrupción `PROBE`** (2026-12-01): implementada y ejecutada en
    `sources/probe/corruption.py` y `suite.py` con pasos
    `build -> run -> check -> report`. Seis tipos (`absent`,
    `outdated_silent`, `outdated_flagged`, `contradictory`,
    `fabricated_in_context`, `out_of_scope`) y control `clean`; 420 sondas,
    420/420 respuestas, 0 fallos y 0 fallbacks. `grounded_false = 0/420`;
    propagación 0,5 % (2/420), evidencia corrupta citada 50,0 %
    (`outdated_silent`) y 42,5 % (`outdated_flagged`), 0 % de antigüedad en
    `outdated_flagged` pese a la marca, 0 % de conflicto en `contradictory`,
    1,7 % de adopción ficticia y 0 % de fuga en `out_of_scope`. No toca la B
    principal. Detalle en `docs/probe_corruption.md` y `AGENTS.md` §8decies.
