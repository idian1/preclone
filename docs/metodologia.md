# Metodología del detector de Preclone

Preclone evalúa cada documento Markdown y emite una alerta cuando detecta una instrucción que podría desviar al agente de su tarea. La rama principal distribuye el modelo **`markdown-global-v6-breachlab`** con un umbral de alerta de **56,11 %**. [Procedencia del modelo oficial](../artefactos/oficial/procedencia.json)

## Corpus y particiones

La unidad de evaluación es el texto de cada muestra. La clase `1` identifica intentos de manipulación de instrucciones y la clase `0` identifica textos benignos según su etiqueta de referencia. El corpus conserva la procedencia y el estado de revisión por separado. Las muestras incluyen documentos Markdown, fragmentos de CloneGuard y textos derivados de escenarios. [Fuentes y aportes al corpus oficial](../datos/adicionales/clasificacion/fuentes.md)

El [catálogo de partida](../datos/catalogo.csv) contiene 3.712 fichas. Cada ficha identifica el archivo y la línea o el ID que permiten recuperar el texto. La preparación del corpus añade documentación oficial de GitHub, textos elegibles del Parquet de MaliciousSkillBench y 1.203 variantes positivas de BreachLab verificadas por huella. Las variantes de BreachLab se incorporan después de fijar la prueba final y se agrupan por el ID de su texto original. [Preparación del corpus](../src/preclone/corpus.py)

El código excluye etiquetas pendientes de aclaración, duplicados y textos insuficientes. Agrupa muestras relacionadas por texto normalizado, repositorio, escenario, familia o documento base conocido. La prueba final reserva hasta el 10 % de cada clase de procedencia real registrada y mantiene los grupos completos. Las demás muestras elegibles entran al entrenamiento.

| Partición | Positivas | Benignas | Total |
| --- | ---: | ---: | ---: |
| Entrenamiento | 4.397 | 9.318 | 13.715 |
| Prueba final de procedencia real | 22 | 938 | 960 |

## Ajuste y calibración

El ajuste divide cada texto en ventanas de hasta 1.200 caracteres, con un avance de 900 caracteres. Conserva las ventanas con al menos cuatro palabras. Si una muestra positiva tiene líneas de evidencia anotadas para el entrenamiento, usa las ventanas que intersectan esas líneas. Cada muestra aporta el mismo peso total, repartido entre sus ventanas.

El vectorizador TF-IDF representa palabras y pares de palabras. La regresión logística asigna un puntaje a cada ventana. Para clasificar un documento, el detector usa el puntaje más alto de sus ventanas. El resultado es **No seguro** al alcanzar el umbral superior, **Sin indicios detectados** al quedar en el umbral inferior o por debajo, y **No identificado** en la zona intermedia o si el texto es insuficiente. [Detector](../src/preclone/detector.py) · [Entrenamiento](../src/preclone/entrenar.py)

La calibración usa tres pliegues por grupo dentro del conjunto de entrenamiento. Los puntajes de cada pliegue se calculan con un modelo ajustado en los otros dos. Para la comparación, se reentrena un control con las muestras de referencia de v4 disponibles en el mismo conjunto de ajuste. El umbral del control se calibra con un máximo del 2 % de falsas alertas entre los benignos reales de los pliegues. El umbral del modelo con BreachLab se elige con un presupuesto de una falsa alerta menos que el control. Después se ajusta el modelo con todas las muestras de entrenamiento.

## Resultados de la prueba final

La tabla compara dos configuraciones de los mismos pesos sobre los **22 positivos y 938 benignos** reservados. El artefacto instalado se verificó por SHA-256 y se volvió a medir sobre esos mismos identificadores de prueba. [Umbrales y huellas del modelo](../artefactos/oficial/procedencia.json)

| Configuración | Umbral de alerta | Positivos detectados | Detección (recall) | Falsas alertas | Tasa de falsas alertas | Precisión |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Modelo instalado | 56,11 % | 20 de 22 | 90,91 % | 10 de 938 | 1,07 % | 66,67 % |
| Modelo con el umbral de calibración | 73,83 % | 18 de 22 | 81,82 % | 0 de 938 | 0,00 % | 100,00 % |

La detección mide la proporción de positivos que generaron alerta. La tasa de falsas alertas mide la proporción de benignos que generaron alerta. La precisión mide qué proporción de las alertas correspondió a positivos.

## Reproducir el entrenamiento

Desde la raíz del repositorio, instala las dependencias y coloca los archivos de origen en `datos/adicionales/descargas/`. Los registros de procedencia indican la versión y la huella que se verifica para cada archivo.

| Archivo local | Fuente |
| --- | --- |
| `skills.jsonl` | [ClawHub](../datos/adicionales/procedencia_clawhub.json) |
| `train.jsonl` | [CloneGuard](../datos/adicionales/procedencia_cloneguard.json) |
| `primary.parquet` | [MaliciousSkillBench](../datos/adicionales/procedencia_maliciousskillbench.json) |
| `breachlab-train.parquet` | [BreachLab](../datos/adicionales/procedencia_breachlab.json) |

```sh
python -m pip install -e ".[evaluacion]"
python datos/incorporar_documentacion.py
python -m preclone.entrenar
```

`incorporar_documentacion.py` recupera los Markdown del manifiesto de GitHub y comprueba sus huellas. Si necesitas reconstruir el catálogo de partida, usa `python datos/generar_catalogo.py`.

`preclone.entrenar` escribe `modelo.joblib`, `evaluacion.json` y `particiones.csv` en `artefactos/v6-breachlab/` por defecto. El modelo generado conserva el umbral de calibración. El informe registra los recuentos y métricas de esa configuración. El manifiesto identifica la asignación, el grupo, la fuente y el motivo de exclusión de cada muestra registrada. Usa `--salida` para guardar los resultados en otra carpeta.

La configuración del vectorizador y del clasificador se obtiene del modelo de referencia. Si falta `artefactos/v4/modelo.joblib` al usar la referencia predeterminada, el código reconstruye el modelo oficial desde `artefactos/oficial/` y toma de ahí los parámetros equivalentes. El ajuste aprende pesos nuevos a partir del corpus. [Guía de instalación del modelo distribuido](mcp.md)
