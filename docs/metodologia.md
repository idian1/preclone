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
