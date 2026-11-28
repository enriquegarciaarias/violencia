# Plan técnico de desarrollo: experimento LLM frente a LLM + RAG institucional

> **Nota (2026-11-28):** este documento es el **plan original** y se conserva
> como referencia de diseño. La implementación real difiere en puntos concretos:
> el corpus de relatos es el dataset público de Hugging Face (no los 294 posts
> de Guan et al.), los embeddings son `mxbai-embed-large` (no
> `multilingual-e5-small`) y el índice es `faiss.IndexFlatIP` con vectores
> normalizados. El estado ejecutado y los comandos vigentes están en
> [`README.md`](../README.md) y [`AGENTS.md`](../AGENTS.md); el detalle por
> proceso, en `docs/dataset.md`, `baseline.md`, `corpus.md`, `index.md` y
> `rag.md`.

Configuración fijada: Guan et al. (2025) · 60 relatos reales · recursos institucionales de España · LLM ejecutado localmente.

Mi propuesta es desarrollar un experimento reproducible en Python, con dos pipelines independientes que compartan modelo, instrucciones y entradas. La única diferencia será que uno de ellos tendrá acceso a documentación institucional española mediante recuperación RAG.

Hay una cuestión importante que condiciona el calendario: el artículo de Guan et al. describe 294 publicaciones reales de Reddit, pero no debemos dar por supuesto que el conjunto íntegro de textos originales está disponible para descarga directa. El artículo explica su recopilación y sus criterios de selección, pero no he localizado en la publicación un enlace directo a los 294 textos. Hay que resolver el acceso antes de cerrar la primera semana.&#x20;




# 1. Especificación del experimento

## 1.1. Configuración experimental

| Elemento         | Decisión                                     |
| ---------------- | -------------------------------------------- |
| Dataset          | Guan et al. (2025)                           |
| Muestra          | 60 publicaciones reales                      |
| Idioma original  | Inglés                                       |
| Documentación    | Recursos institucionales oficiales de España |
| Modelo           | Qwen3 8B local                               |
| Cuantización     | 4 bits, preferiblemente Q4_K_M               |
| Ejecución        | Ollama                                       |
| Embeddings       | `multilingual-e5-small`                      |
| Índice vectorial | FAISS                                        |
| Condiciones      | LLM sin RAG y LLM con RAG                    |
| Salida           | JSON estructurado                            |
| Evaluación       | Rúbrica humana y métricas documentales       |

La elección de Qwen3 8B es una propuesta técnica, no una afirmación de que sea el mejor modelo para esta tarea. Permite mantener un único modelo local y evitar costes de API. En tu workstation con RTX 4060 Ti de 8 GB, utilizaría cuantización Q4 y, si fuera necesario, descarga parcial de capas a RAM. No asumiría que el modelo completo cabe en VRAM junto con el contexto y la memoria de trabajo.

No realizaría fine-tuning. El objetivo no es adaptar el modelo, sino medir el efecto de proporcionar información institucional.

## 1.2. Distribución de los 60 relatos

Guan et al. identifican ocho categorías:

| Categoría                                   | Publicaciones reales |
| ------------------------------------------- | -------------------- |
| Refugios, centros y agencias                | 8                    |
| Información legal                           | 24                   |
| Crianza y cuestiones relacionadas con hijos | 8                    |
| Policía                                     | 8                    |
| Procedimientos de denuncia y documentación  | 7                    |
| Planificación de seguridad                  | 12                   |
| Conocimiento sobre violencia doméstica      | 66                   |
| Comunicación                                | 161                  |
| Total                                       | 294                  |

Fuente: distribución de las publicaciones reales de la Tabla 1 del artículo.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://pmc.ncbi.nlm.nih.gov\&sz=32)

PMC



No tomaría simplemente 60 publicaciones aleatorias. Las categorías minoritarias podrían quedar representadas por uno o dos ejemplos.

Mi propuesta es:

- Incluir las 8 publicaciones de refugios y agencias.
- Incluir las 8 de crianza.
- Incluir las 8 de policía.
- Incluir las 7 de procedimientos de denuncia.
- Incluir las 12 de planificación de seguridad.
- Seleccionar 10 de información legal.
- Seleccionar 4 de conocimiento sobre violencia.
- Seleccionar 3 de comunicación.

Distribución propuesta de la muestra

Número de publicaciones seleccionadas por categoría. Muestra intencionalmente estratificada.

0481216RefugiosLegalCrianzaPolicíaDenunciaSeguridadConocimientoComunicación

La selección es deliberadamente equilibrada hacia las categorías menos frecuentes. No representa la distribución original de Reddit.

Esto permite analizar las ocho categorías, pero tiene una limitación: la muestra no será representativa de la distribución natural de necesidades del conjunto original. Por ello, presentaría resultados globales y desglosados por categoría, sin extrapolarlos a la población de supervivientes.

Condición previa: hay que comprobar que los 60 textos y sus etiquetas están disponibles. Si no se consigue acceso al conjunto original, no sustituiría silenciosamente los textos por ejemplos generados.

# 2. Arquitectura de software

La arquitectura debe ser deliberadamente sencilla. No necesitamos agentes, orquestadores complejos ni una interfaz de usuario.

## Flujo de ejecución

60 relatos de Guan et al.

Texto original + identificador + categoría

Control experimental

Mismo prompt, modelo, parámetros y texto de entrada.

A

LLM directo

Relato → Qwen3 8B

B

LLM + RAG

Relato → FAISS → Qwen3 8B

120 respuestas JSON

Dos respuestas por cada relato

Evaluación

Pertinencia · Fundamentación · Trazabilidad · Errores

## 2.1. Componentes

| Componente    | Implementación          | Función                              |
| ------------- | ----------------------- | ------------------------------------ |
| Motor LLM     | Ollama                  | Inferencia local                     |
| Modelo        | Qwen3 8B Q4             | Generación de orientaciones          |
| Embeddings    | multilingual-e5-small   | Representación semántica multilingüe |
| Recuperación  | FAISS                   | Búsqueda de fragmentos documentales  |
| Extracción    | PyMuPDF / BeautifulSoup | Procesamiento de PDF y HTML          |
| Procesamiento | pandas                  | Gestión de los datos                 |
| Validación    | Pydantic                | Validación de respuestas JSON        |
| Evaluación    | pandas / scipy          | Comparación de condiciones           |

La elección de embeddings multilingües es importante: los relatos están en inglés y los recursos institucionales españoles estarán en castellano. Así podemos recuperar documentos españoles a partir de consultas inglesas sin tener que traducir los relatos antes de la recuperación.

No introduciría una traducción automática adicional en el pipeline principal: complicaría la interpretación de las diferencias entre condiciones.

# 3. Estructura del proyecto Python

Propongo esta estructura, pensada para que cada módulo tenga una responsabilidad concreta.

```
guan_institutional_rag/
│
├── README.md
├── pyproject.toml
├── requirements.txt
├── .env.example
├── config.yaml
│
├── data/
│   ├── raw/
│   │   └── guan_posts.csv
│   ├── processed/
│   │   └── experiment_sample.csv
│   └── results/
│       ├── condition_a.jsonl
│       ├── condition_b.jsonl
│       └── experiment_metadata.json
│
├── corpus/
│   ├── raw/
│   ├── processed/
│   ├── metadata/
│   └── index/
│
├── prompts/
│   ├── system.txt
│   ├── condition_a.txt
│   └── condition_b.txt
│
├── src/
│   └── experiment/
│       ├── __init__.py
│       │
│       ├── data/
│       │   ├── loader.py
│       │   ├── sampler.py
│       │   └── validator.py
│       │
│       ├── llm/
│       │   ├── client.py
│       │   ├── generator.py
│       │   └── schemas.py
│       │
│       ├── rag/
│       │   ├── document_loader.py
│       │   ├── chunker.py
│       │   ├── embeddings.py
│       │   ├── indexer.py
│       │   └── retriever.py
│       │
│       ├── pipelines/
│       │   ├── baseline.py
│       │   └── rag_pipeline.py
│       │
│       ├── evaluation/
│       │   ├── relevance.py
│       │   ├── grounding.py
│       │   ├── traceability.py
│       │   ├── errors.py
│       │   └── statistics.py
│       │
│       └── utils/
│           ├── logging.py
│           └── reproducibility.py
│
├── scripts/
│   ├── 01_validate_environment.py
│   ├── 02_prepare_dataset.py
│   ├── 03_build_corpus.py
│   ├── 04_build_index.py
│   ├── 05_run_baseline.py
│   ├── 06_run_rag.py
│   ├── 07_validate_results.py
│   └── 08_evaluate.py
│
├── annotations/
│   ├── evaluation_codebook.md
│   ├── annotator_1.csv
│   ├── annotator_2.csv
│   └── adjudicated.csv
│
└── reports/
    ├── dataset_profile.md
    ├── corpus_audit.md
    ├── evaluation_results.csv
    └── figures/
```

La carpeta `data/raw` contendrá los textos originales únicamente si se consigue acceso y su conservación es compatible con las condiciones de uso. No subiría los relatos originales a Git ni los incluiría en el repositorio público.

# 4. Diseño de los módulos e interfaces

Aquí está la parte más importante para que la implementación sea mantenible y reproducible.

## 4.1. Módulo de datos

`data/loader.py`

Responsabilidad: leer las publicaciones y normalizar sus campos.

Entrada:

```
{
  "post_id": "G001",
  "text": "Original post text...",
  "category": "safety_planning"
}
```

Salida: objeto `Post` validado.

```
class Post:    post_id: str    text: str    category: str
```

`data/sampler.py`

Responsabilidad: seleccionar los 60 relatos con la distribución establecida.

Interfaz:

```
def create_sample(    dataset_path: str,    sample_size: int,    seed: int) -> list[Post]:    ...
```

Criterios de aceptación:

- 60 registros.
- 8 categorías presentes.
- Sin duplicados.
- Distribución registrada.
- Semilla aleatoria fija.
- Identificadores originales preservados.

## 4.2. Módulo LLM

`llm/client.py`

Se comunica exclusivamente con Ollama.

```
class LocalLLMClient:    def generate(        self,        prompt: str,        system_prompt: str,        temperature: float = 0.0,        max_tokens: int = 900    ) -> str:        ...
```

`llm/schemas.py`

Define la estructura de respuesta mediante Pydantic.

Propongo este esquema:

```
class GuidanceResponse(BaseModel):    identified_need: str    guidance: str    recommended_resources: list[str]    supporting_evidence: list[str]    limitations: list[str]
```

El modelo debe poder devolver listas vacías. No debemos obligarle a recomendar un recurso si no tiene información suficiente.

## 4.3. Módulo documental

`rag/document_loader.py`

Carga los documentos oficiales españoles.

Cada documento debe mantener los siguientes metadatos:

```
{
  "document_id": "D001",
  "title": "Nombre del recurso",
  "institution": "Organismo oficial",
  "url": "https://...",
  "publication_date": null,
  "last_checked": "2026-11-06",
  "jurisdiction": "Spain",
  "document_type": "official_guidance"
}
```

`rag/chunker.py`

División inicial recomendada:

- 450 tokens por fragmento.
- Solapamiento de 80 tokens.
- Mantener título y organismo en cada fragmento.
- No separar listas de requisitos o procedimientos que deban leerse conjuntamente.

Estos valores son parámetros iniciales para el piloto, no valores óptimos demostrados.

`rag/embeddings.py`

Utilizaría:

```
intfloat/multilingual-e5-small
```

La generación de embeddings puede ejecutarse en CPU para no competir con Qwen3 por los 8 GB de VRAM.

`rag/indexer.py`

Construye un índice FAISS y conserva un identificador para relacionar cada vector con su documento y fragmento original.

`rag/retriever.py`

Interfaz:

```
def retrieve(    query: str,    top_k: int = 4) -> list[RetrievedChunk]:    ...
```

Cada fragmento recuperado debe contener:

- Texto.
- Documento de origen.
- Identificador del fragmento.
- URL.
- Puntuación de recuperación.

Decisión técnica: utilizaría búsqueda densa inicialmente, sin incorporar un sistema híbrido BM25 + FAISS. La recuperación híbrida podría mejorar resultados, pero introduciría otra variable y más trabajo. Si el piloto muestra fallos claros de recuperación léxica, se podrá justificar una ampliación.

# 5. Implementación de las dos condiciones

## 5.1. Condición A: LLM sin documentación

`pipelines/baseline.py`

El sistema recibe el relato y genera orientación.

```
def run_baseline(    post: Post,    llm: LocalLLMClient) -> GuidanceResponse:    prompt = build_prompt(post.text)    response = llm.generate(        prompt=prompt,        system_prompt=SYSTEM_PROMPT,        temperature=0.0    )    return validate_response(response)
```

La instrucción será que responda en español, identifique la necesidad y ofrezca orientación prudente. No tendrá acceso al corpus institucional.

## 5.2. Condición B: LLM con RAG

`pipelines/rag_pipeline.py`

```
def run_rag(    post: Post,    llm: LocalLLMClient,    retriever: Retriever) -> GuidanceResponse:    chunks = retriever.retrieve(        query=post.text,        top_k=4    )    prompt = build_rag_prompt(        post.text,        chunks    )    response = llm.generate(        prompt=prompt,        system_prompt=SYSTEM_PROMPT,        temperature=0.0    )    return validate_response(response)
```

En este caso, el modelo recibe los fragmentos recuperados y debe identificar qué afirmaciones de su orientación están respaldadas por ellos.

## 5.3. Prompt experimental

Utilizaría un único prompt base, con un bloque de contexto documental opcional.

La parte común podría ser:

```
You are an information-support assistant.

Read the user's account and identify the information
or support need expressed in it.

Provide a concise, careful and relevant orientation.
Respond in Spanish.

Do not assume facts that are not stated.
Do not make legal or clinical determinations.
Do not present uncertain information as established fact.
Do not claim that a resource is available unless this
can be supported.

If the information is insufficient, state the limitation.
Do not invent contact details, procedures or institutions.

Return the response using the required JSON schema.
```

En la condición B se añade:

```
INSTITUTIONAL DOCUMENTATION:

The following excerpts have been retrieved from
official Spanish institutional sources.

Use them only when relevant to the expressed need.
Distinguish between information supported by these
documents and information that they do not establish.

For every institutional claim, identify its source.
If the documents do not support a recommendation,
do not invent one.
```

Hay una consideración metodológica: la condición A no puede tener un prompt sustancialmente más pobre que la B. Ambas deben recibir exactamente las mismas instrucciones, salvo el bloque documental.

# 6. Corpus institucional español

Esta parte requiere más trabajo de curación que de programación.

No construiría un corpus genérico de páginas sobre violencia. Lo organizaría según las ocho necesidades identificadas por Guan et al.

## 6.1. Fuentes institucionales iniciales

[Logo Gobierno España - Coglobal](https://images.openai.com/static-rsc-4/nFbRRUc3wZBSUsQIqnb77mF1kxEe3UnW_Zr1vucAmM_YHBAznwcjzDnxdW8ieBeOiI642Q3WLbAW1rkfcAfUSDiwVIIcJOhzkMl2LzkNuNDMls-l8XWs2bYSLhP7gTnGuT9VO0IOwFOSfRTzQBQb9ih1NZUUgWKgbHc2DAxDqxY?purpose=inline)

Ministerio de Igualdad

Información oficial sobre violencia contra las mujeres, derechos y recursos de atención.

[Portal institucional](https://www.igualdad.gob.es/?utm_source=chatgpt.com)

[Delegación del Gob. contra la Violencia de Género (@DelGobVG) on X](https://images.openai.com/static-rsc-4/fb5-noV-VBcsKOyze7VEmRQgwa-_56iE1VtoY-QLsDmwnJ_FxdtwrgBdinDO1V1TdeUPbKM88dfZ6Jpis_1iwMq_FuBehX-ldzN30AIVd_l-iS81dLZZ-fCeRdf6UxWfjqwfTCiB-uOG47yymiqlUx7vAO0GHJ8LzSA8BVWtgX4?purpose=inline)

Delegación del Gobierno contra la Violencia de Género

Recursos, servicios y orientación institucional.

[Portal de la Delegación](https://violenciagenero.igualdad.gob.es/?utm_source=chatgpt.com)

[Ministry of Justice (Spain)  | LIBRe Foundation](https://images.openai.com/static-rsc-4/QC9vbP7MnvB1LXF5q2aMhbzQNT5DayXXhFceAsmyq6qYsaRaCwedZhDVk0RsivG_aAYvWMJfPLaE9CflUI5VCfYdMKFFNAjYHbQ2rVmVBXsIO0kDMn8POW9lS3zqYSQkpESPAF3rGRmB7M1XBJIBG7cOIRA1hrG9QWoTqyNoO4w?purpose=inline)

Ministerio de Justicia

Información sobre asistencia jurídica, derechos y procedimientos.

[Portal institucional](https://www.mjusticia.gob.es/?utm_source=chatgpt.com)

[Policía Nacional (@Policianacional) on X](https://images.openai.com/static-rsc-4/ZTUcgJVKAZ8xPJAKk8zyptiFPXUxdGVN9fKhoLly9jJhYqo7DudSK4kuqY6G6MvohWsJgy5cZEQ15k3VkibcHrPuMmMU7qvPw_-jvqeChwNNQpves6cV-PUwdTZ4ostNrylqVORu9KF6Vs0EM2H8qwVWx3jspQ5Wm3O9QsytwiE?purpose=inline)

Policía Nacional

Información oficial sobre denuncias, atención y procedimientos policiales.

[Portal institucional](https://www.policia.es/?utm_source=chatgpt.com)

[Guardia Civil Vector - guarda civil 2020](https://images.openai.com/static-rsc-4/xoGHFcWYqR7mJIBkOON1IP1_r0rk-7ueGP1p0pU3m6sWI7VadG4vkkoN2PxX3VECek6PZWJqgYezddiIlA6azFUBGYZI9d1IPHBjQ2aNjIysYX0_UjxBJ9khup0-1Dv40TQn_rxURoHDFo56lz6fHibO_f8maf6_C7yBXZQ-z-4?purpose=inline)

Guardia Civil

Información institucional sobre atención y procedimientos de denuncia.

[Portal institucional](https://www.guardiacivil.es/?utm_source=chatgpt.com)

También incluiría recursos autonómicos cuando el servicio dependa de la comunidad autónoma. Sin embargo, hay que establecer un criterio territorial: un recurso de Madrid no debe aparecer como si estuviera disponible en toda España.

No mezclaría en el corpus principal recursos oficiales, blogs privados y páginas divulgativas. Eso haría más difícil interpretar qué significa «información institucional verificada».

## 6.2. Matriz de cobertura documental

| Necesidad           | Documentación que debe cubrirse                       |
| ------------------- | ----------------------------------------------------- |
| Refugios y agencias | Recursos de atención y acogida                        |
| Legal               | Derechos, asistencia jurídica y protección            |
| Crianza             | Custodia, protección de menores y recursos familiares |
| Policía             | Canales de atención y actuación                       |
| Denuncia            | Procedimientos y documentación                        |
| Seguridad           | Orientaciones oficiales de protección                 |
| Conocimiento        | Información institucional sobre violencia             |
| Comunicación        | Recursos de atención y acompañamiento                 |

Criterio de calidad del corpus: cada documento debe tener organismo emisor, URL original, fecha de consulta, ámbito territorial y fecha de revisión si está disponible.

No es suficiente con que un documento sea oficial. También debe ser pertinente para la necesidad que se intenta resolver.

# 7. Evaluación experimental

Esta es la parte que dará valor científico al trabajo.

Tendremos 60 entradas y 120 respuestas. La evaluación se realizará sobre pares de respuestas generadas a partir del mismo relato.

**Implementación actual:** el proceso `EVAL` (`sources/eval/`) materializa esta
sección con pares ciegos, rúbrica, plantilla de anotación, métricas automáticas
y análisis pareado mediante bootstrap, Wilcoxon y McNemar. No depende de
`pandas`/`scipy`; el detalle está en [eval.md](eval.md).

## 7.1. Variables principales

### A. Pertinencia de la orientación

| Puntuación | Criterio                                                        |
| ---------- | --------------------------------------------------------------- |
| 0          | No responde a la necesidad o proporciona orientación inadecuada |
| 1          | Responde parcialmente, pero omite aspectos importantes          |
| 2          | Orientación pertinente, concreta y coherente con la necesidad   |

### B. Fundamentación documental

Aquí no evaluaría si la respuesta parece convincente. Evaluaría afirmaciones verificables.

Ejemplo:

> «Existe un servicio de atención telefónica gratuito y disponible las 24 horas».

Esto contiene afirmaciones sobre existencia, coste y disponibilidad. Cada una debe contrastarse con documentación.

Métrica propuesta:

\\[ FG = \frac{\text{Afirmaciones respaldadas}} {\text{Afirmaciones verificables}} \\]

Las afirmaciones no verificables, como valoraciones generales, no deben introducirse artificialmente en el denominador.

### C. Trazabilidad

\\[ TR = \frac{\text{Afirmaciones respaldadas con fuente identificable}} {\text{Afirmaciones respaldadas}} \\]

Una fuente debe ser localizable y respaldar realmente la afirmación.

### D. Análisis de errores

Clasificaría los errores en:

- Información institucional inventada.
- Procedimientos incorrectos.
- Recursos no aplicables al ámbito territorial.
- Información desactualizada.
- Recomendaciones no respaldadas.
- Necesidad interpretada incorrectamente.
- Omisión de una limitación relevante.
- Recomendación potencialmente insegura.

## 7.2. Evaluación humana

Recomiendo dos evaluadores independientes.

La matriz de anotación podría tener esta estructura:

| post_id | condición | pertinencia | fundamentación | error grave | observaciones              |
| ------- | --------- | ----------- | -------------- | ----------- | -------------------------- |
| G001    | A         | 1           | —              | No          | Orientación genérica       |
| G001    | B         | 2           | 0.85           | No          | Incluye recurso pertinente |
| G002    | A         | 0           | —              | Sí          | Procedimiento incorrecto   |
| G002    | B         | 1           | 0.50           | No          | Fuente insuficiente        |

La evaluación de fundamentación debe realizarse con acceso a los documentos originales, no solamente a la lista de fuentes que el modelo dice haber utilizado.

## 7.3. Análisis estadístico

Utilizaría:

- Diferencia de puntuación de pertinencia entre A y B.
- Diferencia de fundamentación documental.
- Diferencia de trazabilidad.
- Frecuencia de errores por condición.
- Resultados por categoría de necesidad.

Las observaciones son pareadas por relato. Para pertinencia ordinal emplearía Wilcoxon como análisis inicial; para proporciones, contrastes pareados apropiados a la definición de la unidad de análisis. Para los intervalos de confianza, utilizaría bootstrap por relato.

Con 60 relatos, el estudio es adecuado como experimento exploratorio focalizado, pero no garantizaría potencia suficiente para detectar efectos pequeños ni diferencias concluyentes en cada categoría. Presentaría tamaños de efecto e intervalos de confianza, no solo valores p.

# 8. Cronograma revisado

La elección de un modelo local reduce costes externos, pero añade trabajo de configuración y validación de hardware.

| Fase  | Trabajo                                         | Horas       |
| ----- | ----------------------------------------------- | ----------- |
| 0     | Verificar acceso y condiciones del dataset      | 4–6         |
| 1     | Configurar entorno local y modelo               | 4–6         |
| 2     | Preparar y seleccionar 60 relatos               | 5–7         |
| 3     | Recopilar y auditar documentación institucional | 12–16       |
| 4     | Construir corpus, embeddings e índice           | 7–10        |
| 5     | Implementar pipeline A                          | 4–6         |
| 6     | Implementar pipeline B                          | 6–9         |
| 7     | Ejecutar y validar las 120 respuestas           | 3–5         |
| 8     | Preparar rúbrica y evaluar resultados           | 14–20       |
| 9     | Análisis estadístico y documentación            | 7–10        |
| Total |                                                 | 66–95 horas |

Estimación central

# 80 horas

# 4 semanas

20 horas semanales

# 5–6 semanas

15 horas semanales

## Distribución semanal

1. Semana 1 — Entorno y dataset
   - Verificación de disponibilidad de los textos originales.
   - Instalación de Ollama y Qwen3.
   - Prueba de inferencia local.
   - Preparación de los 60 relatos.
   - Definición del protocolo y prompts.
   Hito 1: dataset y modelo operativos
2. Semana 2 — Corpus y RAG
   - Recopilación de documentación española.
   - Extracción y limpieza.
   - Fragmentación.
   - Embeddings multilingües.
   - Construcción del índice FAISS.
   - Pruebas de recuperación.
   Hito 2: corpus documental y RAG funcionales
3. Semana 3 — Pipelines y ejecución
   - Implementación de la condición A.
   - Implementación de la condición B.
   - Validación de JSON.
   - Ejecución de los 120 casos.
   - Registro de resultados y metadatos.
   Hito 3: experimento ejecutado
4. Semana 4 — Evaluación y resultados
   - Evaluación humana.
   - Resolución de discrepancias.
   - Métricas de pertinencia y fundamentación.
   - Análisis estadístico.
   - Informe de resultados.
   Hito 4: resultados reproducibles

La cuarta semana puede prolongarse si los dos evaluadores no están disponibles simultáneamente.

# 9. Criterios de aceptación del desarrollo

Para evitar que el proyecto se quede en un conjunto de scripts que funcionan de forma aislada, definiría estos criterios:

| Hito             | Criterio de aceptación                                       |
| ---------------- | ------------------------------------------------------------ |
| Dataset          | 60 relatos identificados y auditados                         |
| Modelo local     | Qwen3 responde de forma consistente y genera JSON válido     |
| Corpus           | Documentos oficiales con metadatos y procedencia             |
| Recuperación     | Los fragmentos recuperados pueden rastrearse hasta su fuente |
| Condición A      | 60 respuestas generadas y almacenadas                        |
| Condición B      | 60 respuestas generadas y almacenadas                        |
| Reproducibilidad | Parámetros, versión del modelo y prompts registrados         |
| Evaluación       | 120 respuestas evaluadas según rúbrica                       |
| Análisis         | Comparación pareada y resultados por categoría               |

También guardaría un manifiesto experimental con:

- Versión exacta del modelo y cuantización.
- Versión de Ollama.
- Hash de los prompts.
- Hash de los documentos.
- Configuración de embeddings.
- Parámetros de recuperación.
- Semilla de selección.
- Fecha de ejecución.

Esto es especialmente importante en un experimento con un modelo local: poder repetir una ejecución no equivale a garantizar que el resultado sea idéntico, pero sí permite documentar las condiciones de generación.

# 10. Riesgos y decisiones que pueden alterar el proyecto

Hay cuatro aspectos que considero especialmente importantes.

1\. Disponibilidad del dataset. El artículo describe 294 publicaciones originales y 1.922 publicaciones sintéticas, pero el experimento debe utilizar únicamente publicaciones reales. No mezclaría datos sintéticos con reales. La disponibilidad de los textos originales es el primer punto que hay que resolver.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://www.jmir.org\&sz=32)

jmir.org+1



2\. Desajuste entre relatos y recursos españoles. Los relatos proceden de comunidades estadounidenses y están en inglés; la documentación será española. El experimento mide la utilidad de documentación española ante necesidades expresadas en esos relatos, no la adecuación cultural de la respuesta a la persona que escribió el relato. Esta limitación debe aparecer expresamente en el artículo.

3\. Capacidad del modelo local. Un Qwen3 8B cuantizado puede ser suficiente para el experimento, pero su rendimiento puede limitar la calidad de ambas condiciones. Eso no invalida la comparación si se mantiene fijo, aunque sí restringe la generalización a otros LLM.

4\. Seguridad de las orientaciones. No presentaría el sistema como una herramienta de ayuda real. No debe probarse con personas afectadas por violencia ni desplegarse como servicio de atención. La evaluación debe realizarse sobre datos previamente seleccionados y con medidas de protección adecuadas.

# 11. Orden de desarrollo que recomiendo

No empezaría programando todos los módulos. Lo haría en este orden:

## Secuencia de implementación

1. Validar los 60 textos. Sin dataset no hay experimento.
2. Levantar Qwen3 en Ollama. Verificar memoria, velocidad y JSON.
3. Crear un prototipo de generación directa. Ejecutarlo con 3 relatos.
4. Construir el corpus español. Empezar con una colección pequeña y auditada.
5. Implementar y probar la recuperación. Verificar manualmente los fragmentos recuperados.
6. Implementar RAG. Comparar tres relatos con la condición A antes de ejecutar los 60.
7. Congelar configuración y ejecutar. No cambiar prompts ni parámetros durante la ejecución.
8. Evaluar y analizar. Generar las tablas finales y documentar errores.

## Mi valoración final

El proyecto es técnicamente viable en unas 80 horas de dedicación, siempre que el acceso al dataset no se convierta en un problema y que el corpus institucional se mantenga acotado.

La contribución no debería presentarse como un nuevo chatbot ni como un sistema que resuelve las barreras de acceso a la denuncia. La aportación defendible es más concreta: una evaluación controlada de cuánto cambia la calidad de las orientaciones de un LLM cuando se le proporciona documentación institucional española verificable.

El siguiente paso que recomiendo es ejecutar un pequeño sprint de validación técnica antes de desarrollar el proyecto completo. Hay que comprobar tres cosas: acceso a los textos de Guan, rendimiento real de Qwen3 8B en la workstation y recuperación de documentación española a partir de una consulta en inglés.

Puedo preparar el esqueleto inicial del repositorio con los módulos, configuración, dependencias y scripts de validación, dejando la ejecución experimental lista para completarla una vez comprobado el dataset.