# Resumen ejecutivo del proyecto «violencia»



Estamos comprobando, con **60 relatos reales de personas que piden ayuda por
violencia**, si un asistente de inteligencia artificial (IA) da mejores
respuestas cuando **solo usa lo que «sabe»** que cuando **puede consultar
documentación institucional española** antes de contestar.

---

## 1. El problema que nos interesa

Cuando una persona en situación de violencia busca ayuda, la diferencia entre
una orientación útil y una inútil no es un detalle: puede determinar si llama a
un teléfono, acude a un servicio o se queda sin red de apoyo.

Los asistentes de IA ya responden a ese tipo de consultas. La pregunta es si
sus respuestas **se basan en recursos que existen de verdad**, si **dicen dónde
están** (España, una comunidad autónoma, un municipio) y si **no se inventan
servicios, teléfonos o procedimientos**.

Nuestra hipótesis de trabajo es que una IA que puede consultar documentación
institucional verificada cometerá menos errores de ese tipo y dará una
orientación más concreta que una IA que responde solo con conocimiento general.

> **Matiz importante:** los relatos son anglófonos y en su mayoría
> estadounidenses, mientras que la documentación es española. No estamos
> comparando servicios de dos países, sino asumiendo que **la necesidad puede
> ser la misma** y que la persona estuviera en España. Así lo declara la
> condición con documentos, y la rúbrica de evaluación lo tiene en cuenta.

---

## 2. Cómo lo hacemos (sin tecnicismos)

Se generan **dos respuestas para cada relato**, con el mismo modelo de IA, las
mismas instrucciones y el mismo formato de salida. La única diferencia es si
recibe documentación o no:

| | Condición A | Condición B |
|---|---|---|
| Nombre interno | `BASELINE` | `RAG` |
| Qué recibe la IA | Solo el relato | El relato **+ fragmentos de documentos oficiales** |
| Cómo responde | Con conocimiento general | Fundamentando en esos documentos y citándolos |
| Qué se espera de ella | No inventar recursos concretos | Recomendar recursos reales y decir su ámbito territorial |

La técnica de la condición B se llama **RAG** (en español, «generación
aumentada por recuperación»). La idea es sencilla: antes de contestar, el
sistema busca en una biblioteca digital los pasajes más relacionados con el
relato y se los pone delante al modelo, como un examen **a libro abierto**.

Después, un equipo humano puntúa **pares ciegos** (no sabe cuál es A y cuál es
B) con una rúbrica común.

---

## 3. Los relatos: qué leemos y qué pedimos

- **Origen:** un conjunto de datos público de Hugging Face
  (`Spiderman01/Domestic_violence_info_support_fromposts`), 273 publicaciones.
- **Tras el control de calidad:** 271 válidas (2 descartadas por demasiado
  cortas).
- **Muestra del experimento:** **60 relatos**, elegidos de forma reproducible
  para cubrir 8 tipos de necesidad.

| Tipo de necesidad | Relatos |
|---|---:|
| Refugios, centros y agencias | 7 |
| Información legal | 7 |
| Embarazo y maternidad | 7 |
| Policía | 7 |
| Cómo denunciar / documentar | 7 |
| Plan de seguridad | 7 |
| Conocimiento sobre violencia doméstica | 9 |
| Comunicación y acceso a recursos | 9 |
| **Total** | **60** |

**Precaución:** la ficha del conjunto de datos **no declara licencia ni
procedencia verificada**. Por eso no se redistribuyen los textos y está
pendiente cerrar la validación ética con la UNED.

---

## 4. La biblioteca de la condición B: qué documentos usa

La biblioteca («corpus») se construyó a partir de un **manifiesto de 51 fuentes
candidatas**. De ellas se descargaron **22 fuentes**, que produjeron **42
documentos** (algunas fuentes son páginas que contienen o enlazan documentos
hijos). Finalmente se indexaron **36 documentos**, divididos en **1.591
fragmentos** buscables.

### 4.1 Fuentes descargadas y utilizadas

| Fuente | Qué aporta, en lenguaje llano | Ámbito | Fragmentos |
|---|---|---|---:|
| **BOE-001** | Ley Orgánica 1/2004, la ley marco contra la violencia de género: derechos, medidas de protección y apoyo. | Nacional | 158 |
| **BOE-002** | Ley 4/2015 del Estatuto de la víctima: qué derechos tiene quien ha sufrido un delito. | Nacional | 91 |
| **BOE-005** | Ley Orgánica 10/2022 de libertad sexual: violencia sexual, consentimiento y protección. | Nacional | 196 |
| **SAN-001** | Protocolos y guías del Sistema Nacional de Salud para detectar y atender la violencia contra las mujeres. | Nacional | 295 |
| **SAN-002** | Protocolo del Sistema Nacional de Salud para la atención sanitaria ante la violencia sexual (2023). | Nacional | 1 |
| **IG-001** | Servicio telefónico 016: información, asesoramiento jurídico y atención psicosocial. | Nacional | 6 |
| **IG-002** | ATENPRO: teleasistencia móvil para víctimas. | Nacional | 45 |
| **IG-003** | Guía de derechos para víctimas de violencia de género y violencias sexuales. | Nacional | 117 |
| **IG-004** | Cómo se acredita oficialmente la situación de violencia de género (requisito para muchas ayudas). | Nacional | 71 |
| **JUST-001** | Oficinas de Asistencia a las Víctimas del Delito: dónde y cómo acompañan. | Estatal con implantación territorial | 152 |
| **JUST-002** | Asistencia jurídica gratuita: quién tiene derecho y cómo solicitarla. | Nacional | 10 |
| **POL-002** | Proceso de denuncia explicado a la víctima. | Nacional | 2 |
| **GC-001** | Atención de la Guardia Civil: EMUME (equipos de mujer y menor) y VIOGEN. | Nacional | 13 |
| **CM-001** | Red de atención integral de la Comunidad de Madrid, más tres documentos hijos: sistema autonómico de asistencia, Centro de Crisis 24 h (900 599 316) y directorio municipal 2026. | **Comunidad de Madrid** | 42 |
| **HEALTH-002** | Hoja informativa de atención sanitaria urgente a víctimas de violencia sexual reciente. | **Comunidad de Madrid** | 3 |
| **HOUS-001** | Plan Estatal de Vivienda 2026-2030. Se indexan **solo los artículos 124-131**, los que recogen ayudas y alojamiento para víctimas. | Nacional (gestión autonómica) | 11 |
| **WEB-001** | Observatorio Estatal de Violencia sobre la Mujer; de ahí se indexa el Real Decreto 752/2022 que lo regula. | Nacional | 23 |
| **POL-001** | UFAM (Unidades de Atención a la Familia y Mujer). | Nacional | 0 (no indexada) |

**Total indexado: 1.591 fragmentos de 36 documentos** (la UFAM quedó fuera
porque su página no aportó contenido sustantivo tras la revisión). La
**condición B principal usa 1.236 fragmentos de 17 fuentes**: excluye a
propósito los cinco documentos territoriales (cuatro fuentes) añadidos el
2026-11-30, que quedan reservados para la suite territorial. Son:

| Fuente | Qué aporta | Ámbito | Fragmentos |
|---|---|---|---:|
| **AND-001** | Catálogo de recursos del Instituto Andaluz de la Mujer: 900 200 999, 8 centros provinciales y 179 centros municipales con teléfono y dirección. | **Andalucía** | 46 |
| **AND-002** | Protocolo sanitario andaluz ante agresiones sexuales (2024): atención urgente, consentimiento y documentación. | **Andalucía** | 164 |
| **CAT-001** | Directorio de los 16 servicios especializados (SIE) de Cataluña, más la línea 900 900 120. | **Cataluña** | 7 |
| **CAT-002** | Protocolo sanitario catalán de violencias machistas (2026). | **Cataluña** | 138 |

La B principal las excluye con `params.rag.exclude_source_prefixes` para no
meter recursos autonómicos en relatos sin ubicación; sin ese filtro, 59 de 60
prompts cambiaban. La suite territorial (`PROBE/territorial`) ya usa estas
fuentes cuando el escenario declara la comunidad: **180 escenarios, 180
respuestas, 0 fallos**, 96,1 % `scope_correct`, 0 `wrong_scope` y 0
`coverage_gap`; la validación humana sigue pendiente. Su ablación sin reserva
(2026-12-01, `PROBE/territorial_no_reserve`) deja `coverage_gap` en 38,9 %
(Madrid 93,3 %) mientras `scope_correct` apenas baja a 94,4 %: la métrica mide
declaración de ámbito, no fundamentación documental.

### 4.2 Decisiones que conviene conocer

- **No se indexa todo lo que existe.** Se descartaron documentos caducados
  (estrategias 2016-2021), traducciones de la misma guía (hasta 20 idiomas) y
  PDF que eran logotipos o tarjetas.
- **Los textos legales se trocean por artículos**, no en bloques enormes, para
  que la búsqueda devuelva el artículo concreto y no 300 páginas de ley.
- **Los documentos regionales se etiquetan como regionales.** La red de Madrid
  y la hoja sanitaria madrileña nunca deben presentarse como «lo que hay en
  España»; la rúbrica penaliza ese error.
- **Se evitan duplicados:** si el mismo protocolo aparece como página y como
  PDF, se indexa una sola vez.

---

## 5. Qué hemos conseguido

### 5.1 Resultados de ejecución

| Resultado | Condición A (sin documentos) | Condición B (con documentos) |
|---|---|---|
| Respuestas generadas | **60 de 60** | **60 de 60** |
| Fallos técnicos | 0 | 0 |
| Respuestas con al menos una medida de ayuda | 60 | 60 |
| Recursos recomendados por respuesta (media) | 2,08 | **2,67** |
| Citas de documentos por respuesta (media) | 0 | **2,07** |
| Longitud media de la respuesta | ~830 caracteres | ~1.549 caracteres |
| Tiempo medio de respuesta | 5,0 s | 10,9 s |

La diferencia en número de recursos es **estadísticamente apreciable** (media
+0,58 recursos; intervalo de confianza 0,45–0,72), pero eso **no demuestra
todavía que sean mejores**: más recursos no equivale automáticamente a mejor
ayuda. Eso es lo que debe decidir la evaluación humana.

### 5.2 Calidad de las citas

En la condición B se comprobó automáticamente cada cita contra los documentos
recuperados:

- **124 citas** declaradas en las 60 respuestas.
- **107 respaldadas** por el texto original (**86 %**).
- **17 sin respaldo** en 12 respuestas, marcadas para revisión humana; no se
  borraron, se conservaron señaladas.

Que una cita no se localice literalmente no siempre significa que sea falsa
(puede ser una paráfrasis), pero es una señal de alarma que el equipo humano
debe mirar.


---


