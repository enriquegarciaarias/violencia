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
