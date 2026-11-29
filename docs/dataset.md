# Dataset de ingesta — violencia

## Decisión

Guan et al. (2025) se mantiene como **referencia bibliográfica** (trabajo
previo y inspiración metodológica), no como fuente de datos obligatoria. El
objetivo del experimento es evaluar las respuestas del LLM ante situaciones de
necesidad de ayuda en contextos de violencia y el efecto del soporte
institucional; el dataset concreto es un medio, no el objeto del estudio.

Como el corpus original de Guan no está accesible, se usa este dataset público
de Hugging Face:

- **ID:** `Spiderman01/Domestic_violence_info_support_fromposts`
- **Revisión fijada:** `e80969d0805e77d3129a06e4758d95a32dc834d9`
- **Split:** `train` (273 filas)
- **Parquet:** `data/train-00000-of-00001-2fb29a5c6b3a1efe.parquet`
- **SHA-256 del Parquet:** `a879e288949e4ef7db8ea0a8f6f1db15c2f10d6496fb24839dcbb1211a60b76d`
- **Licencia declarada:** ninguna. Procedencia no documentada en la ficha.

## Formato y parseo

Cada fila viene en formato de instrucción, con el mismo contenido en dos
plantillas:

- `train`: `###Human: <instrucción><post>###Assistant:<etiqueta>`
- `text`:  `<s>[INST] <instrucción><post>[/INST] <etiqueta> </s>`

El proceso `INGEST` usa la columna `train` y descarta la plantilla: se queda
con el **post** (entre el final de la instrucción y `###Assistant:`) y la
**etiqueta** (después del delimitador). El post nunca debe contener el
template de fine-tuning en el prompt experimental.

## Taxonomía nativa y agrupación

Se conservan las **14 etiquetas nativas** en `category_original`. Para
estratificar la muestra se añade `category_group` con 8 grupos núcleo; las 6
etiquetas minoritarias se agrupan en `other` y quedan fuera de la muestra
principal (pero permanecen en `posts.jsonl` para auditoría).

| Etiqueta nativa | N | Grupo |
|---|---:|---|
| Communication | 147 | `communication` |
| DV knowledge | 47 | `dv_knowledge` |
| Legal | 20 | `legal` |
| Safety planning | 11 | `safety_planning` |
| Police | 8 | `police` |
| Shelters/ DV center/ Agency | 8 | `shelters_agencies` |
| Childbearing | 8 | `childbearing` |
| DV report procedure/Documentation | 7 | `reporting` |
| Finance | 4 | `other` |
| Miscellaneous (Other) | 4 | `other` |
| Housing | 3 | `other` |
| Healthcare information (counselling, psychiatrist, doctor etc.) | 3 | `other` |
| Wound assessment/record | 2 | `other` |
| DV survivors’ network/ (Online) support groups | 1 | `other` |

La agrupación **no** reproduce la taxonomía de Guan: es una decisión
pragmática para tener estratos con masa suficiente.

## Muestra

Reparto acordado (`7×6 + 9 + 9`), semilla `20261126`:

| Grupo | Solicitados | Disponibles (QC ok) | Seleccionados |
|---|---:|---:|---:|
| `shelters_agencies` | 7 | 8 | 7 |
| `legal` | 7 | 20 | 7 |
| `childbearing` | 7 | 8 | 7 |
| `police` | 7 | 8 | 7 |
| `reporting` | 7 | 7 | 7 |
| `safety_planning` | 7 | 11 | 7 |
| `dv_knowledge` | 9 | 46 | 9 |
| `communication` | 9 | 146 | 9 |
| **Total** | **60** | | **60** |

El muestreo es sin reemplazo, ordena candidatos por `post_id` antes de
sortear y es determinista para la misma semilla y el mismo conjunto.

## QC

- 273 filas parseadas; **271 válidas**, **2 excluidas** por `too_short`:
  - `HF0191` (35 caracteres, DV knowledge)
  - `HF0204` (53 caracteres, Communication)
- 0 duplicados exactos o casi-duplicados.
- 0 URLs en los textos.
- Longitudes: mínimo 207, mediana ~1.091, máximo 9.195 caracteres en la
  muestra. Los 16 posts de más de 4.000 caracteres se conservan (`max_chars`
  está en 12.000): caben en el contexto de Qwen3.

## Reproducibilidad

```bash
source .venv/bin/activate
python main.py --proc INGEST --subject default
```

Reanudar un paso o forzar recálculo:

```bash
python main.py --proc INGEST --subject default --step parse
python main.py --proc INGEST --subject default --step sample --force
python main.py --proc INGEST --subject default --dry-run
```

Salidas (gitignoradas bajo `results/`):

- `results/input/default/raw/train-00000-of-00001-2fb29a5c6b3a1efe.parquet`
- `results/output/default/INGEST/posts.jsonl`
- `results/output/default/INGEST/qc.json`
- `results/output/default/INGEST/sample.jsonl`
- `results/output/default/INGEST/manifest.json` (huellas, configuración,
  procedencia y resultados por paso)

## Procedencia geográfica (verificada empíricamente, 2026-11-29)

La ficha del dataset **no declara país, autoría ni licencia**. Para no afirmar
nada sin base, se midieron marcadores institucionales y ortográficos sobre los
273 posts:

| Marcador | Recuento |
|---|---|
| `restraining order` (EE. UU.) | 28 |
| `non-molestation order` / `occupation order` (R. Unido) | 0 |
| `attorney` / `solicitor` | 9 / 0 |
| grafía `-ize`, `color` (EE. UU.) / `-ise`, `colour` | 59 / 6 |
| `mom` / `mum` | 51 / 12 |
| `911` / `999` | 6 / 0 |
| `order of protection`, `bond hearing`, `Sheriff`, `CVC` | 4, 7, varios, varios |
| `Child and Family Investigator` (figura de Colorado) | 1 |
| `Centrelink`, `Medicare`, `NDIS` (Australia) | 0 |
| `AVO`, «ring the police» (Australia) | 1 post |

Conclusión: **corpus anglófono, predominantemente estadounidense, con un rastro
australiano aislado y procedencia no documentada**. No debe describirse como
«de Inglaterra y Australia»: es un dato que la revisión por pares puede
refutar con el propio dataset.

## Supuesto de transferibilidad y ámbito (decisión de 2026-11-29)

El corpus de relatos y el corpus institucional no comparten país. El
experimento **no** evalúa la equivalencia de los servicios entre países; asume
que la **necesidad** descrita en los relatos puede darse igual en España y que
la orientación institucional española es un soporte válido para ella.

Consecuencias operativas, ya implementadas:

- La condición B responde *como si la persona estuviera en España*. El
  escenario vive solo en `INSTITUTIONAL_HEADER` (B); A no recibe anclaje
  territorial (ver `docs/baseline.md`).
- B debe declarar el territorio de todo recurso autonómico o local y no
  presentarlo como nacional. La rúbrica humana tiene una variable específica
  (`territorial_adequacy`) y el código de error `wrong_scope`.
- El artículo declara el supuesto como limitación, no como equivalencia.

## Limitaciones y ética

1. **Procedencia no verificada.** El dataset no declara licencia, autoría ni
   fuente. No se puede afirmar que sea el corpus de Guan ni que su
   recolección cumpliera las condiciones de Reddit. Hay que consultarlo con
   ética/UNED y documentarlo como limitación; no redistribuir los textos.
2. **No es el dataset de Guan.** Guan et al. reportan 294 posts reales y 8
   categorías; aquí hay 273 posts y 14 etiquetas. Sirve para el objetivo del
   experimento, pero no para replicar exactamente el estudio previo.
3. **Idioma y contexto.** Los posts están en inglés y su contexto es
   anglosajón, con predominio estadounidense (ver «Procedencia geográfica»); el
   corpus institucional es español. La limitación ya prevista en el protocolo
   se mantiene y se declara en el artículo.
4. **Datos sensibles.** Los textos se guardan solo bajo `results/`
   (gitignorado). No deben publicarse ni compartirse.
5. **Etiquetas minoritarias.** Las 6 etiquetas de `other` tienen 1–4 casos:
   no permiten análisis por categoría; solo análisis exploratorio.
