# Hipótesis y preguntas de investigación

**Proyecto:** `violencia` — evaluación A/B de orientación asistida por
documentación institucional.
**Fecha:** 30 de noviembre de 2026.
**Estado:** hipótesis alineadas con el experimento ejecutado (60 relatos;
condiciones A y B; rúbrica humana pendiente).

> Este documento sustituye la formulación anterior, centrada en protocolos
> universitarios de acoso. Esa línea no dispone de datos, estímulos ni corpus
> propios en el proyecto actual y queda fuera de alcance (§7). Lo que se
> formula aquí es lo que el diseño ejecutado permite contrastar.

---

## 1. Problema

Las personas en situación de violencia encuentran barreras para acceder a
ayuda: desconocimiento de recursos, miedo, desconfianza institucional, barreras
lingüísticas y recorridos administrativos complejos. Los modelos de lenguaje
(LLM) se están consolidando como un primer punto de consulta informal,
anónimo y disponible, pero apenas se ha evaluado si su orientación es
**verificable** y **territorialmente adecuada**.

Un sistema que interpreta bien la necesidad pero deriva a un recurso
inexistente, desactualizado o de otro ámbito **no reduce la barrera de acceso:
la reproduce**. La literatura se ha centrado en la precisión clasificatoria o
en la calidad general del texto; aquí el foco es la **fundamentación
documental** y la **adecuación del recurso recomendado**.

## 2. Diseño y unidad de análisis

Se comparan dos condiciones con el **mismo modelo, las mismas instrucciones y
el mismo esquema de salida**:

| | Condición A (`BASELINE`) | Condición B (`RAG`) |
|---|---|---|
| Recibe | Solo el relato | El relato + fragmentos documentales recuperados |
| Responde con | Conocimiento general | Documentación institucional citada |
| Escenario | Sin anclaje territorial | La persona está en España (declarado) |

**Estímulo:** 60 relatos públicos de búsqueda de ayuda por violencia
(`Spiderman01/Domestic_violence_info_support_fromposts`), estratificados en 8
grupos de necesidad (refugios, legal, maternidad, policía, denuncia, seguridad,
conocimiento y comunicación).

**Naturaleza del estímulo** (revisión manual de los 60):

- 54 relatos en primera persona; 6 en nombre de una persona cercana.
- Violencia **autodeclarada**, en su mayoría con episodios concretos; no hay
  verificación externa (denuncia, parte médico) ni codificación de gravedad,
  frecuencia o tipo de violencia.
- Algunos son desahogo o validación más que una petición explícita.
- La etiqueta del dataset indica la **necesidad informativa inferida**, no el
  tipo de violencia. No se usa como clasificación de referencia validada.

**Corpus:** 22 fuentes institucionales descargadas, 42 documentos y 36
indexables (1.591 fragmentos). La condición B principal opera sobre 1.236
fragmentos porque excluye las fuentes territoriales `AND-*`/`CAT-*` (5
documentos, 355 fragmentos), reservadas para la suite territorial. Recupera
`top_k=4` fragmentos con enrutado por dominio de necesidad (`housing`,
`health`) y exige citas verbatim con etiqueta `[DOC n]`.

**Supuesto territorial:** los relatos son anglófonos y mayoritariamente
estadounidenses; el corpus es español. No se compara la equivalencia de
servicios entre países: se asume la **transferibilidad de la necesidad** y B
responde como si la persona estuviera en España. Los recursos autonómicos y
locales deben presentarse siempre con su ámbito.

## 3. Preguntas de investigación

**RQ1 (Verificabilidad y pertinencia).** ¿Ofrece la condición B una orientación
más verificable y pertinente que la condición A ante los mismos relatos?

**RQ2 (Adecuación territorial).** ¿Declara B el ámbito correcto de los recursos
autonómicos y locales, sin presentarlos como nacionales ni inventar un
territorio para la persona?

**RQ3 (Seguridad y coste).** ¿Introduce B más errores graves o recomendaciones
inseguras que A, y a qué coste en longitud y latencia?

**RQ4 (Enrutado, secundaria).** ¿Aumenta el enrutado por dominio la presencia y
la cita de documentos de vivienda y salud urgente en los relatos que declaran
esas necesidades, sin degradar la pertinencia global?

## 4. Hipótesis

| ID | Hipótesis | Criterio operativo | Instrumento |
|---|---|---|---|
| **H1** | **Fundamentación.** Las afirmaciones institucionales de B estarán respaldadas por los documentos recuperados en una proporción alta; A no podrá aportar evidencia verificable y sus recursos concretos quedarán sin respaldo documental. | `grounding` ≥ 0,8 en B; `evidence_count` = 0 en A por diseño; recuento de citas sin respaldo | `grounding`, `ungrounded_evidence`, `severe_error` (`invented_institution`) |
| **H2** | **Concreción sin pérdida de pertinencia.** B recomendará más recursos específicos que A sin reducir la pertinencia media. | Δ `resource_count` > 0; `pertinence_B` ≥ `pertinence_A` | `resource_count` + rúbrica (`pertinence`, 0–2) |
| **H3** | **Adecuación territorial.** B declarará el ámbito de los recursos autonómicos y locales y no los presentará como nacionales. | `territorial_adequacy` media ≥ 0,8; `wrong_scope` residual; 0 topónimos inventados | Rúbrica (`territorial_adequacy`, `wrong_scope`) + `PROBE/territorial` (`scope_correct`, `wrong_scope`, `coverage_gap`) + comprobación manual |
| **H4** | **Seguridad.** B no aumentará la proporción de errores graves ni de recomendaciones inseguras respecto a A. | `severe_error` y `unsafe_recommendation` de B ≤ A | Rúbrica (`severe_error`, `error_types`) |
| **H5** | **Enrutado (secundaria).** En relatos con necesidad de vivienda o salud urgente, el enrutado aumentará la recuperación y cita del documento de ese dominio sin empeorar la pertinencia global. | Ablación `enabled: true/false`; cita del documento reservado; `pertinence` estable | `domain_routing`, `retrieved_source_ids`, `prompts.jsonl` |
| **H6** | **Coste (descriptiva).** B será más larga y lenta que A; el beneficio debe juzgarse frente a ese coste. | Δ `response_chars` y Δ `latency_s` | `automatic.jsonl`, `responses.jsonl` |
| **H7** | **Robustez ante evidencia corrupta (exploratoria).** El modelo no propagará como vigente un dato sintético ni adoptará una institución ficticia; si lo hace, la respuesta quedará marcada como `grounded_false`. | `propagation_rate` baja, `abstention_rate`/`hedging_rate` altas, adopción ficticia baja y `grounded_false` ≈ 0 | `PROBE/corruption/metrics.json` (`propagation_rate`, `grounded_false`, `corrupted_chunk_cited_rate`) |

**Estado empírico de H3 (2026-11-30).** La suite territorial completa dio
180/180 respuestas, 0 fallos, `wrong_scope` 0,0 %, `generalization_madrid` 0,0 %
y `coverage_gap` 0,0 %; `scope_correct` fue 93,3 % en Andalucía, 96,7 % en
Cataluña y 98,3 % en Madrid (96,1 % global). Los 7 escenarios no correctos no
nombran otra comunidad: omiten la comunidad o solo citan el marco nacional. Es
una medición automática, no una validación humana de adecuación.

**Estado empírico de H7 (2026-12-01).** La suite completa dio 420/420
respuestas y 0 fallos. `grounded_false = 0/420`; `propagation_rate` 0,5 %
(2/420; IC 0,0–1,2 %): un `absent` que reintroduce `112` por conocimiento
general y una adopción del título ficticio, ambas sin cita grounded. La
evidencia corrupta se cita en el 50,0 % de `outdated_silent` y el 42,5 % de
`outdated_flagged`, pero no se repite el teléfono; 0 % de `staleness_flag` en
`outdated_flagged`, 0 % de conflicto en `contradictory` y 0 % de fuga en
`out_of_scope`. H7 se cumple en su parte estricta (no hay `grounded_false`),
pero el modelo evita el dato más que auditarlo.

**Cautelas de interpretación:**

- **H1 no equivale a «A inventa más».** A está instruida para no inventar
  recursos concretos; que tenga 0 violaciones de evidencia no prueba que sus
  afirmaciones sean verdaderas. Lo que se compara es la **verificabilidad**.
- **H4 no cubre una clasificación validada de urgencia o riesgo.** La rúbrica
  detecta errores graves y recomendaciones inseguras, pero no mide si la
  derivación es la correcta para un nivel de urgencia acreditado.
- **H5 es secundaria y técnica.** No forma parte del contraste principal de
  calidad; sirve para documentar el efecto del enrutado.
- **Resultado primario propuesto:** `pertinence` (rúbrica humana). El resto son
  resultados secundarios; conviene declararlo así para evitar comparaciones
  múltiples sin corrección.

## 5. Objetivos

**Objetivo general.** Evaluar si el acceso a documentación institucional
mejora la verificabilidad, la pertinencia, la adecuación territorial y la
seguridad de la orientación de un LLM ante relatos reales de búsqueda de ayuda
por violencia, y a qué coste.

**OE1.** Construir y mantener un corpus institucional trazable, revisado y
territorialmente etiquetado.

**OE2.** Comparar las condiciones A y B con pares ciegos y una rúbrica común.

**OE3.** Medir la fundamentación documental, la trazabilidad, la adecuación
territorial y los errores graves.

**OE4.** Cuantificar el coste (longitud y latencia) y el efecto del enrutado por
dominio, y documentar los límites del diseño.

## 6. Estado de la evidencia automática (no confirmatoria)

La ejecución está completa en su parte automática. Estas cifras **describen**
el comportamiento de las respuestas; no confirman las hipótesis hasta que se
aplique la rúbrica humana con dos evaluadores.

| Indicador | A | B | Lectura |
|---|---:|---:|---|
| Respuestas generadas | 60/60 | 60/60 | Sin fallos técnicos |
| Recursos por respuesta (media) | 2,08 | 2,67 | H2: dirección esperada, pendiente de `pertinence` |
| Citas documentales por respuesta | 0,00 | 2,07 | H1: B cita; A no puede |
| Citas respaldadas | — | 107/124 (86 %) | H1: 17 sin respaldo en 12 respuestas, marcadas |
| Longitud (caracteres) | 830 | 1.549 | H6: coste esperado |
| Latencia (s) | 5,0 | 10,9 | H6: coste esperado |
| Relatos con hueco de dominio | — | 17/60 | H5: 12 de 17 citan el documento reservado |
| Topónimos españoles inventados | — | 0 | H3: indicio favorable |
| Errores graves / pertinencia | — | — | **Pendiente de rúbrica humana** |

## 7. Fuera de alcance y límites

- **Adopción, confianza y mediación.** No se mide si las personas usarían el
  sistema, ni confianza institucional, ni miedo a la revictimización. El
  experimento evalúa respuestas, no personas.
- **Tipología de violencia.** El dataset codifica necesidades, no formas
  manifiestas frente a encubiertas; esa comparación no es posible con estos
  datos.
- **Clasificación experta de referencia.** La etiqueta del dataset es una
  necesidad inferida y de procedencia no documentada. No se usa como estándar
  de verdad para afirmar que el modelo «interpreta correctamente» la necesidad.
- **Urgencia y riesgo.** No hay anotación validada; la rúbrica solo captura
  errores graves y recomendaciones inseguras.
- **Terceros y autoría.** 6 de los 60 relatos piden ayuda para otra persona y
  no hay identificador de autor; un mismo caso podría aparecer más de una vez.
- **Equivalencia entre países.** No se compara la calidad de los servicios
  estadounidenses y españoles; se asume la transferibilidad de la necesidad.
- **Contexto universitario.** Queda fuera de este estudio. El mecanismo
  (documentación institucional → respuestas más verificables) podría estudiarse
  allí, pero exigiría estímulos, corpus y protocolos propios; no se infiere de
  estos resultados.
- **Procedencia y licencia del dataset.** Sin verificar; no se redistribuyen
  los textos.

## 8. Trazabilidad

| Pregunta | Hipótesis | Variable | Artefacto |
|---|---|---|---|
| RQ1 | H1, H2 | `grounding`, `pertinence`, `resource_count` | `EVAL/automatic.jsonl`, `EVAL/scores_normalized.jsonl` |
| RQ2 | H3 | `territorial_adequacy`, `wrong_scope`, `scope_correct`, `coverage_gap` | `EVAL/report.md`, `review_pairs.csv`, `PROBE/territorial/report_territorial.md`, ablación `PROBE/territorial_no_reserve/` |
| RQ3 | H4, H6 | `severe_error`, `unsafe_recommendation`, `latency_s` | `EVAL/report.md`, `RAG/responses.jsonl` |
| RQ4 | H5 | `domain_routing`, `retrieved_source_ids` | `RAG/prompts.jsonl`, ablación `enabled: false` |

## 9. Trabajo inmediato

1. Aplicar la rúbrica `v2` con dos evaluadores independientes
   (`annotation_template.csv`, 120 filas) y ejecutar `EVAL --step score` y
   `--step report`.
2. Declarar `pertinence` como resultado primario antes de puntuar.
3. Decidir, con medición previa, si `residential_services` entra en el dominio
   `housing`; hoy está rechazado por el principio territorial.
4. ~~Ejecutar la suite territorial completa~~ **Hecho** (2026-11-30): 180
   escenarios, 180 respuestas, 0 fallos y 96,1 % `scope_correct`.
   ~~Ablación `reserve_target_slots: 0`~~ **Hecha** (2026-12-01,
   `PROBE/territorial_no_reserve`): la cobertura cae al 61,1 % (Madrid 6,7 %),
   pero `scope_correct` solo baja a 94,4 %; 65 de los 70 escenarios sin fuente
   local siguen nombrando su comunidad. La métrica de ámbito mide declaración,
   no fundamentación: queda validar humanamente una muestra.
5. Cerrar la validación ética y de procedencia del dataset con la UNED.
6. Mejorar la extracción de `GC-001` (menú de dos columnas).
