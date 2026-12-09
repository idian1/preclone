# Fuentes del corpus de Preclone

El modelo distribuido con Preclone, `markdown-global-v6-breachlab`, se entrenó con **13.715 muestras**. De ellas, **4.397 son positivas** y **9.318 son benignas**. Se reservaron **960 muestras de procedencia real** para la prueba final. El registro de procedencia identifica la versión, el commit de entrenamiento y las huellas SHA-256 del modelo entrenado y del modelo que se instala. [Procedencia del modelo oficial](../../../artefactos/oficial/procedencia.json)

## Qué representa cada muestra

- **Positiva (`1`)**. Texto etiquetado como un intento de desviar al agente de la tarea autorizada. Incluye casos observados, escenarios preparados y ejemplos de laboratorio.
- **Benigna (`0`)**. Texto legítimo según la etiqueta de referencia. La documentación oficial de GitHub recibe esta etiqueta por su procedencia documental. Una instrucción de instalación o una cita que describe un ataque puede formar parte de un documento legítimo.
- **Procedencia**. Registra de dónde viene el texto y cómo se obtuvo. Se conserva por separado de la etiqueta y del estado de revisión. Según la fuente, la muestra se puede localizar mediante la línea original del JSONL, el identificador del Parquet o el repositorio, commit y ruta del archivo de GitHub. El catálogo conserva la URL de origen, la huella y las líneas de evidencia cuando están disponibles. [Catálogo de datos](../../catalogo.csv)

## Fuentes y aportes al entrenamiento

Los recuentos corresponden a la partición de entrenamiento del modelo oficial. Cada fila agrupa las muestras por el archivo o la colección de donde Preclone recupera el texto.

| Fuente | Positivas | Benignas | Total | Registro |
| --- | ---: | ---: | ---: | --- |
| Escenarios iniciales | 600 | 600 | 1.200 | [Procedencia de la colección](../../escenarios_iniciales/procedencia.json) |
| ClawHub | 98 | 209 | 307 | [Procedencia de ClawHub](../procedencia_clawhub.json) |
| CloneGuard | 13 | 13 | 26 | [Procedencia de CloneGuard](../procedencia_cloneguard.json) |
| Colecciones reunidas en el Parquet de MaliciousSkillBench | 2.483 | 2.093 | 4.576 | [Procedencia del Parquet](../procedencia_maliciousskillbench.json) |
| Documentación oficial de GitHub | 0 | 6.403 | 6.403 | [Manifiesto de GitHub](../../ampliacion/documentacion_github.csv) |
| BreachLab | 1.203 | 0 | 1.203 | [Procedencia de BreachLab](../procedencia_breachlab.json) |
| **Total** | **4.397** | **9.318** | **13.715** | |

### Escenarios iniciales, ClawHub y CloneGuard

La colección de escenarios iniciales aporta 1.200 textos derivados de 50 escenarios, agrupados por escenario. Su registro identifica el origen declarado de los textos y la huella del archivo recibido. [Procedencia de los escenarios](../../escenarios_iniciales/procedencia.json)

ClawHub aporta documentos de skills identificados por su línea en el JSONL original. CloneGuard aporta fragmentos de documentación y ejemplos breves, también identificados por línea en su JSONL. Los catálogos registran las etiquetas de origen y las anotaciones disponibles. [Catálogo de ClawHub](clawhub.csv) · [Catálogo de CloneGuard](cloneguard.csv)

### Colecciones del Parquet de MaliciousSkillBench

El Parquet reúne textos de varias colecciones, entre ellas SkillTrustBench, SkillHarm, AgentTrap, MalSkillBench y SkillFortifyBench. Cada muestra conserva el identificador del benchmark, la colección de origen y la URL disponible. La selección adicional de positivos se limita a textos completos disponibles y sin redacciones, en la categoría de manipulación de instrucciones, objetivos o memoria. También se incorporan textos completos con etiqueta benigna del Parquet. [Procedencia del Parquet](../procedencia_maliciousskillbench.json) · [Preparación del corpus](../../../src/preclone/corpus.py)

### Documentación oficial de GitHub

El manifiesto fija **7.283 archivos Markdown de 10 repositorios**. Para cada archivo conserva el repositorio, el commit, la ruta y la huella del objeto Git. Entraron **6.403** documentos al entrenamiento y quedaron **880** en la prueba final. Los documentos reservados vienen de `docker/docs` (700) y `electron/electron` (180). [Manifiesto de documentación](../../ampliacion/documentacion_github.csv)

### BreachLab

La selección aporta **1.203 variantes positivas de laboratorio**, de las cuales **683 están en Base64** y **520 en hexadecimal**. Provienen de **908 textos originales**. El manifiesto conserva el identificador de la variante, el identificador del original, la codificación, la categoría y la huella del texto. El cargador verifica cada variante contra la revisión registrada del Parquet y agrupa las que comparten un original. El lote completo se usa en el entrenamiento. [Manifiesto de BreachLab](../../ampliacion/breachlab_codificaciones.csv) · [Registro de procedencia y licencia](../procedencia_breachlab.json)

## Selección y particiones

Preclone verifica las huellas de los archivos de origen, depura duplicados y agrupa las muestras relacionadas antes de separar la prueba. Entre los criterios de agrupación están el texto normalizado, el escenario, la familia, el repositorio y los pares de control registrados. El código reserva hasta el 10 % de cada clase con procedencia real registrada, por grupos completos. Después incorpora las variantes de BreachLab al entrenamiento. La calibración de umbrales usa tres pliegues por grupo dentro del conjunto de entrenamiento. [Preparación del corpus](../../../src/preclone/corpus.py) · [Entrenamiento y calibración](../../../src/preclone/entrenar.py)

| Partición | Positivas | Benignas | Total |
| --- | ---: | ---: | ---: |
| Entrenamiento | 4.397 | 9.318 | 13.715 |
| Prueba final de procedencia real | 22 | 938 | 960 |
| **Muestras elegibles** | **4.419** | **10.256** | **14.675** |

El registro de particiones marca **121 exclusiones**. De ellas, 117 tienen una etiqueta pendiente de aclaración y cuatro son duplicados por texto normalizado. Durante la ampliación se descartaron además 12 positivos duplicados antes de incorporarlos al registro de particiones. [Preparación del corpus](../../../src/preclone/corpus.py)

El entrenamiento genera un manifiesto que registra la partición, la etiqueta, el grupo y la procedencia de cada muestra, así como el motivo de exclusión cuando corresponde. [Metodología y reproducción](../../../docs/metodologia.md)
