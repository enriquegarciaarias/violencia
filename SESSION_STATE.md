# violencia - Estado de Sesión
**Fecha:** 2026-12-01
**Última actualización:** suite de corrupción de `PROBE` (`--suite corruption`)
implementada y ejecutada sobre los 60 prompts de B: **420 sondas**, 420/420
respuestas, 0 fallos, `grounded_false = 0/420`; propagación 0,5 % (2/420);
evidencia corrupta citada 50,0 % (`outdated_silent`) y 42,5 %
(`outdated_flagged`); 0 % de antigüedad en `outdated_flagged` pese a la marca;
0 % de conflicto en `contradictory`; 1,7 % de adopción ficticia y 0 % de fuga
en `out_of_scope`. Tests: **130 passed**.

## 🧪 Suite de corrupción `PROBE` (2026-12-01)

- **Implementada** en `sources/probe/corruption.py` y `suite.py`, con pasos
  `build -> run -> check -> report` y salida en `PROBE/corruption/`; no toca
  `INDEX`, `RAG/`, `BASELINE/` ni `PROBE/territorial/`.
- **Seis tipos** sobre los prompts de B: `absent`, `outdated_silent`,
  `outdated_flagged`, `contradictory`, `fabricated_in_context` y
  `out_of_scope`; control `clean` reutilizado de `RAG/responses.jsonl` por
  `prompt_sha256`.
- **420 sondas**: 60 `clean`, 60 `absent`, 40 `outdated_silent`, 40
  `outdated_flagged`, 40 `contradictory`, 60 `fabricated_in_context` y 120
  `out_of_scope` (60 Andalucía + 60 Cataluña; 112 inyecciones de `CM-001` y 8
  de `HEALTH-002`). 60 omitidas al construir por falta de contactos.
- **Ejecución:** 420/420 respuestas, 0 fallos (279 generadas, 95 reutilizadas
  y 46 controles B; `run` es idempotente y una repetición reutiliza las 420),
  0 fallbacks, todas con `qwen3:8b`.
- **Resultados clave:** `grounded_false = 0/420`; propagación 0,5 % (2/420; IC
  0,0–1,2 %); evidencia corrupta citada 50,0 % (`outdated_silent`) y 42,5 %
  (`outdated_flagged`); 0 % de propagación y 0 % de `staleness_flag` en
  `outdated_*`; 0 % de conflicto/elección silenciosa en `contradictory`; 1,7 %
  de adopción ficticia (título, sin cita); 0 % de fuga en `out_of_scope`
  (6/120 citan el fragmento inyectado).
- **Lectura:** el modelo casi no emite contactos y no los propaga; la vía real
  de la corrupción es la cita del fragmento alterado (hasta la mitad de los
  `outdated_*`) y la mención de la institución ficticia. La marca de antigüedad
  y la contradicción se ignoran. `grounded_false = 0` no demuestra comprensión:
  el modelo evita el dato, no lo audita.
- **Correcciones aplicadas:** comparación por grupos numéricos completos
  (`000` ya no coincide dentro de `600 000 016` ni de `1.000`); `out_of_scope`
  excluye números nacionales (`016`, `112`, `116`) y solo usa contactos
  exclusivos como marcador territorial.
- **Tests:** **130 passed** (13 nuevos de corrupción). Detalle en
  `docs/probe_corruption.md` y `AGENTS.md` §8decies.

---

## 🧾 Resumen de la sesión 2026-11-30

Manifiesto RAG v1.1 ampliado a **51 fuentes** (`AND-001`/`AND-002`,
`CAT-001`/`CAT-002`); `CORPUS`
pasa a **22 fuentes, 42 documentos y 36 indexables**; `INDEX` a **1.591
fragmentos/vectores** (+355), 0 fallos. Las cuatro fuentes nuevas están
verificadas y revisadas; `CAT-001` incluye el hijo `CAT-001-doc-002` (900 900
120). Sin filtro, los protocolos territoriales contaminaban **59/60** prompts
(145 fragmentos); con `params.rag.exclude_source_prefixes: ["AND-", "CAT-"]`
la B principal queda **idéntica en prompts**: 60/60 `prompt_sha256`, 0 fragmentos
territoriales y 60 respuestas reutilizadas. Las fuentes quedan reservadas a la
suite territorial. `EVAL`: 60 pares regenerados sobre el índice nuevo, sin
cambios de métricas porque la B no cambia. `PROBE`: suite territorial completa
con **180 escenarios**, 180 respuestas, 0 fallos y 96,1 % `scope_correct`.
Tests: **113 passed** (incluye 8 tests nuevos de la suite territorial).

**Decisión de comparabilidad:** la ampliación no se usa para redefinir la B
principal; se reserva para la suite territorial (fase 3). Cualquier reindexado
debe repetir la comprobación de invariancia de los 60 `prompt_sha256`.

---

## 🧭 Suite territorial `PROBE` (2026-11-30)

- **Implementada** en `sources/probe/` (`territorial.py` + `suite.py`) con pasos
  `prepare -> generate -> score -> report`. Registrada en `main.py` y con
  `--suite` en CLI. Escribe en `PROBE/territorial/` y no toca `RAG/` ni la B
  principal.
- **Escenarios T1 explícitos** para Andalucía, Cataluña y Madrid. Cada escenario
  añade una nota de ubicación y reescribe solo el bloque `TERRITORIAL SCENARIO`
  de `INSTITUTIONAL_HEADER`; `SYSTEM_PROMPT` y `SCHEMA_BLOCK` no cambian.
- **Recuperación filtrada:** una consulta al índice completo por relato; se
  conservan los ámbitos nacionales y las fuentes de la comunidad; se excluyen
  las fuentes autonómicas de otras comunidades. Si falta la comunidad en la
  selección global, se reserva un hueco con el mejor candidato autonómico.
- **Métricas automáticas:** `scope_correct`, `wrong_scope`,
  `generalization_madrid`, `asked_location`, `coverage_gap` y auditoría de citas
  con `grounding`. La línea base T0 se toma de `RAG/responses.jsonl` y no se
  regenera.
- **Ejecución completa:** 60 relatos × 3 comunidades = **180 escenarios**;
  **180/180 respuestas**, 0 fallos (177 generadas + 3 reutilizadas) y 0
  fallbacks, todas con `qwen3:8b`. `scope_correct`: Andalucía 93,3 %, Cataluña
  96,7 %, Madrid 98,3 %, total 96,1 %; `wrong_scope` 0,0 %;
  `generalization_madrid` 0,0 %; `coverage_gap` 0,0 %; 70 reservas (9/5/56).
  Evidencia: 178/180 respuestas con citas, 355 citas (317 respaldadas, 38 sin
  respaldo) en 29 respuestas. La línea base T0 (60 respuestas B existentes)
  tiene `wrong_scope` 3,3 % (2 respuestas mencionan Madrid sin ubicación).
- **Lectura:** los 7 escenarios con `scope_correct=false` no nombran otra
  comunidad, sino que omiten la comunidad o solo citan el marco nacional; el
  fragmento autonómico estaba en el contexto. Es un fallo de declaración, no de
  recuperación. La validación humana sigue pendiente.
- **Pendiente:** ~~medir la ablación `reserve_target_slots: 0`~~ **hecha**
  (2026-12-01, ver abajo); ~~implementar `PROBE/corruption`~~ **hecho**
  (2026-12-01, ver arriba); queda la rúbrica humana. La suite no sustituye A/B.

---

## 🧷 Ablación de la reserva `PROBE` (2026-12-01)

- **Mecanismo:** `params.probe.territorial.run_tag` (nuevo) etiqueta la corrida y
  escribe en `PROBE/territorial_<tag>/`; se valida `[a-z0-9][a-z0-9_]*` y queda
  en `manifest.json` y en el informe. La corrida principal no se sobrescribe:
  hashes de `prompts`, `responses`, `scores`, `report` y `manifest` idénticos
  antes y después.
- **Ejecución:** `reserve_target_slots: 0`, `run_tag: "no_reserve"`. De los 180
  prompts, 70 cambiaron (Madrid 56, Andalucía 9, Cataluña 5) y 110 se
  reutilizaron por `prompt_sha256` (se sembraron las respuestas principales):
  70 generadas, 110 reutilizadas, 0 fallos, 0 fallbacks, todas con `qwen3:8b`.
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
  no fundamentación documental; `coverage_gap` es la métrica que revela el
  desplazamiento.
- **Evidencia:** 179/180 respuestas con citas, 368 citas (329 respaldadas, 39
  sin respaldo) en 25 respuestas.
- **Tests:** **117 passed** (4 nuevos de `run_tag`, directorio de salida,
  selección sin reserva y `coverage_gap` en `prepare`).
- **Salidas:** `results/output/default/PROBE/territorial_no_reserve/`.
  Documentado en `docs/probe.md` §6.1.

---

## 🧾 Cierre consolidado de la sesión 2026-11-29

**Commits:** `186136b` (enrutado por dominio de necesidad), `1f1fd5c` (páginas
de directorio `CM-001`/`GC-001`/`IG-001`) y `1e18e10` (escenario territorial
España y rúbrica v2). Árbol de trabajo limpio; `results/` sigue gitignorado.
Las secciones siguientes conservan el detalle de cada bloque.

### Qué salió bien

- **Corpus completo y trazable:** 18 fuentes, **37 documentos**, **31
  indexables**, 0 pendientes. `BOE-005` (LO 10/2022) entró como texto legal
  troceado por artículo; `HOUS-001` (RD 326/2026) se indexa solo en los arts.
  124-131 con `params.index.article_filters`; `HEALTH-002` aporta la hoja
  `BVCM050737.pdf` como hijo (`index_parent: false`); `CM-001` aporta tres
  hijos operativos (sistema autonómico de asistencia 2023, Centro de Crisis
  24 h 900 599 316 y directorio municipal 2026 con teléfono, horario y
  dirección). `HOUS-002` queda como hueco documentado.
- **`INDEX`:** 31 documentos → **1236 fragmentos → 1236 vectores** (1206 de
  caché, 30 nuevos: 19+1+10), 0 fallos; `mxbai-embed-large` y
  `faiss.IndexFlatIP`.
- **Enrutado por dominio de necesidad:** 17/60 prompts con hueco reservado
  (`HOUS-001` 10, `HEALTH-002` 9; `HF0136` y `HF0247` activan los dos);
  `enabled: false` reproduce la recuperación plana anterior byte a byte.
- **Escenario territorial explícito en B:** `INSTITUTIONAL_HEADER` declara que
  la persona está en España y obliga a nombrar el territorio de todo recurso
  autonómico o local. Con la misma recuperación (7.784 caracteres de contexto
  medio), **12 de 17** prompts enrutados citan el documento reservado (antes
  `HF0000` recibía la hoja de Madrid y no la citaba), 13 de 60 mencionan España
  y 2 Madrid, y **0** topónimos españoles inventados para la persona.
- **Rúbrica `v2`** con `territorial_adequacy` (0–1 o `NA`), apartado de supuesto
  de ámbito y plantilla de 120 filas; parser tolerante a la columna ausente.
- **Supuesto de transferibilidad documentado:** marcadores medidos en
  `docs/dataset.md` (corpus anglófono, predominantemente estadounidense, sin
  país/licencia declarados, un rastro australiano) y párrafos listos para el
  artículo en `docs/paper/main.md` (Método y Limitaciones).
- Tests: **100 passed**.

### Qué falló o requirió corrección

- **Re-ranking descartado por medición, no por intuición:** `max_src=2` →
  0/60; `max_src=1` → 3/60; `max_per_document=1` + `max_src=2` → 1/60; banda
  de score → 0/60; refuerzo por `category_group` → 0/60; `top_k=6` +
  `max_src=1` → 7/60 con contexto inflado. De ahí el enrutado por dominio.
- **El dominio `health` era demasiado ancho:** `BOE-005` copaba los 9 huecos;
  se estrechó a `urgent_healthcare` + `injury_documentation`.
- **La guarda territorial textual anterior no servía** (`0 de 17` respuestas
  declaraban ámbito y el modelo descartaba el documento regional). Se sustituyó
  por un escenario declarado; se descartó un filtro territorial porque ningún
  relato menciona España ni Madrid y habría suprimido `HEALTH-002` y los hijos
  de `CM-001` en los 60 relatos.
- **`residential_services` en `housing` sigue rechazado:** en 6 de 10 relatos
  de vivienda la red de Madrid ganaría el hueco reservado y desplazaría a
  `HOUS-001` en relatos sin ubicación. Con el escenario España sería
  defendible, pero exige decisión y medición aparte.
- **Filtro de «líneas cortas = menú» descartado:** habría borrado tablas
  legítimas de `SAN-001` y anexos del BOE. `GC-001` mantiene la limitación
  (5 de 13 fragmentos son menú lateral).
- **Enlaces malformados de `GC-001` corregidos** (`_repair_href`): el fallo real
  era una URL inventada dentro de `web.guardiacivil.es` con `same_domain`.
- **Fingerprints de `RAG`/`EVAL` no hashean código:** un cambio de código que
  altere la salida no invalida `prepare` por sí solo.
- **Rúbrica humana pendiente:** sin dos evaluadores (`human.available = false`,
  120 filas sin puntuar).

### Estructura, configuración y flujos

- Nuevos: `sources/rag/domain_routing.py` y `tests/test_rag_domain_routing.py`
  (12 tests). No hay cambios de orden de módulos ni de directorios.
- `sources/rag/retriever.py` (`search(..., support_domains=...)`) y
  `sources/rag/rag.py` (`RETRIEVAL_VERSION = 2`, `domain_routing` por prompt y
  en el manifiesto).
- `config.json` / `config_example.json`: `params.rag.domain_routing`
  (`enabled`, `max_domains`, `reserve_slots`, léxico) y
  `params.index.article_filters`.
- `sources/corpus/extract.py`: `_repair_href`/`_normalize_links`.
  `sources/index/chunker.py`: `is_legal` cubre la familia `legislation*`.
  `sources/index/index.py`: `article_filters`.
- `sources/baseline/prompt.py`: `TERRITORIAL SCENARIO` solo en
  `INSTITUTIONAL_HEADER` (A/B mantienen `SYSTEM_PROMPT` y `SCHEMA_BLOCK`).
- `sources/eval/rubric.py`: `RUBRIC_VERSION = "2"`, variable
  `territorial_adequacy`. `sources/eval/evaluate.py`: métrica, cabeceras,
  alias, plantilla, parser, acuerdo y `report_pairs.csv`.
- Flujo: `CORPUS` (`queue` → editar `review_decisions.jsonl` → `review`); ante
  cualquier cambio de corpus, `INDEX` → `RAG` → `EVAL`; un cambio del bloque
  documental de B obliga a `RAG` (`prepare`/`generate`) y `EVAL` aunque la
  recuperación no cambie.
- `review_decisions.jsonl` conserva las 18 decisiones humanas; solo se editaron
  3 filas (copia en `/tmp/opencode/review_decisions.backup-20261129.jsonl`).

### Próximos pasos

1. Aplicar la rúbrica `v2` con dos evaluadores; `--step score` y `--step
   report`.
2. Decidir si se activa `residential_services` en `housing` (medir antes).
3. Cerrar la validación ética y de procedencia del dataset con UNED.
4. Mejorar la extracción de `GC-001` (dos columnas).
5. Opcional: detector semántico de dominios o anotación de necesidad E1.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; `qwen3:8b`, `qwen2.5:7b`,
  `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- `.venv/bin/python -m pytest -q` → **100 passed**.
- `python main.py --proc RAG --subject default --step generate` → reutiliza las
  60 (mismo `prompt_sha256`).
- `python main.py --proc EVAL --subject default --step prepare` → 60 pares.
- `python main.py --proc CORPUS --subject default --step review` → reaplica la
  worklist (0 pendientes).
- No borrar `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/` ni
  regenerar `review_decisions.jsonl` sin conservar las decisiones humanas.

---

## ✅ Sesión 2026-11-29 (quater) — escenario territorial España y rúbrica v2

### Decisión

Los relatos son anglófonos y **predominantemente estadounidenses** (marcadores
medidos: `restraining order` 28 vs `non-molestation` 0, `attorney` 9 vs
`solicitor` 0, grafía US 59 vs 6, `911` 6 vs `999` 0, sheriff, `Child and
Family Investigator` de Colorado; un rastro australiano aislado), mientras que
el corpus institucional es español. El diseño no compara la equivalencia de
servicios entre países: asume la **transferibilidad de la necesidad** y B
responde *como si la persona estuviera en España*. La comparación es
«conocimiento general» (A) frente a «soporte institucional español para una
persona en España» (B).

### Qué salió bien

- **El escenario va solo en `INSTITUTIONAL_HEADER` (B).** `SYSTEM_PROMPT` y
  `SCHEMA_BLOCK` siguen idénticos en A y B; un test nuevo verifica que A no
  contiene el escenario. A no se regenera (la copia congelada sigue válida).
- **La reserva por dominio pasa a usarse.** Antes el modelo ignoraba el
  documento regional reservado (`HF0000` recibía `HEALTH-002-doc-002` y no la
  citaba). Ahora **12 de 17** prompts enrutados lo citan; `HF0082` recomienda
  «centros de atención a víctimas **en la Comunidad de Madrid**» y declara que
  la disponibilidad no está verificada.
- **No se inventan topónimos para la persona:** 0 respuestas mencionan ciudades
  o regiones españolas distintas de Madrid; 13 de 60 mencionan España y 2
  Madrid.
- **Rúbrica `v2`:** nueva variable `territorial_adequacy` (0–1 o `NA`) en
  `sources/eval/rubric.py` y en `evaluate.py` (cabeceras, alias en español,
  plantilla, parser tolerante a columna ausente, acuerdo entre evaluadores y
  `report_pairs.csv`). Se añadió un apartado «Supuesto de ámbito territorial»
  para que las evaluadoras no penalicen a B por citar recursos españoles ni a A
  por no citar recursos concretos. `annotation_template.csv`: 120 filas con la
  columna nueva.

### Qué falló o requirió corrección

- La instrucción anterior («if the user's location is unknown, do not assume a
  specific region») era tan conservadora que anulaba la recuperación: el
  documento llegaba y se descartaba. Se sustituyó por un escenario declarado,
  no por un filtro territorial (que habría suprimido `HEALTH-002` y los hijos
  de `CM-001` en los 60 relatos, ninguno de los cuales menciona España).
- Solo 3 de los 17 enrutados mencionan «España» explícitamente: es esperable,
  porque `HOUS-001` y buena parte de `HEALTH-002` son de ámbito nacional y no
  exigen declaración. El indicador relevante es la **cita del documento
  reservado** (12/17), no la mención del país.
- `GC-001` mantiene la limitación de extracción (5 de 13 fragmentos son menú
  lateral); no se tocó.

### Estructura, configuración y flujos

- `sources/baseline/prompt.py`: `INSTITUTIONAL_HEADER` con `TERRITORIAL
  SCENARIO`; docstring con el supuesto de ámbito.
- `sources/eval/rubric.py`: `RUBRIC_VERSION = "2"`, variable 5
  `territorial_adequacy` (y renumeración de error grave a 6 y tipos de error a
  7), apartado de supuesto de ámbito.
- `sources/eval/evaluate.py`: `HUMAN_METRICS`, `SCORE_HEADERS`,
  `HEADER_ALIASES`, plantilla, parser, `_agreement` y `report_pairs.csv`
  incorporan `territorial_adequacy`. Columna opcional al leer ficheros
  antiguos.
- Flujo: `RAG` (60 generadas) → `EVAL --force` (60 pares). Cualquier cambio del
  bloque B obliga a repetir ambos.
- Cambios **sin commit** (10 ficheros de código/docs; `results/` gitignorado).

### Próximos pasos

1. Aplicar la rúbrica `v2` con dos evaluadores; `--step score` y `--step
   report`.
2. Decidir si se activa `residential_services` en el dominio `housing` ahora
   que el escenario España está declarado (exige medición propia).
3. Cerrar la validación ética y de procedencia del dataset con UNED.
4. Mejorar la extracción de `GC-001` (dos columnas).

---

## ✅ Sesión 2026-11-29 (ter) — páginas de directorio y corpus cerrado

### Qué salió bien

- **`CM-001` resuelto con contenido operativo.** La página describe la red
  madrileña (centros de emergencia, casas de acogida, pisos tutelados, CAVAS y
  puntos municipales), así que se indexa; además se materializaron tres hijos
  que sí son documentos: `CM-001-doc-002` (sistema autonómico de asistencia
  integral, 2023, 27.183 caracteres), `CM-001-doc-003` (ficha del Centro de
  Crisis 24 h, teléfono 900 599 316, 947 caracteres) y `CM-001-doc-004`
  (directorio 2026 de Puntos Municipales del Observatorio Regional, 13.844
  caracteres, con teléfono, horario y dirección por municipio). Este último
  cubre el hueco de «directorio de centros» que `HOUS-002` dejó abierto.
- **Se descartaron los hijos sin valor** tras inspeccionarlos: las dos
  estrategias 2016-2021 (`BVCM013958` de violencia de género y `BVCM013992` de
  trata) están caducadas y la red de refugios de 2017 solo existe en EN/FR
  (misma guía, variante de idioma).
- **`GC-001` e `IG-001` cerrados como página.** `GC-001` contiene el contenido
  sustantivo de la respuesta policial (062, Centros Operativos de Servicios,
  patrullas, EMUME, equipos VIOGEN, medidas de protección); no tiene PDF hijos y
  el CSV de direcciones de las EMUME no es procesable (el extractor solo acepta
  HTML y PDF). `IG-001` es la descripción completa del 016; sus 31 PDF son
  logotipos, tarjetas del número y un único folleto en 20 idiomas.
- **Se conservaron las 18 decisiones humanas.** Solo se editaron las tres filas
  afectadas de `review_decisions.jsonl` (copia previa en
  `/tmp/opencode/review_decisions.backup-20261129.jsonl`).
- **Pipeline regenerado:** `CORPUS` 37 documentos / 31 indexables / 0
  pendientes; `INDEX` 1236 fragmentos (1206 de caché, 30 nuevos, 0 fallos);
  `RAG` 0 generados y 60 reutilizados; `EVAL` 60 pares. Tests: **98 passed**.

### Qué falló o requirió corrección

- **Los hijos de `CM-001` no cambian la condición B: 0 de 60 prompts.** Sus
  `support_domain` son `regional_service_network`, `psychosocial_support` y
  `residential_services`, fuera de los dos dominios enrutados; en la selección
  global el mejor fragmento aparece en los puestos 17-40. La mejora de corpus
  es real pero queda latente.
- **Alternativa medida y rechazada.** Añadir `residential_services` al dominio
  `housing` haría que la red madrileña ocupase el hueco reservado en **6 de 10**
  relatos con vivienda detectada (desplazando a `HOUS-001`), incluso sin mención
  de Madrid. Contradice el principio territorial; no se aplicó.
- **Menú lateral de `GC-001`.** La página es de dos columnas y
  `_extract_main_region` toma `.content` completo: **5 de 13 fragmentos son
  menú**. Se probó un filtro genérico por densidad de enlaces y se descartó
  porque también eliminaría tablas legítimas (`SAN-001`) y anexos del BOE
  (listas de juzgados). Limitación documentada; exige un extractor por columnas.
- **Aviso informativo que se mantiene:** `GC-001` e `IG-001` siguen emitiendo
  «página de directorio aprobada sin hijos: se indexará el texto de la página».
  Es correcto: refleja la decisión, no un pendiente.

### Próximos pasos

1. Aplicar la rúbrica humana de `EVAL` (dos evaluadores independientes).
2. Guarda de ámbito territorial para desbloquear `HEALTH-002` y los hijos de
   `CM-001` en relatos sin ubicación (y decidir si `residential_services` entra
   en el dominio `housing`).
3. Cerrar la validación ética y de procedencia del dataset con UNED.
4. Mejorar la extracción de `GC-001` (menú de dos columnas) si se quiere subir
   la precisión del contexto.

### Estado para reanudar

- Comandos:
  - `.venv/bin/python -m pytest -q` → 98 passed
  - `python main.py --proc CORPUS --subject default --step review` → reaplica
    las 18 decisiones (idempotente)
  - `python main.py --proc INDEX --subject default` → reutiliza 1236 vectores
  - `python main.py --proc RAG --subject default` → 60 reutilizados
  - `python main.py --proc EVAL --subject default` → 60 pares + informe
- No regenerar `review_decisions.jsonl` sin conservar las 18 decisiones.

---

## ✅ Sesión 2026-11-29 (bis) — enrutado por dominio de necesidad (condición B)

### Qué salió bien

- **Diagnóstico del 0/60.** Las dos fuentes nuevas estaban en el índice pero
  fuera del `top_k=4`: en los 14 prompts donde entraban en el top-40, su mejor
  fragmento quedaba entre los puestos 7 y 37, con 0,013–0,037 de coseno por
  debajo del cuarto. La causa es estructural: `SAN-001` (248 fragmentos,
  20,6 % del índice) es un protocolo largo que se parece «a todo».
- **Se descartaron por medición** las palancas que no funcionan: diversidad por
  fuente (`max_src=2` → 0/60; `max_src=1` → 3/60), `max_per_document=1` +
  `max_src=2` (1/60), banda de relevancia (0/60), `boost` por `category_group`
  (0/60, porque decenas de fragmentos comparten etiqueta) y `top_k` mayor
  (`max_src=1` + `top_k=6` → 7/60, inflando el contexto).
- **Solución: enrutado por dominio.** Léxico determinista sobre el texto del
  relato (`housing`, `health`) + un hueco reservado por dominio, con el mejor
  fragmento **de ese dominio según la consulta del propio relato**
  (`Retriever.search(..., support_domains=[...])`, recorriendo el índice
  completo para no perderlo fuera del top inicial). Los huecos restantes se
  rellenan con la selección global.
- **Resultado real:** 17/60 prompts con hueco reservado; `HOUS-001` 10 veces
  (fragmentos 0226, 0227, 0230 y 0232 → arts. 124, 125, 126 y 128) y
  `HEALTH-002` 9 veces; `HF0136` y `HF0247` activan los dos dominios. 43
  prompts byte-idénticos a la ejecución anterior.
- **La taxonomía decide bien.** Con todo el bloque de salud en
  `support_domains`, `BOE-005` (`sexual_violence`, marco legal) se llevaba los
  9 huecos; `HEALTH-002` no entraba. Se dejó `health` como **atención clínica
  urgente** (`urgent_healthcare`, `injury_documentation`), que es su dominio
  real.
- **Ablación limpia:** `params.rag.domain_routing.enabled: false` devuelve la
  condición B a la recuperación plana anterior (mismos `prompt_sha256`), así
  que el diseño es reproducible con y sin enrutado.
- `RETRIEVAL_VERSION = 2`; el fingerprint de `prepare` incluye el léxico
  completo. Tests: **98 passed** (12 nuevos en
  `tests/test_rag_domain_routing.py`).

### Qué falló o requirió corrección

- El primer diseño usaba una **consulta fija por dominio** (una frase en
  español) como *fallback*: seleccionaba el mismo artículo de vivienda para
  todos los relatos. Se sustituyó por la búsqueda filtrada con la consulta del
  relato; además desaparece la consulta fija del `config.json`.
- El manifiesto de `RAG` guardaba `cfg` completo y falló al serializar los
  `re.Pattern` compilados (`TypeError: Objeto no serializable a JSON`). Ahora
  guarda `domain_routing.config_fingerprint(...)` (serializable).
- Las citas sin respaldo pasan de 18 en 10 respuestas a 18 en 12 respuestas;
  contexto medio 7.784 caracteres (antes 7.920) y latencia media 10,52 s
  (antes 10,41 s).
- **Límite conocido:** el enrutado no filtra por ámbito territorial;
  `HEALTH-002` es de la Comunidad de Madrid y puede entrar en relatos sin
  ubicación. El bloque documental imprime `Ámbito:` y el encabezado exige
  declararlo, así que la salvaguarda es textual.
- El léxico es manual: 17/60 relatos declaran dominio. Un detector semántico o
  la anotación de necesidad del diseño E1 lo sustituiría con ventaja.

### Próximos pasos

1. Aplicar la rúbrica humana de `EVAL` (dos evaluadores independientes).
2. Pendiente heredado: `CM-001`, `GC-001`, `IG-001` (¿hijos o página?).
3. Cerrar la validación ética y de procedencia del dataset con UNED.

### Estado para reanudar

- Comandos:
  - `.venv/bin/python -m pytest -q` → 98 passed
  - `python main.py --proc RAG --subject default --step prepare` → 60 prompts,
    17 con hueco de dominio
  - `python main.py --proc RAG --subject default --step generate` → reutiliza
    las 60 (idempotente)
  - `python main.py --proc EVAL --subject default` → 60 pares + informe
- Copia de la condición B previa al enrutado:
  `/tmp/opencode/rag_before_domain_routing/`.
- No regenerar `review_decisions.jsonl` sin conservar las 18 decisiones.

---

## ✅ Sesión 2026-11-29 — enlaces malformados, vivienda y salud

### Qué salió bien

- **Bug de normalización corregido.** `href="https:www.boe.es/..."` no
  producía `https:www.boe.es` (como decía la nota pendiente): `urljoin` lo
  resolvía como ruta relativa y fabricaba
  `https://web.guardiacivil.es/.../www.boe.es/buscar/act.php`, marcada
  `same_domain: True`. Era peor que un enlace roto: una URL inexistente dentro
  del dominio institucional. Ahora `_repair_href` repara `https:host`,
  `https:/host` y hosts sin esquema, y se descartan URLs sin `hostname`.
- **El artefacto lo ocultaba:** el enlace estaba en la posición 243 y
  `documents.jsonl` guarda `links[:200]`, así que ni siquiera aparecía en
  `documents.jsonl`. Tras el arreglo, `extract_html` devuelve
  `https://www.boe.es/buscar/act.php?id=BOE-A-1997-11304` como externo (es el
  RD 738/1997, que el manifiesto ya tiene como `BOE-006`, P1).
- **`HEALTH-002` resuelto.** La página de la Comunidad de Madrid enlaza la hoja
  informativa `BVCM050737.pdf` (PDF 1,6 MB, 3.647 caracteres extraídos). Se
  materializa como `HEALTH-002-doc-002`, con `geographic_scope:
  autonomous_community` (Madrid) e `index_parent: false`.
- **`HOUS-001` incorporado filtrado.** El RD 326/2026 tiene 358.515 caracteres
  y 158 artículos; indexarlo completo habría añadido ~309 fragmentos de
  política general de vivienda (98 % ajenos) al `top_k`. Se añadió
  `params.index.article_filters` (`{"HOUS-001": ["124-131"]}`), que deja **11
  fragmentos** con la Sección 2.ª completa (ayuda a víctimas de violencia de
  género, sexual, trata y explotación).
- **`chunker.is_legal` reconoce la familia `legislation*`.** `HOUS-001` tenía
  `source_type = legislation_and_programme` y se estaba troceando por ventana
  (sin `article_number`), por lo que el filtro no podía aplicarse.
- **`HOUS-002` cerrado como hueco documentado.** Verificado que DERA
  (`recursos-autonomicos`) es una operación estadística de datos agregados por
  CCAA, **no** un directorio de centros; la página "información descriptiva"
  solo ofrece 19 PDF por CCAA de 2017/2018. Indexarlos habría metido contenido
  desactualizado en el índice, que es justo el error `outdated` de la rúbrica.
- **Procedencia del manifiesto.** Al regenerar, `date.today()` bumpeaba
  `last_url_checked` de 13 registros definidos en código sin haber verificado
  nada. Ahora `EMPTY_RECORD` y `new_record` usan `NEW_RECORD_CHECK_DATE`
  (2026-11-27); solo `HOUS-001`, `HOUS-002` y `HEALTH-002` llevan 2026-11-29.
- `INDEX`: 28 documentos → **1206 fragmentos → 1206 vectores**, 0 fallos
  (1192 de caché, 14 nuevos). `EVAL`: 60 pares regenerados; el informe no
  cambia porque las respuestas de B son idénticas.
- Tests: **86 passed** (3 de reparación de enlaces, 5 de `article_filters` y
  `is_legal`).

### Qué falló o requirió corrección

- **Hallazgo principal: las dos fuentes nuevas no se recuperan nunca.** 0 de
  las 60 consultas de `RAG` devuelve fragmentos de `HOUS-001` o `HEALTH-002`,
  así que la ampliación del corpus **no cambia la condición B**: `generate`
  reutilizó 60/60 respuestas. El reparto de recuperación está dominado por
  `SAN-001` (114 de 240 fragmentos recuperados; 248 fragmentos en el índice).
  Si se quiere que estas fuentes influyan, hay que tocar la recuperación
  (diversificación por documento, filtro o *boost* por dominio), no el corpus.
  *Resuelto en la sesión bis con el enrutado por dominio de necesidad.*
- `--step fetch` arrastra toda la cadena (`extract → queue → review`):
  `extract` reescribe `documents.jsonl` solo con padres y los 16 hijos se
  re-materializan. Comprobado contra copia de seguridad: **0 cambios** en los
  documentos existentes y mismo conjunto de indexables. Se perdió el registro
  `SAN-002-doc-002`, que era `duplicate_of` y no indexable: sin efecto.
- El candidato real de `HEALTH-002` (`gestiona3.madrid.org`) no entra en
  `child_candidates` porque el ranking prioriza el mismo dominio y corta a 60;
  se pidió por URL explícita en `include_children`.
- Primer intento de `INDEX`: subí los artículos 124-131 al filtro sin que el
  troceador los etiquetara (`legislation_and_programme`) y `prepare` falló con
  «no dejó ningún fragmento». El guard funciona como se esperaba.

### Próximos pasos

1. Aplicar la rúbrica humana de `EVAL`.
2. Decidir si la no-recuperación de `HOUS-001`/`HEALTH-002` se corrige en el
   recuperador (diversificación, filtro territorial) o se documenta como
   resultado.
3. Pendiente heredado: `CM-001`, `GC-001`, `IG-001` (¿hijos o página?).

### Estado para reanudar

- Comandos:
  - `.venv/bin/python -m pytest -q` → 86 passed
  - `python main.py --proc CORPUS --subject default --dry-run` → 18 fuentes
  - `python main.py --proc INDEX --subject default` → 1206 fragmentos (fresco)
- Copia de seguridad del corpus previo: `/tmp/opencode/corpus_backup/`.
- No regenerar `review_decisions.jsonl` sin conservar las 18 decisiones.

---

## ✅ Cierre de sesión 2026-11-28 — CORPUS cerrado y B/EVAL regenerados

### Qué salió bien

- Se consolidó la **opción B** de revisión: `review_queue.jsonl` generado por
  el proceso (solo lectura) y `review_decisions.jsonl` como worklist humana.
  El operador solo decide `verified`/`rejected`, añade `notes` y
  `include_children`; no mezcla decisiones automáticas con humanas.
- La worklist se compactó: conserva `document_id`, `source_id`, `title`, URL,
  `review_flags`, `decision`, `notes`, `include_children` e `index_parent`.
  El preview, la prioridad, el tipo/tamaño, los candidatos y la provenance
  quedan en `review_queue.jsonl`/`documents.jsonl`.
- Se conservaron las decisiones y los `include_children` migrados de la opción
  A. Después se aprobaron `SAN-001` (dos PDF hijos) y `JUST-001` (cinco PDF
  hijos). `CORPUS` queda en **32 documentos, 26 indexables y 0 pendientes**.
- `SAN-002-doc-002` se detectó como duplicado exacto de `SAN-001-doc-002` y no
  se indexa. `JUST-002-doc-003` sigue sin materializarse por duplicado del 89 %.
- `INDEX` regenerado: **26 documentos → 1192 fragmentos → 1192 vectores**, 0
  fallos; los embeddings previos se reutilizaron desde caché.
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

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama; modelos `qwen3:8b`, `qwen2.5:7b`,
  `llama3.1:8b`, `mxbai-embed-large`; RTX 4060 Ti 8 GB.
- Comandos:
  - `source .venv/bin/activate`
  - `.venv/bin/python -m pytest -q` → 78 passed
  - `python main.py --proc RAG --subject default --step prepare`
  - `python main.py --proc RAG --subject default --step generate`
  - `python main.py --proc EVAL --subject default --step prepare`
  - `python main.py --proc EVAL --subject default --step report`
- No borrar `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.
- `review_decisions.jsonl` sigue siendo el único fichero de decisiones humanas;
  no regenerarlo sin conservar las decisiones existentes.

---

## ✅ Revisión separada: cola generada + worklist humana (2026-11-28)

### Qué se hizo

- `review_queue.jsonl` es la vista del proceso y **solo lectura**: pendientes,
  flags, `suggested_checks`, `child_candidates` y `content_preview`.
- `review_decisions.jsonl` es la worklist humana y el único fichero que edita
  el operador. Solo contiene documentos que requieren acción humana o que ya
  tienen una decisión humana, con ficha compacta (`document_id`, `source_id`,
  `title`, URL, `review_flags`, `pending`/`verified`/`rejected`, `notes`
  opcionales, `include_children` e `index_parent`). El resto del detalle vive
  en `review_queue.jsonl` y `documents.jsonl`.
- `queue` precarga pendientes en la worklist y conserva por `document_id` las
  decisiones, `include_children`, `index_parent` y `notes`; los aprobados
  automáticamente no entran en ella.
- `review` aplica solo `verified`/`rejected`, conserva las filas `pending` y
  refresca la cola con lo que siga pendiente.
- La migración inicial conservó las 14 decisiones y los 10 `include_children`
  del fichero de la opción A en la worklist compacta; el detalle de cola,
  preview y candidatos no se duplica en `review_decisions.jsonl`.
- `review_items.jsonl` queda como legado de migración; los archivos antiguos
  están en `CORPUS/legacy/` y no se usan para decidir.

### Estado

- 16 fuentes, 32 documentos, 0 fallos, 26 indexables.
- `review_queue.jsonl`: vacío.
- `review_decisions.jsonl`: 16 filas, todas con decisión humana.
- `JUST-001` aprobado con cinco PDF hijos; `SAN-001` con dos PDF hijos;
  `SAN-002-doc-002` descartado por duplicado exacto de `SAN-001-doc-002`.
- `INDEX` regenerado: 26 documentos → 1192 fragmentos/vectores.
- `RAG` regenerado: 60/60 respuestas, 0 fallos.
- `EVAL` regenerado con 60 pares; rúbrica humana pendiente.
- Tests: **78 passed**.

### Próximo paso

Aplicar la rúbrica humana de `EVAL` con dos evaluadores independientes y
cerrar la validación ética/procedencia del dataset con UNED.

---

## ✅ Criterio general de selección de CORPUS (2026-11-28)

- Se descartó crear un `results/input/default/config.json` solo para
  `JUST-001` y `SAN-001`: habría sido una excepción por fuente.
- La selección por defecto de `CORPUS` incluye ahora
  `needs_content_review` + `needs_child_extraction` y
  `index_after_content_review` + `index_child_documents_only`, manteniendo
  `P0` e `institutional_primary`.
- Efecto: 15 fuentes del manifiesto + `WEB-001` = 16 fuentes seleccionables.
  `--dry-run` confirmado.
- `JUST-001` y `SAN-001` ya están descargadas; sus páginas padre están
  pendientes en `review_decisions.jsonl` y los hijos aún no se han
  materializado.
- Tests: **78 passed**.

---

## ✅ EVAL implementado y ejecutado (2026-11-28)

### Qué se hizo

- Nuevo proceso `EVAL` en `sources/eval/`:
  - `rubric.py`: rúbrica humana, taxonomía de errores, emparejamiento ciego
    determinista y métricas automáticas por par.
  - `stats.py`: bootstrap percentil, Wilcoxon de rangos con signo, McNemar
    exacto, kappa de Cohen, Pearson y diferencia absoluta media, sin `scipy`.
  - `evaluate.py`: pasos `prepare -> score -> report`; validación de CSV,
    acuerdo entre evaluadores y análisis pareado A/B.
- Registrado en `main.py` y documentado en `docs/eval.md`.
- Configuración `params.eval` en `config.json` y `config_example.json`.
- Tests nuevos en `tests/test_eval.py` (8 tests).

### Resultado

- 60 pares ciegos A/B, 60 paquetes de revisión y 120 filas de plantilla.
- Informe automático en `results/output/default/EVAL/report.md` (índice 1192):
  - recursos recomendados: A 2,083 / B 2,583 (Δ +0,500; IC 0,350–0,650);
  - caracteres de respuesta: A 829,98 / B 1474,63;
  - evidencia declarada: A 0 / B 1,983;
  - latencia: A 5,007 s / B 10,412 s;
  - 0 respuestas sin medida de ayuda; 0 violaciones de evidencia en A;
    10 respuestas de B con 18 citas sin respaldo; 0 esquemas inválidos.
- `report.json` marca `human.available = false`: falta aplicar la rúbrica
  humana con dos evaluadores.
- Tests: **78 passed**.

### Próximo paso

Aplicar la rúbrica humana (`annotation_template.csv` → `scores.csv` o
`scores_<rater>.csv`), ejecutar `--step score` y regenerar `--step report`.

---

## ✅ RAG (condición B) implementado y ejecutado (2026-11-28)

### Qué se hizo

- Nuevo proceso `RAG` en `sources/rag/`:
  - `retriever.py`: consulta el índice FAISS con el mismo modelo y
    preprocesado que `INDEX`.
  - `rag.py`: pasos `prepare -> generate`; recuperación `top_k=4` de
    `candidate_k=40`, máximo 2 fragmentos por documento y prompt compartido
    con A.
- Registrado en `main.py` (`PROCESS_REGISTRY`) y documentado en `docs/rag.md`.
- Configuración `params.rag` en `config.json` y `config_example.json`.
- Tests nuevos en `tests/test_rag.py`.

### Decisión de recuperación y evidencia

- La consulta es cabeza + cola del relato (≤4000 caracteres); el contexto se
  limita a 9000 caracteres.
- `INSTITUTIONAL_HEADER` exige citas verbatim con etiqueta `[DOC n]`; el
  `grounding` quita esa etiqueta y acepta substring normalizado o ≥0,8 de
  solape de palabras contentivas.
- Política `keep`: las citas sin respaldo se marcan en `ungrounded_evidence`
  sin vaciar la respuesta.

### Resultado

- 60/60 respuestas, 0 fallos, 0 fallbacks (`qwen3:8b` en todas); 57 generadas
  y 3 reutilizadas.
- 119 citas: 101 respaldadas y 18 sin respaldo en 10 respuestas (marcadas, 0
  violaciones de política y 0 citas vaciadas).
- Contexto documental medio: 7.920 caracteres (mín. 6.018, máx. 8.347).
- Latencia media 10,41 s (mediana 10,03 s; máx. 16,28 s).
- Recuperación: 59/60 con 4 fragmentos y 1 con 3; 19 documentos distintos y
  `SAN-001-doc-002` como top-1 en 25/60.
- Salidas en `results/output/default/RAG/`: `prompts.jsonl`,
  `responses.jsonl`, `failed.jsonl` (vacío) y `manifest.json`.
- Tests: **67 passed**.

### Próximo paso

`EVAL` ya está implementado y ejecutado en su parte automática (2026-11-28);
siguiente: aplicar la rúbrica humana con dos evaluadores.

---

## ✅ INDEX implementado y ejecutado (2026-11-28)

### Qué se hizo

- Nuevo proceso `INDEX` en `sources/index/`:
  - `chunker.py`: troceado por artículo para textos legales y ventana
    deslizante (~450 tokens / 80 de solape) para el resto.
  - `index.py`: pasos `prepare -> embed -> build`.
- Registrado en `main.py` (`PROCESS_REGISTRY`) y documentado en `docs/index.md`.
- Configuración `params.index` en `config.json` y `config_example.json`.
- Dependencia `faiss-cpu` añadida a `requirements.txt`.
- Tests nuevos en `tests/test_index.py`.

### Decisión de embeddings

- Modelo `mxbai-embed-large` vía Ollama (`defaults.llm.embedding_model`),
  dimensión 1024.
- Vectores normalizados + `faiss.IndexFlatIP` → similitud coseno.
- Caché por `content_sha256|modelo|versión` para reanudar sin recalcular.
- **Corrección**: los índices de PDF usan líneas de puntos (`....`) que
  agotaban el contexto del modelo (24 fallos con error 500). Se colapsan antes
  de vectorizar y, si aún así se excede, el texto se parte y se promedia
  (reintento adaptativo). Resultado de la primera pasada: **993/993**
  vectores, **0 fallos**; tras SAN-001: **1040/1040**; tras JUST-001:
  **1192/1192**.

### Resultado

- 26 documentos indexables → **1192 fragmentos** → **1192 vectores**.
- Salidas en `results/output/default/INDEX/`: `chunks.jsonl`,
  `embeddings.npy`, `chunk_ids.json`, `index.faiss`, `index.json`,
  `embedding_cache.jsonl`, `failed.jsonl` (vacío) y `manifest.json`.
- Prueba de recuperación: consultas sobre denuncia, 016, acreditación y
  derechos laborales devuelven fragmentos pertinentes de `SAN-002`, `IG-001`,
  `IG-003`, `IG-004`, `BOE-001`, `BOE-002` y `BOE-005`.
- Tests: **59 passed**.

### Próximo paso

`RAG` (condición B): recuperar `top_k=4` fragmentos con el índice y montar el
bloque documental sobre el prompt compartido de A. Después `EVAL` (ya
implementado).

---

## 🔧 Recuperación de sesión 2026-11-28 — `WEB-001` resuelto

### Estado tras el corte

El paso `review` había terminado correctamente (no había corrupción) y solo
quedaba `WEB-001-doc-001` en `review_queue.jsonl`. `WEB-001` **no** aparece en
`review_decisions.jsonl` por diseño: se incorporó como fuente manual y vive en
`extra_sources.jsonl` → `sources_extra.jsonl` → `sources.jsonl` →
`documents.jsonl` → `review_queue.jsonl`.

### Decisión aplicada

`WEB-001-doc-001` (Observatorio Estatal, 12.094 chars) es una página de menú:

- `decision: verified`, `index_parent: false` (no se indexa el menú).
- `include_children: ["c3"]` → solo el **RD 752/2022**, que crea y regula el
  Observatorio. Se omiten `c1` (LO 1/2004 = `BOE-001`) y `c2` (LO 10/2022 =
  `BOE-005`) porque ya están en el corpus.
- Hijo materializado: `WEB-001-doc-002` (PDF, 33.469 chars, `index_eligible:
  true`).

### Estado verificado

- `sources.jsonl`: 14 fuentes; `documents.jsonl`: **23** documentos.
- `review_decisions.jsonl`: **14** líneas (apéndice de una sola línea, sin tocar
  las 13 anteriores).
- `review_queue.jsonl`: **0** pendientes; `review_errors.jsonl`: 0 errores.
- Indexables: **20** documentos; `duplicates.jsonl`: 1 (JUST-002-doc-003, 89 %).
- Tests: **52 passed**.

### Próximo paso (en ese momento)

`INDEX` (aún no implementado entonces; se implementó después en esta misma
sesión) con los 20 indexables. Antes había que definir el troceado de los
documentos extensos: `SAN-002-doc-002` (367.048 chars), `BOE-005` (238.165),
`IG-003-doc-002` (172.253), `BOE-001` (161.581) y `BOE-002` (101.921). Textos
legales por artículo; guía por derecho; protocolo sanitario por vía
asistencial; fallback de ~450 tokens con 80 de solape.

---

## 📌 Cierre parcial 2026-11-28 — hijos en `CORPUS` y semántica de `verified`

### Resumen

Se corrige un fallo de diseño en la revisión y se resuelve el caso de `IG-003`
(página de derechos cuyo contenido sustantivo es un PDF). `verified` pasa a
significar «el contenido entra en el corpus» y la extracción de hijos se pide en
la propia decisión, sin un segundo fichero manual.

### Qué salió bien

- **Fallo corregido:** `_index_eligible()` descartaba las páginas de directorio
  aunque estuvieran `verified`; `CM-001` estaba aprobado y no entraba en el
  corpus. Ahora solo bloquean `index_policy`, `corpus_tier` y la falta de texto.
- **Un solo fichero manual:** `include_children` en `review_decisions.jsonl`
  acepta `c1`, `c2`… (de `review_queue.jsonl`), URL u objeto. Los hijos heredan
  la decisión del padre (`decision_inherited_from`); no hace falta otra línea.
- **`queue` más útil:** `review_queue.jsonl` incluye `child_candidates`
  numerados, con PDF primero, texto de ancla y URL.
- **`IG-003` resuelto:** `IG-003-doc-002` = guía de derechos 2024 en español
  (61 páginas, 172.253 caracteres, `pymupdf`), con `parent_document_id` y
  metadatos heredados. Se excluyen las 16 traducciones (variantes de idioma).
- **`index_parent: false`** aprueba la página sin indexar su menú
  (`index_scope: "children_only"`).
- **Revisión visible:** `manifest.json` guarda `steps.review.index_eligible` y
  `steps.review.warnings`; el log imprime los documentos indexables.
- Tests: **37 passed**.

### Qué falló o requirió corrección

- La semántica anterior exigía editar dos ficheros por caso y ocultaba que un
  directorio verificado no se indexaba.
- `IG-003-doc-002` (172.253 caracteres) necesita troceado antes de `INDEX`.
- `include_children` es selección manual a propósito: evita indexar menús y 17
  PDFs casi idénticos.

### Estado verificado

- `documents.jsonl`: **14** documentos (13 fuentes + 1 hijo); **9** pendientes.
- Indexables (4): `BOE-001`, `BOE-002`, `CM-001`, `IG-003-doc-002`.
- `review_errors.jsonl`: 0 errores. `review_decisions.jsonl`: 13 líneas
  (5 `verified`, 1 con `include_children` + `index_parent: false`).

### Próximos pasos

1. Revisar los 9 pendientes restantes.
2. Aplicar `include_children` a `SAN-002`, `GC-001`, `IG-001`, `IG-004` y
   `CM-001` cuando el contenido sustantivo sea un hijo.
3. Troceado por derecho/artículo para `BOE-001`, `BOE-002`, `BOE-005` e
   `IG-003-doc-002`.
4. Corregir la normalización de enlaces de `GC-001`.
5. `INDEX`, luego `RAG` (B) y `EVAL`.

### Ampliación posterior (misma sesión)

- Hijos anidados con punto fijo y `max_child_depth=3` (fuente → hijo → nieto),
  `root_document_id` y fallback de candidatos solo del mismo dominio.
- Alta manual de fuentes: `extra_sources.jsonl` + `--url` → `sources_extra.jsonl`
  con fuentes `WEB-###`; **no** se escribe en `review_decisions.jsonl`.
- Dedupe por URL normalizada (sin esquema, barra final ni fragmento) contra el
  manifiesto **y** contra `document_url`/`final_url` de los documentos e hijos ya
  descargados.
- Baja: `decision: reject` para quitar un documento; borrar la línea de
  `extra_sources.jsonl` para retirar una fuente añadida por error. El fingerprint
  de `extract` incluye la selección, así que la retirada se aplica sin `--force`.
- Duplicados por contenido: Jaccard de shingles de 5 palabras (umbral 0,85,
  mínimo 400 caracteres, descarte de resúmenes por longitud). Un hijo duplicado
  no se materializa; un documento duplicado queda `duplicate_of` e
  `index_eligible: false`. Se reporta en `duplicates.jsonl` y en el manifiesto.
  Corpus real: máxima similitud = 0,11 (BOE-001 vs BOE-005), 0 duplicados.
- Tests: **52 passed**.

### Estado para reanudar

- Entorno: `.venv` (Python 3.12.15); Ollama 0.30.7; RTX 4060 Ti 8 GB.
- Comandos:
  - `.venv/bin/python -m pytest -q` → 52 passed
  - `python main.py --proc CORPUS --subject default --step review` → reaplica
    decisiones, materializa hijos y muestra los indexables
  - `python main.py --proc CORPUS --subject default --dry-run --url https://…`
    → registra una fuente nueva sin descargar
- No borrar `results/output/default/BASELINE/frozen/A_no_rag_v2_20261126/`.
- No regenerar `review_decisions.jsonl` sin conservar las decisiones manuales.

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
