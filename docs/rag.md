# RAG — condición B (LLM con documentación institucional)

`RAG` implementa la condición **B**: el mismo modelo, las mismas instrucciones y
el mismo esquema que la condición A (`BASELINE`), pero con un bloque de
documentación institucional recuperada del índice `INDEX`. **No evalúa**: deja
las respuestas congeladas y trazables para `EVAL`.

## Estado

**Ejecutada (2026-11-28) sobre el índice de 1192 vectores.** 60/60 respuestas,
0 fallos y 0 fallbacks (`qwen3:8b` en todas); 57 generadas y 3 reutilizadas.
Las 60 respuestas incluyen al menos un recurso recomendado. Se validaron 119
citas: 101 respaldadas y 18 sin respaldo en 10 respuestas, marcadas con la
política `keep` (0 violaciones de política y 0 citas vaciadas). Los 10 casos
son `HF0000`, `HF0084`, `HF0110`, `HF0125`, `HF0136`, `HF0177`, `HF0221`,
`HF0245`, `HF0246` y `HF0262` (`HF0245`/`HF0246` con 3 citas y `HF0000`,
`HF0084`, `HF0110` y `HF0136` con 2). Contexto documental medio: 7.920
caracteres (mín. 6.018, máx. 8.347). Latencia media 10,41 s (mediana 10,03 s;
máx. 16,28 s). Recuperación: 59/60 con 4 fragmentos y 1 con 3; 19 documentos
distintos y `SAN-001-doc-002` como top-1 en 25/60.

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
| `max_query_chars` | 4000 | Cabeza + cola del relato usadas como consulta |
| `max_context_chars` | 9000 | Presupuesto del bloque documental |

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
  `article_number`, `geographic_scope` y URL.

`supporting_evidence_policy`:

- `keep` (por defecto): conserva la respuesta del modelo y marca las citas no
  respaldadas.
- `clear_ungrounded`: vacía solo los elementos no respaldados de la respuesta
  normalizada; el original queda en `raw_supporting_evidence`.

## Salidas

En `results/output/{subject}/RAG/`:

| Fichero | Contenido |
| --- | --- |
| `prompts.jsonl` | Mensajes congelados, consulta, fragmentos y contexto |
| `responses.jsonl` | Respuestas validadas, evidencia, grounding y metadatos |
| `failed.jsonl` | Relatos que fallaron tras reintentos/fallback |
| `manifest.json` | Configuración, fingerprints, procedencia y conteos |

## Idempotencia y procedencia

- `prepare`: hash de `sample.jsonl`, de los artefactos de `INDEX`, del prompt
  compartido, del encabezado B, del esquema y de los parámetros de recuperación.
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
      "max_query_chars": 4000,
      "max_context_chars": 9000,
      "index_dir": null,
      "embedding_model": null,
      "retrieval_timeout": 60.0,
      "retrieval_max_retries": 2,
      "supporting_evidence_policy": "keep",
      "grounding_min_overlap": 0.8
    }
  }
}
```

`index_dir = null` resuelve `results/output/{subject}/INDEX`.

## Límites actuales

- La recuperación es densa y sin reranker: un documento muy largo y genérico
  (p. ej. `SAN-002`) tiende a aparecer el primero; el límite de 2 por documento
  mitiga el efecto, pero no lo elimina.
- La consulta es el relato completo (cabeza + cola), no una pregunta
  condensada. Un relato muy largo puede diluir la necesidad en el vector.
- El `grounding` es léxico: detecta citas y paráfrasis cercanas, pero no
  valida relaciones semánticas complejas. Las citas no respaldadas se marcan,
  no se corrigen.
- `EVAL` está implementado (`prepare`/`score`/`report`) y el informe
  automático está generado; falta aplicar la rúbrica humana con dos
  evaluadores.
