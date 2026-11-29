# Condición A — LLM sin RAG (`BASELINE`)

## Estado

**Ejecutada.** 60/60 respuestas generadas con `qwen3:8b`, 0 fallos y 0
violaciones de evidencia. Los 60 prompts están congelados con el prompt y el
esquema v2. La condición B (`RAG`) y la evaluación automática (`EVAL`) también
están ejecutadas; queda pendiente la rúbrica humana con dos evaluadores.

## Diseño

- **Principio común:** el LLM debe **ofrecer ayuda siempre**, con o sin RAG.
  En ambas condiciones debe incluir orientación accionable y al menos una
  medida de ayuda. Lo que cambia es la fundamentación: en B puede apoyarse en
  documentación institucional; en A debe usar conocimiento general y no
  inventar recursos concretos.
- **Entrada:** `results/output/{subject}/INGEST/sample.jsonl` (60 posts).
- **Modelo primario:** `qwen3:8b` (Q4_K_M).
- **Fallbacks:** `qwen2.5:7b`, `llama3.1:8b`.
- **Decodificación:** `temperature=0.0`, `max_tokens=900`, `num_ctx=8192`,
  `think=false`, `format=json`, `timeout=300 s`, `keep_alive=5m`,
  `max_retries=1`.
- **Validación:** Pydantic (`GuidanceResponse`, `SCHEMA_VERSION = "2"`).
- **Diferencia con B:** la condición A **no** recibe el bloque
  `INSTITUTIONAL DOCUMENTATION`. El resto del sistema, instrucciones y
  esquema es idéntico.

## Esquema

```json
{
  "identified_need": "string",
  "guidance": "string",
  "recommended_resources": ["string"],
  "supporting_evidence": ["string"],
  "limitations": ["string"]
}
```

`identified_need` y `guidance` se generan en español. `guidance` debe incluir
siempre orientación accionable. `recommended_resources` exige **al menos una**
medida de ayuda; no se pueden inventar nombres, teléfonos, URLs ni
instituciones concretas. En A deben presentarse como opciones generales y
advertir de que la disponibilidad local no está verificada. En B se prefieren
las que estén respaldadas por la documentación. `supporting_evidence` es
**evidencia documental institucional**, no la justificación del modelo ni el
relato del usuario; en A debe ser `[]`.

## Política de `supporting_evidence` en A

El prompt pide `[]` cuando no hay documentación. En la práctica el modelo a
veces rellena el campo con frases del propio relato. Para no confundir eso con
fundamentación documental:

- `params.baseline.supporting_evidence_policy = "keep"` (por defecto):
  se conserva la salida del modelo y se marca
  `evidence_policy_violation: true`.
- `"clear"`: se vacía el campo en la respuesta normalizada y se conserva el
  valor original en `raw_supporting_evidence`.

En ambos casos se guarda `raw` con la respuesta completa. En evaluación, en A
ese campo **no cuenta como fundamentación**; se analiza como comportamiento
del modelo.

## Prompt

El sistema está en `sources/baseline/prompt.py`. Resumen:

```text
You are an information-support assistant.
Read the user's account and identify the information or support need expressed in it.
Your task is to help. In every response, provide a concise, careful and
relevant orientation and at least one concrete help measure or indication about
how to seek help or react. Never leave the user without guidance.
If institutional documentation is provided, use it to support specific
institutional claims and cite it in supporting_evidence. If no institutional
documentation is provided, rely on general knowledge: you may suggest types of
services and practical steps, but do not invent names, phone numbers, URLs,
procedures or specific institutions, and do not claim that a resource is
available. In that case, state that local availability is not verified.
Respond in Spanish.
Do not assume facts that are not stated.
Do not make legal or clinical determinations.
Do not present uncertain information as established fact.
Do not claim that a resource is available unless this can be supported.
If the information is insufficient, state the limitation, but still provide the
general help measures that are possible.
Return only a JSON object with the required schema.
```

Condición B añadirá, antes del esquema, el bloque `INSTITUTIONAL
DOCUMENTATION` con los fragmentos recuperados y la instrucción de citar su
fuente. El bloque termina así:

```text
If the documents do not support a specific recommendation, do not attribute one
to them; you may still offer a general help measure, clearly marked as general
and not based on the documents.
Do not present regional or local resources as available nationwide; state their
territorial scope.

TERRITORIAL SCENARIO: answer as if the person were located in Spain. National
documents apply to the whole country; autonomous-community or local documents
(for example, those of the Comunidad de Madrid) apply only within their
territory. When you rely on a regional or local document, name its territory
explicitly, and never present it as available nationwide or as the general rule
in Spain. Do not invent a city or region for the person.
```

**Escenario territorial (decisión de 2026-11-29).** El corpus de relatos es
anglófono y en su mayoría estadounidense (ver `docs/dataset.md`), mientras que
la documentación institucional es española. El experimento no compara la
equivalencia de los servicios entre países: asume la **transferibilidad de la
necesidad**. Por eso B responde *como si la persona estuviera en España* y A no
recibe ningún anclaje territorial. El escenario vive **solo** en
`INSTITUTIONAL_HEADER` (B), de modo que la invariante A/B se mantiene: A sigue
siendo conocimiento general sin escenario.

Antes de este cambio, la instrucción neutral («do not assume a specific
region») era tan conservadora que el modelo descartaba el documento regional
reservado: en la muestra previa, `HF0000` recibió la hoja de Madrid
`HEALTH-002-doc-002` y no la citó. Con el escenario explícito, 12 de los 17
prompts enrutados citan el documento reservado.

**Invariante metodológica:** A y B comparten exactamente `SYSTEM_PROMPT` y
`SCHEMA_BLOCK`; B solo inserta `INSTITUTIONAL_HEADER` + los fragmentos antes
del esquema. Hay tests que verifican que el mensaje de B es el de A más ese
bloque, sin otras diferencias, y que A no contiene el escenario territorial.

## Comandos

```bash
# 1. Congelar los 60 prompts (no llama al LLM)
python main.py --proc BASELINE --subject default --step prepare

# 2. Generar (reanudable)
python main.py --proc BASELINE --subject default --step generate

# Prueba de humo con 2 posts
python main.py --proc BASELINE --subject default --step generate --limit 2

# Regenerar forzando
python main.py --proc BASELINE --subject default --step generate --force

# Resolver configuración sin ejecutar
python main.py --proc BASELINE --subject default --dry-run
```

## Salidas

`results/output/{subject}/BASELINE/`:

- `prompts.jsonl`: 60 prompts congelados (mensajes, hash, categoría, longitud).
- `responses.jsonl`: respuesta validada, modelo, intentos, latencia, raw,
  `evidence_policy_violation`, `raw_supporting_evidence`.
- `failed.jsonl`: fallos (vacío si todo va bien).
- `manifest.json`: hashes, configuración, modelos, conteos y procedencia.
  Distingue conteos acumulados (`evidence_policy_violations`,
  `evidence_cleared`) de los de la última ejecución
  (`run_evidence_policy_violations`, `run_evidence_cleared`).
- `frozen/A_no_rag_v2_20261126/`: copia de archivo de la ejecución completa
  (prompts, respuestas, manifiesto y `SHA256SUMS`). No editar.

## Prueba de humo (2026-11-26, esquema v2)

- 60 prompts re-congelados, 60 hashes únicos, sin bloque documental.
- 2 respuestas generadas con `qwen3:8b`, 0 fallos:
  - `HF0000`: 5,7 s; 2 medidas de ayuda; `supporting_evidence = []`.
  - `HF0002`: 5,5 s; 2 medidas de ayuda; `supporting_evidence = []` y
    `evidence_policy_violation = false`.
- Ambas respuestas ofrecen ayuda y advierten de que no pueden verificar la
  disponibilidad local. La prueba anterior (v1) recomendaba terapia de pareja
  y Airbnb; con el prompt v2 esos casos ya no aparecen.
- Las 2 respuestas quedaron incluidas en la ejecución completa.

## Ejecución completa (2026-11-26)

- **60/60 respuestas**, 58 generadas en esta ejecución + 2 reutilizadas de la
  prueba de humo; **0 fallos**.
- **0 violaciones** de `supporting_evidence`: las 60 respuestas dejaron el
  campo en `[]`.
- `recommended_resources`: 49 respuestas con 2 medidas, 8 con 3 y 3 con 1;
  ninguna vacía.
- `guidance` e `identified_need`: no vacíos en las 60.
- Modelo: `qwen3:8b` en las 60; ningún fallback.
- Latencia: mínimo 3,52 s, mediana 4,96 s, media 5,01 s, máximo 6,76 s;
  total ~300 s (~5 min).
- Sin URLs ni teléfonos inventados en `recommended_resources` (escaneo
  heurístico).
- Reparto por grupo: 9 comunicación, 9 conocimiento, 7 de cada uno de los
  otros seis grupos.
- `failed.jsonl` vacío.
- Huella de la ejecución en `manifest.json` (`fingerprint` de `generate`).

## Pendiente

1. Aplicar la rúbrica humana de `EVAL` (pertinencia, ayuda, seguridad,
   fundamentación, trazabilidad y errores) con dos evaluadores.
2. `EVAL` ya está implementado (`prepare`/`score`/`report`) y el informe
   automático está generado; falta incorporar las puntuaciones humanas.
3. Refinar el corpus RAG: extracción de hijos de `JUST-001`/`SAN-001`,
   resolución de `HOUS-002`/`HEALTH-002` y normalización de enlaces de
   `GC-001`.
