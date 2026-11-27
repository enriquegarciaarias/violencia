# CORPUS — descarga, extracción y cola de revisión

`CORPUS` es el proceso que convierte el manifiesto de fuentes RAG v1.1 en
documentos revisables. **No indexa**: descarga, extrae texto, detecta
páginas padre/directorios y deja una cola de revisión explícita para que
`INDEX` solo consuma documentos verificados.

## Alcance del MVP

La selección por defecto es:

- prioridad `P0`;
- `content_status = needs_content_review`;
- `index_policy = index_after_content_review`;
- `corpus_tier = institutional_primary`.

Eso produce 13 fuentes:

`BOE-001`, `BOE-002`, `BOE-005`, `CM-001`, `GC-001`, `IG-001`, `IG-002`,
`IG-003`, `IG-004`, `JUST-002`, `POL-001`, `POL-002`, `SAN-002`.

`JUST-001` y `SAN-001` son P0, pero requieren extracción de hijos y quedan
fuera de esta primera pasada. `HOUS-002` y `HEALTH-002` siguen siendo huecos
explícitos. El tercer sector (`NETWORK-001`) no se incluye.

**Estado (2026-11-27):** 13/13 fuentes descargadas y extraídas, 0 fallos y
13 documentos en `documents.jsonl`; 10 siguen en `review_queue.jsonl` y 3 están
verificados (`BOE-001`, `BOE-002`, `CM-001`). Solo `BOE-001` y `BOE-002` son
indexables; `CM-001` es un directorio y no se indexa como documento único. Los
hijos de `SAN-002`, `JUST-001` y `SAN-001` quedan pendientes.
`review_decisions.jsonl` tiene 13 líneas: 3 `verified`, 5
`needs_content_review` y 5 `needs_child_extraction`.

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
```

`--step` arranca en ese paso y continúa hasta el final. `--limit` limita el
número de fuentes seleccionadas. `--force` recalcula el paso y los posteriores.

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
3. **queue**: genera `review_queue.jsonl` con los documentos pendientes,
   sus flags y una lista de comprobaciones sugeridas.
4. **review**: aplica `review_decisions.jsonl` si existe. Actualiza
   `content_status`, `index_eligible`, notas y fecha de revisión.

## Salidas

En `results/output/{subject}/CORPUS/`:

- `sources.jsonl` — fuentes seleccionadas del manifiesto.
- `fetch.jsonl` — resultado de cada descarga (URL final, tipo, hash, ruta).
- `documents.jsonl` — documento extraído, metadatos, texto, enlaces y estado.
- `review_queue.jsonl` — cola de revisión con flags y comprobaciones.
- `review_decisions.jsonl` — propuesta editable de decisiones por documento.
- `failed.jsonl` — fallos de descarga o extracción.
- `review_errors.jsonl` — decisiones inválidas o documentos inexistentes.
- `manifest.json` — selección, fingerprints, conteos y procedencia.

## Revisión manual

La revisión no es “leer 34 fuentes”: es revisar los documentos que el proceso
marca como pendientes. En la ejecución del 2026-11-27 ya existe
`results/output/default/CORPUS/review_decisions.jsonl` con los 13 documentos;
3 están verificados y 10 siguen pendientes. Es una **propuesta de trabajo**, no
una aprobación. Cada línea incluye
`source_url` (URL del manifiesto), `final_url` (URL tras redirecciones),
`raw_file` (copia local) y `document_kind` para poder comprobar el contenido.
Edita cada línea y cambia `decision` a `verified` solo después de comprobar el
documento; las líneas con `needs_child_extraction` indican páginas que
requieren extraer hijos.

El formato es una línea por documento:

```jsonl
{"document_id": "IG-001-doc-001", "final_url": "https://violenciagenero.igualdad.gob.es/informacion-3/recursos/telefono016/", "decision": "verified", "notes": "Teléfonos y horarios comprobados el 2026-11-27."}
{"document_id": "JUST-002-doc-001", "final_url": "https://www.mjusticia.gob.es/es/ciudadania/tramites/asistencia-juridica-gratuita", "decision": "needs_content_review", "notes": "La página es muy breve; buscar el PDF o el trámite completo."}
{"document_id": "SAN-002-doc-001", "final_url": "https://www.sanidad.gob.es/organizacion/sns/planCalidadSNS/equidad/saludGenero/vcm/ccicvggt/pcasvsex2023.htm", "decision": "needs_child_extraction", "notes": "Extraer el protocolo PDF enlazado."}
```

Después:

```bash
python main.py --proc CORPUS --subject default --step review
```

Decisiones admitidas:

- `verified` → `verified_content`; `index_eligible = true` solo si la política
  es `index_after_content_review`, el tier es `institutional_primary`, hay
  contenido y el documento no es una página padre, directorio, catálogo o
  landing (`document_kind` indexable: `html_page`, `pdf_document` o
  `text_document`).
- `reject` → `rejected`; no se indexa.
- `historical` → `historical`; no se indexa en el corpus principal.
- `needs_child_extraction` → queda pendiente de extraer hijos.
- `needs_content_review` → sigue pendiente.

La revisión de datos críticos —teléfonos, horarios, requisitos, artículos
legales y ámbito territorial— debe ser humana. El proceso puede automatizar la
extracción y las comprobaciones, pero no la aprobación final.

## Flags de revisión

- `empty_content`, `short_content`, `pdf_no_text`: problemas de extracción.
- `regional_or_local_scope`: fuente autonómica o local; no presentar como
  nacional.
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

- Todavía no hay extracción automática de documentos hijos: la primera pasada
  deja la página padre y los enlaces para revisión.
- `SAN-002` necesita el PDF completo; `JUST-001` y `SAN-001` necesitan
  directorio/catálogo; `NETWORK-001` queda fuera del corpus principal.
- No hay detección de idioma ni OCR.
- `INDEX` debe filtrar por `index_eligible`, `content_status`,
  `corpus_tier` y ámbito territorial.
