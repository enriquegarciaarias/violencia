# violencia

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Status](https://img.shields.io/badge/Status-Ingest%20%2B%20Baseline%20%2B%20Corpus-brightgreen)
![License](https://img.shields.io/badge/License-MIT-green)

Esqueleto base del proyecto **violencia**, construido sobre el patrón común
heredado de los proyectos **PSRI** y **SLIP**.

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
  texto, detección de páginas padre y cola de revisión (`documents.jsonl`,
  `review_queue.jsonl`).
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
`review_decisions.jsonl`, `failed.jsonl` y `manifest.json`. El proceso no
indexa: deja documentos revisables y una cola manual. Detalle en
[docs/corpus.md](docs/corpus.md).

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
│   ├── dataset.md
│   ├── baseline.md
│   └── corpus.md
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
│   └── corpus/
│       ├── __init__.py
│       ├── fetch.py             # descarga HTTP + reintentos
│       ├── extract.py           # extracción HTML/PDF
│       └── corpus.py            # proceso CORPUS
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
