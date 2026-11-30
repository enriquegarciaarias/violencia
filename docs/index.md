# INDEX — troceado, embeddings e índice vectorial

`INDEX` convierte los documentos revisados de `CORPUS` en un índice vectorial
listo para la condición B. **No genera respuestas**: trocea, vectoriza y
construye el índice que consumirá `RAG`.

## Entrada

Lee `results/output/{subject}/CORPUS/documents.jsonl` y se queda **solo** con
los documentos que cumplen:

- `index_eligible = true`;
- `content` no vacío.

El resto (pendientes, rechazados, duplicados, `index_parent: false`) no entra.
`--dry-run` muestra cuántos documentos y fragmentos saldrían sin calcular
embeddings.

## Pasos

```bash
# Ver la selección y el número de fragmentos sin ejecutar
python main.py --proc INDEX --subject default --dry-run

# Pipeline completo: prepare -> embed -> build
python main.py --proc INDEX --subject default

# Reanudar desde un paso
python main.py --proc INDEX --subject default --step prepare
python main.py --proc INDEX --subject default --step embed
python main.py --proc INDEX --subject default --step build

# Forzar recálculo
python main.py --proc INDEX --subject default --step embed --force
```

| Paso | Qué hace | Salida |
| --- | --- | --- |
| `prepare` | Filtra y trocea los documentos | `chunks.jsonl` |
| `embed` | Vectoriza los fragmentos con Ollama | `embeddings.npy`, `chunk_ids.json` |
| `build` | Construye el índice FAISS | `index.faiss`, `index.json` |

`--step` arranca en ese paso y continúa hasta el final. `--force` recalcula el
paso.

## Troceado

El tamaño se expresa en **tokens** y se convierte a caracteres con
`chars_per_token` (4 por defecto). Los valores iniciales son los de
`docs/pipeline.md`: **450 tokens con 80 de solape** (~1.800 y ~320 caracteres).

Dos estrategias:

- **`article`** (textos legales: `source_type` que empieza por `legislation`
  —incluye `legislation_and_programme`— o `extract_fields` con
  `article_number`): corta por `Artículo N.` y por
  `Disposición adicional/transitoria/derogatoria/final`. El preámbulo y la
  exposición de motivos se trocean con la ventana. Cada fragmento conserva
  `article_number` y `article_heading`.
- **`window`** (guías, protocolos y páginas): ventana deslizante que corta en
  el límite más cercano posible (párrafo → línea → frase → palabra). Absorbe
  una cola final minúscula en el último fragmento en vez de crear un residuo.

Cada fragmento (`chunks.jsonl`) conserva la trazabilidad completa:
`chunk_id`, `document_id`, `source_id`, `title`, `issuer`, URL (`final_url` o
`source_url`), `priority`, `corpus_tier`, `geographic_scope`, `category_group`,
`support_domain`, `chunk_strategy`, `article_number`, `content`,
`content_sha256`, `char_start`, `char_end` y `token_estimate`.

### Selección de artículos (`article_filters`)

Cuando el manifiesto declara un `document_selector` (por ejemplo «artículos
124-125 y disposiciones relacionadas»), indexar la norma completa metería
cientos de fragmentos ajenos en el índice y desplazaría los pertinentes en el
`top_k`. `params.index.article_filters` recorta el resultado del troceado:

```json
"article_filters": { "HOUS-001": ["124-131"] }
```

- Se aplica **después** del troceado y **por `source_id`**; solo afecta a
  documentos legales, que son los únicos con `article_number`.
- Admite números sueltos y rangos (`"124-131"`, `"132 bis"`).
- Si la selección no deja ningún fragmento, `prepare` **falla** en vez de
  omitir el documento en silencio.
- Entra en el `fingerprint` de `prepare` y el filtro aplicado se registra en
  `manifest.json` (`steps.prepare.per_document[].article_filter`).

## Embeddings

- Modelo: `defaults.llm.embedding_model` (por defecto `mxbai-embed-large`) vía
  Ollama (`/api/embeddings`). `params.index.embedding_model` puede
  sobrescribirlo.
- `normalize_embeddings = true`: los vectores se normalizan y el índice usa
  producto interno, equivalente a similitud coseno.
- **Saneado**: antes de vectorizar se colapsan las líneas de puntos de los
  índices de PDF (`....`) y los separadores largos, que consumen contexto sin
  aportar contenido. El texto original se conserva en `chunks.jsonl`.
- **Reintento adaptativo**: si un texto agota el contexto del modelo, se parte
  por la mitad y se promedia el vector de las partes (hasta 3 niveles).
- **Caché** en `embedding_cache.jsonl` indexada por
  `content_sha256|modelo|versión`. Una interrupción no rehace lo ya calculado y
  los fragmentos idénticos se vectorizan una sola vez.
- Los fallos por fragmento se registran en `failed.jsonl` y no bloquean al
  resto; el fragmento fallido queda fuera del índice (no se generan vectores
  falsos).

## Índice

- `faiss.IndexFlatIP` sobre vectores normalizados (búsqueda exacta por coseno).
  Si `faiss` no estuviera instalado, se conservan igualmente `embeddings.npy`
  y los metadatos.
- `index.json` guarda modelo, dimensión, métrica, número de vectores,
  `chunk_ids` en el mismo orden que las filas de la matriz y `top_k`.
- La recuperación (`RAG`) leerá `index.faiss`, `embeddings.npy`,
  `chunk_ids.json` y `chunks.jsonl`.

## Salidas

En `results/output/{subject}/INDEX/`:

| Fichero | Contenido |
| --- | --- |
| `chunks.jsonl` | Fragmentos con metadatos y trazabilidad |
| `embeddings.npy` | Matriz `float32` (n × dimensión) |
| `chunk_ids.json` | `chunk_id` de cada fila de la matriz |
| `index.faiss` | Índice FAISS |
| `index.json` | Metadatos del índice |
| `embedding_cache.jsonl` | Caché de vectores por hash de contenido |
| `failed.jsonl` | Fragmentos que no se pudieron vectorizar |
| `manifest.json` | Configuración, fingerprints, procedencia y conteos |

## Idempotencia y procedencia

Cada paso guarda un `fingerprint` reproducible en `manifest.json`:

- `prepare`: hash de `documents.jsonl`, documentos seleccionados, parámetros
  de troceado y `article_filters`.
- `embed`: hash de `chunks.jsonl`, modelo y normalización.
- `build`: hash de `embeddings.npy`, `chunks.jsonl` y tipo de índice.

Si el fingerprint coincide y la salida existe, el paso se reutiliza. `--force`
lo recalcula.

## Estado actual (2026-11-30)

- **36 documentos indexables** de `CORPUS` → **1591 fragmentos** → **1591
  vectores** (dimensión 1024), **0 fallos**.
- `index.faiss` con `IndexFlatIP` (coseno) y `chunks.jsonl` con trazabilidad
  por documento y artículo.
- `HOUS-001` entra filtrado a los arts. 124-131 (11 fragmentos de 11.668
  caracteres); sin el filtro habría aportado ~309 fragmentos de política
  general de vivienda.
- `HEALTH-002-doc-002` aporta 3 fragmentos (hoja de atención urgente a
  violencia sexual reciente, Madrid).
- Los tres hijos de `CM-001` aportan 30 fragmentos: sistema autonómico de
  asistencia (19), Centro de Crisis 24 h (1) y directorio municipal 2026 (10).
- La ampliación territorial aporta **355 fragmentos**: `AND-001` 46,
  `AND-002` 164, `CAT-001-doc-001` 4, `CAT-001-doc-002` 3 y `CAT-002` 138.
- Comprobación de recuperación: consultas sobre denuncia, 016, acreditación y
  derechos laborales devuelven fragmentos de `SAN-002`, `IG-001`, `IG-003`,
  `IG-004`, `BOE-001`, `BOE-002` y `BOE-005`, como se espera.
- **Filtro territorial:** `RAG` excluye `AND-*`/`CAT-*` de la B principal
  (`params.rag.exclude_source_prefixes`); los fragmentos siguen en el índice
  para la suite territorial. Sin el filtro, 59/60 prompts cambiaban y entraban
  145 fragmentos territoriales (ver `docs/rag.md`).
- **Aviso histórico:** antes del enrutado por dominio, ninguna de las 60
  consultas recuperaba `HOUS-001` ni `HEALTH-002`; el enrutado por dominio
  (2026-11-29) lo corrigió para 19 huecos en 17 prompts.

## Configuración

```json
{
  "params": {
    "index": {
      "documents": "documents.jsonl",
      "corpus_dir": null,
      "chunk_tokens": 450,
      "overlap_tokens": 80,
      "chars_per_token": 4.0,
      "min_chunk_chars": 80,
      "embedding_model": null,
      "embedding_timeout": 60.0,
      "embedding_max_retries": 2,
      "checkpoint_every": 25,
      "normalize_embeddings": true,
      "top_k": 4,
      "index_type": "faiss_flat_ip",
      "article_filters": {}
    }
  }
}
```

`corpus_dir = null` resuelve `results/output/{subject}/CORPUS` vía
`processControl.env`. `documents` es relativo a ese directorio si no es una
ruta absoluta.

## Límites actuales

- El troceado de guías y protocolos es una ventana genérica; no divide todavía
  por epígrafe o vía asistencial. Se puede refinar sin cambiar el contrato de
  `chunks.jsonl`.
- No hay detección de idioma ni OCR: los PDF escaneados sin texto no llegan a
  `INDEX` porque `CORPUS` no los marca como indexables.
- El índice es exacto y plano; con este corpus (1591 fragmentos) no hace
  falta IVF/HNSW.
- `RAG` (condición B) y `EVAL` ya consumen este índice. La rúbrica humana de
  `EVAL` sigue pendiente.
