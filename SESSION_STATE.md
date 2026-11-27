# violencia - Estado de Sesión
**Fecha:** 2026-11-27
**Última actualización:** Cierre de sesión: manifiesto v1.1 con 47 fuentes; `CORPUS` P0 con 13 fuentes, 3 verificadas y 10 pendientes

---

## ✅ Cierre de sesión 2026-11-27

### Resumen

Sesión de consolidación del corpus RAG: se amplió el manifiesto v1.1 de 44 a
**47 fuentes**, se promovió `BOE-005` (LO 10/2022) a **P0**, se ejecutó
`CORPUS` sobre **13 fuentes P0** y se reaplicaron las decisiones manuales de
revisión. El detalle técnico está en las secciones siguientes.

### Qué salió bien

- Manifiesto v1.1 regenerado y validado: **47 fuentes**, **15 P0**, 34 con
  `needs_content_review`; SHA-256 `6bace1a8…`.
- Añadidas `BOE-005` (LO 10/2022, **P0**), `BOE-006` (RD 738/1997, P1) y
  `BOE-007` (RD 752/2022, P2), con URL oficial del BOE; `BOE-001` intacta.
- `CORPUS` P0: **13/13** fuentes descargadas y extraídas, **0 fallos**, **13
  documentos**; `BOE-005` respondió 200 y generó 238.165 caracteres.
- Revisión: **3 verificados** (`BOE-001`, `BOE-002`, `CM-001`), **10
  pendientes** y **2 indexables** (`CM-001` es directorio).
- `review_decisions.jsonl`: 13 líneas; se conservaron las 3 decisiones
  `verified` del usuario y se añadió `BOE-005` como `needs_content_review`.
- Tests: **33 passed**; `--dry-run` confirma 13 fuentes P0; manifiesto válido.

### Qué falló o requirió corrección

- Los conteos de documentación quedaron desfasados tras ampliar el manifiesto;
  se corrigieron a 47 fuentes, 13 documentos, 10 pendientes y 13 decisiones.
- `BOE-005` es demasiado grande (238.165 caracteres) para indexarlo como bloque
  único; necesita extracción por artículos/chunks antes de `INDEX`.
- `GC-001` sigue normalizando mal `href="https:www.boe.es/..."` y produce una
  URL falsa de `web.guardiacivil.es`; pendiente de corregir.
- `JUST-002` tiene solo 431 caracteres y no detecta hijos; `SAN-002` necesita
  el PDF hijo; `JUST-001` y `SAN-001` siguen siendo directorios.
- `BOE-006` y `BOE-007` están en el manifiesto, pero no se descargaron porque
  son P1/P2 y quedan fuera de la pasada P0.
- `review_decisions.jsonl` es una entrada manual: no regenerarla ni
  sobrescribirla.

### Estructura, configuración y flujos

- `sources/rag/build_manifest.py`: fuente de verdad de las tres nuevas fuentes
  BOE; `BOE-005` queda en P0.
- `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`: 47
  registros; no sobrescribe la v1.0.
- `params.corpus` no cambia; la selección por defecto sigue siendo P0 +
  `needs_content_review` + `index_after_content_review` +
  `institutional_primary`, ahora con 13 fuentes.
- `sources/corpus/`: `fetch.py`, `extract.py` y `corpus.py`; flujo
  `fetch -> extract -> queue -> review`.
- `main.py` registra `CORPUS`; `requirements.txt` incluye `trafilatura` y
  `pymupdf`; nuevo `tests/test_rag_manifest.py`.
- No hay cambios de directorios ni de orden de módulos; los cambios están sin
  commit.

### Próximos pasos

1. Revisar los 10 documentos de `CORPUS/review_queue.jsonl`, empezando por
   `BOE-005`, `SAN-002`, `GC-001` y los que tengan
   `pdf_child_links_detected`.
2. Extraer hijos de `SAN-002`, `JUST-001` y `SAN-001`; revisar `JUST-002`.
3. Corregir la normalización de enlaces malformados en `GC-001`.
4. Decidir si `BOE-006`/`BOE-007` se descargan o se quedan como manifiesto.
5. Implementar `INDEX` solo con `index_eligible=true`; después `RAG` (B) y
   `EVAL`.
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

## 📌 Sesión 2026-11-27 — `CORPUS` MVP P0 (descarga, extracción y revisión)

### Resumen

Se implementa el proceso `CORPUS` sobre el manifiesto v1.1. La primera pasada
selecciona las 13 fuentes P0 con `needs_content_review` e
`index_after_content_review`, las descarga, extrae texto y genera una cola de
revisión humana. El proceso **no indexa** y no aprueba contenido
automáticamente.

### Decisiones

- No revisar manualmente las 34 fuentes `needs_content_review` antes de
  empezar: construir primero el MVP y revisar solo los documentos marcados.
- Mantener `JUST-001` y `SAN-001` fuera de la primera pasada: requieren
  extracción de hijos.
- `CM-001` se incluye con ámbito regional explícito; nunca como fuente
  nacional.
- La aprobación final de teléfonos, horarios, requisitos y ámbito territorial
  es humana; el proceso solo automatiza extracción y comprobaciones.
- `INDEX` consumirá únicamente documentos con `index_eligible=true`.

### Cambios aplicados

- `sources/corpus/`: `fetch.py` (HTTP con reintentos, límite de tamaño,
  guardado atómico), `extract.py` (HTML/PDF, contenedor principal,
  `trafilatura` y enlaces) y `corpus.py` (pasos `fetch`, `extract`, `queue`,
  `review`).
- `main.py`: registrado `"CORPUS": "sources.corpus.corpus.run"`.
- `config.json` / `config_example.json`: bloque `params.corpus`.
- `requirements.txt`: `trafilatura>=2.0` y `pymupdf>=1.24`; `pdftotext` del
  sistema queda como fallback.
- `docs/corpus.md` y `tests/test_corpus.py`.
- `AGENTS.md`, `README.md` y `docs/README.md` actualizados.

### Resultados verificados

- Selección por defecto: **13 fuentes P0**: `BOE-001`, `BOE-002`, `BOE-005`,
  `CM-001`, `GC-001`, `IG-001`, `IG-002`, `IG-003`, `IG-004`, `JUST-002`,
  `POL-001`, `POL-002`, `SAN-002`.
- **13/13 descargadas**, 0 fallos de descarga y 0 fallos de extracción.
- **13 documentos** en `documents.jsonl`; **10** en `review_queue.jsonl`;
  **3** con `verified_content` (`BOE-001`, `BOE-002`, `CM-001`) y **2**
  indexables (`BOE-001`, `BOE-002`; `CM-001` es directorio).
- `review_decisions.jsonl` con los 13 `document_id`: 3 `verified`, 5
  `needs_content_review` y 5 `needs_child_extraction`; **13 decisiones
  aplicadas**, **3 verificadas**. Cada línea incluye `source_url`,
  `final_url`, `raw_file` y `document_kind` para comprobar el contenido.
- Extracción principal: `main_region+html.parser` en las fuentes HTML
  principales; PDFs con `pymupdf` (`pdftotext` como fallback).
- Flags relevantes: `CM-001` regional/directorio; `SAN-002`, `IG-002` y otras
  con `pdf_child_links_detected`; `JUST-002` con solo 431 caracteres y sin
  hijos detectados.
- `python -m pytest -q`: **33 passed**.

Salidas en
`results/output/default/CORPUS/{sources,fetch,documents,review_queue,review_decisions,failed}.jsonl`
y `manifest.json`.

### Pendiente

- Revisar los 10 documentos pendientes de `review_queue.jsonl` y editar
  `review_decisions.jsonl`, cambiando a `verified` solo los aprobados.
- Extraer hijos: PDF de `SAN-002`; directorios de `JUST-001` y `SAN-001`;
  revisar `JUST-002`.
- Implementar `INDEX` con embeddings multilingües y filtros de ámbito.
- Implementar `RAG` (B) y `EVAL`.

---

## 📌 Sesión 2026-11-27 — Revisión de fuentes RAG

### Resumen

Se revisaron `docs/metodologia.md` (sección «Fuentes de RAG») y
`results/input/RAG/AERA_Violencia_RAG_fuentes_maestro.json` (v1.0, 36
registros). La propuesta es coherente con el objetivo y viable, pero el JSON es
un manifiesto de adquisición, no un corpus listo para indexar. Se documentó la
revisión, las URLs corregidas, los huecos de cobertura y el plan de acción en
`docs/rag_sources_review.md`. Después se generó y validó el manifiesto v1.1
con `sources/rag/build_manifest.py`.

### Decisiones

- No empezar `CORPUS`/`INDEX` hasta cerrar un manifiesto v1.1 normalizado y
  validado.
- Separar el esquema de fuentes (`source_id`) del esquema de documentos
  (`document_id` + `content`); una fuente puede generar varios documentos.
- Separar `acquisition_status` (URL) de `content_status` (contenido verificado).
- Mantener el corpus institucional primario separado del tercer sector.
- Recuperación principal con embeddings multilingües y el post original en
  inglés; la traducción al español queda como ablación.
- Priorizar fuentes nacionales; las autonómicas solo con ámbito territorial
  explícito.

### Hallazgos principales

- 36 registros: 18 `verified_url`, 2 `verified_landing_page`, 7
  `candidate_url_check`, 3 `research_required`, 3 `duplicate_alias`, 1
  `landing_page_only`, 1 `candidate_subdocument` y 1 `internal_only`.
- URLs corregidas: `IG-001`, `IG-002`, `IG-003`, `IG-004`, `IG-007`,
  `JUST-002`, `POL-002`, `HOUS-001` y las páginas específicas de SEPE para
  `ECON-002`.
- `HOUS-001` puede apuntar al Real Decreto 326/2026; su artículo 124 cubre
  expresamente a víctimas de violencia de género, sexual y trata.
- Huecos: `DV survivors’ network` sin fuente verificada; `Police` con solo dos;
  `Finance` y `Housing` débiles; cobertura regional muy centrada en Madrid.
- Etiquetas a normalizar: `Reporting` → `DV report procedure/Documentation`;
  `Healthcare information` → etiqueta completa del dataset.
- Los alias `HEALTH-001`, `CHILD-001` y `CHILD-002` necesitan
  `canonical_source_id`.

### Cambios aplicados

- `docs/rag_sources_review.md` y entrada en `docs/README.md`.
- `INSTITUTIONAL_HEADER`: exige indicar el ámbito territorial y no presentar
  recursos autonómicos/locales como nacionales.
- Test adicional de ámbito territorial; **33 tests** (7 INGEST + 13 BASELINE
  + 11 CORPUS + 2 manifiesto RAG).
- `sources/rag/__init__.py` y `sources/rag/build_manifest.py`: constructor y
  validador del manifiesto v1.1.
- `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`: 47
  registros únicos, sin sobrescribir la v1.0.
- `docs/metodologia.md`: corregidos el enlace EMUME, la imagen de X, la frase
  de recuperación multilingüe, las etiquetas exactas del dataset y los
  artefactos de copia (`BOE+1`, `Observatorio de Salud de las Mujeres+1`,
  `favicons`, `utm_source`).

### Manifiesto v1.1

- **47 registros**: 38 `verified_url`, 3 `verified_landing_page`, 1
  `candidate_subdocument`, 3 `duplicate_alias`, 1 `research_required` y 1
  `internal_only`.
- **Contenido**: 34 `needs_content_review`, 6 `needs_child_extraction`, 2
  `historical`, 3 `alias_only`, 1 `no_document_yet` y 1 `not_a_source`.
- **Indexado**: 36 `index_after_content_review`, 5
  `index_child_documents_only`, 3 `alias_only` y 3 `do_not_index`.
- **Nuevas fuentes**: `IG-008` a `IG-013` (DGVG), `ECON-003` y `ECON-004`
  (SEPE), `BOE-005` (LO 10/2022, **P0**), `BOE-006` (RD 738/1997, P1) y
  `BOE-007` (RD 752/2022, P2); `NETWORK-001` pasa a la página de asociaciones.
- **Normalización**: etiquetas nativas exactas, 9 grupos, ámbito territorial
  (`autonomous_communities`, `province`, `municipality`, `territory_notes`),
  alias canónicos y `review_required_before_ingest` coherente con
  `content_status`.
- **Validación**: IDs únicos, etiquetas/grupos, URLs `https` en dominios
  institucionales, referencias cruzadas, fechas y cobertura de las 14
  etiquetas y 9 grupos.
- **Huecos explícitos**: `HOUS-002` (directorio de centros) y `HEALTH-002`
  (documento hijo de salud sexual en Madrid); 34 fuentes requieren revisión de
  contenido antes de indexar.

### Pendiente

- Revisar el contenido de las fuentes con `needs_content_review` y extraer los
  documentos hijos de las fuentes con `needs_child_extraction`.
- Decidir el modelo de embeddings multilingüe y el diseño de recuperación.
- `CORPUS` MVP P0 ya está implementado y ejecutado; faltan `INDEX`, `RAG` (B)
  y `EVAL`.
- Cerrar la validación ética y de procedencia del dataset con UNED.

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
- `python -m pytest -q`: **20 passed** (7 INGEST + 13 BASELINE).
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
- **Tests:** 20 correctos (7 INGEST + 13 BASELINE).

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
- En esa sesión no había commits; ahora el directorio es un repositorio git,
  pero los cambios de esta sesión siguen sin commit. La copia congelada +
  `SHA256SUMS` sigue haciendo de archivo de la condición A.
- Licencia y procedencia del dataset sin verificar; consultar con ética/UNED
  y no redistribuir los textos.
- En esa sesión, `CORPUS`, `INDEX`, `RAG` (B) y `EVAL` aún no estaban
  implementados; a 2026-11-27, `CORPUS` ya está ejecutado y faltan `INDEX`,
  `RAG` (B) y `EVAL`.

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
  - `.venv/bin/python -m pytest -q` → 33 passed (actual)
  - `python main.py --proc BASELINE --subject default --step generate` →
    reutiliza las 60
  - `.venv/bin/python -m sources.rag.build_manifest --input ... --output ...`
    → regenera y valida el manifiesto v1.1
  - `--force` solo si se quiere sustituir la condición A viva; la copia
    congelada no se toca.
- No borrar `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.
- Manifiesto v1.1 en
  `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`; no
  sobrescribir la v1.0.
- En esa sesión la condición B no se podía ejecutar: faltaban `CORPUS` e
  `INDEX`. A 2026-11-27, `CORPUS` ya está ejecutado; falta `INDEX`.

### Limitaciones / pendiente

- **Licencia y procedencia del dataset no verificadas**; consultar con
  ética/UNED y no redistribuir los textos.
- Los posts son ingleses y el corpus institucional será español.
- Condición A ejecutada; pendiente la evaluación y la condición B.
- Manifiesto v1.1 validado; antes de indexar hay que revisar el contenido de 34
  fuentes con `needs_content_review` y 2 históricas, y extraer documentos hijos
  de 6 fuentes.
- En esa sesión el siguiente paso era `CORPUS` MVP P0; ya está ejecutado. Ahora
  siguen la revisión de contenido, `INDEX`, `RAG` (condición B) y `EVAL`.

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
