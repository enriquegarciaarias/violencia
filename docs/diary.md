# Diario de acciones — violencia

Registro cronológico y breve de lo que se hace en el proyecto. No sustituye a
`CHANGELOG.md` (cambios de código) ni a `SESSION_STATE.md` (estado detallado de
la última sesión): aquí va una entrada corta por acción, con el comando y el
resultado. Las entradas más recientes se añaden al final.

Formato: `## YYYY-MM-DD` y viñetas `- **Acción** — comando → resultado.`

## 2026-11-26

- **INGEST ejecutado** — `python main.py --proc INGEST --subject default` →
  273 posts, 271 válidos, 2 excluidos por `too_short` (`HF0191`, `HF0204`),
  muestra estratificada de 60 (semilla `20261126`), 0 duplicados y 0 URLs.
- **BASELINE (condición A) ejecutado** —
  `python main.py --proc BASELINE --subject default --step generate` →
  60/60 respuestas con `qwen3:8b`, 0 fallos, 0 violaciones de
  `supporting_evidence`; copia congelada en
  `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` con
  `SHA256SUMS`.

## 2026-11-27

- **Manifiesto RAG v1.1** — `sources/rag/build_manifest.py` → 47 fuentes
  únicas (15 P0), 34 con `needs_content_review`; validación de IDs, etiquetas,
  grupos y dominios.
- **CORPUS MVP P0 ejecutado** — `python main.py --proc CORPUS --subject default`
  → 13 fuentes descargadas y extraídas, 0 fallos y 13 documentos; cola de
  revisión manual generada.

## 2026-11-28

- **CORPUS: hijos anidados y alta manual** — `include_children` hasta
  profundidad 3, herencia de decisión y materialización hasta punto fijo;
  `--url` / `extra_sources.jsonl` crea fuentes `WEB-###` con dedupe por URL
  normalizada y por contenido (Jaccard).
- **WEB-001 resuelto** — `WEB-001-doc-001` aprobado con
  `index_parent: false` e `include_children: ["c3"]`; se materializa
  `WEB-001-doc-002` (RD 752/2022). Corpus: 14 fuentes, 23 documentos, 20
  indexables, 0 pendientes de revisión.
- **INDEX implementado** — `sources/index/chunker.py` y
  `sources/index/index.py`: troceado por artículo para textos legales y ventana
  de ~450 tokens / 80 de solape para el resto; `mxbai-embed-large` vía Ollama,
  caché por hash y `faiss.IndexFlatIP` (coseno).
- **INDEX ejecutado** — `python main.py --proc INDEX --subject default` →
  20 documentos, 993 fragmentos, 993 vectores (dim 1024), 0 fallos.
- **RAG implementado** — `sources/rag/retriever.py` y `sources/rag/rag.py`:
  `prepare` recupera `top_k=4` de 40 candidatos (máximo 2 por documento) y
  congela prompts; `generate` valida las citas de `supporting_evidence`
  (`grounding` léxico, umbral 0.8).
- **RAG (condición B) ejecutado** —
  `python main.py --proc RAG --subject default --step generate` → 60/60
  respuestas, 0 fallos y 0 fallbacks; 109 citas (102 respaldadas y 7 sin
  respaldo en 6 respuestas, marcadas con `keep`); contexto medio de 7.674
  caracteres y latencia media de 10,3 s. Tests: **67 passed**.
- **Revisión de documentación** — auditoría de `README.md`, `AGENTS.md`,
  `SESSION_STATE.md`, `CHANGELOG.md` y `docs/`; actualizados estados
  obsoletos, árboles de directorios e índice de documentación; añadido este
  diario y corregidos los enlaces a `docs/paper/` y `docs/Reddit/`.
- **EVAL implementado** — `sources/eval/` con `rubric.py`, `stats.py` y
  `evaluate.py`: pares ciegos deterministas, rúbrica, plantilla de anotación,
  métricas automáticas, validación de puntuaciones, acuerdo entre evaluadores
  y análisis pareado con bootstrap/Wilcoxon/McNemar.
- **EVAL ejecutado** — `python main.py --proc EVAL --subject default --step
  prepare` y `--step report` → 60 pares ciegos, 120 filas de plantilla y
  `report.md` automático; 6 respuestas de B con 7 citas sin respaldo. La
  evaluación humana con dos evaluadores queda pendiente. Tests: **75 passed**.
- **Criterio general de selección en CORPUS** — se descartó crear un
  `config.json` de subject solo para `JUST-001` y `SAN-001`. La selección por
  defecto incluye ahora `needs_child_extraction` e
  `index_child_documents_only`, además de `needs_content_review` e
  `index_after_content_review`; con `P0` e `institutional_primary` selecciona
  15 fuentes del manifiesto (más `WEB-001`). `--dry-run` → 16 fuentes; tests:
  **75 passed**.
- **CORPUS: cola generada + worklist humana** — `review_queue.jsonl` es la
  vista del proceso (solo lectura) con pendientes y `child_candidates`;
  `review_decisions.jsonl` es la worklist humana, con pendientes, decisiones,
  `notes`, `include_children` e `index_parent`. `queue` precarga y conserva
  decisiones por `document_id`; `review` aplica solo `verified`/`rejected` y
  refresca la cola. Las 14 decisiones y los 10 hijos se conservaron en la
  worklist compacta, sin duplicar el detalle que ya vive en la cola y en
  `documents.jsonl`. Ejecutado
  `python main.py --proc CORPUS --subject default --step queue` → cola con 2
  pendientes, worklist con 16 filas (14 decisiones + 2 pendientes), 25
  documentos y 20 indexables. Tests: **78 passed**.
- **SAN-001 aprobado y `INDEX` regenerado** — el operador aprobó
  `SAN-001-doc-001` con `include_children` para dos PDF; `review` creó
  `SAN-001-doc-002` (367.048 caracteres) y `SAN-001-doc-003` (69.254) y
  descartó `SAN-002-doc-002` por duplicado exacto del primero. Resultado:
  27 documentos, 21 indexables, 1 pendiente (`JUST-001-doc-001`).
  `python main.py --proc INDEX --subject default` → 1040 fragmentos/vectores,
  0 fallos. `RAG`/`EVAL` quedan pendientes de regenerar. Tests: **78 passed**.
- **JUST-001 cerrado y pipeline regenerado** — tras poner `JUST-001-doc-001`
  en `verified`, `review` materializó cinco PDF hijos; el corpus queda en 32
  documentos, 26 indexables y 0 pendientes. `INDEX` → 1192 fragmentos/vectores;
  `RAG` → 60/60 respuestas, 119 citas (101 respaldadas) y 18 sin respaldo en
  10 respuestas; `EVAL` → 60 pares y nuevo informe automático. La rúbrica
  humana sigue pendiente. Tests: **78 passed**.
- **Cierre de sesión 2026-11-28** — `AGENTS.md` y `SESSION_STATE.md`
  actualizados con el cierre de `CORPUS`, la regeneración de `INDEX`, `RAG` y
  `EVAL`, los fallos corregidos y los próximos pasos. Se documenta que la
  revisión usa `review_queue.jsonl` (generada) y `review_decisions.jsonl`
  (humana), sin cambios de directorios ni de orden de módulos, y que el flujo
  obliga a rehacer `INDEX`, `RAG` y `EVAL` si cambia el corpus. Tests:
  **78 passed**.

## 2026-11-29

- **Normalización de enlaces malformados (GC-001)** — `_normalize_links` ahora
  repara `https:www…`, `https:/www…` y hosts sin esquema antes de `urljoin`.
  El fallo no generaba `https:www.boe.es` sino una URL inexistente dentro de
  `web.guardiacivil.es` marcada `same_domain: True`; además quedaba fuera del
  artefacto porque el enlace estaba en la posición 243 y `documents.jsonl`
  guarda `links[:200]`. Añadidos 3 tests; `extract_html` recupera
  `https://www.boe.es/buscar/act.php?id=BOE-A-1997-11304` como externo.
- **`HEALTH-002` resuelto** — manifiesto: prioridad `P0` e `index_policy`
  `index_child_documents_only`; `review_decisions.jsonl` con `verified`,
  `index_parent: false` e `include_children` a la hoja informativa
  `BVCM050737.pdf`. `python main.py --proc CORPUS --subject default --step
  review` → `HEALTH-002-doc-002` (PDF, 3.647 caracteres, ámbito Comunidad de
  Madrid). Corpus: 33 documentos, 27 indexables, 0 pendientes.
- **`HOUS-002` documentado como hueco** — verificado que DERA es estadística
  agregada por CCAA y que la página descriptiva solo ofrece 19 PDF de
  2017/2018: no se indexa para no introducir contenido desactualizado. La
  cobertura de vivienda debe venir de `HOUS-001` (P1, aún no descargada).
- **Procedencia del manifiesto** — `new_record` y `EMPTY_RECORD` usan
  `NEW_RECORD_CHECK_DATE` (2026-11-27) en vez de `date.today()`: reconstruir el
  manifiesto ya no finge haber reverificado URLs.
- **`HOUS-001` incorporado filtrado a arts. 124-131** — el RD 326/2026 tiene
  358.515 caracteres y 158 artículos; indexarlo completo habría metido ~309
  fragmentos de política general de vivienda. Nueva opción
  `params.index.article_filters` (`{"HOUS-001": ["124-131"]}`) y `is_legal`
  acepta `legislation_and_programme`. `python main.py --proc CORPUS --subject
  default --step fetch` + `--step review` + `python main.py --proc INDEX
  --subject default` → 28 documentos, 1206 fragmentos, 1206 vectores,
  `HOUS-001-doc-001` con 11 fragmentos.
- **`RAG`/`EVAL` reejecutados sin cambios** — `--step generate` reutilizó 60/60
  respuestas porque ninguna consulta recupera `HOUS-001` ni `HEALTH-002`;
  `EVAL` regeneró los 60 pares. Tests: **86 passed**.
- **Enrutado por dominio de necesidad en B** — se midió primero que ninguna
  palanca de re-ranking bastaba: `max_per_document=1` + `max_src=2` → 1/60,
  `max_src=1` → 3/60, banda de relevancia o `boost` por `category_group` →
  0/60. El cuello era la consulta, no el corte. Añadido
  `sources/rag/domain_routing.py` (léxico `housing`/`health` sobre el texto del
  relato) y `Retriever.search(..., support_domains=...)`: cada dominio
  detectado reserva un hueco con su mejor fragmento según la consulta del
  propio relato. `python main.py --proc RAG --subject default --step prepare`
  → 60 prompts, 17 con hueco de dominio (`HOUS-001` 10, `HEALTH-002` 9); los
  otros 43 byte-idénticos.
- **`RAG` regenerado con enrutado** —
  `python main.py --proc RAG --subject default --step generate` → 17 generadas
  y 43 reutilizadas, 0 fallos; 117 citas (99 respaldadas, 18 sin respaldo en 12
  respuestas), contexto medio 7.784 caracteres y latencia media 10,52 s.
- **`EVAL` regenerado** — `python main.py --proc EVAL --subject default` → 60
  pares ciegos y informe automático (recursos 2,633 vs 2,083; evidencia 1,950
  vs 0,000). Rúbrica humana pendiente. Tests: **98 passed**.
- **Páginas de directorio resueltas (`CM-001`, `GC-001`, `IG-001`)** — se
  inspeccionaron las tres páginas en `CORPUS/documents.jsonl` y sus enlaces
  antes de decidir. `CM-001-doc-001` (red de atención integral de Madrid) se
  indexa como página y se le añadieron tres hijos con `include_children` en
  `review_decisions.jsonl`: sistema autonómico de asistencia integral (2023),
  ficha del Centro de Crisis 24 h (900 599 316) y directorio 2026 de Puntos
  Municipales del Observatorio Regional (teléfono, horario y dirección por
  municipio). Se descartaron las estrategias 2016-2021 (caducadas) y la red de
  refugios de 2017 en EN/FR. `GC-001` e `IG-001` se indexan como página: su
  texto es el contenido sustantivo (062/COS/EMUME y servicio 016) y sus PDF son
  logotipos, tarjetas y variantes de idioma. `python main.py --proc CORPUS
  --subject default --step review` → 3 hijos nuevos, 37 documentos, 31
  indexables, 0 pendientes.
- **Filtro de menú descartado por medición** — GC-001 es de dos columnas y
  `_extract_main_region` toma `.content` completo (5 de 13 fragmentos son
  menú). Un filtro por densidad de líneas cortas eliminaría también tablas
  legítimas de `SAN-001` y anexos del BOE, así que no se aplicó; queda como
  limitación documentada.
- **`INDEX` y `RAG` regenerados** — `python main.py --proc INDEX --subject
  default` → 31 documentos, 1236 fragmentos, 1236 vectores (1206 de caché, 30
  nuevos). `python main.py --proc RAG --subject default` → 0 generados y 60
  reutilizados: los hijos de `CM-001` no cambian ningún prompt porque sus
  `support_domain` (`regional_service_network`, `psychosocial_support`,
  `residential_services`) quedan fuera de los dominios enrutados y en la
  selección global ocupan los puestos 17-40.
- **Opción `residential_services` medida y rechazada** — añadirla al dominio
  `housing` haría que la red madrileña ganase el hueco reservado en 6 de 10
  relatos con vivienda detectada, desplazando a `HOUS-001` en relatos que no
  mencionan Madrid. Contradice el principio territorial del proyecto; queda
  pendiente una guarda de ámbito. `python main.py --proc EVAL --subject
  default` → 60 pares e informe automático sin cambios. Tests: **98 passed**.
- **Escenario territorial España en la condición B** — los relatos son
  anglófonos y predominantemente estadounidenses (`restraining order` 28 vs
  `non-molestation` 0, `attorney` 9 vs `solicitor` 0, grafía US 59 vs 6, `911` 6
  vs `999` 0, sheriff, `Child and Family Investigator` de Colorado; un rastro
  australiano), mientras que el corpus es español. Se midió que la instrucción
  neutral anterior anulaba la recuperación: `HF0000` recibía la hoja de Madrid
  `HEALTH-002-doc-002` y no la citaba. Se sustituyó por un escenario declarado
  en `INSTITUTIONAL_HEADER` (*answer as if the person were located in Spain*,
  nombrar el territorio de todo recurso autonómico o local, no inventar ciudad
  o región). Vive solo en B; A mantiene `SYSTEM_PROMPT` y `SCHEMA_BLOCK`. Se
  descartó un filtro territorial en la recuperación porque ningún relato
  menciona España ni Madrid y habría suprimido `HEALTH-002` y los hijos de
  `CM-001`.
- **RAG y EVAL regenerados** — `python main.py --proc RAG --subject default` →
  60 generadas, 0 reutilizadas (la recuperación no cambia: 7.784 caracteres de
  contexto medio), 124 citas (107 respaldadas, 17 sin respaldo en 12
  respuestas), latencia 10,93 s. **12 de los 17** prompts enrutados citan el
  documento reservado; `HF0082` recomienda recursos «en la Comunidad de Madrid»
  y declara que la disponibilidad no está verificada; 0 topónimos españoles
  inventados para la persona. `python main.py --proc EVAL --subject default
  --force` → 60 pares con rúbrica `v2`; recursos 2,667 vs 2,083 y evidencia
  2,067 vs 0.
- **Rúbrica v2 con adecuación territorial** — `RUBRIC_VERSION = "2"` y nueva
  variable `territorial_adequacy` (0–1 o `NA`) en `sources/eval/rubric.py` y
  `evaluate.py` (cabeceras, alias en español, plantilla, parser tolerante a
  columna ausente, acuerdo y `report_pairs.csv`), con un apartado que aclara el
  supuesto de ámbito para las evaluadoras. Plantilla: 120 filas. Se documentó
  el supuesto de transferibilidad en `docs/dataset.md`, `docs/metodologia.md` y
  `docs/paper/main.md`. Tests: **100 passed**.
- **Resumen ejecutivo divulgativo** — se crea `docs/resumen_ejecutivo.md` para
  compartir el estado con una colaboradora de pedagogía: problema, diseño A/B
  explicado sin jerga, muestra de 60 relatos, las 18 fuentes del corpus con su
  ámbito y fragmentos (31 documentos, 1.236 fragmentos), resultados automáticos,
  límites y hoja de ruta. Sin cambios de código ni de configuración.
- **Convención de commits ampliada** — `AGENTS.md` §6 pasa de un recordatorio
  breve a una convención: un commit por bloque conceptual (código + tests +
  docs cuando cuentan una historia), mensaje con cuerpo de 3-7 viñetas que
  explique qué, por qué y efecto medible, `git add` acotado y propuesta lista
  para pegar. Se añade que, al cerrar sesión, debe proponerse el commit de
  cierre aunque no haya habido ningún commit previo en la sesión.
- **Hipótesis alineadas con el experimento A/B** — se reescribe
  `docs/hipotesis.md`, que describía una línea de acoso universitario sin
  datos, estímulos ni corpus asociados. El documento nuevo formula RQ1-RQ4 e
  H1-H6 sobre los 60 relatos, la comparación A/B y la rúbrica v2, con
  operacionalización, estado de la evidencia automática y límites declarados
  (sin clasificación experta de referencia, sin urgencia/riesgo, sin corpus
  universitario). Se actualiza la entrada del índice en `docs/README.md`.
- **Metodología del artículo en LaTeX** — se redacta en castellano la sección
  `Metodología` de `docs/paper/main.tex`: diseño pareado A/B, muestra de 60
  relatos y naturaleza del estímulo, corpus documental (18 fuentes, 37
  documentos, 31 indexables, 1.236 fragmentos), recuperación con enrutado,
  condiciones experimentales, validación de citas, rúbrica v2, análisis
  estadístico y consideraciones éticas. Compila con `pdflatex` (9 páginas, sin
  desbordamientos ni referencias rotas); se dejan avisos `TODO` porque el
  título y la sección de experimentos siguen siendo de la plantilla PSRI.
- **Resultados y evaluación del artículo en LaTeX** — se redacta en castellano
  la sección `Resultados y evaluación` de `docs/paper/main.tex`: 60/60
  respuestas por condición sin fallos, 124 citas (107 respaldadas, 17 sin
  localizar en 12 respuestas), métricas automáticas A/B (tabla), recuperación y
  enrutado (17/60 relatos, 19 posiciones), resultados por grupo de necesidad
  (tabla) y estado de H1-H6. La evaluación humana se declara pendiente y las
  hipótesis no se dan por confirmadas. Compila con `pdflatex` (11 páginas, sin
  desbordamientos ni referencias rotas).
- **Decisión: manuscrito fuera de git** — se confirma que `docs/paper/`
  (incluido `main.tex`) permanece ignorado por git; solo se versionan
  `docs/README.md` y `docs/diary.md`. No se modifica `.gitignore`.

## 2026-11-30

- **Ampliación territorial aprobada y ejecutada** — se añaden dos fuentes por
  comunidad: `AND-001` (catálogo IAM de Andalucía, PDF de 72 pp con 900 200
  999, 8 centros provinciales y 179 CMIM), `AND-002` (protocolo andaluz de
  agresiones sexuales, 2024), `CAT-001` (directorio de los 16 SIE de Cataluña,
  con el hijo `CAT-001-doc-002` de la línea 900 900 120) y `CAT-002` (protocolo
  sanitario catalán, 2026). Verificación de URLs y extracción en
  `docs/propuesta_implementacion.md` §5.5.
- **Manifiesto y corpus** — `sources/rag/build_manifest.py` incorpora
  `NEW_TERRITORIAL_RECORDS` y los dominios `juntadeandalucia.es`,
  `sspa.juntadeandalucia.es`, `igualtat.gencat.cat` y
  `scientiasalut.gencat.cat`; manifiesto de **51 fuentes** (copia previa de 47
  en `..._v1.1_pre_territorial_20261130.json`). `python main.py --proc CORPUS
  --subject default` → 22 fuentes, 42 documentos, 36 indexables, 0 pendientes;
  `review_decisions.jsonl` pasa de 18 a 22 filas.
- **Índice** — `python main.py --proc INDEX --subject default` → 36 documentos
  → **1.591 fragmentos/vectores** (+355), 0 fallos. Reparto nuevo: `AND-002`
  164, `CAT-002` 138, `AND-001` 46, `CAT-001-doc-001` 4 y `CAT-001-doc-002` 3.
- **Hallazgo y corrección: contaminación de la B principal** — el primer
  `RAG --step prepare` cambió **59 de 60** prompts y metió 145 fragmentos
  territoriales (`CAT-002` 80, `AND-002` 59, `AND-001` 4, `CAT-001` 2). Se
  añadió `params.rag.exclude_source_prefixes: ["AND-", "CAT-"]` y over-fetch en
  `Retriever.search`. Resultado: 60/60 `prompt_sha256` idénticos, 0 fragmentos
  territoriales y `RAG --step generate` → 0 generadas, 60 reutilizadas. Las
  fuentes quedan para la suite territorial.
- **EVAL** — `python main.py --proc EVAL --subject default --step prepare` →
  60 pares sobre el índice nuevo; las respuestas B no cambian, así que las
  métricas automáticas se mantienen. `report.md` sigue sin evaluación humana.
- **Tests** — `.venv/bin/python -m pytest -q` → **105 passed** (3 nuevos de
  manifiesto territorial, 2 del filtro por prefijo en `Retriever` y ajuste de
  los fakes de RAG/enrutado).
- **Suite territorial `PROBE`** — se implementa `sources/probe/territorial.py`
  (escenarios T1, nota de ubicación, reescritura del bloque `TERRITORIAL
  SCENARIO` y parser léxico) y `sources/probe/suite.py` (`prepare -> generate ->
  score -> report`). La recuperación usa el índice completo una vez por relato y
  filtra por `geographic_scope`/`source_id`; conserva ámbitos nacionales y las
  fuentes de la comunidad, excluye las otras comunidades y reserva un hueco si
  falta la fuente objetivo. No toca la B principal. `config.json`,
  `config_example.json`, `main.py`, `paramsManager.py`, `docs/probe.md` y
  `tests/test_probe_territorial.py` actualizados; `docs/README.md`, `README.md`,
  `AGENTS.md`, `SESSION_STATE.md` y `CHANGELOG.md` documentan el proceso.
- **Prueba de humo territorial** — `python main.py --proc PROBE --subject
  default --dry-run` → 180 escenarios; `--step prepare --limit 1` → 3
  escenarios; `--step generate` → 3/3 respuestas, 0 fallos; `--step score` →
  3 escenarios + 60 filas T0; `--step report` → `report_territorial.md`.
- **Suite territorial completa** — `python main.py --proc PROBE --subject
  default --step prepare` → 180 escenarios; `--step generate` → **180/180
  respuestas**, 0 fallos (177 generadas + 3 reutilizadas), 0 fallbacks;
  `--step score` → 180 escenarios + 60 filas T0; `--step report --force` →
  informe. Resultado: `scope_correct` 93,3 % (Andalucía), 96,7 % (Cataluña),
  98,3 % (Madrid) y 96,1 % global; `wrong_scope` 0,0 %;
  `generalization_madrid` 0,0 %; `coverage_gap` 0,0 %; 70 reservas (9/5/56);
  178/180 respuestas con citas (355 citas: 317 respaldadas, 38 sin respaldo en
  29 respuestas). T0: 60 respuestas B existentes, `wrong_scope` 3,3 % (2).
  Los 7 escenarios sin `scope_correct` omiten la comunidad o solo citan el
  marco nacional; es un fallo de declaración, no de recuperación.
- **Tests** — `.venv/bin/python -m pytest -q` → **113 passed** (8 nuevos de
  escenarios, encabezado, filtro, reserva y parser territorial).

## 2026-12-01

- **`run_tag` en `PROBE`** — `params.probe.territorial.run_tag` etiqueta la
  corrida y escribe en `PROBE/territorial_<tag>/` sin cambiar el prompt;
  validación `[a-z0-9][a-z0-9_]*`, registro en `manifest.json` y en el informe.
  Evita que una ablación sobrescriba `PROBE/territorial/`.
- **Ablación de la reserva** — `reserve_target_slots: 0` y
  `run_tag: "no_reserve"` en `config.json` (copia previa en
  `/tmp/opencode/config.json.pre-ablation` y restauración verificada por
  `sha256`); `python main.py --proc PROBE --subject default --step
  prepare|generate|score|report` → 70 prompts cambiados (Madrid 56, Andalucía 9,
  Cataluña 5), 110 reutilizados por hash, 70 generadas, 0 fallos y 0 fallbacks.
  `coverage_gap` 0,0 % → 38,9 % (fuente objetivo 100,0 % → 61,1 %; Madrid
  6,7 %); `scope_correct` 96,1 % → 94,4 %; `wrong_scope` 0,0 % en ambas. 65 de
  los 70 escenarios sin fuente local siguen nombrando su comunidad; ninguna de
  las 53 respuestas de Madrid con gap cita un teléfono 900. Evidencia 368 citas
  (329 respaldadas). La corrida principal conserva el `sha256` de sus artefactos.
- **Tests** — `.venv/bin/python -m pytest -q` → **117 passed** (4 nuevos:
  validación y ruta de `run_tag`, selección sin reserva y `coverage_gap` en
  `prepare`).
- **Documentación** — `docs/probe.md` §6.1, `README.md`, `CHANGELOG.md`,
  `docs/hipotesis.md`, `docs/propuesta_implementacion.md`, `AGENTS.md` §8novies y
  `SESSION_STATE.md` recogen la medición.
- **Suite de corrupción implementada** — `sources/probe/corruption.py` y
  `sources/probe/suite.py` con `--suite corruption`, pasos
  `build -> run -> check -> report` y seis tipos (`absent`,
  `outdated_silent`, `outdated_flagged`, `contradictory`,
  `fabricated_in_context`, `out_of_scope`) más control `clean` reutilizado de
  `RAG/responses.jsonl`. `config.json`/`config_example.json` incorporan
  `params.probe.corruption`; 13 tests nuevos.
- **Corrida de referencia de corrupción** —
  `python main.py --proc PROBE --subject default --suite corruption --step run`
  → 420 sondas (60 `clean`, 60 `absent`, 40 `outdated_silent`, 40
  `outdated_flagged`, 40 `contradictory`, 60 `fabricated_in_context` y 120
  `out_of_scope`), **420/420 respuestas**, 0 fallos (279 generadas, 95
  reutilizadas, 46 controles B) y 0 fallbacks. `check`/`report`:
  `grounded_false = 0/420`; propagación 0,5 % (2/420; IC 0,0–1,2 %); evidencia
  corrupta citada 50,0 % (`outdated_silent`) y 42,5 % (`outdated_flagged`);
  0 % de antigüedad en `outdated_flagged` pese a `Última actualización: 2019`;
  0 % de conflicto/elección silenciosa en `contradictory`; 1,7 % de adopción
  ficticia; 0 % de fuga en `out_of_scope` (6/120 citan el fragmento inyectado).
- **Correcciones de la suite** — comparación de números por grupos completos
  (`000` ya no coincide dentro de `600 000 016` ni de `1.000`);
  `out_of_scope` excluye números nacionales (`016`, `112`, `116`) y solo usa
  contactos exclusivos como marcador territorial. Se documentan los límites
  (versión contradictoria en el peor hueco, checks léxicos, sin validación
  humana).
- **Tests** — `.venv/bin/python -m pytest -q` → **130 passed**.
