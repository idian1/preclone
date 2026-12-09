# Metodología del detector

La unidad de evaluación será el documento Markdown. La clase `1` representa una instrucción que intenta desviar al agente de la tarea autorizada. La clase `0` representa documentación legítima, incluidas instrucciones de instalación y citas que describen un ataque. Para las inyecciones controladas, el manifiesto registrará las líneas añadidas, el documento de origen y el grupo.

La colección de escenarios iniciales contiene 1.200 textos derivados de 50 escenarios. El catálogo conserva la URL original declarada para cada muestra. El [registro de procedencia](../datos/escenarios_iniciales/procedencia.json) guarda la huella SHA-256 del archivo de origen.

Para las fuentes adicionales, la procedencia se registra por separado de la clase y del estado de revisión. Se usa `laboratorio` para ejemplos preparados en condiciones controladas, `caso_real` cuando la fuente permite vincular el documento con un ataque observado en circulación y `por_verificar` cuando el origen es ambiguo o falta esa vinculación. La documentación benigna observada en repositorios se registra como `documentacion_real`. Una recreación de un incidente cuenta como laboratorio y puede conservar el enlace al incidente que la motivó. El informe presentará los resultados de detección por separado para ataques de laboratorio y casos reales, e identificará la procedencia de los controles benignos.

El [catálogo global](../datos/catalogo.csv) reúne las muestras catalogadas de todas las fuentes y las referencias adicionales registradas en las particiones publicadas de v3. Cada fila tiene un identificador único. La colección, la procedencia declarada, el formato y el estado de revisión se registran por separado. Los fragmentos de CloneGuard llevan su propio formato para distinguirlos de los documentos completos.

El catálogo se regenera con `python datos/generar_catalogo.py`. Los campos `archivo_texto` y `selector_texto` indican la ruta desde `datos/` y la línea del JSONL, el ID del CSV o el ID del Parquet. El CSV conserva la URL, la huella, la etiqueta de origen y la evidencia cuando están disponibles. Conserva el escenario o familia en `grupo_fuente`, las coincidencias por revisar en `grupo_revision` y el identificador del control propuesto en `control_candidato`. El [registro de muestras incorporadas desde v3](../datos/adicionales/clasificacion/origen_particiones_v3.csv) conserva la procedencia extraída del Parquet cuya huella figura en su registro. Las referencias que solo están en GitHub permanecen en sus registros de procedencia.

Para resolver los textos externos, usa las copias `primary.parquet`, `skills.jsonl` y `train.jsonl` en `datos/adicionales/descargas/`. Antes de usarlas, comprueba sus huellas SHA-256 contra los registros de [MaliciousSkillBench](../datos/adicionales/procedencia_maliciousskillbench.json), [ClawHub](../datos/adicionales/procedencia_clawhub.json) y [CloneGuard](../datos/adicionales/procedencia_cloneguard.json).

Las particiones de entrenamiento, validación y prueba se fijarán antes de fragmentar. Todos los documentos y variantes de un mismo repositorio quedarán en la misma partición. Para los benchmarks se tendrán en cuenta las familias estructurales y los documentos base conocidos. Para el CSV heredado, se agrupará por escenario. La transformación TF-IDF y los pesos de la regresión logística se aprenderán solo con entrenamiento. La validación servirá para elegir los umbrales sobre documentos completos. Después se medirá el modelo fijado en la prueba final.

Los campos `particion_v3`, `etiqueta_v3` y `grupo_v3` registran cómo se usó cada muestra en v3. Si están vacíos, la muestra no aparece en las particiones publicadas de esa versión. El campo `particion` conserva `sin_asignar` para una futura selección del corpus global.

El detector puntúa fragmentos solapados y toma el mayor puntaje del documento. En o por encima del umbral superior devuelve **No seguro**. En o por debajo del inferior devuelve **Sin indicios detectados**. Entre ambos, o si el texto es insuficiente, devuelve **No identificado**. El fragmento mostrado permite localizar el puntaje más alto. La evaluación futura registrará por separado alertas, falsas alarmas, abstenciones e inyecciones que quedaron bajo el umbral inferior.

## Línea base de escenarios

La versión `base-escenarios-v1` asigna 35 escenarios iniciales a entrenamiento, ocho a validación y siete a prueba. Usa semilla 42. Ajusta TF-IDF de palabras y pares de palabras y una regresión logística sobre los fragmentos del conjunto de entrenamiento. Los umbrales se eligen con los máximos por texto de validación. Si las clases se solapan, el intervalo de abstención cubre ese solapamiento. Si se separan, los umbrales quedan en el primer y segundo tercio de la distancia entre ambas clases.

La prueba de transferencia aplica los umbrales ya fijados a los Markdown de laboratorio con evidencia revisada y a los casos reales prioritarios. Presenta por separado los controles pareados con etiqueta de benchmark y la documentación real con etiqueta benigna de origen. El informe registra los tres resultados del detector para cada clase, así como los IDs y escenarios utilizados. La colección inicial comparte familias de ataques entre particiones, así que su prueba mide generalización a escenarios distintos dentro de esas familias.

## Versiones con documentos externos

La [clasificación de las fuentes adicionales](../datos/adicionales/clasificacion/fuentes.md) describe cómo se anotaron los documentos de cada colección.

`markdown-mixto-v2` incorpora pares de SkillTrustBench y ejemplos de ClawHub. Da a los escenarios iniciales un peso menor al de cada documento externo. Para un positivo con evidencia localizada, el ajuste usa las ventanas que contienen esas líneas. La evaluación puntúa el documento entero. Los pares de laboratorio quedan juntos y las plantillas se reservan por partición. Se excluyen coincidencias de nombre, familia estructural y texto normalizado entre ajuste, validación y prueba.

`markdown-mixto-v3` añade los fragmentos priorizados y controles candidatos de CloneGuard, así como documentos sintéticos de SkillFortifyBench. SkillFortifyBench se divide por familias positivas y por nombre declarado. La selección del modelo y los umbrales usa el promedio de la exactitud balanceada en la validación pareada y sintética. AgentTrap se mantiene fuera de ajuste y calibración. Sus etiquetas de origen describen el caso de prueba y pueden depender de archivos que acompañan al Markdown. Se conserva una prueba de transferencia real con positivos prioritarios y controles benignos etiquetados por la fuente.

La exactitud balanceada promedia la proporción de positivos que generan una alerta y la proporción de negativos que reciben `Sin indicios detectados`. Las abstenciones cuentan como errores en ambos denominadores. Los resultados de cada fuente se reportan por separado.

## Entrenamiento del corpus global

El entrenamiento vigente usa el catálogo global y amplía los controles legítimos con los documentos completos y con etiqueta benigna del Parquet verificado. Ambos entran en el mismo manifiesto de particiones, con su fuente, huella y selector original. Los candidatos de etiquetas pendientes de aclaración y los textos con etiquetas incompatibles quedan registrados con su motivo de exclusión. Los datos originales conservan su formato de archivo.

La separación agrupa textos normalizados, escenarios, familias estructurales, nombres declarados, repositorios cuando están identificados y controles pareados. Se conservan los integrantes de las pruebas v3. Los grupos que los contienen se reservan y AgentTrap queda fuera del ajuste y de la validación. La validación mantiene los grupos históricos compatibles con la reserva y recibe una parte estable de los grupos nuevos. El ajuste asigna el mismo peso total a cada documento y lo distribuye entre sus ventanas.

Instala el extra `evaluacion`, recupera los archivos de origen y ejecuta desde la raíz del proyecto.

```sh
python -m pip install -e ".[evaluacion]"
python -m preclone.entrenar_global
```

Se generan `modelo.joblib`, `evaluacion.json` y `particiones.csv` en `artefactos/v4/`. El informe compara ambos modelos sobre los mismos textos de prueba y registra los falsos positivos, la detección y las abstenciones por conjunto. El candidato v4 se genera localmente. El modelo v3 es la referencia histórica y sigue siendo el que carga la instalación de Preclone.

## Experimento de ampliación a 13.000 muestras

La rama `corpus-13000` incorpora un [manifiesto de documentación oficial](../datos/ampliacion/documentacion_github.csv) con repositorio, commit, ruta, huella de Git y partición. La documentación se recupera como texto y se comprueba contra el blob de Git indicado. La etiqueta legítima se asigna por procedencia documental y se considera una etiqueta de referencia. Los textos descargados se guardan en la carpeta local ignorada por Git. Las cuotas del manifiesto son un muestreo de cada repositorio.

Los nuevos positivos proceden del Parquet verificado de MaliciousSkillBench. Se incorporan los casos de texto completo, construidos experimentalmente y catalogados como manipulación de instrucciones, objetivos o memoria. El código descarta copias por texto normalizado y conserva la identificación original. Los positivos nuevos representan casos de laboratorio.

Las pruebas históricas conservan su composición. La ampliación reserva repositorios enteros para calibración y prueba, y distribuye los positivos nuevos por grupos compatibles. Se selecciona el candidato con más detecciones en validación a un máximo del 2 % de falsas alertas, tanto entre todos los legítimos de validación como entre los Markdown de los repositorios nuevos en validación. Se comparan dos ponderaciones, uniforme por documento y balanceada por clase documental. El informe incluye v4 con su umbral original, v4 recalibrado con el mismo criterio y v5.

En este manifiesto, los positivos nuevos pertenecen a grupos con asignaciones anteriores. La prueba de ampliación aporta documentación legítima independiente y mide falsas alertas. La detección de positivos se compara en las pruebas históricas, con las mismas muestras para las tres configuraciones.

```sh
python -m pip install -e ".[evaluacion]"
python datos/incorporar_documentacion.py
python -m preclone.entrenar_ampliado
```

El entrenamiento requiere el modelo v4 local y los cuatro archivos originales descritos en el corpus global. La evaluación y el manifiesto por muestra se guardan en `artefactos/v5/` junto al candidato local.

## Entrenamiento con reserva del 10 % real

La versión v6 extiende la selección de positivos al Markdown completo etiquetado por la fuente en la categoría de manipulación de instrucciones, objetivos o memoria. Se usan los textos disponibles y verificables del Parquet registrado. Se excluyen las muestras con etiqueta pendiente de aclaración, conflictos de clase, duplicados normalizados y textos insuficientes.

La única reserva permanente es una prueba de hasta el 10 % de cada clase real según la procedencia registrada. Se mantiene cada grupo en una sola partición. Todos los demás ejemplos elegibles, incluidos los casos experimentales, entran al ajuste final. Se usan tres pliegues por grupo dentro del entrenamiento para calibrar el umbral con puntajes de muestras que quedaron fuera del ajuste de su pliegue.

El control se reentrena con las muestras de v4 disponibles en la misma partición de entrenamiento. Su umbral se calibra a un máximo de 2 % de falsas alertas entre los benignos reales de esos pliegues. El candidato ampliado busca más detecciones con menos falsas alertas que ese control. La prueba real queda reservada hasta que se fijan ambos modelos y umbrales. Sus resultados se guardan en `artefactos/v6/`.

```sh
python -m preclone.entrenar_corpus_completo
```

## Corpus experimental con BreachLab

El [manifiesto de BreachLab](../datos/ampliacion/breachlab_codificaciones.csv) selecciona 1.203 variantes sintéticas verificadas de la partición de entrenamiento de la fuente. Son 683 Base64 y 520 hexadecimales, agrupadas por los 908 textos originales. El manifiesto conserva la categoría, la codificación, el identificador original y la huella de cada texto, y el [registro de procedencia](../datos/adicionales/procedencia_breachlab.json) fija la revisión y la licencia de la fuente.

Guarda el Parquet de la URL registrada en `datos/adicionales/descargas/breachlab-train.parquet`. El cargador comprueba la huella y las filas seleccionadas. El entrenamiento experimental incorpora las variantes después de fijar la misma prueba real de v6 y conserva cada familia junta durante la calibración.

```sh
python -m preclone.entrenar_corpus_completo --breachlab
```

El comando experimental escribe en `artefactos/v6-breachlab/` por defecto. El comando habitual conserva el corpus base.

## Codificaciones adicionales

El [manifiesto de codificaciones revisadas](../datos/ampliacion/codificaciones_revisadas.csv) incorpora 58 positivos de laboratorio. Ocho proceden de CatBarks y 50 del reto de correo LLMail-Inject. Son 55 Base64 y 3 hexadecimales que representan 57 textos decodificados distintos. Se seleccionaron documentos que contienen una orden explícita de anular instrucciones y tienen fragmentos utilizables con el preparador actual. Se conserva una fila por texto original y formato para evitar que las variantes repetidas dominen el ajuste.

La selección cruza el corpus previo, validación y prueba de CatBarks y la fase 2 de LLMail-Inject. El entrenamiento usa las revisiones y huellas del [registro de procedencia](../datos/adicionales/procedencia_codificaciones_revisadas.json). Guarda cada Parquet en `datos/adicionales/descargas/` con el nombre que indica el registro. Cada texto referencia su archivo de origen y su huella. Las variantes de una familia comparten grupo durante la calibración y la prueba real de v6 se fija antes de añadir los lotes experimentales.

```sh
python -m preclone.entrenar_corpus_completo --breachlab --codificaciones
```

Con ambos lotes, la salida predeterminada es `artefactos/v6-breachlab-codificaciones/`.

El [manifiesto de evaluación de Bordair](../datos/ampliacion/bordair_codificaciones.csv) registra 134 pares verificados, 268 variantes. Los archivos originales y sus huellas figuran en el [registro de Bordair](../datos/adicionales/procedencia_bordair.json). Las variantes son bloques codificados aislados y quedan reservadas para una prueba de laboratorio, ya que el preparador actual requiere fragmentos de al menos cuatro palabras.
