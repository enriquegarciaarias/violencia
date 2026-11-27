# Documentación — violencia

Este directorio contiene la documentación del proyecto.

## Índice

- [README](../README.md) — descripción general, operativa y estructura.
- [AGENTS.md](../AGENTS.md) — contexto para agentes (memoria del proyecto).
- [SESSION_STATE.md](../SESSION_STATE.md) — bitácora operativa.
- [CHANGELOG.md](../CHANGELOG.md) — historial de cambios.
- [pipeline.md](pipeline.md) — plan técnico original del experimento.
- [dataset.md](dataset.md) — dataset de ingesta, QC y limitaciones.
- [baseline.md](baseline.md) — condición A (LLM sin RAG): prompt y ejecución.
- [corpus.md](corpus.md) — proceso `CORPUS`: descarga, extracción y revisión.
- [rag_sources_review.md](rag_sources_review.md) — revisión de fuentes RAG y manifiesto v1.1 validado.
- [peticionReddit.md](peticionReddit.md) — propuesta de acceso a datos de Reddit.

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
