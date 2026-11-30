# CORPUS — descarga, extracción y cola de revisión

`CORPUS` es el proceso que convierte el manifiesto de fuentes RAG v1.1 en
documentos revisables. **No indexa**: descarga, extrae texto, detecta
páginas padre/directorios y deja una cola de revisión explícita para que
`INDEX` solo consuma documentos verificados.

## Alcance del MVP

La selección por defecto es:

- prioridad `P0`;
- `content_status` en `needs_content_review` o `needs_child_extraction`;
- `index_policy` en `index_after_content_review` o
  `index_child_documents_only`;
- `corpus_tier = institutional_primary`.

La regla es general: toda fuente P0 institucional que requiera revisión de
contenido o extracción de hijos entra en la pasada. Eso produce 15 fuentes del
manifiesto:

`BOE-001`, `BOE-002`, `BOE-005`, `CM-001`, `GC-001`, `IG-001`, `IG-002`,
`IG-003`, `IG-004`, `JUST-001`, `JUST-002`, `POL-001`, `POL-002`, `SAN-001`,
`SAN-002`.

A ellas se suma `WEB-001` (Observatorio Estatal), incorporada manualmente con
`--url` / `extra_sources.jsonl`, dos fuentes promovidas a P0 el 2026-11-29
(`HEALTH-002` y `HOUS-001`) y cuatro fuentes territoriales nuevas
(`AND-001`/`AND-002` de Andalucía y `CAT-001`/`CAT-002` de Cataluña). Total:
**22 fuentes seleccionables**. `HOUS-002` queda como hueco documentado: DERA es
una operación estadística agregada por CCAA, no un directorio de centros, y la
página descriptiva solo ofrece PDF por CCAA de 2017/2018. El tercer sector
(`NETWORK-001`) no se incluye.

**Estado (2026-11-30):** 22 fuentes seleccionadas y descargadas (15 del
manifiesto + `WEB-001` + `HEALTH-002` + `HOUS-001` + las cuatro territoriales),
0 fallos y **42 documentos** en `documents.jsonl`. **36 documentos son
indexables**. `review_queue.jsonl` está vacío; `review_decisions.jsonl` es la
worklist humana, con 22 filas y todas las decisiones tomadas. `JUST-001` se
aprobó con cinco PDF hijos y `SAN-001` con dos; `SAN-002-doc-002` quedó fuera
por duplicado exacto. `WEB-001-doc-001` (menú del Observatorio) se aprueba con
`index_parent: false` y solo se materializa su hijo `WEB-001-doc-002` (RD
752/2022). `IG-003-doc-001` también está verificado pero no se indexa porque su
texto es un menú. `HEALTH-002-doc-002` (hoja informativa de atención urgente a
violencia sexual reciente, Madrid) se indexa como hijo con
`index_parent: false`. `HOUS-001-doc-001` (RD 326/2026, Plan Estatal de
Vivienda) se indexa filtrado a los arts. 124-131 vía
`params.index.article_filters`; el resto de la norma no entra.

**Ampliación territorial (2026-11-30).** Se añadieron dos fuentes por
comunidad, emparejadas por función:

| Fuente | Tipo | Contenido | Documento(s) |
|---|---|---|---|
| `AND-001` | Directorio | Catálogo IAM de Andalucía (72 pp): 900 200 999, 8 centros provinciales y 179 CMIM con teléfono y dirección | `AND-001-doc-001` |
| `AND-002` | Protocolo sanitario | Protocolo andaluz de agresiones sexuales (2024, 161 pp) | `AND-002-doc-001` |
| `CAT-001` | Directorio | Directorio de los 16 SIE de Cataluña | `CAT-001-doc-001` + hijo `CAT-001-doc-002` (900 900 120) |
| `CAT-002` | Protocolo sanitario | Protocolo sanitario catalán de violencias machistas (2026, 92 pp) | `CAT-002-doc-001` |

Las cuatro están etiquetadas como `autonomous_community` y **no** se enrutan
por los dominios `urgent_healthcare`/`housing_assistance`: la B principal las
excluye con `params.rag.exclude_source_prefixes` y quedan para la suite
territorial. Sus `review_decisions` se aprobaron tras revisar extracción y
contenido. Detalle de selección y verificación en
`docs/propuesta_implementacion.md` §5.5.

**Páginas de directorio (2026-11-29).** `CM-001-doc-001` (red de atención
integral de la Comunidad de Madrid) se indexa como página porque describe los
tipos de recurso de la red, y además se materializan tres hijos con el
contenido operativo:

| Hijo | Contenido | Caracteres |
|---|---|---|
| `CM-001-doc-002` | Sistema autonómico de asistencia integral (2023) | 27.183 |
| `CM-001-doc-003` | Centro de Crisis 24 h (900 599 316) | 947 |
| `CM-001-doc-004` | Directorio 2026 de Puntos Municipales del Observatorio Regional | 13.844 |

`CM-001-doc-004` es el directorio de centros que faltaba: una fila por
municipio o mancomunidad con teléfono, horario y dirección. Se descartaron las
dos estrategias 2016-2021 enlazadas (caducadas) y la versión EN/FR de la red de
2017 (variante de idioma y desactualizada).

`GC-001-doc-001` (Guardia Civil) e `IG-001-doc-001` (016) se indexan como
página. En `GC-001` el texto sustantivo es la respuesta policial (062, Centros
Operativos de Servicios, patrullas, EMUME y equipos VIOGEN, medidas de
protección); no tiene PDF hijos y el CSV con direcciones de las EMUME no es
procesable por el extractor (solo HTML y PDF). En `IG-001` el texto es la
descripción completa del servicio (canales, horarios, idiomas, accesibilidad);
sus 31 PDF son logotipos, tarjetas del número y un único folleto en 20 idiomas,
es decir, material promocional y variantes de idioma.

Limitación conocida de `GC-001`: la página es un diseño de dos columnas y
`_extract_main_region` toma el contenedor `.content` completo, así que **5 de
sus 13 fragmentos son el menú lateral**. Se midió un filtro genérico por
densidad de enlaces: descartaría también tablas legítimas (protocolos
`SAN-001`, anexos del BOE), así que no se aplicó; corregirlo exige un
extractor de *boilerplate* por columnas.

`INDEX` se regeneró en esa pasada (1.236 fragmentos, 31 documentos; 30 vectores
nuevos); la ampliación territorial de 2026-11-30 lo llevó a 1.591. `RAG` no
cambió ningún prompt: los hijos de `CM-001` quedan en los puestos 17-40 de la
selección global y sus `support_domain` no están en los dominios enrutados (ver
`docs/rag.md`).

## Comandos

```bash
# Ver la selección sin ejecutar nada
python main.py --proc CORPUS --subject default --dry-run

# Pipeline completo: fetch -> extract -> queue -> review
python main.py --proc CORPUS --subject default

# Reanudar desde un paso
python main.py --proc CORPUS --subject default --step fetch
python main.py --proc CORPUS --subject default --step extract
python main.py --proc CORPUS --subject default --step queue
python main.py --proc CORPUS --subject default --step review

# Prueba de humo y recálculo
python main.py --proc CORPUS --subject default --limit 2
python main.py --proc CORPUS --subject default --step extract --force

# Registrar una fuente nueva que no cuelga de ninguna existente
python main.py --proc CORPUS --subject default --dry-run --url https://…/pagina.html
```

`--step` arranca en ese paso y continúa hasta el final. `--limit` limita el
número de fuentes seleccionadas. `--force` recalcula el paso y los posteriores.

## Flujo de trabajo en cuatro pasos

```bash
# 1. Registrar una fuente nueva que no cuelga de otra (una sola línea)
python main.py --proc CORPUS --subject default --dry-run --url https://…/pagina.html

# 2. Descargar, extraer y generar review_queue.jsonl + review_decisions.jsonl
python main.py --proc CORPUS --subject default

# 3. Abrir SOLO review_decisions.jsonl, revisar las filas con decision
#    "pending" y cambiar a "verified" o "rejected". Para hijos, pegar la URL
#    en include_children o consultar las referencias c1, c2… en review_queue.

# 4. Aplicar decisiones (materializa hijos y dice qué queda indexable)
python main.py --proc CORPUS --subject default --step review
```

## Pasos

1. **fetch**: descarga cada `source_url` a
   `results/output/{subject}/CORPUS/raw/{source_id}/source.{html|pdf|...}`.
   Comprueba HTTP, tipo de contenido, tamaño máximo y hash; guarda
   `fetch.jsonl` y `failed.jsonl`.
2. **extract**: extrae texto y enlaces. Usa, por orden:
   - contenedor principal reconocible (`#contenido`, `<main>`, `<article>`,
     etc.) para no perder encabezados legales;
   - `trafilatura` para eliminar navegación y plantilla;
   - parser HTML de la biblioteca estándar como último recurso.
   Genera `documents.jsonl`.
3. **queue**: genera `review_queue.jsonl` con una fila por documento pendiente
   (flags, comprobaciones y `child_candidates` numerados `c1`, `c2`…, con PDF
   primero). Es la vista del proceso y **no se edita**. Además crea o actualiza
   `review_decisions.jsonl`, la worklist humana: solo documentos que requieren
   acción humana (pendientes o con decisión humana ya registrada), conservando
   por `document_id` las decisiones, `include_children`, `index_parent` y
   `notes`. Las filas nuevas nacen con `decision: "pending"`; los aprobados
   automáticamente no entran en esta worklist.
4. **review**: aplica solo las filas de `review_decisions.jsonl` con
   `decision: "verified"` o `"rejected"`. Las filas `pending` se conservan sin
   tocar. Materializa los hijos pedidos con `include_children`, resuelve
   duplicados y actualiza `content_status`, `index_eligible`, notas y fecha de
   revisión. Después refresca `review_queue.jsonl` con lo que siga pendiente.

## Salidas

En `results/output/{subject}/CORPUS/`:

- `sources.jsonl` — fuentes seleccionadas del manifiesto.
- `fetch.jsonl` — resultado de cada descarga (URL final, tipo, hash, ruta).
- `documents.jsonl` — documento extraído, metadatos, texto, enlaces y estado.
- `review_queue.jsonl` — vista generada por el proceso, **solo lectura**. Una
  fila por documento pendiente con flags, comprobaciones, `child_candidates` y
  `content_preview`; no contiene decisiones.
- `review_decisions.jsonl` — worklist humana. Solo filas que requieren acción
  humana o que ya tienen decisión humana; es el único fichero que se edita.
  Ficha compacta: `document_id`, `source_id`, `title`, URL, `review_flags`,
  `decision` (`pending`/`verified`/`rejected`), `notes` opcionales,
  `include_children` e `index_parent`.
- `legacy/review_decisions.v1.jsonl` — archivo de las decisiones anteriores a
  la migración. Solo lectura.
- `legacy/review_queue.v1.jsonl` — archivo de la antigua cola generada. Solo
  lectura.
- `extra_sources.jsonl` — entrada manual de URLs nuevas (solo URL).
- `sources_extra.jsonl` — fuentes `WEB-###` resueltas a partir de las anteriores.
- `failed.jsonl` — fallos de descarga o extracción.
- `review_errors.jsonl` — decisiones inválidas, documentos inexistentes o hijos
  que no se pudieron materializar.
- `duplicates.jsonl` — contenido duplicado detectado y cómo se resolvió
  (`not_indexed` / `not_materialized`).
- `manifest.json` — selección, fingerprints, conteos, procedencia y
  `steps.review.index_eligible` / `steps.review.warnings`.
- `raw/{source_id}/children/{document_id}/source.{pdf|html}` — hijos
  descargados.

## Revisión manual

La revisión no es “leer 34 fuentes”: es revisar las filas de
`review_decisions.jsonl` que tengan `decision: "pending"`. **Ese es el único
fichero que se edita**; `review_queue.jsonl` es la vista de referencia del
proceso y no se toca. La worklist es deliberadamente compacta: `document_id`,
`source_id`, `title`, `source_url`/`final_url`, `review_flags`, `decision`,
`notes` e `include_children` (más `index_parent` si aplica). El preview, el
tipo de documento, el tamaño, las comprobaciones y los `child_candidates`
están en `review_queue.jsonl` y `documents.jsonl`. `notes` es opcional y no lo
exige el proceso.

El ciclo es:

1. Ejecutar `queue` (o el pipeline completo) para generar la cola y precargar
   pendientes en la worklist.
2. Abrir `review_decisions.jsonl` y cambiar `decision` a `verified` o
   `rejected`; añadir `notes` si hace falta.
3. Si el contenido sustantivo está en un hijo, añadir sus referencias a
   `include_children` en la misma fila.
4. Ejecutar `review`. Las filas `pending` no se aplican; las decididas se
   aplican y la worklist se actualiza sin perder decisiones. La cola se
   refresca con lo que siga pendiente.

### Semántica de las decisiones

El operador solo necesita dos valores finales:

- `pending` → aún no hay decisión. Se conserva en `review_decisions.jsonl`; no
  se aplica.
- `verified` → `verified_content`. **Significa que el contenido del documento
  entra en el corpus**: no se descarta por ser página de directorio o de
  aterrizaje. Solo lo bloquean `index_policy`, `corpus_tier` o la falta de
  texto, y en ese caso el aviso aparece en `manifest.json`
  (`steps.review.warnings`) y en el log.
- `rejected` → `rejected`; no se indexa. Es la forma de **dar de baja un
  documento**: queda `index_eligible: false` y sus hijos heredan el rechazo.

`reject`, `historical`, `needs_child_extraction` y `needs_content_review` se
siguen aceptando al leer ficheros antiguos, pero no forman parte del flujo
actual: `queue` ya no genera decisiones `needs_*` y `review` solo aplica
`verified`/`rejected` (además de `historical` legado).

### Duplicados por contenido

El proceso no se fía solo de la URL: compara el **texto** de los documentos y
resuelve la duplicación él mismo.

- Compara los documentos con 400 caracteres o más. Similitud = Jaccard sobre
  shingles de 5 palabras, con hash exacto como atajo. Umbral **0,85**; si una
  versión tiene menos del 60 % del texto de la otra no se compara (sería un
  resumen, no una copia). Medido en este corpus: la misma norma en PDF
  (`igualdad.gob.es`) y en HTML del BOE da **0,92–0,94**; dos leyes distintas
  (`BOE-001` y `BOE-005`), **0,11**.
- `not_materialized`: si un hijo de `include_children` ya está en el corpus (por
  ejemplo, el PDF de una ley que ya entró desde el BOE), **no se materializa**;
  se descarga, se compara y se descarta, y queda anotado.
- `not_indexed`: si dos documentos ya existentes tienen el mismo contenido, uno
  se conserva como canónico y el otro queda con `duplicate_of` y
  `index_eligible: false`. Nunca se borra: la traza se conserva.
- El canónico se elige, por este orden: fuente del manifiesto antes que
  `WEB-###`, padre antes que hijo, contenido no rechazado, mayor prioridad y,
  como desempate, el `document_id`.
- Todo se reporta en `duplicates.jsonl`, en `manifest.json`
  (`steps.review.duplicates`) y en el log; los verificados que quedan fuera por
  duplicado salen en `warnings` («verificado pero no indexable: duplicado por
  contenido de X»). Nada se excluye en silencio.
- Si prefieres la otra copia, rechaza la canónica (`decision: "rejected"`): en
  la siguiente ejecución se reelige canónico entre las que queden.

### Dar de baja un documento o retirar una fuente

Son dos operaciones distintas y conviene no confundirlas:

- **Quitar un documento del corpus** (es una decisión de contenido): una fila
  con `decision: "rejected"` y `notes` explicando el motivo.

  ```jsonl
  {"document_id": "IG-002-doc-001", "decision": "rejected", "notes": "Página desactualizada; sustituida por BOE-005."}
  ```

  El registro se conserva en `documents.jsonl` con `content_status: rejected`:
  es la traza de que se revisó y no entra. Vale igual para una fuente del
  manifiesto que para una `WEB-###`.

- **Retirar una fuente añadida por error** (no es una decisión de contenido,
  es corregir el alta): borra su línea de `extra_sources.jsonl` y ejecuta el
  pipeline normal. La fuente sale de la selección y su documento desaparece de
  `documents.jsonl` al reejecutarse `extract` (la selección forma parte del
  fingerprint: no hace falta `--force`). Los ficheros ya descargados quedan en
  `raw/WEB-00N/` y se pueden borrar a mano. No hace falta `reject`: si la
  fuente ya no está seleccionada, no se indexa ni se revisa.

### Hijos: un mecanismo y tres ficheros con papeles separados

No hay dos maneras de crear hijos. Hay **una instrucción** (`include_children`
dentro de la fila del padre) y **tres ficheros** que conviene no confundir:

| Fichero | Quién lo escribe | Qué contiene |
|---|---|---|
| `review_queue.jsonl` | El proceso | Documentos pendientes y, por cada uno, `child_candidates` numerados (`c1`, `c2`…) con URL y texto. Solo lectura. |
| `review_decisions.jsonl` | **Tú** (el proceso solo precarga pendientes y conserva decisiones) | La worklist humana; aquí van `decision`, `notes` e `include_children`. |
| `documents.jsonl` | El proceso | Los documentos reales, incluidos los hijos, cada uno con su `document_id` y `parent_document_id`. |

Dicho de otro modo: en `review_decisions.jsonl` **no aparece**
`IG-003-doc-002`. Lo que aparece es una fila de `IG-003-doc-001` con
`include_children`; el `IG-003-doc-002` se crea como registro en
`documents.jsonl` y hereda la decisión del padre. Esa es la relación
padre→hijo que se ve en el corpus, no una segunda forma de declararla.

Una página puede tener el contenido correcto y, aun así, no ser el documento
que interesa indexar (por ejemplo, un directorio cuyo contenido sustantivo es
un PDF). En ese caso, la misma decisión lo declara:

```jsonl
{"document_id": "IG-003-doc-001", "decision": "verified", "index_parent": false, "include_children": ["c1"], "notes": "Página correcta; el contenido está en la guía PDF en español de 2024."}
```

- `include_children` acepta referencias `c1`, `c2`… (las que muestra
  `review_queue.jsonl`), URLs completas u objetos `{"ref": "c1"}` /
  `{"url": "https://…"}`. Las URLs son más auditables; las referencias son más
  rápidas de escribir.
- **Nada se descarga por su cuenta.** Tener `pdf_child_links_detected` o
  `child_candidates` no incorpora nada: el proceso no elige por ti. Solo
  materializa lo que esté en `include_children`.
- Un hijo puede ser a su vez padre: su decisión puede llevar su propio
  `include_children`, así que se admiten cadenas **fuente → hijo → nieto**.
  El límite es `params.corpus.max_child_depth` (3 por defecto); al alcanzarlo
  se registra el motivo en `review_errors.jsonl` y no se materializa más.
  Cada hijo guarda `root_document_id` además de `parent_document_id`.
- Las decisiones pueden ir en cualquier orden: la materialización itera hasta
  punto fijo, así que una línea para un hijo que aún no existe se resuelve
  cuando su padre lo crea.
- Cada hijo se descarga a `raw/{source_id}/children/{document_id}/`, se extrae
  y se registra como `{source_id}-doc-00N` con `document_level: "child"`,
  `parent_document_id` y `document_url` del hijo. Hereda emisor, ámbito
  territorial, categorías, `index_policy` y `corpus_tier` del padre (un
  `index_child_documents_only` del padre pasa a `index_after_content_review`
  en el hijo).
- Los hijos **heredan la decisión del padre** si no tienen línea propia
  (`decision_inherited_from`), de modo que no hay que escribir una línea más.
  Si se escribe una línea propia para el hijo, prevalece.
- `index_parent: false` aprueba la página pero no mete su texto en el corpus
  (`index_scope: "children_only"`). Es lo recomendable cuando la página es un
  menú. Por defecto el padre también se indexa.
- La segunda ejecución no duplica hijos: se reutiliza el documento ya
  materializado.

Para la guía de derechos (`IG-003`) se descargó el PDF en español (61 páginas,
172.253 caracteres) y se excluyeron las 16 traducciones de la misma guía:
indexarlas produciría casi-duplicados y ruido de recuperación.

La revisión de datos críticos —teléfonos, horarios, requisitos, artículos
legales y ámbito territorial— debe ser humana. El proceso puede automatizar la
extracción y las comprobaciones, pero no la aprobación final.

## Fuentes nuevas que no cuelgan de ninguna existente

Cuando una página nueva interesa y no es hija de nada, no se escribe a mano en
`review_decisions.jsonl`: se registra como entrada aparte y `queue` le crea su
fila pendiente en la worklist. Un solo comando, **en una sola línea** (el `\`
de ejemplo anterior era un salto de línea del terminal y rompe la orden si se
copia):

```bash
python main.py --proc CORPUS --subject default --dry-run --url https://www.boe.es/buscar/doc.php?id=BOE-A-2022-14630
```

`--dry-run` registra la URL y muestra la selección resultante **sin descargar
nada**. Quita `--dry-run` para ejecutar el pipeline completo.

También se puede editar a mano `results/output/{subject}/CORPUS/extra_sources.jsonl`
(una línea por URL, admite `notes`, `title`, `issuer` y `priority`):

```jsonl
{"url": "https://www.boe.es/buscar/doc.php?id=BOE-A-2022-14630", "notes": "Detectada en revisión."}
```

### Qué hace el sistema y qué no

| Comprobación | ¿Se hace sola? | Dónde se ve |
|---|---|---|
| URL sintácticamente válida (`http`/`https`) | Sí | `manifest.json` → `intake.ignored`, y aviso en el log |
| Ya está en el manifiesto de fuentes | Sí | `intake.ignored` con `manifiesto: <source_id>` |
| Ya está descargada como documento o hijo | Sí | `intake.ignored` con `documento: <document_id>` |
| Duplicada entre entradas | Sí | `intake.ignored` con `duplicada (WEB-00N)` |
| Mismo contenido en otra URL | Sí, en `review` | `duplicates.jsonl`, `duplicate_of`, `index_eligible: false` |
| HTTP 200, tipo de contenido y tamaño | Sí, al hacer `fetch` | `failed.jsonl` |
| Existe en el sitio y tiene contenido | Sí, al hacer `extract` | `review_flags` (`short_content`, `empty_content`, `pdf_no_text`) |
| Elegir sus enlaces hijos | **No** | los verás en `review_queue.jsonl` como `child_candidates`; se incorporan solo si los pones en `include_children` en `review_decisions.jsonl` |
| Ámbito territorial, emisor, categorías | **No** | `scope_unverified` y `verification_note`: los confirmas tú |

La comparación de URLs ignora el esquema (`http`/`https`), la barra final y el
fragmento (`#…`), así que `https://x/guia.pdf` y `http://x/guia.pdf#pag=3`
cuentan como la misma.

### Reglas de los metadatos

- `priority` P1, `content_status: needs_content_review`,
  `index_policy: index_after_content_review`, `review_required_before_ingest:
  true`, `acquisition_status: manual_intake`, `origin: manual_intake`.
- `corpus_tier` es `institutional_primary` **solo** si el dominio ya figura como
  institucional en el manifiesto; si no, `complementary_third_sector` (no
  indexable por defecto: incorporar tercer sector es una decisión de política
  del corpus, no de revisión por documento).
- `geographic_scope: unknown_verify` → flag `scope_unverified`: hay que
  confirmar el ámbito antes de aprobar.
- Los IDs asignados se conservan entre ejecuciones: borrar una entrada del
  fichero no renumera las demás.

Desde ahí la fuente recorre `fetch → extract → queue → review` como cualquier
otra, y se aprueba en `review_decisions.jsonl` con el formato habitual.

| Fichero | Lo escribe | Contenido |
|---|---|---|
| `extra_sources.jsonl` | Operador (o `--url`) | URLs nuevas a incorporar |
| `sources_extra.jsonl` | Proceso | Fuentes `WEB-###` resueltas (no editar) |
| `review_queue.jsonl` | Proceso | Cola de pendientes y candidatos (solo lectura) |
| `review_decisions.jsonl` | Operador | Worklist de decisiones humanas e hijos |

## Flags de revisión

- `empty_content`, `short_content`, `pdf_no_text`: problemas de extracción.
- `regional_or_local_scope`: fuente autonómica o local; no presentar como
  nacional.
- `scope_unverified`: ámbito sin verificar (habitual en fuentes `WEB-###`).
- `needs_child_extraction`: página padre que requiere documentos hijos.
- `directory_or_catalogue`: directorio o catálogo; no indexar como documento
  final.
- `child_links_detected`, `pdf_child_links_detected`: hay enlaces hijos o PDF
  que pueden ser documentos indexables.
- `source_requires_review`: la fuente sigue en estado de revisión.

## Dependencias

- `trafilatura` (y `lxml`) para extracción de contenido principal.
- `pymupdf` o el binario del sistema `pdftotext` para PDF. El proceso intenta
  `pymupdf` y, si no está, usa `pdftotext`.

## Límites actuales

- La extracción de hijos es manual: no recorre enlaces por su cuenta; hay que
  indicar con `include_children` cuál se quiere (`review_queue.jsonl` ya lista
  los candidatos numerados `c1`, `c2`…). Profundidad máxima 3.
- Las fuentes `WEB-###` entran con prioridad P1 y metadatos conservadores: hay
  que confirmar ámbito, emisor y categorías antes de aprobarlas.
- `SAN-002` necesita el PDF completo; `JUST-001` y `SAN-001` necesitan
  directorio/catálogo; `NETWORK-001` queda fuera del corpus principal.
- No hay detección de idioma ni OCR. Si un PDF es escaneado quedará
  `pdf_no_text` y no debe aprobarse.
- `BOE-005` (238.165 caracteres), `IG-003-doc-002` (172.253 caracteres, 61
  páginas) y `BOE-001`/`BOE-002` se trocean en `INDEX` por artículo/ventana.
- `INDEX` filtra por `index_eligible`; `content_status`, `corpus_tier` y
  ámbito territorial se aplican al decidir la elegibilidad en `review`.
- Queda corregir la normalización de enlaces malformados de `GC-001`
  (`href="https:www.boe.es/..."`).
