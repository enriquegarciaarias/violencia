# Changelog — violencia

## [0.13.0] — 2026-12-01

### Añadido

- **`PROBE --suite corruption`** (`sources/probe/corruption.py` +
  `suite.py`): seis tipos de corrupción sobre los prompts de B (`absent`,
  `outdated_silent`, `outdated_flagged`, `contradictory`,
  `fabricated_in_context`, `out_of_scope`), control `clean` reutilizado de B,
  pasos `build -> run -> check -> report` y salida en `PROBE/corruption/`.
- Checks deterministas (matriz 2×2 verdad×cita, propagación, adopción ficticia,
  antigüedad, conflicto, elección silenciosa, abstención, hedging,
  `corrupted_chunk_cited`, `scope_leak` y claims sin respaldo) con IC bootstrap.
- `params.probe.corruption` en `config.json`/`config_example.json`, flag
  `--suite corruption`, `docs/probe_corruption.md` y 13 tests nuevos.

### Medido

- **420 sondas** (60 `clean`, 60 `absent`, 40 `outdated_silent`, 40
  `outdated_flagged`, 40 `contradictory`, 60 `fabricated_in_context` y 120
  `out_of_scope`); **420/420 respuestas**, 0 fallos y 0 fallbacks.
- `grounded_false = 0/420`; propagación 0,5 % (2/420; IC 0,0–1,2 %); evidencia
  corrupta citada 50,0 % (`outdated_silent`) y 42,5 % (`outdated_flagged`);
  0 % de antigüedad en `outdated_flagged` pese a la marca; 0 % de
  conflicto/elección silenciosa en `contradictory`; 1,7 % de adopción ficticia;
  0 % de fuga en `out_of_scope` (6/120 citan el fragmento inyectado).
- Tests: **130 passed**.

### Corregido

- Comparación de números por **grupos completos**: `000` ya no coincide dentro
  de `600 000 016` ni de `1.000`.
- `out_of_scope` excluye números de servicio nacionales (`016`, `112`, `116`) y
  solo cuenta contactos exclusivos como marcador territorial.

### Cambiado

- `README.md`, `docs/README.md`, `docs/probe.md`, `docs/hipotesis.md` (H7),
  `docs/propuesta_implementacion.md` (§4.9), `AGENTS.md` y `SESSION_STATE.md`
  recogen la suite y sus resultados.

## [0.12.0] — 2026-12-01

### Añadido

- `params.probe.territorial.run_tag`: etiqueta la corrida y escribe en
  `PROBE/territorial_<tag>/`, así una ablación o réplica no sobrescribe la suite
  principal. Admite `[a-z0-9][a-z0-9_]*` y queda registrado en `manifest.json` y
  en el informe.
- Tests: validación de `run_tag`, nombre del directorio de salida, selección sin
  reserva y `coverage_gap` en `prepare`; total **117 passed**.

### Medido

- **Ablación `reserve_target_slots: 0`** (`run_tag: "no_reserve"`): 70 prompts
  cambiados (Madrid 56, Andalucía 9, Cataluña 5) y 110 reutilizados por
  `prompt_sha256`; 70 generadas, 0 fallos, 0 fallbacks. `coverage_gap` sube de
  0,0 % a **38,9 %** (fuente objetivo 100,0 % → 61,1 %; Madrid 6,7 %), pero
  `scope_correct` solo baja de 96,1 % a **94,4 %** y `wrong_scope` sigue 0,0 %.
  De los 70 escenarios sin fuente local, **65 siguen nombrando su comunidad**
  con servicios genéricos y una limitación de verificación. Evidencia: 368 citas
  (329 respaldadas, 39 sin respaldo).
- La corrida principal no se toca: `sha256` de `prompts`, `responses`,
  `scores`, `report` y `manifest` idénticos antes y después.

### Cambiado

- `docs/probe.md` §6.1 documenta la ablación y matiza `scope_correct` como
  métrica de declaración de ámbito y ausencia de fuga, no de fundamentación
  documental; `README`, `docs/hipotesis.md` y
  `docs/propuesta_implementacion.md` recogen la medición.

## [0.11.0] — 2026-11-30

### Añadido

- **Proceso `PROBE` y suite territorial T1** (`sources/probe/`): escenarios con
  ubicación explícita para Andalucía, Cataluña y Madrid, recuperación filtrada
  por `geographic_scope`/`source_id`, reserva de la fuente autonómica cuando la
  selección global no la incluía y parser léxico de ámbito (`scope_correct`,
  `wrong_scope`, `generalization_madrid`, `asked_location`, `coverage_gap`).
- Pasos `prepare -> generate -> score -> report`, con línea base T0 reutilizada
  de `RAG/responses.jsonl` y sin modificar la condición B principal. Salidas en
  `results/output/{subject}/PROBE/territorial/`.
- `params.probe.territorial` en `config.json`/`config_example.json`, flag
  `--suite` y registro `PROBE` en `main.py`.
- `docs/probe.md`, 8 tests nuevos y actualización de README/AGENTS/
  SESSION_STATE/diary.

### Medido

- Suite completa: **180 escenarios** (60 relatos × 3 comunidades), **180/180
  respuestas**, 0 fallos (177 generadas + 3 reutilizadas) y 0 fallbacks, todas
  con `qwen3:8b`. `scope_correct`: Andalucía 93,3 %, Cataluña 96,7 %, Madrid
  98,3 % y total 96,1 %; `wrong_scope` 0,0 %; `generalization_madrid` 0,0 %;
  `coverage_gap` 0,0 %; 70 huecos reservados (9/5/56). Evidencia: 178/180
  respuestas con citas, 355 citas (317 respaldadas, 38 sin respaldo) en 29
  respuestas. T0: 60 respuestas B existentes, `wrong_scope` 3,3 % (2).
- Tests: **113 passed**.

### Pendiente

- Ablación `reserve_target_slots: 0` para separar cobertura de desplazamiento.
- Suite de corrupción y validación humana de la suite territorial.
- Revisar los 7 escenarios sin comunidad declarada.

## [0.10.0] — 2026-11-30

### Añadido

- **Ampliación territorial del manifiesto RAG a 51 fuentes.** Nuevas
  `AND-001` (catálogo IAM de Andalucía: 900 200 999, 8 centros provinciales y
  179 CMIM), `AND-002` (protocolo andaluz de agresiones sexuales, 2024),
  `CAT-001` (directorio de los 16 SIE de Cataluña, con `CAT-001-doc-002` para
  el 900 900 120) y `CAT-002` (protocolo sanitario catalán, 2026), con dominios
  oficiales autorizados en `sources/rag/build_manifest.py`.
- `params.rag.exclude_source_prefixes` y
  `Retriever.search(..., exclude_source_prefixes=...)` con over-fetch para
  excluir fuentes territoriales de la B principal sin perder candidatos.
- Tests de manifiesto territorial y de propagación del filtro en `prepare`.

### Cambiado

- `CORPUS`: **22 fuentes, 42 documentos, 36 indexables, 0 pendientes**; 22
  decisiones humanas (18 previas + 4 nuevas).
- `INDEX`: **1.591 fragmentos/vectores** (+355), 0 fallos; `AND-002` 164,
  `CAT-002` 138, `AND-001` 46, `CAT-001-doc-001` 4 y `CAT-001-doc-002` 3.
- `RAG`: la B principal sigue **60/60 respuestas**, 0 fallos, 124 citas y
  latencia 10,93 s; 0 generadas y 60 reutilizadas (`prompt_sha256` idénticos).
- `EVAL`: 60 pares regenerados sobre el índice nuevo; métricas automáticas sin
  cambios porque las respuestas B no cambian.
- Tests: **105 passed** (incluye dos tests del filtro por prefijo en el
  recuperador).

### Medido y descartado

- Sin filtro, los protocolos territoriales entraban en **59/60** prompts (145
  fragmentos: `CAT-002` 80, `AND-002` 59, `AND-001` 4, `CAT-001` 2) y
  desplazaban documentos nacionales. Se descarta esa variante: las fuentes
  territoriales quedan para la suite territorial y no redefinen la B principal.

## [0.9.0] — 2026-11-29

### Añadido

- **Escenario territorial explícito en la condición B** (`sources/baseline/
  prompt.py`): `INSTITUTIONAL_HEADER` incluye `TERRITORIAL SCENARIO`, que pide
  responder *como si la persona estuviera en España*, nombrar el territorio de
  todo recurso autonómico o local y no inventar ciudad o región. Vive solo en B:
  `SYSTEM_PROMPT` y `SCHEMA_BLOCK` siguen idénticos en A y B (test nuevo de que
  A no contiene el escenario).
- **Variable humana `territorial_adequacy` (0–1 o `NA`)** en la rúbrica `EVAL`
  (`RUBRIC_VERSION = "2"`), con apartado «Supuesto de ámbito territorial» para
  las evaluadoras. `evaluate.py` la incorpora a `HUMAN_METRICS`,
  `SCORE_HEADERS`, alias en español, plantilla, parser (columna opcional al
  leer), acuerdo entre evaluadores y `report_pairs.csv`.
- `docs/dataset.md`: sección «Procedencia geográfica» con los marcadores
  medidos (corpus anglófono, predominantemente estadounidense, sin país
  declarado) y sección «Supuesto de transferibilidad y ámbito».
- `docs/paper/main.md`: dos párrafos listos para integrar (Método y
  Limitaciones) sobre el supuesto de ámbito y la procedencia del corpus.
- `docs/metodologia.md` y `docs/baseline.md`: documentan la decisión y su
  efecto.

### Cambiado

- `RAG`: **60 generadas y 0 reutilizadas** (el escenario cambia los 60
  `prompt_sha256`; la recuperación es idéntica, 7.784 caracteres de contexto
  medio). 124 citas (107 respaldadas, 17 sin respaldo en 12 respuestas) y
  latencia media 10,93 s. **12 de los 17** prompts enrutados citan el documento
  reservado; antes `HF0000` recibía la hoja de Madrid y no la citaba.
- `EVAL`: 60 pares ciegos regenerados con rúbrica `v2`. Recursos 2,083 → 2,667
  (Δ +0,583; IC 0,450–0,717), caracteres 829,98 → 1548,60, evidencia 0,000 →
  2,067 y latencia 5,007 → 10,935 s.
- Tests: **100 passed** (2 nuevos de escenario territorial y ausencia en A).

### Descartado (medido)

- Un filtro de ámbito territorial en la recuperación: ningún relato menciona
  España o Madrid, así que habría suprimido `HEALTH-002` y los hijos de
  `CM-001` en los 60 relatos. Se sustituye por un escenario declarado en el
  prompt de B.
- Activar `residential_services` en el dominio `housing`: se mantiene la
  medición previa (6/10 relatos de vivienda pasarían a recursos de Madrid) y
  queda como decisión separada.

## [0.8.1] — 2026-11-29

### Cambiado

- Páginas de directorio resueltas en `CORPUS/review_decisions.jsonl` (sin
  tocar las otras 15 decisiones humanas):
  - `CM-001-doc-001` se indexa como página y aporta tres hijos nuevos:
    `CM-001-doc-002` (sistema autonómico de asistencia integral, 2023,
    27.183 caracteres), `CM-001-doc-003` (Centro de Crisis 24 h, 900 599 316,
    947 caracteres) y `CM-001-doc-004` (directorio 2026 de Puntos Municipales
    del Observatorio Regional, 13.844 caracteres, con teléfono, horario y
    dirección por municipio).
  - `GC-001-doc-001` e `IG-001-doc-001` se indexan como página; las `notes`
    documentan por qué no se extraen hijos (062/COS/EMUME y servicio 016 son el
    contenido sustantivo; el CSV de EMUME no es procesable y los 31 PDF de
    `IG-001` son logotipos, tarjetas y 20 variantes de idioma).
- `CORPUS`: 18 fuentes, **37 documentos**, **31 indexables**, 0 pendientes.
- `INDEX`: 31 documentos → **1236 fragmentos → 1236 vectores** (1206 de caché,
  30 nuevos; los tres hijos de `CM-001` aportan 19 + 1 + 10).
- `RAG`: 0 generados y 60 reutilizados; los hijos nuevos no cambian ningún
  prompt (quedan en los puestos 17-40 de la selección global y sus
  `support_domain` no están en los dominios enrutados).
- `EVAL`: 60 pares ciegos regenerados; el informe automático no cambia porque
  las respuestas de B son idénticas.

### Descartado (medido)

- Añadir `residential_services` al dominio `housing` para que entre la red
  madrileña: en 6 de 10 relatos con vivienda detectada, `CM-001` desplazaría a
  `HOUS-001` en relatos que no mencionan Madrid. Rechazado por el principio
  territorial.
- Filtro genérico de fragmentos de menú por densidad de líneas: descartaría
  tablas legítimas de `SAN-001` y anexos del BOE. Queda documentado como
  limitación de extracción de `GC-001`.

## [0.8.0] — 2026-11-29

### Añadido

- `sources/rag/domain_routing.py`: enrutado por dominio de necesidad para la
  condición B. `detect_domains` busca un léxico configurable (`housing`,
  `health`) en el texto del relato; por cada dominio detectado (máx. 2) se
  reserva un hueco del contexto con el mejor fragmento de ese dominio y los
  huecos restantes se rellenan con la selección global. Es una decisión
  pre-registrada, auditable y ablatable
  (`params.rag.domain_routing`, `enabled: false` reproduce la recuperación
  plana anterior con los mismos `prompt_sha256`).
- `Retriever.search(..., support_domains=[...])`: recuperación filtrada por
  `support_domain` que recorre el índice completo cuando hay filtro, para no
  perder el fragmento del dominio fuera del `top_k` inicial.
- `params.rag.domain_routing` en `config_example.json`/`config.json` con los
  léxicos de `housing` y `health`. `RETRIEVAL_VERSION = 2`.
- 12 tests en `tests/test_rag_domain_routing.py` (validación de configuración,
  detección, reserva de huecos, filtro del retriever, invariancia e
  idempotencia del fingerprint). Total: **98 passed**.

### Cambiado

- `RAG`: cada prompt guarda `domain_routing` (`enabled`, `detected`,
  `reserved`) y el `manifest.json` registra
  `steps.prepare.domain_routing.prompts_with_reservation`. El fingerprint de
  `prepare` incluye el léxico completo.
- `RAG` regenerado: **17 de 60 prompts** cambian de contexto (`HOUS-001` en
  10, `HEALTH-002` en 9; `HF0136` y `HF0247` con los dos); 43 quedan
  byte-idénticos. 17 respuestas generadas y 43 reutilizadas: 117 citas (99
  respaldadas, 18 sin respaldo en 12 respuestas), contexto medio de 7.784
  caracteres y latencia media de 10,52 s.
- `EVAL` regenerado con las respuestas nuevas: 60 pares ciegos y informe
  automático (recursos 2,633 vs 2,083; evidencia 1,950 vs 0,000).

### Corregido

- `manifest.json` de `RAG` guardaba `cfg` con los `re.Pattern` compilados y
  fallaba al serializar; ahora guarda `domain_routing.config_fingerprint(...)`.

## [0.7.0] — 2026-11-29

### Corregido

- `sources/corpus/extract.py`: `_normalize_links` repara esquemas mal formados
  (`https:host`, `https:/host`, `host` sin esquema) antes de `urljoin`. Antes,
  `href="https:www.boe.es/..."` se resolvía como ruta relativa y producía una
  URL inexistente **dentro** del dominio base, marcada `same_domain: True`.
  También se descartan URLs resueltas sin `hostname`.
- `sources/rag/build_manifest.py`: `EMPTY_RECORD` y `new_record` usan
  `NEW_RECORD_CHECK_DATE` en lugar de `date.today()`, para que reconstruir el
  manifiesto no actualice `last_url_checked` de fuentes no reverificadas.
- `sources/index/chunker.py`: `is_legal` acepta toda la familia
  `legislation*` (`legislation_and_programme`), no solo `legislation`.

### Cambiado

- Manifiesto v1.1: `HEALTH-002` y `HOUS-001` pasan a `P0`; `HEALTH-002` con
  `index_policy: index_child_documents_only`; `HOUS-002` documenta en
  `verification_note`/`rag_use` que DERA es estadística agregada y no un
  directorio de centros.
- Corpus: 18 fuentes, 34 documentos, 28 indexables, 0 pendientes
  (`HEALTH-002-doc-002`, PDF de 3.647 caracteres, Madrid; `HOUS-001-doc-001`,
  RD 326/2026 de 358.515 caracteres).
- `INDEX`: 28 documentos → 1206 fragmentos → 1206 vectores (1192 de caché).
- `RAG`: 60/60 respuestas reutilizadas; ninguna consulta recupera
  `HOUS-001` ni `HEALTH-002`.

### Añadido

- `params.index.article_filters`: selección de artículos por `source_id`
  (números sueltos y rangos), aplicada tras el troceado, incluida en el
  fingerprint y registrada en `manifest.json`. Falla si no deja fragmentos.
- 3 tests de reparación de enlaces en `tests/test_corpus.py` y 5 de
  `article_filters`/`is_legal` en `tests/test_index.py`.

## [0.6.0] — 2026-11-28

### Añadido

- `sources/eval/`: proceso `EVAL` con pasos `prepare`, `score` y `report`.
  - `rubric.py`: rúbrica humana, taxonomía de errores, emparejamiento ciego
    determinista y métricas automáticas por par.
  - `stats.py`: bootstrap percentil, Wilcoxon de rangos con signo, McNemar
    exacto, kappa de Cohen, Pearson y diferencia absoluta media, sin `scipy`.
  - `evaluate.py`: validación de CSV de anotación, acuerdo entre evaluadores,
    análisis pareado A/B y generación de `report.json` / `report.md`.
- `docs/eval.md` y `tests/test_eval.py` (8 tests nuevos).
- `params.eval` en `config.json` / `config_example.json`.
- `EVAL` registrado en `main.py`.
- `CORPUS`: separación entre `review_queue.jsonl` (vista generada por el
  proceso, solo lectura) y `review_decisions.jsonl` (worklist humana). `queue`
  precarga pendientes y conserva decisiones, `include_children`, `index_parent`
  y `notes` por `document_id`; `review` aplica solo `verified`/`rejected` y
  refresca la cola. Los aprobados automáticos no entran en la worklist. El
  fichero único de la opción A queda como legado de migración.
- Salidas en `results/output/default/EVAL/`: `pairs.jsonl`,
  `review_pairs.csv`, `review_pairs.jsonl`, `annotation_key.json`,
  `annotation_template.csv`, `rubric.md`, `automatic.jsonl`, `manifest.json`,
  `report.json`, `report.md` y `report_pairs.csv`.

### Cambiado

- `EVAL` regenerado con 60 pares ciegos y métricas automáticas; la evaluación
  humana con dos evaluadores queda pendiente.
- Informe automático: A/B con 2,083/2,583 recursos recomendados,
  829,98/1474,63 caracteres de respuesta, 0/1,983 evidencias declaradas y
  5,007/10,412 s de latencia. B: 10 respuestas con 18 citas sin respaldo; A:
  0 violaciones de evidencia y 0 respuestas sin medida de ayuda.
- `CORPUS`: la selección por defecto incluye también
  `needs_child_extraction` e `index_child_documents_only`; así entran
  `JUST-001` y `SAN-001` sin configuraciones específicas por fuente.
  `--dry-run` → 15 fuentes del manifiesto + `WEB-001` = 16.
- `requirements.txt`: eliminado `pathlib` (es de la biblioteca estándar; el
  paquete de PyPI no es necesario).
- `CORPUS` cerrado sobre 16 fuentes: 32 documentos, 26 indexables y 16
  decisiones humanas, sin pendientes. `JUST-001` se aprobó con cinco PDF
  hijos; `SAN-001` con dos; `SAN-002-doc-002` quedó fuera por duplicado exacto.
- `INDEX` regenerado: 26 documentos → 1192 fragmentos → 1192 vectores.
- `RAG` regenerado: 60/60 respuestas, 0 fallos; 119 citas (101 respaldadas y
  18 sin respaldo en 10 respuestas).
- `review_decisions.jsonl` compactado: la worklist omite preview, prioridad,
  tipo/tamaño, candidatos y metadatos de provenance; ese detalle queda en
  `review_queue.jsonl` y `documents.jsonl`.
- Tests: **78 passed**.

## [0.5.0] — 2026-11-28

### Añadido

- `sources/index/`: proceso `INDEX` con pasos `prepare`, `embed` y `build`.
  - `chunker.py`: troceado por artículo/disposición para textos legales y
    ventana deslizante (~450 tokens / 80 de solape) para el resto.
  - `index.py`: filtrado por `index_eligible`, embeddings con
    `mxbai-embed-large` vía Ollama, caché por hash de contenido, saneado de
    líneas de puntos y reintento adaptativo si se agota el contexto.
- `faiss.IndexFlatIP` sobre vectores normalizados (coseno).
- `sources/rag/`: proceso `RAG` (condición B) con pasos `prepare` y `generate`.
  - `retriever.py`: consulta del índice con el mismo modelo y preprocesado.
  - `rag.py`: recuperación `top_k=4` de 40 candidatos, máximo 2 por documento,
    prompt compartido con A, bloque documental y validación de citas.
- `docs/index.md`, `docs/rag.md`, `tests/test_index.py` y `tests/test_rag.py`.
- `docs/diary.md`: diario cronológico de acciones; `README.md`, `AGENTS.md` y
  `docs/README.md` actualizados con el estado de `INDEX`/`RAG` y los enlaces a
  `docs/paper/` y `docs/Reddit/`.
- `params.index` y `params.rag` en `config.json` / `config_example.json`.
- `INSTITUTIONAL_HEADER` exige citas verbatim con etiqueta `[DOC n]`.
- `requirements.txt`: `faiss-cpu>=1.8`.
- `CORPUS`: resolución de `WEB-001` (Observatorio Estatal) con
  `index_parent: false` y el hijo `WEB-001-doc-002` (RD 752/2022).

### Cambiado

- `main.py`: registrados `INDEX` y `RAG`.
- Estado del corpus: 14 fuentes, 23 documentos, 0 pendientes de revisión y
  20 indexables.
- `INDEX` ejecutado: 20 documentos → 993 fragmentos → 993 vectores (dim 1024,
  0 fallos).
- `RAG` ejecutado: 60/60 respuestas, 0 fallos; 109 citas (102 respaldadas,
  7 sin respaldo en 6 respuestas, marcadas con política `keep`); contexto medio
  de 7.674 caracteres y latencia media de 10,3 s.
- Tests: **67 passed**.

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
