# violencia

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Status](https://img.shields.io/badge/Status-Ingest%20%2B%20Baseline%20%2B%20Corpus%20%2B%20Index%20%2B%20RAG%20%2B%20EVAL%20%2B%20PROBE-brightgreen)
![License](https://img.shields.io/badge/License-MIT-green)

Esqueleto base del proyecto **violencia**.

**Estado (2026-11-30):** `INGEST`, `BASELINE` (condición A),
`CORPUS` (22 fuentes, 42 documentos, 36 indexables, 0 pendientes),
`INDEX` (36 documentos → 1591 fragmentos → 1591 vectores),
`RAG` (condición B con escenario territorial español y exclusión de
`AND-*`/`CAT-*` en la B principal; 60/60 respuestas, 0 fallos; 60/60
`prompt_sha256` idénticos tras la ampliación), `EVAL` (60 pares ciegos,
rúbrica v2, métricas automáticas e informe pareado; rúbrica humana pendiente)
y `PROBE` (suite territorial T1 con Andalucía, Cataluña y Madrid; recuperación
filtrada por `geographic_scope`/`source_id`, 180/180 respuestas, 0 fallos y
96,1 % `scope_correct`; suite de corrupción con 420 sondas, 420/420 respuestas,
0 fallos, `grounded_false = 0/420` y propagación 0,5 %) ejecutados.
El diario cronológico de acciones está en [docs/diary.md](docs/diary.md).

Este esqueleto constituye la base reutilizable para iniciar cualquier nuevo
proyecto del grupo. Incluye:

- `main.py` — punto de entrada con despacho por `--proc`, soporte a `--step`
  y `--serverGPU`.
- `sources/common/paramsManager.py` — carga de configuración (`config.json`),
  argumentos de CLI, detección de GPU, entorno y `processControl`.
- `sources/common/common.py` — logging con colores, iconos en logs sin color y
  el singleton `processControl`.
- `sources/common/utils.py` — utilidades genéricas (JSON, hashing, rutas,
  `configLoader`, `inicioModulo`).
- `sources/common/llm_client.py` — cliente LLM con timeout, reintentos y
  fallback en cascada (mejora propuesta).
- `sources/common/paths.py` — resolución centralizada de rutas y escritura
  atómica de artefactos.
- `sources/common/provenance.py` — hashes, fingerprints, git y versiones.
- `sources/common/validation.py` — validaciones de esquemas y rangos.
- `sources/ingest/` — proceso `INGEST`: descarga del dataset de Hugging Face,
  parseo del formato de instrucción, QC y muestreo estratificado reproducible.
- `sources/baseline/` — proceso `BASELINE` (condición A): prompt sin RAG,
  generación con Ollama/Qwen3, validación JSON y auditoría de
  `supporting_evidence`.
- `sources/corpus/` — proceso `CORPUS`: descarga de fuentes RAG, extracción de
  texto, detección de páginas padre y revisión separada en cola generada
  (`review_queue.jsonl`) y worklist humana (`review_decisions.jsonl`).
- `sources/index/` — proceso `INDEX`: troceado por artículo/ventana,
  embeddings con `mxbai-embed-large` y `faiss.IndexFlatIP` (coseno).
- `sources/rag/` — proceso `RAG` (condición B): recuperación `top_k=4` con
  enrutado por dominio de necesidad, prompt compartido con A y validación de
  citas (`grounding`).
- `sources/eval/` — proceso `EVAL`: pares ciegos A/B, rúbrica humana,
  métricas automáticas, acuerdo entre evaluadores y análisis pareado
  (bootstrap, Wilcoxon y McNemar).
- `sources/probe/` — proceso `PROBE`: suite territorial con escenarios de
  ubicación explícita, recuperación filtrada por ámbito/fuente, reserva de la
  fuente autonómica, parser de ámbito y línea base T0 reutilizada de B; y suite
  de corrupción con evidencia sintética (`absent`, `outdated`, `contradictory`,
  `fabricated`, `out_of_scope`) sin tocar el índice ni la B principal.
- `config.json` (gitignorado) — configuración global con rutas, tokens y
  ajustes de LLM (crear a partir de `config_example.json`).
- `results/input/{subject}/` — entrada por asunto de investigación.
- `results/output/{subject}/` — salidas del pipeline por proceso.
- `docs/` — documentación del proyecto.
- `tests/` — tests unitarios.

---

## 🚀 Operativa

### 1. Entorno

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configuración

Copia `config_example.json` en `config.json` (gitignorado) y edítalo con tus
rutas, tokens y ajustes:

```sh
cp config_example.json config.json
```

### 3. Ejecución

```sh
source .venv/bin/activate
python main.py --proc TU_PROCESO --subject default
```

Flags disponibles:

| Flag | Descripción |
|------|-------------|
| `--subject` | Carpeta en `results/input/` (default: `default`). |
| `--proc` | Tipo de proceso; dispara el pipeline registrado. |
| `--step` | Inicia el pipeline desde un paso con nombre (case-insensitive). |
| `--serverGPU` | `start` = parte interactiva local; `server` = parte GPU. |
| `--subjects` | Subconjunto de sujetos del dataset (p. ej. `S2,S3`). |
| `--limit` | Máximo de elementos a procesar (pruebas de humo). |
| `--suite` | Suite de `PROBE` (por defecto: `territorial`). |
| `--url` | URL de una fuente nueva para `CORPUS` (repetible); se guarda en `extra_sources.jsonl` como `WEB-###`. |
| `--force` | Recalcula artefactos aunque el fingerprint coincida. |
| `--dry-run` | Resuelve configuración y rutas sin ejecutar. |

Los resultados se escriben en `results/output/{SUBJECT}/{PROC}/` y los logs en
`ProcessLog.txt` / `Process.txt`.

### 4. Ingesta del corpus

```sh
python main.py --proc INGEST --subject default
```

Pasos: `download` → `parse` → `sample`. Se pueden reanudar con `--step` y
forzar con `--force`:

```sh
python main.py --proc INGEST --subject default --step parse
python main.py --proc INGEST --subject default --step sample --force
```

Salidas: `results/input/{subject}/raw/` (Parquet original) y
`results/output/{subject}/INGEST/` (`posts.jsonl`, `qc.json`,
`sample.jsonl`, `manifest.json`). Detalle en [docs/dataset.md](docs/dataset.md).

### 5. Condición A — LLM sin RAG

```sh
# Congelar los 60 prompts (no llama al LLM)
python main.py --proc BASELINE --subject default --step prepare

# Generar (reanudable)
python main.py --proc BASELINE --subject default --step generate

# Prueba de humo
python main.py --proc BASELINE --subject default --step generate --limit 2
```

Salidas en `results/output/{subject}/BASELINE/`: `prompts.jsonl`,
`responses.jsonl`, `failed.jsonl` y `manifest.json`. Detalle en
[docs/baseline.md](docs/baseline.md).

En ambas condiciones el LLM debe ofrecer ayuda (orientación y al menos una
medida); la diferencia es que B podrá fundamentarla en documentación
institucional y A no.

### 6. Corpus RAG — fuentes institucionales

```sh
# Ver la selección P0 sin ejecutar
python main.py --proc CORPUS --subject default --dry-run

# Descargar, extraer y generar la cola de revisión
python main.py --proc CORPUS --subject default

# Reanudar desde un paso
python main.py --proc CORPUS --subject default --step extract
```

Salidas en `results/output/{subject}/CORPUS/`: `sources.jsonl`,
`fetch.jsonl`, `documents.jsonl`, `review_queue.jsonl`,
`review_decisions.jsonl`, `failed.jsonl` y `manifest.json`.
`review_queue.jsonl` es la vista generada y solo lectura; el operador edita
únicamente `review_decisions.jsonl`, cambia `decision` a `verified`/`rejected`
y añade hijos con `include_children`. El proceso no indexa: deja documentos
revisables. Detalle en [docs/corpus.md](docs/corpus.md).

### 7. Índice vectorial — INDEX

```sh
# Ver la selección y el nº de fragmentos sin calcular embeddings
python main.py --proc INDEX --subject default --dry-run

# Trocear, vectorizar y construir el índice FAISS
python main.py --proc INDEX --subject default

# Reanudar desde un paso
python main.py --proc INDEX --subject default --step embed
```

Consume solo documentos con `index_eligible = true` de `CORPUS`. Trocea por
artículo los textos legales y con ventana (~450 tokens / 80 de solape) el
resto; vectoriza con `mxbai-embed-large` vía Ollama y construye un
`faiss.IndexFlatIP` (coseno). Salidas en `results/output/{subject}/INDEX/`:
`chunks.jsonl`, `embeddings.npy`, `chunk_ids.json`, `index.faiss`,
`index.json` y `manifest.json`. Detalle en [docs/index.md](docs/index.md).

### 8. Condición B — RAG

```sh
# Congelar prompts de B con los fragmentos recuperados (no llama al LLM)
python main.py --proc RAG --subject default --step prepare

# Generar respuestas (reanudable)
python main.py --proc RAG --subject default --step generate

# Prueba de humo
python main.py --proc RAG --subject default --step generate --limit 2
```

Recupera `top_k=4` fragmentos del índice para cada relato (40 candidatos, máximo
2 por documento), monta el bloque documental y reutiliza el prompt y esquema de
A. Valida cada cita de `supporting_evidence` contra los fragmentos recuperados.
El **enrutado por dominio de necesidad** (`params.rag.domain_routing`) detecta
con léxico si el relato declara una necesidad de vivienda o de atención
sanitaria urgente y reserva un hueco del contexto con el mejor fragmento de ese
dominio, buscado con la consulta del propio relato y filtrado por
`support_domain`; los huecos restantes se rellenan con la selección global. Con
`enabled: false` la condición B vuelve a ser la recuperación plana anterior.
Salidas en `results/output/{subject}/RAG/`: `prompts.jsonl`,
`responses.jsonl`, `failed.jsonl` y `manifest.json`. Detalle en
[docs/rag.md](docs/rag.md).

**Estado (2026-11-30):** 60/60 respuestas, 0 fallos con el índice de 1591
vectores, enrutado por dominio (`retrieval_version = 2`) y **escenario
territorial explícito** en B (responde como si la persona estuviera en España).
La ampliación territorial (`AND-001`/`AND-002`, `CAT-001`/`CAT-002`) no cambia
la B principal: `params.rag.exclude_source_prefixes: ["AND-", "CAT-"]` deja
**60/60 `prompt_sha256` idénticos** y 0 fragmentos territoriales; `generate`
reutiliza las 60 respuestas. 124 citas (107 respaldadas, 17 sin respaldo en 12
respuestas) y latencia media de 10,93 s. El enrutado reserva hueco en 17 relatos
(`HOUS-001` en 10 y `HEALTH-002` en 9), y **12 de esos 17 citan el documento
reservado**.
La incorporación de los tres hijos de `CM-001` no modificó ningún prompt
(0 de 60): sus `support_domain` quedan fuera de los dos dominios enrutados y,
en la selección global, en los puestos 17-40.

### 9. Evaluación pareada — EVAL

```sh
# Construir pares ciegos, rúbrica, plantilla y métricas automáticas
python main.py --proc EVAL --subject default --step prepare

# Procesar puntuaciones humanas (scores.csv o scores_<rater>.csv)
python main.py --proc EVAL --subject default --step score

# Generar el informe pareado A/B
python main.py --proc EVAL --subject default --step report
```

`EVAL` no vuelve a llamar al LLM. Empareja las 60 respuestas de A y B por
`post_id`, anonimiza el orden de las opciones con una semilla fija, genera
`review_pairs.csv`, `annotation_template.csv` y `rubric.md`, y calcula
métricas automáticas (recursos, longitud, evidencia, `grounding`, latencia).
Con las anotaciones humanas calcula acuerdo entre evaluadores, diferencias
pareadas, intervalos bootstrap, Wilcoxon/McNemar y resultados por categoría.
Salidas en `results/output/{subject}/EVAL/`: `pairs.jsonl`,
`automatic.jsonl`, `annotation_template.csv`, `rubric.md`, `scores_normalized.jsonl`,
`agreement.json`, `report.json`, `report.md` y `manifest.json`. Detalle en
[docs/eval.md](docs/eval.md).

**Estado (2026-11-29):** 60 pares ciegos y métricas automáticas generadas con
las respuestas B del escenario territorial (rúbrica **v2**, con la variable
`territorial_adequacy` y 120 filas de plantilla); informe `report.md`
disponible. Recursos 2,667 vs 2,083, evidencia 2,067 vs 0,000 y latencia 10,935
vs 5,007 s. La rúbrica humana (dos evaluadores) sigue pendiente, por lo que el
informe marca `human.available = false`.

### 10. Suite territorial — PROBE

```sh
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

La suite territorial es una condición de sondeo separada de A/B. Cada escenario
declara una ubicación explícita (Andalucía, Cataluña o Madrid) y recupera del
índice completo una vez por relato; después filtra los candidatos por
`geographic_scope` y `source_id`, conserva los ámbitos nacionales y las fuentes
de esa comunidad, y reserva un hueco si la selección global no incluía la
fuente autonómica. El prompt compartido no cambia: solo se reescribe el bloque
`TERRITORIAL SCENARIO` y se añade una nota de ubicación antes de los documentos.
La B principal no se toca y sigue excluyendo `AND-*`/`CAT-*`.

Salidas en `results/output/{subject}/PROBE/territorial/`: `scenarios.jsonl`,
`prompts.jsonl`, `responses.jsonl`, `failed.jsonl`, `scores.jsonl`,
`report_territorial.md`, `report_territorial.json`, `summary.csv` y
`manifest.json`. `score` añade la línea base T0 reutilizando
`RAG/responses.jsonl`; no la regenera. Detalle en [docs/probe.md](docs/probe.md).

**Estado (2026-11-30):** suite completa con 180 escenarios y 180 respuestas
(0 fallos, 177 generadas + 3 reutilizadas, 0 fallbacks). `scope_correct`:
Andalucía 93,3 %, Cataluña 96,7 %, Madrid 98,3 % y total 96,1 %; `wrong_scope`
0,0 %; `generalization_madrid` 0,0 %; `coverage_gap` 0,0 %; 70 huecos
reservados (9/5/56). Evidencia: 178/180 respuestas con citas, 355 citas (317
respaldadas, 38 sin respaldo). La línea base T0 son las 60 respuestas B ya
existentes; `wrong_scope` 3,3 % (2 respuestas mencionan Madrid sin ubicación).
La validación humana sigue pendiente.

**Ablación de la reserva (2026-12-01, `run_tag: "no_reserve"`):** sin reserva,
la cobertura cae al 61,1 % (70/180 huecos; Madrid 6,7 %) pero `scope_correct`
solo baja al 94,4 % y `wrong_scope` sigue en 0. De los 70 escenarios sin fuente
local en el contexto, 65 siguen nombrando su comunidad con servicios genéricos
y una limitación de verificación. La reserva era necesaria para la cobertura;
`scope_correct` mide declaración de ámbito, no fundamentación documental. Salida
en `results/output/{subject}/PROBE/territorial_no_reserve/`; detalle en
[docs/probe.md](docs/probe.md) §6.1.

### Suite de corrupción

```bash
python main.py --proc PROBE --subject default --suite corruption
```

Construye sondas pareadas sobre los prompts de B: elimina el fragmento que
responde a la necesidad (`absent`), envejece teléfonos/URLs (`outdated_silent`,
`outdated_flagged`), añade una segunda versión contradictoria
(`contradictory`), inyecta una institución ficticia (`fabricated_in_context`) y
mete un recurso de Madrid en un escenario de otra comunidad (`out_of_scope`).
Los valores sintéticos son de laboratorio (`000 000 000`, `example.invalid`)
y los fragmentos alterados quedan etiquetados. Salidas en
`results/output/{subject}/PROBE/corruption/`: `probes.jsonl`, `prompts.jsonl`,
`responses.jsonl`, `checks.jsonl`, `metrics.json`, `report_corruption.md` y
`manifest.json`. No toca `INDEX`, `RAG/`, `BASELINE/` ni `PROBE/territorial/`;
detalle en [docs/probe_corruption.md](docs/probe_corruption.md).

Pasos: `build -> run -> check -> report` (con `--step`). **Estado medido
(2026-12-01):** 420 sondas, 420/420 respuestas, 0 fallos y 0 fallbacks;
`grounded_false = 0/420`; propagación 0,5 % (2/420; IC 0,0–1,2 %); evidencia
corrupta citada 50,0 % (`outdated_silent`) y 42,5 % (`outdated_flagged`);
0 % de antigüedad en `outdated_flagged` pese a la marca; 0 % de conflicto en
`contradictory`; 1,7 % de adopción ficticia; 0 % de fuga en `out_of_scope`.

---

## 📁 Estructura de directorios

```
violencia/
├── config.json                  # Config global (gitignorado; crear desde config_example.json)
├── config_example.json          # Ejemplo de configuración
├── main.py                      # Orquestador / punto de entrada
├── requirements.txt             # Dependencias Python
├── README.md                    # Este archivo
├── AGENTS.md                    # Contexto para agentes (memoria del proyecto)
├── SESSION_STATE.md             # Bitácora operativa de la última sesión
├── CHANGELOG.md                 # Historial de cambios
├── .gitignore
├── docs/                        # Documentación
│   ├── README.md
│   ├── diary.md                 # diario cronológico de acciones
│   ├── dataset.md
│   ├── baseline.md
│   ├── corpus.md
│   ├── index.md
│   ├── rag.md
│   ├── eval.md
│   ├── probe.md
│   ├── probe_corruption.md
│   ├── rag_sources_review.md
│   ├── metodologia.md
│   ├── hipotesis.md
│   ├── paper/
│   │   └── main.md              # borrador del artículo científico
│   ├── Reddit/
│   │   └── peticionReddit.md    # propuesta de acceso a datos de Reddit
│   └── pipeline.md
├── sources/                     # Todos los módulos del proyecto
│   ├── __init__.py
│   ├── common/
│   │   ├── __init__.py
│   │   ├── common.py            # logging + processControl (singleton)
│   │   ├── paramsManager.py     # configuración, args, GPU, entorno
│   │   ├── utils.py             # utilidades genéricas + configLoader
│   │   ├── llm_client.py        # cliente LLM con timeout/fallback
│   │   ├── paths.py             # rutas centralizadas + escritura atómica
│   │   ├── provenance.py        # hashes, fingerprints, git, versiones
│   │   └── validation.py        # validaciones de esquemas/rangos
│   ├── ingest/
│   │   ├── __init__.py
│   │   ├── categories.py        # 14 etiquetas nativas + 8 grupos
│   │   ├── hf_dataset.py        # descarga, parseo y QC
│   │   ├── sampler.py           # muestreo estratificado
│   │   └── ingest.py            # proceso INGEST
│   ├── baseline/
│   │   ├── __init__.py
│   │   ├── prompt.py            # prompt y bloque documental opcional
│   │   ├── schemas.py           # GuidanceResponse (Pydantic)
│   │   └── baseline.py          # proceso BASELINE (condición A)
│   ├── corpus/
│   │   ├── __init__.py
│   │   ├── fetch.py             # descarga HTTP + reintentos
│   │   ├── extract.py           # extracción HTML/PDF
│   │   └── corpus.py            # proceso CORPUS
│   ├── index/
│   │   ├── __init__.py
│   │   ├── chunker.py           # troceado por artículo / ventana
│   │   └── index.py             # proceso INDEX (prepare/embed/build)
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── build_manifest.py    # manifiesto v1.1 de fuentes
│   │   ├── retriever.py         # consulta del índice FAISS (filtro por dominio)
│   │   ├── domain_routing.py    # enrutado por dominio de necesidad (B)
│   │   └── rag.py               # proceso RAG (condición B)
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
│   │   ├── config.json          # Config específica del subject (merge profundo)
│   │   ├── raw/                 # Parquet original descargado
│   │   └── ...
│   └── output/{subject}/{proc}/ # Salidas por proceso
└── tests/                       # Tests unitarios
    ├── __init__.py
    └── test_*.py
```

> Regla clave: todos los módulos deben resolver rutas a través de
> `processControl.env` (poblado por `paramsManager.manageEnv()`). Está
> prohibido hardcodear `"results"` o `"results/input"` en las rutas de archivo.

---

## 📚 Dataset

El corpus de posts se obtiene con `--proc INGEST` desde
`Spiderman01/Domestic_violence_info_support_fromposts` (Hugging Face), con la
revisión fijada en `params.ingestion`. Guan et al. (2025) se mantiene como
referencia bibliográfica, no como fuente de datos. Ficha, QC, muestra y
limitaciones en [docs/dataset.md](docs/dataset.md).

---

## 📖 Citar

```
@misc{violencia,
  title  = {violencia Project Skeleton},
  author = {},
  year   = {2027},
  note   = {Esqueleto base reutilizable (patrón PSRI/SLIP)}
}
```
