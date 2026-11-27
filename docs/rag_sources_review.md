# Revisión de fuentes RAG y del manifiesto maestro

**Fecha:** 2026-11-27

**Documentos revisados:**

- `docs/metodologia.md`, sección «Fuentes de RAG».
- `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro.json` (v1.0, 36 registros).

## Veredicto

La sección de fuentes de RAG es **coherente con el objetivo del experimento y
técnicamente viable**. Separa correctamente tres cosas que no deben mezclarse:
Guan et al. como referencia bibliográfica, el dataset de Hugging Face como
fuente de los 60 casos y el corpus institucional español como base documental
de la condición B. Conserva las 14 etiquetas nativas y los 8 grupos
experimentales, incorpora las seis categorías minoritarias bajo `other` y
plantea una recuperación condicionada por necesidad, territorio y tipo de
recurso. La propuesta de evaluación (pertinencia, fundamentación, trazabilidad
y análisis de errores) también es adecuada.

El JSON es un **buen manifiesto de adquisición**, no un corpus listo para
indexar. Tiene 36 fuentes, metadatos ricos y notas metodológicas valiosas, pero
mezcla el esquema de fuentes con el esquema de documentos, contiene vocabularios
inconsistentes, varias URLs candidatas que ya no existen y algunos registros
que todavía son marcadores de posición. Es una base excelente para construir
`CORPUS`, pero antes necesita una normalización y una verificación de contenido.

## Lo que está bien

- **Cobertura taxonómica:** las 14 etiquetas nativas y los 8 grupos están
  representados a nivel de fuente. Las seis categorías minoritarias se mantienen
  en `other` sin perder su etiqueta original.
- **Metadatos útiles para recuperación:** `support_domain`, `geographic_scope`,
  `territory_fields`, `extract_fields`, `format_expected`, `ingestion_method`,
  `priority`, `refresh_policy` y `rag_use`.
- **Notas metodológicas explícitas:** no indexar fuentes sin verificar, no
  duplicar vectores, filtrar territorialmente, no usar DERA como directorio de
  centros, no mezclar foros/testimonios y separar el corpus de tercer sector.
- **Estados realistas:** distingue URL verificada, página de aterrizaje,
  candidata, investigación pendiente, alias duplicado y registro interno.
- **Base del dataset correcta:** 273 filas, 271 válidos, 60 experimentales, 14
  etiquetas y 8 grupos, con la revisión `e80969d0…`.
- **Trazabilidad:** cada registro conserva `source_id`, emisor, URL, fecha de
  comprobación y nota de verificación.

## Inconsistencias y riesgos

### 1. El manifiesto de fuentes no es el esquema de documentos

Los registros usan `source_id`, `url` y `status`; el esquema propuesto para el
corpus usa `document_id`, `source_url`, `content` y `verification_status`. Una
fuente puede producir **varios documentos** (por ejemplo, los artículos de una
ley, las filas de DERA o las oficinas de un directorio). Por tanto:

- `source_id` no debe convertirse sin más en `document_id`.
- El corpus debe ser un `documents.jsonl` separado, con una clave foránea
  `source_id` y un `document_id` único por documento o fragmento.
- Conviene añadir un `document_selector` a cada fuente (qué parte se extrae:
  «artículo 124», «una fila por comunidad», «una oficina por registro»).

### 2. `verified_url` no significa contenido verificado

`verified_url` solo indica que la URL oficial existe. No garantiza que el
contenido sea vigente, completo o adecuado. Ejemplos claros:

- `SAN-004` es el protocolo de 2012; la propia nota dice que no debe usarse
  para violencia sexual donde el protocolo de 2023 es el vigente.
- `ECON-001` es una publicación estadística 2006-2022; su nota advierte que no
  es guía de aplicación actual.

Conviene separar dos estados:

- `acquisition_status`: estado de la URL/fuente.
- `content_status`: `verified_content`, `needs_content_review`, `historical`,
  `superseded`, `unavailable`, `not_a_source`.

Y añadir `last_url_checked` y `last_content_verified` por separado.

### 3. `review_required_before_ingest` es ambiguo e inconsistente

`IG-005` e `IG-006` son `verified_landing_page` y tienen
`review_required_before_ingest: false`, pero son páginas de aterrizaje que
necesitan extracción y comprobación de documentos hijos. Deberían requerir
revisión hasta que exista contenido verificado. Lo mismo aplica a cualquier
`verified_url` antes de la verificación de contenido.

### 4. Etiquetas nativas no exactas

El dataset usa estas etiquetas exactas (ver `sources/ingest/categories.py`):

- `DV report procedure/Documentation`
- `Healthcare information (counselling, psychiatrist, doctor etc.)`

El JSON usa a veces `Reporting` y `Healthcare information`. Si se cruzan por
igualdad exacta, esas fuentes no se asignarán a la categoría correcta. Hay que
normalizar con un mapa de alias:

```python
CATEGORY_ALIASES = {
    "Reporting": "DV report procedure/Documentation",
    "Healthcare information": "Healthcare information (counselling, psychiatrist, doctor etc.)",
}
```

### 5. `geographic_scope` y `territory_fields` mezclan tipos

El esquema común propone `national|autonomous_community|province|municipality|regional_limited`,
pero el JSON usa además `national_framework_regional_management`,
`autonomous_communities`, `regional_and_local`, `national_and_regional` y
`not_applicable`. Además, `territory_fields.autonomous_community` a veces es
`null`, a veces una cadena (`"multiple"`, `"varies"`, `"SNS common framework"`)
y a veces una lista de comunidades (`JUST-001`).

Propuesta:

- `geographic_scope`: enum cerrado.
- `autonomous_communities`: lista de comunidades autónomas reales.
- `province` y `municipality`: campos escalares, nulos cuando no aplican.
- `territory_notes`: texto libre para «marco común SNS», «implementación
  autonómica», «múltiples», etc.

### 6. Los alias duplicados no tienen un campo canónico legible por máquina

`HEALTH-001`, `CHILD-001` y `CHILD-002` son `duplicate_alias`, pero el vínculo
con su canónico solo está en prosa (`verification_note`/`ingestion_method`).
Añadir `canonical_source_id`:

- `HEALTH-001` → `SAN-004`
- `CHILD-001` → `BOE-003`
- `CHILD-002` → `SAN-005`

Y `index_policy: "alias_only"` para ellos.

### 7. `index_policy` no discrimina

Todos los registros tienen `index_if_verified_and_non_duplicate`. Eso no sirve
para `internal_only` ni para `duplicate_alias`. Valores propuestos:

- `index_after_content_review`
- `index_child_documents_only`
- `alias_only`
- `do_not_index`

### 8. Registros que todavía son marcadores de posición

- `HOUS-001`: URL raíz de BOE; debe apuntar al Real Decreto 326/2026 concreto.
- `HOUS-002`: apunta a DERA, que es agregado, no directorio de centros.
- `ECON-002`: URL raíz de SEPE; hay páginas específicas para víctimas.
- `NETWORK-001`: URL raíz de la DGVG; hay una página de asociaciones, pero no
  es un directorio de servicios.
- `HEALTH-002`: `candidate_subdocument` sin URL hija concreta.

### 9. Cobertura insuficiente en algunos ámbitos

Con los 18 `verified_url` actuales:

| Grupo | Fuentes verificadas | Observación |
|---|---:|---|
| communication | 9 | Mejora al promover 016, ATENPRO y Punto Violeta |
| dv_knowledge | 5 | Añadir «Qué hacer» y «Cómo detectarla» |
| legal | 7 | Promover derechos, acreditación, justicia gratuita y extranjeras |
| safety_planning | 4 | Añadir ATENPRO, control telemático y autoprotección |
| police | 2 | Solo UFAM y Guardia Civil; falta promover denuncia |
| shelters_agencies | 7 | DERA es agregado; cobertura regional muy centrada en Madrid |
| childbearing | 7 | Cobertura razonable |
| reporting | 5 | Promover el PDF de denuncia y el subdocumento sanitario |
| other | 15 | Finance, Housing y Survivors siguen siendo los puntos débiles |

Las etiquetas nativas con **cero fuentes verificadas** son:

- `DV survivors’ network/ (Online) support groups` (solo `NETWORK-001`,
  `research_required`).
- `Miscellaneous (Other)` (correcto: no debe tener corpus específico).

`Police` solo tiene dos fuentes verificadas (`POL-001` y `GC-001`); `POL-002`
es candidata pero su PDF responde correctamente.

## Verificación de URLs (2026-11-27)

Se comprobaron las URLs candidatas y algunas de las principales. Resultado:

| Registro | URL actual | Resultado | Acción |
|---|---|---|---|
| `IG-001` | `…/informacionUtil/recursos/telefono016/` | 200, redirige a `…/informacion-3/recursos/telefono016/` | Usar la URL canónica y promover a `verified_url` |
| `IG-002` | `…/informacionUtil/recursos/servicioTelefonicoAtencionProteccion/` | **404** | Usar `…/informacion-3/recursos/serviciotecnico/` (ATENPRO) |
| `IG-003` | `…/informacionUtil/derechos/` | **404** | Usar `…/informacion-3/derechos/` |
| `IG-004` | `…/informacionUtil/acreditacion/` | 200, redirige a `…/informacion-3/acreditacion/` | Usar la URL canónica |
| `IG-007` | `…/informacionUtil/PuntoVioleta/` | 200, redirige a `…/informacion-3/puntovioleta/` | Usar la URL canónica |
| `JUST-002` | `https://www.mjusticia.gob.es/ciudadania/justicia-gratuita` | 200 pero **página de error** | Usar `https://www.mjusticia.gob.es/es/ciudadania/tramites/asistencia-juridica-gratuita` |
| `POL-002` | `https://www.policia.es/miscelanea/ufam/info_proceso_denuncia.pdf` | 200, PDF | Promover a `verified_url`; revisar versión |
| `HOUS-001` | `https://www.boe.es/` | 200, raíz | Usar `https://www.boe.es/buscar/act.php?id=BOE-A-2026-8872&p=20261022&tn=1` |
| `ECON-002` | `https://www.sepe.es/` | 200, raíz | Sustituir por páginas específicas de SEPE |
| `016 PDF` | `https://violenciagenero.igualdad.gob.es/wp-content/uploads/Servicio_016.pdf` | 200, PDF | Documento hijo de `IG-001` |

La URL del Real Decreto 326/2026 se comprobó además por contenido: el título es
«Real Decreto 326/2026, de 22 de abril, por el que se regula el Plan Estatal de
Vivienda 2026-2030» y su artículo 124 se refiere expresamente a víctimas de
violencia de género, violencia sexual, trata y explotación. Es una fuente de
alto valor para `Housing`.

### Páginas específicas de SEPE para Finance

- `https://sepe.es/HomeSepe/prestaciones-desempleo/quiero-cobrar-el-paro/soy-victima-de-violencia-de-genero-o-domestica.html`
  — «Soy víctima de violencia de género o doméstica».
- `https://sepe.es/HomeSepe/prestaciones-desempleo/subsidio-desempleo/victimas-violencia-genero-o-sexual.html`
  — «Subsidio para víctimas de violencia de género o sexual».
- `https://www.sepe.es/HomeSepe/encontrar-trabajo/plan-recuperacion-transformacion-resiliencia_Lectura-Facil/empleo-mujer_Lectura-Facil`
  — programas de empleo para mujeres víctimas.

Las tres responden 200 y sustituyen con ventaja la URL raíz de `ECON-002`.

## Fuentes adicionales recomendadas

La propia web de la DGVG ofrece páginas que cubren huecos del manifiesto. Todas
responden 200:

| Nueva fuente | URL | Uso |
|---|---|---|
| Guía del sistema de acción y coordinación | `https://violenciagenero.igualdad.gob.es/informacion-3/guia/` | Marco transversal: actores, coordinación y itinerarios |
| Autoprotección | `https://violenciagenero.igualdad.gob.es/informacion-3/autoproteccion/` | Safety planning; no es un plan individual |
| Mujeres extranjeras | `https://violenciagenero.igualdad.gob.es/informacion-3/extranjeras/` | Legal/derechos de residencia y acreditación |
| Dispositivos de control telemático | `https://violenciagenero.igualdad.gob.es/informacion-3/recursos/dispositivoscontroltelematico/` | Safety planning y medidas de alejamiento |
| Asociaciones | `https://violenciagenero.igualdad.gob.es/informacion-3/asociaciones/` | Semilla del corpus complementario de tercer sector |
| Qué hacer | `https://violenciagenero.igualdad.gob.es/informacion-3/quehacer/` | DV knowledge / comunicación |
| Cómo detectarla | `https://violenciagenero.igualdad.gob.es/informacion-3/comodetectarla/` | DV knowledge / indicadores |

No se recomienda añadir `…/informacion-3/lecturafacil/`: su título es
«Testimonios» y el manifiesto prohíbe usar testimonios como evidencia
institucional. Habría que verificar su contenido antes de considerarla.

## Cobertura después de las correcciones

Si se aplican las promociones y las fuentes adicionales, se pasaría de 18 a
aproximadamente 34 fuentes con URL verificada. No todas serán documentos
indexables directamente: algunas son catálogos, páginas padre o directorios que
deben generar documentos hijos. Aun así, la cobertura mejora de forma clara:

- `Communication`: 016 (teléfono, WhatsApp, correo, chat, 53 idiomas,
  accesibilidad), ATENPRO y Punto Violeta.
- `Safety planning`: ATENPRO, control telemático, autoprotección y guía de
  coordinación.
- `Legal`: guía de derechos, acreditación, justicia gratuita y mujeres
  extranjeras.
- `Finance`: BOE 1452/2005, SEPE (RAI, subsidio, empleo), ECON-001 como
  contexto histórico y CM-005 para apoyo al empleo.
- `Housing`: Real Decreto 326/2026 (artículos 124-125) y red de Madrid.
- `Survivors`: página de asociaciones como semilla, pero sigue siendo el ámbito
  más débil y requiere curación manual.

## Decisiones metodológicas pendientes

### Idioma y recuperación

Los posts están en inglés y el corpus en español. Hay dos opciones:

1. **Recomendada:** usar un modelo de embeddings multilingüe (por ejemplo,
   `bge-m3` o `multilingual-e5-large`), indexar los documentos en español y
   consultar con el post original en inglés. Mantener el texto original como
   entrada del LLM. No se altera la situación descrita.
2. **Alternativa:** traducir la consulta al español antes de recuperar y
   comparar `Recall@k`/`nDCG@k` con y sin traducción, tal como propone la
   metodología. Sería una ablación, no el flujo principal.

BM25 es léxico: si se usa sobre documentos en español, una consulta en inglés no
funcionará bien. Para el flujo principal conviene apoyarse en embeddings
multilingües y metadatos; BM25 puede añadirse como ablación con consultas
traducidas.

### Territorio

Los posts no tienen procedencia geográfica documentada y el corpus contiene
muchas fuentes de Madrid. Para no presentar recursos autonómicos como
nacionales:

- El flujo principal debería priorizar fuentes de alcance nacional.
- Las fuentes autonómicas solo deberían recuperarse si el caso menciona esa
  comunidad o si el diseño experimental lo justifica.
- El prompt de B debe exigir indicar el ámbito territorial y no generalizar
  recursos de Madrid a toda España.
- La evaluación debe comprobar explícitamente la «aplicabilidad territorial».

### Tercer sector

El corpus complementario (asociaciones, entidades sociales) debe mantenerse
separado del corpus gubernamental, con un campo `corpus_tier` y sin mezclarlo
con testimonios o foros. La página de asociaciones es una semilla, no un
directorio de servicios: habrá que verificar cada entidad y cada servicio.

## Cambios propuestos al manifiesto (v1.1)

### Campos

Añadir o separar:

- `canonical_source_id`
- `acquisition_status`
- `content_status`
- `last_url_checked`
- `last_content_verified`
- `index_policy` con valores discriminativos
- `corpus_tier` (`institutional_primary`, `complementary_third_sector`,
  `internal`)
- `document_selector`
- `autonomous_communities`, `province`, `municipality` y `territory_notes`
- `supersedes` / `superseded_by` / `supersession_note`
- `document_version`
- `legal_reference`
- `review_required_before_ingest`

Mantener `source_id`, `title`, `issuer`, `source_type`, `source_url`,
`native_categories`, `category_group`, `support_domain`, `geographic_scope`,
`extract_fields`, `ingestion_method`, `priority`, `refresh_policy`, `rag_use` y
`verification_note`.

### Glosario de estados

`content_status` es un **campo de cada registro** del manifiesto
(`results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`), no un
archivo ni un proceso. `acquisition_status` indica si la URL/fuente se localizó
y comprobó; `content_status` indica si el contenido se ha revisado y puede
indexarse.

- `needs_content_review`: URL verificada, pero contenido pendiente de revisión.
- `needs_child_extraction`: la URL es una página, catálogo o directorio; hay que
  extraer documentos hijos antes de indexar.
- `historical`: documento antiguo o no vigente; solo contexto, no orientación
  actual.
- `alias_only`: registro duplicado; no genera documentos ni vectores.
- `no_document_yet`: no hay documento verificado; hueco explícito.
- `not_a_source`: registro interno de curación; no se indexa.
- `verified_content`: contenido revisado y apto para indexar. Actualmente no hay
  ningún registro del manifiesto en este estado; la verificación operativa de
  `CORPUS` se registra en `documents.jsonl` y `review_decisions.jsonl`.

`review_required_before_ingest` es un booleano derivado de `content_status`;
no es un fichero ni una cola de trabajo.

### Registros concretos

- `IG-001`: URL canónica y `verified_url`.
- `IG-002`: URL canónica de ATENPRO y `verified_url`.
- `IG-003`: URL canónica de la guía de derechos y `verified_url`.
- `IG-004`: URL canónica de acreditación y `verified_url`.
- `IG-007`: URL canónica de Punto Violeta y `verified_url`.
- `JUST-002`: URL correcta de asistencia jurídica gratuita y `verified_url`.
- `POL-002`: `verified_url`, con revisión de versión.
- `HOUS-001`: URL del Real Decreto 326/2026 y `verified_url`; extraer artículos
  124-125.
- `ECON-002`: sustituir el portal por tres páginas específicas de SEPE
  (`ECON-002`, `ECON-003` y `ECON-004`); las tres `verified_url`.
- `NETWORK-001`: sustituir por la página de asociaciones;
  `verified_landing_page`, `review_required_before_ingest: true`,
  `corpus_tier: complementary_third_sector`.
- `HEALTH-001` → `canonical_source_id: SAN-004`, `index_policy: alias_only`.
- `CHILD-001` → `canonical_source_id: BOE-003`, `index_policy: alias_only`.
- `CHILD-002` → `canonical_source_id: SAN-005`, `index_policy: alias_only`.
- `MISC-001` → `index_policy: do_not_index`, `corpus_tier: internal`.
- `BOE-005`: añadir la LO 10/2022 de garantía integral de la libertad sexual
  (P0, `verified_url`, texto consolidado).
- `BOE-006`: añadir el RD 738/1997 de ayudas a víctimas de delitos violentos y
  contra la libertad sexual (P1, `verified_url`, texto consolidado).
- `BOE-007`: añadir el RD 752/2022 del Observatorio Estatal de Violencia sobre
  la Mujer (P2, `verified_url`, texto consolidado).
- Añadir `IG-008` a `IG-013` con las páginas adicionales de la DGVG.

## Resultado de la v1.1 (2026-11-27)

Se generó `results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json`
sin sobrescribir la v1.0. El constructor y validador están en
`sources/rag/build_manifest.py`:

```bash
.venv/bin/python -m sources.rag.build_manifest \
  --input results/input/RAG/AERA_Violencia_RAG_fuentes_maestro.json \
  --output results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json

# Validar un manifiesto ya generado sin reconstruirlo
.venv/bin/python -m sources.rag.build_manifest \
  --input results/input/RAG/AERA_Violencia_RAG_fuentes_maestro_v1.1.json --check
```

Resultado:

- **47 registros únicos**: 38 `verified_url`, 3 `verified_landing_page`,
  1 `candidate_subdocument`, 3 `duplicate_alias`, 1 `research_required` y
  1 `internal_only`.
- **Estados de contenido separados**: 34 `needs_content_review`, 6
  `needs_child_extraction`, 2 `historical`, 3 `alias_only`, 1
  `no_document_yet` y 1 `not_a_source`.
- **Políticas de indexado**: 36 `index_after_content_review`, 5
  `index_child_documents_only`, 3 `alias_only` y 3 `do_not_index`.
- **Fuentes nuevas**: `IG-008` a `IG-013` (DGVG), `ECON-003` y `ECON-004`
  (SEPE), `BOE-005` (LO 10/2022, P0), `BOE-006` (RD 738/1997, P1) y
  `BOE-007` (RD 752/2022, P2); `NETWORK-001` se sustituye por la página de
  asociaciones.
- **Correcciones aplicadas**: URLs de `IG-001` a `IG-004`, `IG-007`,
  `JUST-002`, `HOUS-001` y las tres páginas de SEPE; `HEALTH-001`,
  `CHILD-001` y `CHILD-002` tienen `canonical_source_id`; `MISC-001` queda
  como registro interno.
- **Cobertura**: las 14 etiquetas nativas y los 9 grupos tienen al menos una
  fuente. `DV survivors’ network` queda cubierta por `NETWORK-001`, pero es
  tercer sector y requiere curación.
- **Validación**: IDs únicos, etiquetas y grupos exactos, URLs `https` en
  dominios institucionales, alias canónicos, referencias cruzadas, fechas y
  coherencia entre `content_status` y `review_required_before_ingest`.

El `content_status` del manifiesto es independiente de la revisión operativa de
`CORPUS`: los 3 documentos verificados (`BOE-001`, `BOE-002`, `CM-001`) se
marcan en `documents.jsonl` y `review_decisions.jsonl`, no en el registro de la
fuente.

Huecos explícitos que no bloquean el arranque de `CORPUS`: `HOUS-002`
(directorio verificado de centros residenciales) y `HEALTH-002` (documento
hijo de salud sexual en Madrid). Las fuentes con `needs_content_review` y las
2 históricas deben revisarse antes de indexar; las de
`needs_child_extraction` deben generar documentos hijos.

## Correcciones aplicadas a `docs/metodologia.md`

**Estado (2026-11-27):** aplicadas en `docs/metodologia.md`.

- **Línea 209:** el enlace de EMUME apuntaba al dataset de Hugging Face, no a
  EMUME. Sustituido por la página de Guardia Civil (`GC-001`).
- **Línea 443:** la frase «El corpus orif¡ginal es en inglés…» estaba corrupta.
  Reescrita con la decisión de recuperación multilingüe y traducción como
  ablación.
- **Línea 306:** el enlace a una imagen de X no era una fuente institucional.
  Sustituido por la página de protocolos del Ministerio de Sanidad (`SAN-001`).
- **Tabla de taxonomías:** usadas las etiquetas exactas del dataset
  (`Shelters/ DV center/ Agency`,
  `Healthcare information (counselling, psychiatrist, doctor etc.)`,
  `DV survivors’ network/ (Online) support groups`).
- **Artefactos de copia:** limpiados `BOE+1`, `Observatorio de Salud de las
  Mujeres+1`, el guion suelto de la línea 146, los iconos `favicons` y los
  parámetros `utm_source=chatgpt.com`.

## Plan de acción recomendado

### P0 — Cerrado (2026-11-27)

1. Crear una versión `v1.1` del manifiesto, sin sobrescribir la v1.0.
2. Normalizar etiquetas nativas, `geographic_scope` y `territory_fields`.
3. Separar `acquisition_status` y `content_status`; ajustar
   `review_required_before_ingest`.
4. Añadir `canonical_source_id` y `index_policy` discriminativo.
5. Aplicar las correcciones de URL verificadas y promover las fuentes.
6. Sustituir los marcadores de posición por fuentes concretas o declararlos
   huecos explícitos.
7. Validar el manifiesto con un script (esquema, etiquetas, URLs, duplicados,
   cobertura).

**Estado:** los puntos 1-7 se completaron el 2026-11-27 con la v1.1 y
`sources/rag/build_manifest.py`.

### P1 — Completar cobertura

8. Finance: BOE 1452/2005 + SEPE (RAI, subsidio, empleo).
9. Housing: Real Decreto 326/2026 + directorios autonómicos o alcance
   nacional/Madrid explícito.
10. Survivors: página de asociaciones + curación de 2-3 entidades.
11. Safety: ATENPRO, control telemático, autoprotección, guía de coordinación.
12. Communication: 016 (teléfono, WhatsApp, correo, chat y accesibilidad),
    ATENPRO y Punto Violeta.
13. Legal: derechos, acreditación, justicia gratuita y mujeres extranjeras.

### P2 — Implementar el pipeline

14. `CORPUS`: descarga, extracción, verificación, deduplicación y generación de
    `documents.jsonl` con el esquema común.
15. `INDEX`: chunking, embeddings multilingües, metadatos y filtros por
    categoría, dominio, territorio, `corpus_tier` y `content_status`.
16. `RAG` (B): mismo prompt y esquema que A + bloque documental; citas
    verificables; ámbito territorial; medida general si los documentos no
    respaldan una recomendación concreta.
17. `EVAL`: rúbrica, FG/TR, taxonomía de errores, análisis pareado y chequeo de
    aplicabilidad territorial.

### Secuencia recomendada: qué bloquea y qué no

- **No bloquea empezar `CORPUS`:** las 34 fuentes con `needs_content_review`
  (más 2 históricas) y las 6 con `needs_child_extraction`. `CORPUS` es
  precisamente el proceso que descarga, extrae y prepara la revisión.
- **Sí bloquea indexar un documento:** que su contenido no esté revisado. No
  hace falta revisar las 34 fuentes de golpe: basta un **corpus mínimo viable**
  de fuentes P0/P1 para la primera iteración de `INDEX`.
- **No bloquea el MVP:** los huecos `HOUS-002` y `HEALTH-002`. Se documentan
  como limitación y se resuelven en una segunda iteración.
- **No debe entrar en el índice principal:** `NETWORK-001` y cualquier fuente
  `complementary_third_sector`; requieren colección separada y curación manual.
- **Sí bloquea `INDEX`:** elegir y probar el modelo de embeddings multilingüe
  (`bge-m3` o `multilingual-e5-large`), definir chunking y filtros de metadatos.

Secuencia propuesta:

1. `CORPUS` MVP con 10-14 fuentes P0: extraer documentos padre e hijos,
   deduplicar y generar `documents.jsonl` + `review_queue.jsonl`. **Hecho**
   (2026-11-27): 13/13 fuentes P0 descargadas, 13 documentos, 3 verificados y
   10 pendientes en `review_queue.jsonl`; los hijos quedan pendientes.
2. Revisar esas fuentes P0 y marcar `verified_content`; mantener el resto como
   `needs_content_review`.
3. `INDEX` MVP solo con documentos revisados, embeddings multilingües y filtros
   por territorio, categoría, `corpus_tier` y `content_status`.
4. `RAG` B y evaluación A/B con ese corpus mínimo.
5. Ampliar a P1/P2, resolver `HOUS-002`/`HEALTH-002` y, si se decide, curar el
   tercer sector en una colección aparte.

## Siguiente paso

El inventario v1.1 está generado y validado, y `CORPUS` MVP P0 ya se ejecutó
(13 fuentes descargadas, 13 documentos, 3 verificados y 10 pendientes). El
siguiente paso es revisar `results/output/default/CORPUS/review_queue.jsonl`,
editar `review_decisions.jsonl` solo para los documentos aprobados y extraer
los hijos de `SAN-002`, `JUST-001` y `SAN-001`. No se debe indexar todavía el
texto de las páginas de aterrizaje, los alias, los registros internos ni el
tercer sector.
