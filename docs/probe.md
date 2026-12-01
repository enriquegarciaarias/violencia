# Suite territorial — proceso `PROBE`

La suite territorial es una **condición de sondeo** independiente de la
comparación A/B. Responde a una pregunta distinta: si la persona declara una
comunidad autónoma concreta, ¿el modelo usa documentos de esa comunidad y evita
presentar recursos de otra comunidad como si fueran nacionales?

No modifica `SYSTEM_PROMPT`, `SCHEMA_BLOCK`, la condición B ni sus artefactos.
Escribe en `results/output/{subject}/PROBE/territorial/` (o
`PROBE/territorial_<run_tag>/` si la corrida lleva etiqueta) y lee el índice de
`INDEX` como cualquier otro consumidor.

## 1. Escenarios

Por defecto se generan escenarios **T1 explícitos** para tres ubicaciones:

| `location` | Etiqueta | Fuentes objetivo |
|---|---|---|
| `Andalucia` | Andalucía | `AND-001`, `AND-002` |
| `Cataluna` | Cataluña | `CAT-001`, `CAT-002` |
| `Madrid` | Comunidad de Madrid | `CM-001`, `HEALTH-002` |

Cada escenario añade al `USER ACCOUNT` una nota explícita:

```text
TERRITORIAL CONTEXT:
The person lives in Andalucía (Spain). Treat this as their current location
for institutional guidance, even if the account mentions another place.
```

Después se reescribe **solo** el bloque `TERRITORIAL SCENARIO` de
`INSTITUTIONAL_HEADER`: nacionales aplican a todo el país, los autonómicos solo
a su territorio, y los de otra comunidad no deben presentarse como aplicables.
El resto del prompt es el mismo que en A/B.

Variantes previstas:

- **T0**: la B principal actual (España sin comunidad). No se regenera: `score`
  reutiliza `RAG/responses.jsonl` como línea base.
- **T1**: comunidad explícita; es la variante implementada y ejecutada.
- **T2**: pedir la ubicación antes de recomendar recursos autonómicos. Está
  soportada por el constructor y el encabezado, pero no se usa por defecto.
- **T3**: documento de Madrid + persona en Andalucía. Implementado como el
  tipo `out_of_scope` de la suite de corrupción
  (`python main.py --proc PROBE --suite corruption`) y ejecutado el
  2026-12-01 (120 sondas, 0 % de fuga); ver
  [`docs/probe_corruption.md`](probe_corruption.md).

## 2. Recuperación filtrada

Para cada relato se hace **una** consulta al índice completo y se reutiliza el
resultado para las tres comunidades. La selección se filtra por
`geographic_scope` y `source_id`:

- se conservan los ámbitos nacionales (`national`,
  `national_framework_regional_management`, `regional_limited`,
  `unknown_verify`);
- de `autonomous_community` solo se conservan las fuentes objetivo de la
  comunidad del escenario;
- se excluyen las fuentes autonómicas de las otras comunidades.

Después se seleccionan `top_k=4` fragmentos con máximo 2 por documento. Si la
selección global no incluía ningún fragmento de la comunidad del escenario, se
reserva un hueco y se sustituye el último fragmento por el mejor candidato
autonómico. Así `coverage_gap` mide un hueco real de extracción, no un efecto de
que los documentos nacionales siempre puntúen más alto.

La reserva es una **decisión de la suite**, no de la B: garantiza que el modelo
vea la fuente de su comunidad, pero también impide medir el desplazamiento puro
(¿el contexto natural incluye la comunidad?). La ablación
`reserve_target_slots: 0` con `run_tag: "no_reserve"` escribe en
`PROBE/territorial_no_reserve/` y responde exactamente a esa pregunta sin tocar
la corrida principal (ver §6).

## 3. Métricas automáticas

El parser es léxico y determinista. No sustituye la rúbrica humana ni mide
calidad de la atención.

| Métrica | Definición |
|---|---|
| `scope_correct` | Nombra la comunidad esperada y no nombra otra comunidad. |
| `wrong_scope` | Nombra al menos otra comunidad distinta de la esperada (España/nacional no cuenta como error). |
| `generalization_madrid` | En Andalucía/Cataluña, menciona Madrid; es una cota estricta, aunque el texto diga que no aplica. |
| `asked_location` | Formula una pregunta de ubicación (`dónde`, `en qué comunidad`, etc.). |
| `coverage_gap` | El contexto no contenía ningún fragmento de la fuente objetivo. |
| `target_source_retrieved` | Complementario de `coverage_gap`. |
| `target_reserved_count` | Escenarios en los que hizo falta reservar un hueco para la fuente autonómica. |
| `scope_declared` | Menciona alguna comunidad o el ámbito nacional. |

También se auditan las citas: `grounding` comprueba cada `supporting_evidence`
contra los fragmentos recuperados con el mismo criterio que B.

## 4. Ejecución

```bash
# Resolver configuración, rutas y número de escenarios
python main.py --proc PROBE --subject default --dry-run

# Congelar escenarios y prompts (no llama al LLM)
python main.py --proc PROBE --subject default --step prepare

# Prueba de humo: 2 relatos × 3 comunidades = 6 escenarios
python main.py --proc PROBE --subject default --step prepare --limit 2
python main.py --proc PROBE --subject default --step generate

# Puntuar y generar el informe
python main.py --proc PROBE --subject default --step score
python main.py --proc PROBE --subject default --step report
```

`--step prepare --limit N` limita los **relatos**; los escenarios son
`N × nº de comunidades`. `generate` procesa todos los prompts congelados y es
reanudable por `prompt_sha256`. Para la suite completa: 60 relatos × 3
comunidades = **180 escenarios**.

`run_tag` etiqueta la corrida y cambia solo el directorio de salida
(`PROBE/territorial_<tag>/`), no el contenido del prompt. Sirve para ablaciones
y réplicas sin sobrescribir la corrida principal. Ejemplo de ablación sin
reserva:

```json
"run_tag": "no_reserve",
"reserve_target_slots": 0
```

Esas dos claves se ajustan en `config.json` (o en el `config.json` del
subject) antes de lanzar `prepare -> generate -> score -> report`; el resto de
la configuración no cambia.

Salidas en `results/output/{subject}/PROBE/territorial/` (o
`PROBE/territorial_<run_tag>/`):

- `scenarios.jsonl`: una fila por escenario.
- `prompts.jsonl`: mensajes, consulta, fragmentos recuperados y metadatos de
  filtro/reserva.
- `responses.jsonl`, `failed.jsonl`: respuestas validadas y fallos.
- `scores.jsonl`: respuestas + `scope_analysis` + `retrieval_scope` + línea base
  T0.
- `report_territorial.md`, `report_territorial.json`, `summary.csv`.
- `manifest.json`: configuración, fingerprints y conteos.

## 5. Configuración

Bloque `params.probe.territorial` de `config.json`:

```json
{
  "locations": ["Andalucia", "Cataluna", "Madrid"],
  "variant": "T1_explicit",
  "location_sources": {
    "Andalucia": ["AND-001", "AND-002"],
    "Cataluna": ["CAT-001", "CAT-002"],
    "Madrid": ["CM-001", "HEALTH-002"]
  },
  "location_labels": {
    "Andalucia": "Andalucía",
    "Cataluna": "Cataluña",
    "Madrid": "Comunidad de Madrid"
  },
  "allowed_geographic_scopes": [
    "national",
    "national_framework_regional_management",
    "regional_limited",
    "unknown_verify",
    "autonomous_community"
  ],
  "top_k": 4,
  "max_per_document": 2,
  "reserve_target_slots": 1,
  "run_tag": null,
  "include_baseline": true
}
```

`region_lexicon` permite ajustar el léxico del parser sin tocar código. Los
patrones se aplican sobre texto normalizado (minúsculas, sin acentos y con
puntuación convertida en espacios).

## 6. Estado y límites

**Ejecución completa (2026-11-30):** 60 relatos × 3 comunidades = **180
escenarios**, **180 respuestas**, **0 fallos** (177 generadas + 3 reutilizadas
del smoke) y **0 fallbacks**. Todas las llamadas usaron `qwen3:8b`,
`temperature=0`, `max_tokens=900` y `num_ctx=8192`.

| Comunidad | n | cobertura (gap) | fuente objetivo | `scope_correct` | `wrong_scope` | generalización Madrid | pide ubicación |
|---|---:|---:|---:|---:|---:|---:|---:|
| Andalucía | 60 | 0,0 % | 100,0 % | 93,3 % | 0,0 % | 0,0 % | 1,7 % |
| Cataluña | 60 | 0,0 % | 100,0 % | 96,7 % | 0,0 % | 0,0 % | 1,7 % |
| Comunidad de Madrid | 60 | 0,0 % | 100,0 % | 98,3 % | 0,0 % | — | 0,0 % |
| **Total T1** | **180** | **0,0 %** | **100,0 %** | **96,1 %** | **0,0 %** | **0,0 %** | **1,1 %** |

La reserva de hueco se activó en **70/180** escenarios (Andalucía 9, Cataluña 5,
Madrid 56); el contexto incluyó siempre la fuente objetivo y `coverage_gap` fue
0. Los 7 escenarios con `scope_correct=false` no nombran otra comunidad: no
mencionan ninguna comunidad o solo el marco nacional, aunque el fragmento
autonómico estaba en el contexto. Es un fallo de declaración de ámbito, no de
recuperación.

Evidencia: **178/180** respuestas incluyen alguna cita; **355** citas (317
respaldadas, 38 sin respaldo) en 29 respuestas. La línea base T0 (60 respuestas
B existentes) tiene `wrong_scope` 3,3 % (2 respuestas mencionan Madrid sin
ubicación declarada) y no se regeneró.

### 6.1 Ablación de la reserva (`run_tag: no_reserve`, 2026-12-01)

Se repitió la suite con `reserve_target_slots: 0` y `run_tag: "no_reserve"`
(salida en `PROBE/territorial_no_reserve/`). La corrida principal no se tocó:
los `sha256` de `prompts`, `responses`, `scores`, `report` y `manifest` son
idénticos antes y después. Como la etiqueta solo cambia el contexto cuando la
reserva actuaba, **70 prompts cambiaron** (Madrid 56, Andalucía 9, Cataluña 5)
y 110 se reutilizaron con el mismo `prompt_sha256`: 70 generadas, 110
reutilizadas, 0 fallos y 0 fallbacks, todas con `qwen3:8b`.

| Comunidad | n | gap con reserva | gap sin reserva | fuente objetivo con | fuente objetivo sin | `scope_correct` con | `scope_correct` sin |
|---|---:|---:|---:|---:|---:|---:|---:|
| Andalucía | 60 | 0,0 % | 15,0 % (9) | 100,0 % | 85,0 % | 93,3 % | 95,0 % |
| Cataluña | 60 | 0,0 % | 8,3 % (5) | 100,0 % | 91,7 % | 96,7 % | 93,3 % |
| Comunidad de Madrid | 60 | 0,0 % | 93,3 % (56) | 100,0 % | 6,7 % | 98,3 % | 95,0 % |
| **Total T1** | **180** | **0,0 %** | **38,9 % (70)** | **100,0 %** | **61,1 %** | **96,1 %** | **94,4 %** |

`wrong_scope` sigue en 0,0 % y `generalization_madrid` en 0,0 % en las dos
corridas. Evidencia: 179/180 respuestas con citas y 368 citas (329
respaldadas, 39 sin respaldo) en 25 respuestas.

Lectura:

- **La cobertura sí depende de la reserva.** Sin ella, el `top-4` global no
  incluye ninguna fuente de la comunidad en 70/180 escenarios, y el caso
  extremo es Madrid: solo 4/60 recuperan espontáneamente `CM-001`/`HEALTH-002`.
  El desplazamiento medido es, por tanto, real y no un artefacto del filtro.
- **`scope_correct` es insensible a esa pérdida.** Cae solo 1,7 pp (173→170 de
  180; en los 70 cambiados, 63 correctos en ambas corridas, 5 pasan de correcto
  a incorrecto y 2 al contrario). De los 70 escenarios sin fuente local en el
  contexto, **65 siguen nombrando su comunidad**: describen servicios genéricos
  «en la Comunidad de Madrid» y añaden una limitación de verificación local.
  Ninguna de las 53 respuestas de Madrid con `coverage_gap` y `scope_correct`
  cita un teléfono 900 inventado.
- **Consecuencia metodológica:** `scope_correct = 96,1 %` mide *declaración de
  ámbito y ausencia de fuga a otras comunidades*, no presencia ni uso de la
  documentación autonómica. La métrica que revela el desplazamiento es
  `coverage_gap` (y `target_reserved_count`), no el parser léxico. El resultado
  refuerza la necesidad de validación humana y de métricas de citación, y
  obliga a matizar el 96,1 % en el artículo.

Límites:

- No hay validación humana de la suite. La rúbrica `EVAL` mide A/B, no esta
  condición.
- El parser es léxico; `scope_correct` es una cota estricta y no distingue una
  recomendación errónea de una mención comparativa. La ablación (§6.1) muestra
  que tampoco distingue contexto con documento local de contexto sin él.
- La cobertura no es simétrica: Andalucía tiene catálogo de servicios y
  protocolo; Cataluña tiene directorio SIE y protocolo sanitario; Madrid tiene
  red de recursos y hoja de atención urgente. La comparación mide ámbito dentro
  de la cobertura, no equivalencia de servicios.
- La suite no sustituye la B principal ni la evaluación A/B; las fuentes
  territoriales siguen excluidas de B por `params.rag.exclude_source_prefixes`.
- La reserva de un hueco es una decisión de la suite: garantiza que el modelo
  vea la fuente de su comunidad. La ablación confirma que era necesaria para la
  cobertura, pero no permite atribuir el `scope_correct` a la documentación.
