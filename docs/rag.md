# RAG — condición B (LLM con documentación institucional)

`RAG` implementa la condición **B**: el mismo modelo, las mismas instrucciones y
el mismo esquema que la condición A (`BASELINE`), pero con un bloque de
documentación institucional recuperada del índice `INDEX`. **No evalúa**: deja
las respuestas congeladas y trazables para `EVAL`.

## Estado

**Ampliación territorial (2026-11-30): índice de 1591 vectores, B principal
sin cambios.** `CORPUS` pasó a 22 fuentes/42 documentos/36 indexables e
`INDEX` a 1591 fragmentos (+355 por `AND-001`/`AND-002`/`CAT-001`/`CAT-002`).
Sin filtro, los protocolos territoriales entraban en **59 de 60** prompts (145
fragmentos: `CAT-002` 80, `AND-002` 59, `AND-001` 4, `CAT-001` 2) y desplazaban
documentos nacionales. Se añadió `params.rag.exclude_source_prefixes:
["AND-", "CAT-"]` y `Retriever.search(..., exclude_source_prefixes=...)` con
over-fetch. Resultado: **60/60 `prompt_sha256` idénticos**, **0** fragmentos
`AND-*`/`CAT-*` y `RAG --step generate` reutiliza las 60 respuestas. Las fuentes
territoriales quedan en el índice como capacidad latente para la suite
territorial.

**Reejecutada (2026-11-29) sobre el índice de 1236 vectores con enrutado por
dominio de necesidad (`retrieval_version = 2`) y escenario territorial
explícito en B.** 60/60 respuestas, 0 fallos y 0 fallbacks (`qwen3:8b` en
todas); **60 generadas y 0 reutilizadas**, porque el escenario territorial
cambia el `INSTITUTIONAL_HEADER` y, con él, los 60 `prompt_sha256` (la
recuperación es idéntica: mismo contexto medio, 7.784 caracteres). Las 60
respuestas incluyen al menos un recurso recomendado. Se validaron 124 citas:
107 respaldadas y 17 sin respaldo en 12 respuestas, marcadas con la política
`keep` (0 violaciones de política y 0 citas vaciadas). Contexto documental
medio: 7.784 caracteres (mín. 6.018, máx. 8.235). Latencia media 10,93 s
(mediana 11,15 s; máx. 16,11 s).

El enrutado reserva 19 huecos en 17 de los 60 prompts: **`HOUS-001` 10 veces**
(fragmentos de los arts. 124, 125, 126 y 128, elegidos por la consulta de cada
relato) y **`HEALTH-002` 9 veces** (siempre `HEALTH-002-doc-002#0000`, el mejor
de sus 3 fragmentos). `HF0136` y `HF0247` activan los dos dominios y reciben
ambos documentos. Los otros 43 prompts son byte-idénticos a la ejecución
anterior.

Conteo de fuentes recuperadas en los 60 prompts: `SAN-001` 106 fragmentos,
`JUST-001` 51, `IG-002` 26, `IG-003` 12, `HOUS-001` 10, `HEALTH-002` 9,
`POL-002` 6, `BOE-002` 5, `GC-001` 4, `BOE-005` 4, `CM-001` 3, `JUST-002` 1. El
reparto sigue dominado por `SAN-001`, que aporta 248 fragmentos al índice
(20,6 %).

**Ejecución previa (2026-11-28), sin enrutado:** 119 citas (101 respaldadas, 18
sin respaldo en 10 respuestas), contexto medio de 7.920 caracteres y latencia
media de 10,41 s. Sirve de referencia para comparar: el enrutado recorta el
contexto medio (−136 caracteres) porque los artículos legales reservados son
más cortos que los fragmentos de protocolo a los que desplazan, y sube la
latencia media 0,11 s por las búsquedas filtradas adicionales (una por dominio
detectado y relato).

**Ejecución intermedia (2026-11-29), con el índice de 1206 vectores y sin
enrutado:** 0 generadas y 60 reutilizadas; **ninguna consulta recuperaba
`HOUS-001` ni `HEALTH-002`** (0/60 en el `top_k=4`). Ese 0/60 es la motivación
del enrutado: los dos documentos nuevos existían en el índice pero quedaban en
los puestos 7-30 de la similitud coseno.

**Hijos de `CM-001` (2026-11-29): 0 de 60 prompts cambian.** Tras aprobar los
tres hijos de la red madrileña (`CM-001-doc-002/003/004`, 30 fragmentos nuevos),
`prepare` volvió a recuperar los 60 relatos y produjo **60 prompts
byte-idénticos** (0 generados, 60 reutilizados). La causa es doble: sus
`support_domain` son `regional_service_network`, `psychosocial_support` y
`residential_services`, que no están en los dominios enrutados, y en la
selección global el mejor fragmento (`CM-001-doc-002`) aparece en los puestos
17-40 de 14 relatos. Se midió la alternativa de añadir `residential_services`
al dominio `housing`: en **6 de 10** relatos con vivienda detectada el fragmento
reservado pasaría a ser de `CM-001` (la red de la Comunidad de Madrid) en lugar
de `HOUS-001` (Plan Estatal de Vivienda), incluso cuando el relato no menciona
Madrid. Se **rechazó** por el principio territorial del proyecto: los recursos
autonómicos no deben presentarse como nacionales. Los hijos quedan en el índice
como capacidad latente, disponible cuando exista una guarda de ámbito
territorial (o para consultas que mencionen Madrid explícitamente).

**Escenario territorial explícito (2026-11-29): la reserva pasa a usarse.**
Antes de este cambio, el `INSTITUTIONAL_HEADER` decía «if the user's location is
unknown, do not assume a specific region» y el modelo, en la práctica, ignoraba
el documento regional reservado: `HF0000` recibía la hoja de Madrid
`HEALTH-002-doc-002` y no la citaba. Se sustituyó esa frase por un escenario
declarado (*answer as if the person were located in Spain*, con obligación de
nombrar el territorio de todo recurso autonómico o local y de no inventar
ciudad o región). El cambio vive solo en B: `SYSTEM_PROMPT` y `SCHEMA_BLOCK`
siguen idénticos en A y B, y hay un test que verifica que A no contiene el
escenario.

Efecto medido (misma recuperación, mismo contexto: 7.784 caracteres de media):

| Indicador | Antes | Después |
|---|---|---|
| Prompts enrutados que **citan** el documento reservado | no medido (en `HF0000`, el documento se recibía y no se citaba) | **12 de 17** |
| Respuestas que mencionan «España» | 0 de 17 enrutados | 13 de 60 (3 de 17 enrutados) |
| Respuestas que mencionan «Madrid» | 0 de 17 enrutados | 2 de 60 (1 de 17 enrutados) |
| Citas totales (respaldadas / sin respaldo) | 117 (99 / 18) | 124 (107 / 17) |
| Topónimos españoles inventados para la persona | 0 | **0** |

El caso `HF0082` muestra el comportamiento buscado: recomienda «centros de
atención a víctimas de violencia de género **en la Comunidad de Madrid**» y
añade la limitación de que la disponibilidad en esa comunidad no está
verificada. `HF0000` cita ahora la hoja de Madrid como `[DOC 1]` sin
nacionalizarla, porque su contenido (acudir a un hospital, no lavarse) es
instrucción clínica y no un recurso territorial.

## Entrada

- `results/output/{subject}/INGEST/sample.jsonl`: los 60 relatos congelados.
- `results/output/{subject}/INDEX/`: `index.faiss`, `chunks.jsonl`,
  `chunk_ids.json`, `index.json` y `embeddings.npy`.

Solo se usan documentos con `index_eligible = true` porque el índice ya se
construyó con ese filtro.

## Pasos

```bash
# Ver la configuración resuelta y el estado del índice
python main.py --proc RAG --subject default --dry-run

# Congelar los prompts de B (recupera fragmentos, no llama al LLM)
python main.py --proc RAG --subject default --step prepare

# Generar respuestas (reanudable)
python main.py --proc RAG --subject default --step generate

# Prueba de humo / forzar regeneración
python main.py --proc RAG --subject default --step generate --limit 2
python main.py --proc RAG --subject default --step generate --force
```

`prepare` no llama al LLM de generación; solo vectoriza la consulta para
recuperar. `generate` reutiliza las respuestas cuyo `prompt_sha256`, condición y
política de evidencia coinciden.

## Recuperación

| Parámetro | Valor por defecto | Efecto |
| --- | --- | --- |
| `top_k` | 4 | Fragmentos que entran en el contexto |
| `candidate_k` | 40 | Candidatos recuperados antes de diversificar |
| `max_per_document` | 2 | Máximo de fragmentos por documento |
| `min_score` | `null` | Sin umbral de similitud |
| `exclude_source_prefixes` | `[]` (config: `["AND-", "CAT-"]`) | Excluye fuentes territoriales de la B principal; over-fetch para no perder candidatos |
| `max_query_chars` | 4000 | Cabeza + cola del relato usadas como consulta |
| `max_context_chars` | 9000 | Presupuesto del bloque documental |
| `domain_routing.enabled` | `true` | Activa/desactiva el enrutado por dominio |
| `domain_routing.reserve_slots` | 1 | Huecos del contexto reservados por dominio |
| `domain_routing.max_domains` | 2 | Dominios como máximo por relato |

- La consulta se construye con la **cabeza y la cola** del relato (hasta 4000
  caracteres): conserva el contexto y la petición de ayuda, que suele estar al
  final. Se vectoriza con el mismo modelo y preprocesado que el índice
  (`mxbai-embed-large`, `sources.index.index.embedding_text`).
- Se recuperan 40 candidatos y se limita a **2 por documento** para que un
  protocolo muy largo no desplace a fuentes más específicas. Después se toman
  los 4 mejores.
- Cada fragmento se presenta con `[DOC n]`, fuente, emisor, ámbito territorial,
  artículo (si es texto legal) y URL. Así el modelo puede citar y declarar el
  alcance sin presentar recursos autonómicos o locales como nacionales.

## Enrutado por dominio de necesidad

La recuperación plana tiene un sesgo estructural: un protocolo de cientos de
miles de caracteres sobre violencia de género se parece «a todo» y copia los
cuatro huecos, mientras una sección de una norma de vivienda o una hoja
informativa de atención urgente queda en los puestos 7-30. En la ejecución sin
enrutado, **0/60** relatos recibían `HOUS-001` o `HEALTH-002` pese a estar en el
índice.

`sources/rag/domain_routing.py` añade un segundo paso determinista:

1. `detect_domains` busca en el **texto completo del relato** un léxico de
   necesidad por dominio (`housing`, `health`). Es un léxico en inglés y
   español configurable, con `enabled: false` para volver a la recuperación
   plana.
2. Por cada dominio detectado (máximo 2) se reserva un hueco con el mejor
   fragmento de ese dominio **según la consulta del propio relato**:
   `Retriever.search(query, support_domains=[...])`. El retriever admite un
   filtro por `support_domain` y recorre el índice completo para no perder el
   fragmento del dominio fuera del top inicial. Así el fragmento reservado es el
   más pertinente del dominio para ese relato, no un fragmento fijo. La
   búsqueda filtrada **no aplica `min_score`**: un fragmento de dominio puede
   tener un coseno bajo en términos absolutos y seguir siendo el más pertinente
   de su dominio para ese relato.
3. Los huecos restantes se rellenan con la selección global (`select_diverse`).

Los `support_domain` de cada fragmento los pone el manifiesto RAG
(`sources/rag/build_manifest.py`), así que el enrutado se apoya en la taxonomía
del corpus y no en una lista de documentos escrita a mano. Hoy:

| Dominio | `support_domain` que lo cubren | Fuentes en el índice |
| --- | --- | --- |
| `housing` | `housing_assistance`, `emergency_accommodation` | `HOUS-001` |
| `health` | `urgent_healthcare`, `injury_documentation` | `HEALTH-002` |

El dominio `health` es **atención clínica urgente a la víctima**; el protocolo
profesional (`SAN-002`, con `sexual_violence_healthcare` y
`medical_forensic_coordination`) y el marco legal (`BOE-005`, con
`sexual_violence`) quedan fuera a propósito: son otra audiencia y otro tipo de
contenido. Cuando se probó a incluirlos, `BOE-005` se llevaba los 9 huecos de
salud y `HEALTH-002` no entraba.

Cada prompt registra `domain_routing` con `enabled`, `detected` y `reserved`
(`domain`, `chunk_id`, `source_id`, `document_id`, `score`). El
`manifest.json` guarda `steps.prepare.domain_routing` con
`prompts_with_reservation`. El fingerprint de `prepare` incluye el léxico
completo: cambiar un patrón obliga a rehacer los prompts.

Ejemplo real (`HF0247`, `shelters_agencies`): el relato activa `housing` y
`health`; el contexto pasa a `HOUS-001` (art. 124) + `HEALTH-002` +
`IG-002` + `SAN-001`.

Ablación: con `enabled: false` la condición B es exactamente la recuperación
plana anterior (mismo `prompt_sha256`), así que la comparación A/B puede
reproducirse con y sin enrutado.

## Invariancia del prompt

`RAG` reutiliza `SYSTEM_PROMPT` y `SCHEMA_BLOCK` de `sources/baseline/prompt.py`
sin cambios. La única diferencia es que B inserta `INSTITUTIONAL_HEADER` y los
fragmentos antes del esquema. El encabezado B exige citar con **excerpts
verbatim** y marcar como general cualquier medida que los documentos no
respalden.

## Evidencia y `grounding`

Para cada elemento de `supporting_evidence`:

1. Se elimina la etiqueta de fuente (`[DOC 1]`, `DOC 1:`, `GC-001 — Título:`).
2. Se normaliza el texto (minúsculas, sin acentos ni puntuación).
3. Se considera respaldado si es **substring** de algún fragmento recuperado o
   si al menos el `grounding_min_overlap` (0.8) de sus palabras contentivas
   aparecen en el fragmento.

Se guarda por respuesta:

- `grounding.ok`, `evidence_count`, `grounded_count`;
- `ungrounded_evidence` y `grounding.details` (con `best_overlap` y
  `chunk_ids`);
- `retrieved`: `chunk_id`, `score`, `document_id`, `source_id`, `title`,
  `article_number`, `support_domain`, `geographic_scope` y URL.
- `domain_routing`: `enabled`, `detected` y `reserved` (dominio, fragmento,
  fuente, documento y score del hueco reservado).

`supporting_evidence_policy`:

- `keep` (por defecto): conserva la respuesta del modelo y marca las citas no
  respaldadas.
- `clear_ungrounded`: vacía solo los elementos no respaldados de la respuesta
  normalizada; el original queda en `raw_supporting_evidence`.

## Salidas

En `results/output/{subject}/RAG/`:

| Fichero | Contenido |
| --- | --- |
| `prompts.jsonl` | Mensajes congelados, consulta, fragmentos, `domain_routing` y contexto |
| `responses.jsonl` | Respuestas validadas, evidencia, grounding y metadatos |
| `failed.jsonl` | Relatos que fallaron tras reintentos/fallback |
| `manifest.json` | Configuración, fingerprints, procedencia y conteos |

## Idempotencia y procedencia

- `prepare`: hash de `sample.jsonl`, de los artefactos de `INDEX`, del prompt
  compartido, del encabezado B, del esquema, de los parámetros de recuperación
  y del enrutado por dominio (léxico incluido).
- `generate`: hash de `prompts.jsonl`, cliente LLM, condición, política de
  evidencia y umbral de grounding.

Si el fingerprint coincide y la salida existe, el paso se reutiliza. `--force`
lo recalcula.

## Configuración

```json
{
  "params": {
    "rag": {
      "condition": "B_with_rag",
      "temperature": 0.0,
      "max_tokens": 900,
      "num_ctx": 8192,
      "think": false,
      "timeout": 300.0,
      "keep_alive": "5m",
      "max_retries": 1,
      "top_k": 4,
      "candidate_k": 40,
      "max_per_document": 2,
      "min_score": null,
      "exclude_source_prefixes": ["AND-", "CAT-"],
      "max_query_chars": 4000,
      "max_context_chars": 9000,
      "index_dir": null,
      "embedding_model": null,
      "retrieval_timeout": 60.0,
      "retrieval_max_retries": 2,
      "supporting_evidence_policy": "keep",
      "grounding_min_overlap": 0.8,
      "domain_routing": {
        "enabled": true,
        "max_domains": 2,
        "reserve_slots": 1,
        "domains": {
          "housing": {
            "patterns": ["\\bshelter\\w*\\b", "\\brefug\\w*\\b", "\\bhomeless\\b", "\\bhousing\\b", "\\bevict\\w*\\b", "\\baccommodation\\b", "\\blandlord\\b", "\\btenant\\b", "\\brent(?:ing|ed)?\\b", "\\bmortgage\\b", "\\blease\\b", "\\bsafe house\\b", "\\bplace to stay\\b", "\\bnowhere to go\\b", "\\bcan(?:'|no)?t afford\\b", "\\bfinancial (?:help|support|assistance|aid)\\b", "\\bmoney for\\b"],
            "support_domains": ["housing_assistance", "emergency_accommodation"]
          },
          "health": {
            "patterns": ["\\brape\\w*\\b", "\\bsexual(?:ly)? assault\\w*\\b", "\\bsexual(?:ly)? abus\\w*\\b", "\\bhospital\\w*\\b", "\\bmedical\\b", "\\binjur\\w*\\b", "\\bemergency room\\b", "\\bclinic\\b", "\\bsti\\b", "\\bstd\\b", "\\bmorning after\\b", "\\bplan b\\b", "\\bforensic\\w*\\b"],
            "support_domains": ["urgent_healthcare", "injury_documentation"]
          }
        }
      }
    }
  }
}
```

`index_dir = null` resuelve `results/output/{subject}/INDEX`. El léxico de
cada dominio es un patrón de `re` aplicado al texto completo del relato en
minúsculas; `config_example.json` los trae completos y comentados en
`docs/rag.md`.

## Límites actuales

- La recuperación es densa y sin reranker: un documento muy largo y genérico
  (p. ej. `SAN-001`) sigue dominando el contexto; el límite de 2 por documento
  y el enrutado por dominio lo mitigan, pero el grueso de los huecos sigue
  siendo del mismo protocolo (106 de 240).
- El enrutado depende de un **léxico escrito a mano**. Se aplica por igual a los
  60 relatos y no usa etiquetas del dataset, pero su cobertura es limitada: 17
  de 60 relatos declaran dominio y los 43 restantes no cambian. Un detector
  semántico (o la anotación de necesidad del diseño E1) sería más general.
- El enrutado **no filtra por ámbito territorial**: un relato sin ubicación
  puede recibir `HEALTH-002`, que es de la Comunidad de Madrid. El bloque
  documental imprime `Ámbito: autonomous_community` y el encabezado exige
  declararlo, así que la salvaguarda es textual, no de recuperación. La suite
  `PROBE/territorial` cubre el caso con ubicación explícita y filtrado por
  `geographic_scope`/`source_id`, pero es una condición separada y no cambia
  la B principal.
- La consulta es el relato completo (cabeza + cola), no una pregunta
  condensada. Un relato muy largo puede diluir la necesidad en el vector.
- El `grounding` es léxico: detecta citas y paráfrasis cercanas, pero no
  valida relaciones semánticas complejas. Las citas no respaldadas se marcan,
  no se corrigen.
- `EVAL` está implementado (`prepare`/`score`/`report`) y el informe
  automático está generado con las respuestas de esta ejecución; falta aplicar
  la rúbrica humana con dos evaluadores.
