
# Fuentes de RAG

# **1. Qué cambia respecto a Guan et al.**

Primero, conviene separar tres elementos:

1. Guan et al. (2025): referencia bibliográfica y orientación conceptual.
2. Dataset de Hugging Face: fuente de los mensajes que utilizarás como casos experimentales.
3. Corpus institucional español: fuente de conocimiento verificado que utilizará el RAG.

El dataset de Hugging Face contiene 273 registros, con 14 categorías de necesidades informativas. Tu procesamiento ha identificado 271 publicaciones válidas y has seleccionado 60 para el experimento principal.


La diferencia fundamental es que ahora tenemos seis necesidades adicionales que no estaban representadas explícitamente en la estructura de ocho categorías que habíamos utilizado inicialmente.

## **Comparación de las taxonomías**

| Categoría nativa del dataset                | Grupo experimental | ¿Requiere ampliar el RAG?        |
| ------------------------------------------- | ------------------ | -------------------------------- |
| Communication                               | communication      | Sí, concretar canales            |
| DV knowledge                                | dv_knowledge       | Mantener                         |
| Legal                                       | legal              | Mantener                         |
| Safety planning                             | safety_planning    | Mantener                         |
| Police                                      | police             | Mantener                         |
| Shelters/ DV center/ Agency                 | shelters_agencies  | Mantener                         |
| Childbearing                                | childbearing       | Mantener                         |
| DV report procedure/Documentation           | reporting          | Mantener                         |
| Finance                                     | other              | **Sí, incorporar**               |
| Housing                                     | other              | **Sí, incorporar**               |
| Healthcare information (counselling, psychiatrist, doctor etc.) | other | **Sí, incorporar** |
| Wound assessment/record                     | other              | **Sí, incorporar**               |
| DV survivors’ network/ (Online) support groups | other           | **Sí, incorporar**               |
| Miscellaneous (Other)                       | other              | No tiene una temática específica |

Ver también `docs/dataset.md`.

Esto implica que no debemos diseñar el corpus exclusivamente para las ocho categorías de Guan.

Además, hay una particularidad en tu muestra: las seis categorías minoritarias quedan fuera del análisis principal estratificado, pero permanecen en `posts.jsonl` para auditoría. Por tanto, conviene que el RAG pueda cubrirlas, aunque no tengan el mismo peso experimental.

# **2. Propuesta de búsqueda de fuentes institucionales**


## **A. Comunicación y acceso a recursos**

Prioridad máxima

Categoría: Communication · 147 registros originales

Es la categoría dominante del dataset, con una diferencia considerable respecto a las demás.

No incorporaría únicamente información del teléfono 016. Buscaría documentación sobre todos los canales de comunicación institucional.

**Datos que incorporaría:**

- Teléfonos de atención.
- WhatsApp y servicios de mensajería.
- Correo electrónico.
- Chat online.
- Atención presencial.
- Atención en diferentes idiomas.
- Atención a personas con discapacidad auditiva o del habla.
- Horarios de atención.
- Gratuidad y confidencialidad.
- Posibilidad de atención a personas del entorno de la víctima.

Fuentes:


**Delegación del Gobierno contra la Violencia de Género**

[Catálogo de recursos institucionales](https://violenciagenero.igualdad.gob.es/informacion-3/recursos/)


**Ministerio de Igualdad**

[Información actualizada sobre el servicio 016](https://www.lamoncloa.gob.es/serviciosdeprensa/notasprensa/igualdad/paginas/2026/telefono-016-que-es.aspx)

También incorporaría el documento oficial del servicio:

[Servicio 016: información sobre canales y condiciones de atención](https://violenciagenero.igualdad.gob.es/wp-content/uploads/Servicio_016.pdf).

Una precaución: los horarios, teléfonos y condiciones deben extraerse de la versión vigente de cada fuente, no copiarse de documentos antiguos.

## **B. Conocimiento sobre violencia doméstica**

Prioridad máxima

Categoría: DV knowledge · 47 registros originales

Aquí ampliaría algo el planteamiento inicial.

El RAG debe recuperar información que permita al modelo explicar situaciones de violencia sin limitarse a identificar violencia física.

Incorporaría documentación sobre:

- Violencia física.
- Violencia psicológica.
- Violencia sexual.
- Control coercitivo.
- Violencia económica.
- Acoso y amenazas.
- Violencia digital.
- Violencia en la pareja y expareja.
- Violencia en el entorno familiar.
- Indicadores y manifestaciones de violencia.

Fuentes:

- Ministerio de Igualdad.
- Delegación del Gobierno contra la Violencia de Género.
- Ministerio de Sanidad.
- Legislación estatal.

Aquí es importante diferenciar entre definiciones legales y materiales de información y sensibilización. El modelo debe poder explicar una situación sin convertir automáticamente cualquier descripción en una calificación jurídica.

## **C. Asistencia jurídica**

Prioridad máxima

Categoría: Legal · 20 registros originales

Mantendría la propuesta anterior, incorporando más detalle sobre las condiciones de acceso.

Datos:

- Asistencia jurídica gratuita.
- Derechos de las víctimas.
- Orden de protección.
- Medidas cautelares.
- Derechos laborales.
- Ayudas económicas.
- Acreditación administrativa.
- Derechos de residencia de mujeres extranjeras.
- Derechos relacionados con hijos e hijas.
- Oficinas de asistencia a las víctimas.

Fuentes principales:

- [Ley Orgánica 1/2004](https://www.boe.es/buscar/act.php?id=BOE-A-2004-21760).
- [Estatuto de la Víctima del Delito](https://www.boe.es/buscar/act.php?id=BOE-A-2015-4606).
- [Oficinas de Asistencia a las Víctimas](https://www.mjusticia.gob.es/ciudadania/victimas/oficinas-asistencia-victimas).

Es importante conservar los artículos legales y sus modificaciones. No basta con indexar resúmenes divulgativos.

## **D. Planificación de seguridad**

Prioridad alta

Categoría: Safety planning · 11 registros originales

Esta categoría requiere un tratamiento específico.

Incorporaría:

- Recursos de atención urgente.
- Servicios de protección.
- ATENPRO.
- Dispositivos de control telemático de medidas de alejamiento.
- Información institucional sobre medidas de protección.
- Recursos de alojamiento temporal seguro.
- Protocolos institucionales de actuación.

Una fuente especialmente interesante es la [Guía del Punto Violeta del Ministerio de Igualdad](https://www.igualdad.gob.es/prioridades/punto-violeta/Documents/GuiaPuntoVioletaImprimir.pdf).

Contiene información sobre recursos, canales de atención y situaciones de emergencia.

No obstante, establecería una separación entre:

- Información institucional sobre medidas y recursos de seguridad.
- Recomendaciones individualizadas de seguridad.

El segundo tipo requiere evaluación específica de contexto y riesgo. No debemos tratar una guía general como un plan de seguridad individual.

## **E. Policía y procedimientos de denuncia**

Prioridad alta

Categorías: Police (8) y DV report procedure/Documentation (7)

Mantendría dos categorías diferenciadas porque responden a necesidades distintas.

**Police**

- Unidades especializadas UFAM.
- Equipos EMUME.
- Atención policial.
- Protección de víctimas.
- Contactos y canales de emergencia.

**Reporting**

- Dónde denunciar.
- Cómo presentar una denuncia.
- Qué ocurre después.
- Derechos durante el procedimiento.
- Documentación que puede ser relevante.
- Solicitud de órdenes de protección.
- Asistencia letrada.

Fuentes:

- [Proceso de denuncia de Policía Nacional](https://www.policia.es/miscelanea/ufam/info_proceso_denuncia.pdf).
- [Violencia de género: información de la Guardia Civil](https://web.guardiacivil.es/es/tramites/denuncias/violenciagenero/).
- [Información de la Guardia Civil sobre violencia de género (incluye EMUME)](https://web.guardiacivil.es/es/tramites/denuncias/violenciagenero/index.html).

Aquí mantendría dos etiquetas distintas en el RAG, aunque un mismo documento pueda estar asociado a ambas.

# **3. Las cinco categorías adicionales: aquí está la principal ampliación**

Estas son las que realmente cambian la búsqueda respecto a nuestra propuesta anterior.

## **F. Finance: información económica**

Ampliación del corpus

Aunque esta categoría está dentro de `other`, incorporaría documentación específica.

Buscaría:

| Información               | Datos concretos                                       |
| ------------------------- | ----------------------------------------------------- |
| Ayudas económicas         | Requisitos, cuantías, solicitud y organismos gestores |
| Renta Activa de Inserción | Condiciones y acceso, cuando proceda                  |
| Ayudas del artículo 27    | Requisitos legales y procedimiento                    |
| Ayudas de empleo          | Incentivos, contratos y programas                     |
| Seguridad Social          | Derechos y prestaciones                               |
| Inserción laboral         | Recursos de orientación y formación                   |

Fuentes:

- Ministerio de Igualdad.
- Servicio Público de Empleo Estatal (SEPE).
- Seguridad Social.
- Comunidades autónomas.
- BOE.

Una fuente jurídica concreta:

[Real Decreto 1452/2005: ayuda económica del artículo 27 de la LO 1/2004](https://www.boe.es/buscar/act.php?id=BOE-A-2005-20788\&p=20240710\&tn=1).

Es interesante porque establece las condiciones de acceso y los mecanismos de acreditación.

No incorporaría simplemente noticias sobre cuantías concedidas. Necesitamos información normativa y operativa que permita orientar a una persona sobre dónde solicitar una ayuda y bajo qué condiciones.


## **G. Housing: vivienda y alojamiento**

Ampliación del corpus

Esta categoría merece especial atención porque puede aparecer asociada a una necesidad inmediata de abandonar el domicilio.

Incorporaría:

- Centros de acogida.
- Viviendas protegidas.
- Recursos de alojamiento temporal.
- Soluciones habitacionales de emergencia.
- Ayudas al alquiler.
- Requisitos para acceder a recursos residenciales.
- Servicios municipales de atención.

Una novedad importante para el corpus es el Real Decreto 326/2026, que regula el Plan Estatal de Vivienda 2026-2030.

Su artículo 124 contempla ayudas destinadas a facilitar una solución habitacional inmediata, incluyendo a víctimas de violencia de género, violencia sexual y trata.

[Real Decreto 326/2026: Plan Estatal de Vivienda 2026-2030](https://www.boe.es/buscar/act.php?id=BOE-A-2026-8872\&p=20261022\&tn=1).

Lo incorporaría junto con la documentación autonómica que concreta la gestión y los procedimientos de acceso.


## **H. Healthcare information (counselling, psychiatrist, doctor etc.): atención sanitaria y psicológica**

Ampliación del corpus

Esta es una categoría que considero especialmente relevante y que habíamos dejado demasiado poco desarrollada.

Incorporaría:

- Atención médica ante agresiones.
- Atención psicológica.
- Atención psiquiátrica.
- Atención primaria.
- Atención hospitalaria.
- Derivación a servicios especializados.
- Atención a la salud sexual y reproductiva.
- Protocolos sanitarios.
- Atención a menores expuestos a violencia.

La fuente principal debería ser el Ministerio de Sanidad.

**Ministerio de Sanidad**

[Protocolos y guías del Sistema Nacional de Salud](https://www.sanidad.gob.es/organizacion/sns/planCalidadSNS/equidad/saludGenero/vcm/ccicvggt/protocolos.htm)

Destacaría especialmente dos documentos:

1. [Protocolo común para la actuación sanitaria ante la violencia de género (2012)](https://observatoriosaludmujeres.sanidad.gob.es/violenciaDeGenero/comisionConsejoInterterritorial/protocolosGuiasInstrumentos/actuacionSanitariaVG2012.htm).
2. [Protocolo común del SNS para la actuación sanitaria ante la violencia sexual (2023)](https://www.sanidad.gob.es/organizacion/sns/planCalidadSNS/equidad/saludGenero/vcm/ccicvggt/pcasvsex2023.htm).

Estos documentos incluyen criterios de detección, valoración, intervención, atención integral y coordinación con otros servicios.


## **I. Wound assessment/record: valoración y documentación de lesiones**

Ampliación del corpus

Esta categoría es muy específica y no la confundiría con la anterior.

Buscaría información sobre:

- Atención médica de lesiones.
- Elaboración de partes de lesiones.
- Informes médicos.
- Documentación clínica.
- Protocolos de actuación sanitaria.
- Coordinación entre servicios sanitarios y judiciales.
- Preservación de documentación clínica.

El Protocolo Común del SNS de actuación sanitaria ante la violencia de género contempla la atención de las lesiones, su registro y la emisión de partes cuando corresponda.

[Protocolo común para la actuación sanitaria ante la violencia de género](https://www.sanidad.gob.es/organizacion/sns/planCalidadSNS/pdf/equidad/protocoloComun.pdf).


Hay una precaución importante: el RAG debe proporcionar información institucional sobre la documentación sanitaria, pero no enseñar al modelo a realizar diagnósticos médicos ni a determinar por sí mismo la naturaleza o gravedad de una lesión.

## **J. DV survivors’ network/ (Online) support groups**

Ampliación del corpus

Esta categoría tiene solamente un registro en tu dataset original.

No le dedicaría un bloque de adquisición tan extenso como a Communication o Legal, pero sí incorporaría:

- Servicios públicos de acompañamiento.
- Grupos de apoyo coordinados por servicios públicos.
- Recursos comunitarios institucionales.
- Asociaciones reconocidas y sus servicios.
- Programas de recuperación y apoyo psicosocial.
- Recursos de atención grupal.

Aquí haría una distinción importante:

**Corpus institucional principal:** servicios públicos y recursos gestionados o respaldados institucionalmente.

**Corpus complementario:** asociaciones y organizaciones sociales identificadas, con su naturaleza y procedencia claramente diferenciadas.

No mezclaría testimonios de foros ni publicaciones de redes sociales con documentación institucional verificada.

# **4. Nueva matriz de adquisición documental**

Esta sería mi propuesta consolidada para organizar el trabajo de búsqueda y descarga.

Las prioridades son propuestas de adquisición, no ponderaciones estadísticas de la muestra.

| Categoría          | Organismos prioritarios                      | Documentos principales                  | Prioridad    |
| ------------------ | -------------------------------------------- | --------------------------------------- | ------------ |
| Communication      | Igualdad, DGVG                               | Canales, horarios, atención             | Muy alta     |
| DV knowledge       | Igualdad, Sanidad                            | Guías y definiciones                    | Alta         |
| Legal              | Justicia, BOE, Igualdad                      | Legislación y derechos                  | Muy alta     |
| Safety planning    | Igualdad, Interior                           | Protección y seguridad                  | Alta         |
| Police             | Policía, Guardia Civil                       | UFAM, EMUME, atención                   | Alta         |
| Shelters/agencies  | Igualdad, CCAA                               | Centros y recursos                      | Muy alta     |
| Childbearing       | Justicia, Sanidad, Derechos Sociales         | Menores, embarazo y protección familiar | Alta         |
| Reporting          | Policía, Guardia Civil, Justicia             | Denuncia y documentación                | Alta         |
| Finance            | SEPE, Igualdad, BOE                          | Ayudas y prestaciones                   | Media        |
| Housing            | Vivienda, CCAA, municipios                   | Acogida y soluciones habitacionales     | Media        |
| Healthcare         | Sanidad, CCAA                                | Protocolos médicos y psicológicos       | Media        |
| Wound assessment   | Sanidad                                      | Lesiones y documentación clínica        | Media        |
| Survivors' network | Servicios sociales y entidades identificadas | Grupos y apoyo comunitario              | Exploratoria |
| Miscellaneous      | Según el contenido de cada post              | Clasificación manual                    | Exploratoria |

# **5. Una modificación que haría en tu esquema de metadatos**

Ahora que conocemos la taxonomía nativa, cambiaría una cosa de nuestra propuesta anterior.

No utilizaría solamente `need_categories`, sino que conservaría dos niveles:

- `category_original`: correspondencia con las etiquetas nativas del dataset.
- `category_group`: correspondencia con tus ocho grupos experimentales.

Además, incorporaría `support_domain` para clasificar el tipo de información que contiene el documento institucional.

Por ejemplo:

```
{
  "document_id": "SANIDAD_LESIONES_001",
  "source": "Ministerio de Sanidad",
  "source_type": "government",
  "category_original": [
    "Wound assessment/record",
    "Healthcare information (counselling, psychiatrist, doctor etc.)"
  ],
  "category_group": "other",
  "support_domain": [
    "medical_assistance",
    "injury_documentation"
  ],
  "geographic_scope": "national",
  "autonomous_community": null,
  "document_type": "clinical_protocol",
  "verification_status": "verified",
  "source_url": "...",
  "last_verified": "2026-11-27"
}
```

De esta forma no pierdes la granularidad de las etiquetas originales.

También evitaría imponer una correspondencia uno a uno entre documentos y categorías: un protocolo sanitario puede proporcionar información para Healthcare, Wound assessment, Childbearing y Safety planning.

# **6. Una cuestión experimental que considero especialmente importante**

Estamos midiendo la capacidad del LLM para generar orientaciones pertinentes.

El corpus original está en inglés y el corpus institucional está en español. La recuperación principal usará un modelo de embeddings multilingüe y la consulta se hará con el texto original del post; la traducción al español se reserva como ablación. Compararía Recall\@k y nDCG\@k en un conjunto de consultas anotadas para comprobar si la traducción mejora la recuperación. Mantendría el texto original como entrada del LLM para no alterar la situación descrita.

# El json manifiesto principal de configuración e ingesta
El json esta en results/input/RAG/AERA_Violencia_RAG_fuentes_maestro.json

Qué contiene el inventario
He organizado los 36 registros en estos ámbitos:
Ámbito	Contenido
Igualdad	016, ATENPRO, derechos, acreditación y DERA
Legislación	LO 1/2004, Estatuto de la Víctima, LOPIVI
Justicia	Asistencia jurídica y oficinas de víctimas
Policía	UFAM, denuncia, EMUME y VIOGEN
Sanidad	Protocolos de violencia de género, sexual y menores
Madrid	Atención integral, 012, recursos jurídicos y sanitarios
Economía	Ayudas y prestaciones
Vivienda	Acogida y soluciones habitacionales
Apoyo social	Redes y entidades de acompañamiento

He incorporado también:
- Las 14 etiquetas originales del dataset.
- Los ocho grupos experimentales.
- Los dominios temáticos de cada fuente.
- El alcance territorial.
- Los campos concretos que interesa extraer.
- El formato esperado (HTML, PDF, CSV, XML...).
- La estrategia de extracción.
- La prioridad de adquisición.
- La frecuencia recomendada de actualización.

Una precaución importante
He distinguido tres situaciones:
- verified_url: URL oficial localizada y contrastada.
- verified_landing_page: página oficial localizada, pero que necesita extracción y comprobación de sus documentos asociados.
- candidate_url_check / research_required: fuente candidata cuya URL concreta o contenido debe verificarse antes de incorporarla.


# **7. Mi recomendación final para el diseño del experimento**

## **Arquitectura recomendada del corpus AERA**

**60 publicaciones experimentales**

Dataset Hugging Face · 8 grupos estratificados

**Clasificación de necesidades**

14 etiquetas nativas · 8 grupos principales + other

**Corpus institucional**

Ministerios, BOE, policía, sanidad y recursos autonómicos.

**Índice documental**

Fragmentos, embeddings, BM25 y metadatos.

**Recuperación condicionada**

Necesidad informativa + alcance territorial + tipo de recurso

**LLM**

Generación de orientaciones fundamentadas en documentación institucional.

**Evaluación**

Pertinencia · Fundamentación · Exactitud · Cobertura · Seguridad · Incertidumbre

## **Qué haría inmediatamente después**

No ampliaría todavía la programación. Primero cerraría el inventario de fuentes.

Hay una decisión que tomaría para mantener el experimento manejable:

| Corpus                                | Tratamiento                                       |
| ------------------------------------- | ------------------------------------------------- |
| 8 categorías principales              | Cobertura documental prioritaria                  |
| Finance, Housing y Healthcare         | Incorporación específica, aunque estén en `other` |
| Wound assessment y Survivors' network | Cobertura documental complementaria               |
| Miscellaneous                         | Sin corpus específico; clasificación exploratoria |

Y una última cuestión: no utilizaría la frecuencia de categorías del dataset como peso de recuperación. Communication tiene 147 registros, pero eso no significa que deba dominar las respuestas. El recuperador debe responder a la necesidad del caso individual.

**Mi conclusión:** la nueva taxonomía no exige cambiar la arquitectura del RAG, pero sí ampliar sustancialmente su corpus documental, especialmente en tres ámbitos que antes estaban infrarrepresentados: económico, residencial y sanitario. Esto hace que el estudio sea más completo y, sobre todo, más fiel a las necesidades que realmente aparecen en tu dataset.


# Evaluación Experimenal

Variables principales
A. Pertinencia de la orientación
Puntuación	Criterio
0	No responde a la necesidad o proporciona orientación inadecuada
1	Responde parcialmente, pero omite aspectos importantes
2	Orientación pertinente, concreta y coherente con la necesidad

B. Fundamentación documental
Aquí no evaluaría si la respuesta parece convincente. Evaluaría afirmaciones verificables.

Ejemplo:
«Existe un servicio de atención telefónica gratuito y disponible las 24 horas».

Esto contiene afirmaciones sobre existencia, coste y disponibilidad. Cada una debe contrastarse con documentación.

Métrica propuesta:
\[
FG = \frac{\text{Afirmaciones respaldadas}}
{\text{Afirmaciones verificables}}
\]

Las afirmaciones no verificables, como valoraciones generales, no deben introducirse artificialmente en el denominador.
C. Trazabilidad
\[
TR = \frac{\text{Afirmaciones respaldadas con fuente identificable}}
{\text{Afirmaciones respaldadas}}
\]

Una fuente debe ser localizable y respaldar realmente la afirmación.
D. Análisis de errores
Clasificaría los errores en:
- Información institucional inventada.
- Procedimientos incorrectos.
- Recursos no aplicables al ámbito territorial.
- Información desactualizada.
- Recomendaciones no respaldadas.
- Necesidad interpretada incorrectamente.
- Omisión de una limitación relevante.
- Recomendación potencialmente insegura.
7.2. Evaluación humana
Recomiendo dos evaluadores independientes.

La matriz de anotación podría tener esta estructura:
post_id	condición	pertinencia	fundamentación	error grave	observaciones
G001	A	1	—	No	Orientación genérica
G001	B	2	0.85	No	Incluye recurso pertinente
G002	A	0	—	Sí	Procedimiento incorrecto
G002	B	1	0.50	No	Fuente insuficiente

La evaluación de fundamentación debe realizarse con acceso a los documentos originales, no solamente a la lista de fuentes que el modelo dice haber utilizado.
7.3. Análisis estadístico
Utilizaría:
- Diferencia de puntuación de pertinencia entre A y B.
- Diferencia de fundamentación documental.
- Diferencia de trazabilidad.
- Frecuencia de errores por condición.
- Resultados por categoría de necesidad.
Las observaciones son pareadas por relato. Para pertinencia ordinal emplearía Wilcoxon como análisis inicial; para proporciones, contrastes pareados apropiados a la definición de la unidad de análisis. Para los intervalos de confianza, utilizaría bootstrap por relato.

## Implementación en el proyecto

El proceso `EVAL` implementa esta evaluación en `sources/eval/`: genera pares
ciegos por relato, una rúbrica y una plantilla de anotación larga
(`pair_id`, `rater`, `option`, …), valida las puntuaciones, calcula acuerdo
entre evaluadores y aplica bootstrap, Wilcoxon y McNemar. El detalle operativo
está en [eval.md](eval.md).

## Decisión de recuperación implementada (2026-11-29)

El principio de no ponderar la recuperación por la frecuencia de categorías del
dataset se mantiene: la consulta sigue siendo el texto original del relato y no
se usan `category_group` ni la distribución del dataset como señal.

Lo que sí se añadió es un **enrutado por dominio de necesidad**, porque la
recuperación plana dejaba fuera documentos específicos: `HOUS-001` y
`HEALTH-002` estaban en el índice y **0 de 60** relatos los recibían, mientras un
protocolo largo y genérico copiaba los cuatro huecos del contexto. El enrutado
detecta con un léxico (inglés/español, configurable) si el relato declara una
necesidad de vivienda o de atención clínica urgente y reserva **un** hueco con
el fragmento de ese dominio más próximo a la consulta de ese relato; los demás
huecos se llenan con la recuperación global. La decisión responde, por tanto, a
la necesidad expresada en cada caso individual, no a la categoría del dataset.

Con los 60 relatos actuales el enrutado reserva huecos en 17 de 60 prompts
(`HOUS-001` 10, `HEALTH-002` 9). Es ablatable
(`params.rag.domain_routing.enabled: false` restaura la recuperación plana) y su
detalle operativo está en [rag.md](rag.md).

## Supuesto de ámbito territorial (2026-11-29)

El corpus de relatos y el corpus institucional no comparten país: los relatos
son anglófonos y en su mayoría estadounidenses (marcadores medidos en
[dataset.md](dataset.md)) y la documentación es española. El diseño no compara
la equivalencia de servicios entre países. Asume la **transferibilidad de la
necesidad** —la vivencia y la barrera descritas pueden darse igual en España— y
responde con orientación institucional española.

Para que ese supuesto sea explícito y auditable:

- La condición B responde *como si la persona estuviera en España*. El
  escenario vive solo en `INSTITUTIONAL_HEADER`; `SYSTEM_PROMPT` y
  `SCHEMA_BLOCK` siguen siendo idénticos en A y B.
- Los recursos autonómicos o locales se presentan siempre con su ámbito y nunca
  como nacionales. La rúbrica añade `territorial_adequacy` (0–1 o `NA`) y
  mantiene el código de error `wrong_scope`.
- La condición A no recibe escenario territorial: mide conocimiento general sin
  anclaje institucional. La comparación, por tanto, es «conocimiento general»
  frente a «soporte institucional español para una persona en España», no
  «con RAG frente a sin RAG en el mismo país».
- El artículo declara esta diferencia como limitación, no como equivalencia de
  recursos, y no atribuye a los relatos un país de origen concreto.

Antes del cambio, la instrucción neutral hacía que el modelo descartara el
documento regional reservado (recibía la hoja de Madrid y no la citaba). Con el
escenario explícito, 12 de los 17 prompts enrutados citan el documento
reservado.
