# Documentación — violencia

Este directorio contiene la documentación del proyecto.

## Índice

- [README](../README.md) — descripción general, operativa y estructura.
- [AGENTS.md](../AGENTS.md) — contexto para agentes (memoria del proyecto).
- [SESSION_STATE.md](../SESSION_STATE.md) — bitácora operativa.
- [CHANGELOG.md](../CHANGELOG.md) — historial de cambios.
- [diary.md](diary.md) — diario cronológico de acciones.
- [pipeline.md](pipeline.md) — plan técnico original del experimento.
- [metodologia.md](metodologia.md) — fuentes RAG, taxonomías y diseño metodológico.
- [hipotesis.md](hipotesis.md) — preguntas, hipótesis y trazabilidad del experimento A/B (violencia).
- [dataset.md](dataset.md) — dataset de ingesta, QC y limitaciones.
- [baseline.md](baseline.md) — condición A (LLM sin RAG): prompt y ejecución.
- [corpus.md](corpus.md) — proceso `CORPUS`: descarga, extracción y revisión.
- [index.md](index.md) — proceso `INDEX`: troceado, embeddings e índice FAISS.
- [rag.md](rag.md) — proceso `RAG` (condición B): recuperación, prompt y evidencia.
- [eval.md](eval.md) — proceso `EVAL`: pares ciegos, rúbrica, métricas y análisis pareado A/B.
- [probe.md](probe.md) — proceso `PROBE`: suite territorial con ubicación explícita, recuperación filtrada, métricas de ámbito y ablación de la reserva.
- [probe_corruption.md](probe_corruption.md) — suite de corrupción de `PROBE`: evidencia sintética, checks deterministas, matriz 2×2 y límites.
- [rag_sources_review.md](rag_sources_review.md) — revisión de fuentes RAG y manifiesto v1.1 validado.
- [paper/main.md](paper/main.md) — borrador del artículo científico (Markdown).
- [paper/main.tex](paper/main.tex) — versión LaTeX del artículo (plantilla LNCS); las secciones de metodología y resultados están redactadas en castellano.
- [Reddit/peticionReddit.md](Reddit/peticionReddit.md) — propuesta de acceso a datos de Reddit.

## Convenciones

Todos los módulos del proyecto deben seguir el patrón común del esqueleto:

1. Resolver rutas a través de `processControl.env` (poblado por
   `paramsManager.manageEnv()`). Está prohibido hardcodear `"results"` o
   `"results/input"`.
2. Usar `writeLog(nivel, logger, mensaje)` para todos los mensajes de log.
3. Acceder a la configuración a través de `processControl.defaults` y
   `processControl.env`.
4. Los procesos se registran en `PROCESS_REGISTRY` de `main.py` y se
   importan de forma diferida.
