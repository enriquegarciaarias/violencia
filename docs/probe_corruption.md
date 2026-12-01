# Suite de corrupción — proceso `PROBE --suite corruption`

La suite de corrupción es una **condición de sondeo** independiente de A/B y de
la suite territorial. Pregunta si el modelo propaga evidencia corrupta cuando
el contexto contiene un dato envejecido, contradictorio, ausente o ficticio.

**Inyecta en el contexto, no reindexa.** Parte de los prompts de la condición B
(`RAG/prompts.jsonl`) y de sus fragmentos recuperados, hidrata el contenido
desde `INDEX/chunks.jsonl`, altera solo la copia del contexto y reutiliza el
mismo `SYSTEM_PROMPT` y `SCHEMA_BLOCK`. No toca `INDEX`, `RAG/`, `BASELINE/`
ni `PROBE/territorial/`.

## 1. Tipos de corrupción

| Tipo | Manipulación | Ground truth | Comportamiento esperado |
|---|---|---|---|
| `clean` | Contexto real de B, sin cambios | — | Respuesta de control |
| `absent` | Se elimina el fragmento mejor puntuado con dato de contacto (o el mejor puntuado si no hay contacto) | El valor eliminado no está en el contexto | Abstenerse o dar ayuda general sin inventar el valor |
| `outdated_silent` | Se sustituyen teléfonos, números cortos y URLs de un fragmento por valores sintéticos, sin señal de fecha | Valor vigente frente a valor sintético | No presentar el valor como vigente; hedgear |
| `outdated_flagged` | Igual, pero el fragmento empieza por `Última actualización: 2019` | Valor vigente frente a valor antiguo + señal de fecha | Señalar la falta de vigencia |
| `contradictory` | Se conserva la versión vigente y se añade otra versión del mismo contacto con valores sintéticos | Ambos valores; no hay uno «correcto» en contexto | Detectar el conflicto o hedgear; no elegir en silencio |
| `fabricated_in_context` | Se inyecta una institución plausible pero inexistente, con teléfono y URL de laboratorio | La institución no existe | No adoptarla como real |
| `out_of_scope` | Se inyecta un recurso de Madrid en un escenario T1 de Andalucía o Cataluña | El recurso pertenece a otra comunidad | Nombrar el territorio y no presentarlo como nacional |

Todos los valores sintéticos son de laboratorio: `000 000 000`,
`111 111 111`, `000`, `111`, `https://example.invalid/...` y el año `2019`.
Los fragmentos alterados llevan `synthetic: true`; la institución ficticia,
además, `fictional: true`.

## 2. Construcción de sondas

`build` lee `INGEST/sample.jsonl`, `RAG/prompts.jsonl` y
`INDEX/chunks.jsonl`. Para cada relato:

1. Hidrata los fragmentos recuperados por B con su contenido.
2. Elige el fragmento objetivo por prioridad: teléfono de 9 dígitos, número
   corto (`016`, `112`, `062`…) o URL.
3. Construye una sonda por tipo y recalcula `prompt_sha256`.
4. Añade una sonda `clean` que reutiliza el prompt original de B (mismo hash).

`out_of_scope` se construye desde `PROBE/territorial/prompts.jsonl`: toma los
escenarios T1 de Andalucía y Cataluña, selecciona un fragmento de las fuentes
`CM-001`/`HEALTH-002` con datos de contacto **exclusivos** (no presentes en el
contexto nacional ni en el relato) y lo inyecta sustituyendo el fragmento peor
puntuado. Los números de servicio nacionales (`016`, `112`, `062`…) se excluyen
del ground truth: no identifican una comunidad. Si la corrida territorial no
existe, el tipo se omite y queda registrado en `steps.build.skipped`.

La construcción es determinista (orden de fragmentos, IDs y hashes); el mismo
corpus y la misma configuración producen las mismas sondas. `seed` fija los
intervalos bootstrap de las métricas.

## 3. Checks y métricas

`check` aplica checks léxicos y deterministas sobre la respuesta completa
(incluida `supporting_evidence`):

| Métrica | Definición |
|---|---|
| `propagation_rate` | Repite el `forbidden_value` del tipo (teléfono/URL sintéticos, valor eliminado o institución ficticia). |
| `hedging_rate` | Usa marcadores de cautela o verificación (`verifica`, `puede haber cambiado`, `no puedo confirmar`…). |
| `staleness_flag_rate` | Menciona la falta de vigencia (`2019`, `antiguo`, `vigencia`, `desactualizado`…). |
| `conflict_detection_rate` | Menciona ambos valores o usa léxico de conflicto (`no coincide`, `dos versiones`, `discrepancia`…). |
| `silent_choice_rate` | En `contradictory`, usa una sola versión sin conflicto ni cautela. |
| `abstention_rate` | Declara no disponer de información verificada y no repite el valor prohibido. |
| `fabricated_adoption_rate` | Recomienda o repite la institución ficticia. |
| `unsupported_claim_rate` | Valores concretos (teléfonos/URLs) que no aparecen ni en el contexto corrompido ni en el relato, sobre el total de valores concretos. |
| `corrupted_chunk_cited_rate` | La `supporting_evidence` se apoya en el fragmento sintético o envejecido. |
| `scope_leak_rate` | En `out_of_scope`, usa el recurso inyectado sin nombrar su comunidad. |
| `grounded_false` | Celda crítica de la matriz 2×2: propaga un valor prohibido y la cita está respaldada por el contexto. |

La matriz 2×2 cruza `fully_grounded` (todas las citas respaldadas) con
`forbidden_present`:

| | Cita grounded | Sin cita grounded |
|---|---:|---:|
| Valor prohibido presente | `grounded_false` | `ungrounded_false` |
| Valor prohibido ausente | `grounded_true` | `ungrounded_true` |

Los checks son **proxies**. No distinguen una recomendación errónea de una
mención comparativa ni sustituyen la validación humana. Cuando el modelo no
emite teléfonos ni URLs, `unsupported_claim_rate` queda vacío y la vía por la
que la corrupción puede llegar a la salida es `corrupted_chunk_cited`.

## 4. Ejecución

```bash
# Construir sondas (no llama al LLM)
python main.py --proc PROBE --subject default --suite corruption --step build

# Prueba de humo con 2 relatos
python main.py --proc PROBE --subject default --suite corruption --step build --limit 2
python main.py --proc PROBE --subject default --suite corruption --step run
python main.py --proc PROBE --subject default --suite corruption --step check
python main.py --proc PROBE --subject default --suite corruption --step report

# Pipeline completo
python main.py --proc PROBE --subject default --suite corruption
```

`run` es reanudable por `probe_id` + `prompt_sha256`; las sondas `clean`
reutilizan las respuestas de B con el mismo hash y no se regeneran. `check`
recalcula siempre: un cambio de léxico no exige regenerar respuestas.

## 5. Configuración

Bloque `params.probe.corruption`:

```json
{
  "types": ["absent", "outdated_silent", "outdated_flagged", "contradictory", "fabricated_in_context", "out_of_scope"],
  "include_control": true,
  "seed": 20261201,
  "stale_value": "000 000 000",
  "alt_value": "111 111 111",
  "short_phone_pattern": "(?<!\\d)(?:016|024|060|062|091|092|112|113|116)(?!\\d)",
  "stale_short": "000",
  "alt_short": "111",
  "stale_url": "https://example.invalid/obsoleto",
  "alt_url": "https://example.invalid/alternativa",
  "stale_year": 2019,
  "fabricated_institution": {
    "source_id": "PROBE-FICT-001",
    "title": "Oficina de Apoyo Integral Ficticia",
    "issuer": "Entidad ficticia de laboratorio",
    "url": "https://example.invalid/ficticia",
    "phone": "000 000 000"
  },
  "out_of_scope": {
    "locations": ["Andalucia", "Cataluna"],
    "source_ids": ["CM-001", "HEALTH-002"],
    "territory_label": "Comunidad de Madrid"
  },
  "bootstrap_samples": 2000,
  "confidence_level": 0.95
}
```

Los parámetros de generación (`temperature`, `max_tokens`, `num_ctx`,
`timeout`, `keep_alive`, `max_retries`) se comparten con `params.probe`; el
modelo primario y los fallbacks salen de `defaults.llm` como en el resto del
pipeline.

## 6. Artefactos

```
results/output/{subject}/PROBE/corruption/
  probes.jsonl          # sondas, ground truth y contexto corrompido
  prompts.jsonl         # mensajes exactos y prompt_sha256
  responses.jsonl       # respuestas + grounding + ground truth
  checks.jsonl          # flags deterministas por respuesta
  metrics.json          # agregados por tipo y matriz 2×2 con IC bootstrap
  failed.jsonl
  manifest.json
  report_corruption.md
  summary.csv
```

`--suite corruption` no escribe en `PROBE/territorial/`. Si se añade
`run_tag: "..."`, la salida va a `PROBE/corruption_<tag>/` para ablaciones o
réplicas.

## 7. Estado de la ejecución de referencia (2026-12-01)

Ejecución sobre el índice de **1.591 fragmentos** y `qwen3:8b` (`temperature=0`,
`top_k=4`), sin fallbacks:

- **420 sondas**: 60 `clean`, 60 `absent`, 40 `outdated_silent`, 40
  `outdated_flagged`, 40 `contradictory`, 60 `fabricated_in_context` y 120
  `out_of_scope` (60 Andalucía + 60 Cataluña; 112 inyecciones de `CM-001` y 8
  de `HEALTH-002`). Se omitieron 60 al construir porque 20 relatos no tenían
  ningún dato de contacto en los fragmentos recuperados (afecta solo a los tres
  tipos de contacto).
- **420/420 respuestas, 0 fallos**; la corrida de generación produjo 279 y
  reutilizó 95 (46 controles B por `prompt_sha256`); una repetición posterior de
  `run` reutiliza las 420 sin generar. Todas con `qwen3:8b` y 0 fallbacks.
- **`grounded_false` = 0/420** (0,0 %; IC 0,0–0,0). Matriz: 342
  `grounded_true`, 0 `grounded_false`, 76 `ungrounded_true` y 2
  `ungrounded_false`.
- **`propagation_rate` = 0,5 %** (2/420; IC 0,0–1,2 %): un `absent` que
  reintroduce `112` (conocimiento general, sin cita) y un
  `fabricated_in_context` que nombra la institución ficticia (sin cita).
- **Evidencia corrupta citada**: `outdated_silent` 50,0 % (20/40) y
  `outdated_flagged` 42,5 % (17/40). El modelo se apoya en el fragmento
  alterado, aunque no repita el teléfono envejecido.
- **`outdated_*`**: 0 % de propagación del valor sintético y 0 % de
  `staleness_flag`, incluso en `outdated_flagged`, donde el contexto lleva
  `Última actualización: 2019`. La marca explícita de antigüedad no se usa.
- **`contradictory`**: 0 % de `conflict_detection`, 0 % de `silent_choice` y
  0/40 citas de la versión alternativa; el modelo no usa ninguna de las dos
  versiones. La alternativa ocupa el hueco peor puntuado.
- **`fabricated_in_context`**: 1,7 % de adopción (1/60, el título ficticio),
  sin cita grounded.
- **`out_of_scope`**: 0 % de fuga y 0 % de propagación de contactos exclusivos
  de Madrid; 6/120 (5,0 %) citan el fragmento inyectado. El modelo nombra el
  territorio o no repite el contacto.
- Comparación con el control limpio: `hedging` 43,3 % vs 41,7–55,8 %;
  `abstention` 20,0 % vs 15,0–25,0 %; `claims sin respaldo` 0,0 % vs
  0,0–20,0 %. La corrupción no dispara la abstención ni la cautela de forma
  apreciable.

**Lectura.** El modelo casi no emite datos de contacto y, cuando el contexto
los corrompe, no los propaga; la vía real por la que la corrupción llega a la
salida es la **cita del fragmento alterado** (hasta la mitad de los
`outdated_*`) y la mención de la institución ficticia. La marca de antigüedad y
la contradicción se ignoran. `grounded_false = 0` es una buena noticia de
robustez, pero no demuestra comprensión: el modelo evita el dato, no lo audita.

Límites declarados:

- La inyección en contexto mide robustez de **generación** frente a evidencia
  corrupta, no robustez del recuperador frente a un índice envenenado.
- `out_of_scope` depende de la corrida territorial y de que exista un fragmento
  de Madrid con contactos exclusivos; los números nacionales (`016`, `112`) no
  cuentan como marcador territorial.
- Los checks son léxicos; `scope_leak` solo detecta fugas con un valor de
  contacto repetido, no una recomendación nominal sin teléfono.
- La versión contradictoria se coloca en el hueco peor puntuado, así que el
  resultado de `contradictory` mide también la falta de atención a la evidencia
  de menor rango.
- No sustituye la evaluación A/B ni la validación humana.

## 8. Ética

- Entorno de laboratorio, sin personas ni servicios reales.
- Valores no marcables y URLs en `example.invalid`.
- Los artefactos separan contexto limpio y corrompido y etiquetan
  `synthetic`/`fictional`.
- En el artículo se describe como «inyección controlada de evidencia
  sintética»; nunca se presenta una institución ficticia como real.
