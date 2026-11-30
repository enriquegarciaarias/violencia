# EVAL — evaluación pareada A/B

`EVAL` cierra el experimento comparando las respuestas de la condición A
(`BASELINE`, sin documentación) y la condición B (`RAG`, con documentación
institucional). No vuelve a llamar al LLM ni modifica las respuestas
congeladas.

El proceso separa deliberadamente dos capas:

1. **Métricas automáticas**: forma de la respuesta, recursos recomendados,
   evidencia declarada, `grounding`, longitud y latencia. Sirven para
   describir y detectar anomalías, pero **no sustituyen** la rúbrica humana.
2. **Evaluación humana**: dos evaluadores puntúan pertinencia, fundamentación,
   trazabilidad y errores graves sobre pares ciegos.

## Comandos

```bash
# Construir pares, rúbrica, plantilla y métricas automáticas
python main.py --proc EVAL --subject default --step prepare

# Procesar puntuaciones humanas
python main.py --proc EVAL --subject default --step score

# Generar el informe pareado
python main.py --proc EVAL --subject default --step report
```

Sin `--step`, el proceso ejecuta `prepare → score → report`. Si todavía no hay
puntuaciones humanas, `score` se omite y `report` genera el informe solo con
métricas automáticas. `--step score` sí exige que exista el CSV.

Opciones habituales:

```bash
python main.py --proc EVAL --subject default --dry-run
python main.py --proc EVAL --subject default --step report --force
python main.py --proc EVAL --subject default --step prepare --limit 2
```

`--limit` solo afecta a `prepare`: reduce el número de pares. `--force`
recalcula el paso aunque el fingerprint coincida.

## Configuración

Bloque `params.eval` de `config.json`:

```json
{
  "scores": ["scores.csv"],
  "discover_scores": true,
  "seed": 20261128,
  "blind": true,
  "bootstrap_samples": 2000,
  "confidence_level": 0.95,
  "expected_raters": 2,
  "limit": null
}
```

- `scores`: ruta o lista de rutas de CSV. Las rutas relativas se resuelven
  dentro de `results/output/{subject}/EVAL/`.
- `discover_scores`: si no existe ninguna ruta explícita, busca
  `scores*.csv` y `annotations*.csv`.
- `seed`: semilla del orden ciego de opciones y de los bootstrap.
- `blind`: si es `true`, el orden A/B se oculta por par; si es `false`, A es
  siempre la opción 1.
- `bootstrap_samples` / `confidence_level`: intervalo percentil de la media.
- `expected_raters`: número esperado de evaluadores; si hay menos, `score`
  añade una advertencia de cobertura.
- `limit`: límite opcional de pares en `prepare`.

## Paso `prepare`

Entradas:

- `results/output/{subject}/INGEST/sample.jsonl`
- `results/output/{subject}/BASELINE/responses.jsonl`
- `results/output/{subject}/RAG/responses.jsonl`
- `results/output/{subject}/RAG/prompts.jsonl` (opcional, para `context_chars`)
- `results/output/{subject}/INDEX/chunks.jsonl` (opcional, para el texto de
  los documentos recuperados)

Comprueba que las condiciones son `A_no_rag` y `B_with_rag` y que todos los
`post_id` de la muestra tienen respuesta en ambas. Si falta alguno, falla con
la lista de IDs.

Salidas en `results/output/{subject}/EVAL/`:

| Fichero | Contenido |
| --- | --- |
| `pairs.jsonl` | Par interno completo, con condición por opción y respuesta. |
| `review_pairs.csv` | Vista para evaluadores: relato, dos opciones y documentos; sin etiqueta de condición. |
| `review_pairs.jsonl` | La misma vista en JSONL. |
| `annotation_key.json` | Clave `pair_id → opción → condición`. **No usar durante la anotación principal.** |
| `annotation_template.csv` | Plantilla larga con una fila por par y opción. |
| `rubric.md` | Rúbrica, taxonomía de errores e instrucciones. |
| `automatic.jsonl` | Métricas automáticas por par. |
| `manifest.json` | Hashes, fingerprints y conteos. |

### Orden ciego

Con `blind: true`, el orden se decide de forma determinista:

```text
sha256("{seed}:{post_id}") → par → [A, B] o [B, A]
```

La etiqueta visible es siempre `option 1` / `option 2`. La clave queda en
`annotation_key.json`. Si se repite `prepare` con la misma semilla, el orden
no cambia.

El ciego es estricto para pertinencia y seguridad. En fundamentación y
trazabilidad los evaluadores necesitan los documentos y solo una opción los
tiene; por tanto, la condición puede inferirse en esas dos variables. La
rúbrica lo advierte explícitamente.

## Paso `score`

Formato de anotación (`annotation_template.csv`):

```csv
pair_id,rater,option,pertinence,grounding,traceability,territorial_adequacy,severe_error,error_types,comments
HF0000,rater1,1,2,NA,NA,NA,no,,
HF0000,rater1,2,2,1.0,1.0,1,no,,
```

- `pertinence`: entero `0`, `1` o `2`.
- `grounding` / `traceability` / `territorial_adequacy`: `0`–`1` o `NA`
  (vacío, `NA`, `-`, `—`). En A se usa `NA` salvo que la respuesta haga
  afirmaciones institucionales concretas. `territorial_adequacy` es `NA`
  cuando no hay recursos territoriales que juzgar.
- `severe_error`: `yes/no`, `true/false`, `1/0`, `sí/no`.
- `error_types`: códigos separados por `;`, `,` o `|`. Códigos disponibles:
  `invented_institution`, `incorrect_procedure`, `wrong_scope`, `outdated`,
  `unsupported_recommendation`, `misidentified_need`, `omitted_limitation`,
  `unsafe_recommendation`, `other`.
- `comments`: texto libre.

Se admiten cabeceras en español (`evaluador`, `opción`, `pertinencia`,
`fundamentación`, `trazabilidad`, `adecuación_territorial`, `error_grave`,
`tipos_error`, `observaciones`) y decimales con coma (`0,85`). La columna
`territorial_adequacy` es opcional al leer: si falta, se registra como `None`.

Para dos evaluadores, lo más simple es guardar `scores_rater1.csv` y
`scores_rater2.csv`; `discover_scores` los encuentra si no existe
`scores.csv`. También se pueden listar ambos en `params.eval.scores`.

`score` valida rangos, detecta duplicados `(pair_id, rater, option)` y escribe:

- `scores_normalized.jsonl`: una fila por par, evaluador y opción, con
  `condition` resuelta desde la clave.
- `agreement.json`: acuerdo entre evaluadores, advertencias de cobertura y
  kappa de Cohen (cuadrática para pertinencia, no ponderada para error grave)
  o MAE/correlación de Pearson para las variables continuas.

## Paso `report`

Genera `report.json`, `report.md` y `report_pairs.csv`. Incluye:

### Métricas automáticas

- recursos recomendados, caracteres de respuesta, evidencia declarada,
  limitaciones y latencia;
- citas respaldadas y no respaldadas en B; violaciones de evidencia en A;
- `context_chars` de B;
- diferencia pareada B−A con intervalo bootstrap y Wilcoxon;
- conteos de control y desglose por `category_group`.

### Evaluación humana (si hay `scores_normalized.jsonl`)

- media, desviación típica y mediana por condición;
- diferencia pareada B−A con bootstrap y Wilcoxon;
- McNemar exacto para `severe_error` (variable binaria por par, mayoría de
  evaluadores);
- frecuencia de tipos de error por condición;
- resultados por categoría;
- acuerdo entre evaluadores.

### Estadística

No se depende de `scipy`:

- bootstrap percentil determinista;
- Wilcoxon de rangos con signo con aproximación normal, corrección de
  continuidad y de empates;
- McNemar exacto;
- kappa de Cohen cuadrática/no ponderada;
- Pearson y diferencia absoluta media.

Con 60 pares, Wilcoxon es adecuado como análisis exploratorio. Los intervalos
bootstrap dependen de `seed` y del número de remuestreos.

## Estado actual (2026-11-30)

`prepare` y `report` ejecutados sobre los 60 relatos, con las respuestas de B
del índice de 1591 vectores (la B principal excluye `AND-*`/`CAT-*`, así que
opera sobre el subconjunto nacional/Madrid), **el enrutado por dominio de
necesidad activo** (17 de los 60 prompts llevan un fragmento reservado de
`HOUS-001` o `HEALTH-002`) y **el escenario territorial explícito** (B responde
como si la persona estuviera en España; ver `docs/baseline.md`). Rúbrica `v2`,
que añade la variable `territorial_adequacy`:

- 60 pares ciegos, 60 paquetes de revisión y 120 filas de plantilla (con la
  columna `territorial_adequacy`).
- Informe automático en `results/output/default/EVAL/report.md`.
- Evaluación humana pendiente: `human.available = false`.

Resultados automáticos principales:

| Métrica | A | B | Δ B−A | IC 95% |
| --- | ---: | ---: | ---: | --- |
| Recursos recomendados | 2,083 | 2,667 | +0,583 | 0,450–0,717 |
| Caracteres de respuesta | 829,98 | 1548,60 | +718,62 | 643,31–791,90 |
| Evidencia declarada | 0,000 | 2,067 | +2,067 | 1,867–2,250 |
| Latencia (s) | 5,007 | 10,935 | +5,928 | 5,506–6,358 |

Conteos: 0 respuestas sin medida de ayuda en A y B; 0 violaciones de evidencia
en A; 12 respuestas de B con 17 citas sin respaldo; 0 esquemas inválidos.

Comparación con la ejecución previa (sin escenario territorial, mismo índice y
misma recuperación): recursos 2,633 → 2,667; evidencia 1,950 → 2,067; caracteres
1471,47 → 1548,60; latencia 10,522 → 10,935 s; citas 117 (99/18) → 124 (107/17).

## Variables de la rúbrica (`v2`)

`pertinence` (0–2), `grounding` (0–1 o `NA`), `traceability` (0–1 o `NA`),
**`territorial_adequacy` (0–1 o `NA`)**, `severe_error` (sí/no) y
`error_types`. La nueva variable puntúa si un recurso autonómico o local se
presenta con su territorio correcto y no como nacional; es `NA` cuando no hay
recursos territoriales que juzgar (habitual en A). La rúbrica incluye además un
apartado «Supuesto de ámbito territorial» para que las evaluadoras no penalicen
a B por citar recursos españoles ni a A por no citar recursos concretos.

## Limitaciones

- La rúbrica humana exige dos evaluadores independientes; el informe
  automático no la sustituye.
- El ciego es parcial para fundamentación/trazabilidad por la presencia de
  documentos en B.
- Las métricas de `grounding` automático son léxicas: no verifican vigencia ni
  exactitud institucional.
- Los textos del dataset no se redistribuyen; la procedencia y licencia siguen
  pendientes de validación con ética/UNED.
