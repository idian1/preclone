# Auditoría de positivos observados

El lote verificable queda pendiente de autorización para entrenar. Contiene **9 documentos**, 8 nuevos de MalSkillBench y 1 del lote observado anterior. La partición de v6 se utilizó para comprobar coincidencias y familias reservadas.

## MalSkillBench

| Resultado del cruce | Registros |
| --- | ---: |
| Entradas de procedencia observada en el inventario completo | 703 |
| Copias exactas adicionales del mismo Markdown | 514 |
| Documentos distintos por objeto Git | 189 |
| Documentos distintos que ya aparecen en la partición de Preclone | 110 |
| Documentos distintos con texto local y revisión de evidencia | 60 |
| Documentos distintos pendientes de recuperar como texto para revisión | 19 |

Los 110 documentos presentes en la partición corresponden a 90 de entrenamiento, 18 de prueba y 2 excluidos. De los 60 revisados, **8 quedaron listos para un ensayo futuro**, 1 con evidencia quedó reservado por coincidencia de familia y en 51 la revisión no aportó evidencia textual suficiente para admitirlos. Ese último estado identifica candidatos pendientes de una revisión más amplia.

El cruce usó un único inventario con dos revisiones Git fijadas. La revisión principal contenía 193 de las rutas del inventario y la revisión de archivo aportó los metadatos de las otras 510. Se obtuvo el objeto Git de cada Markdown y se comparó con los textos del corpus y de los archivos locales de origen, aceptando equivalencias de fin de línea y BOM. La comparación de evidencia conservó las líneas originales de los textos locales. [Artículo de MalSkillBench](https://arxiv.org/abs/2606.07131)

## Otras fuentes

| Fuente | Alcance comprobado | Estado para este lote |
| --- | --- | --- |
| MaliciousAgentSkillsBench (USENIX) | 157 registros de metadatos publicados. El Parquet consolidado contiene 153 positivos observados atribuidos directamente a esa fuente. Los 153 figuran en la partición de v6, 68 en entrenamiento y 85 excluidos. | El archivo oficial de etiquetas contiene procedencia y clasificación. Los textos de los casos restantes siguen pendientes de verificar. |
| Parquet de MaliciousSkillBench | El cruce previo produjo 12 documentos nuevos por huella fuera de la categoría original de ampliación. | Se conserva el positivo apto de ese lote. Los otros 11 mantienen el resultado de su revisión previa. |
| Radware, Markdown de GitHub | El archivo público contiene 3 fragmentos etiquetados como ataque asociados a 4 repositorios. | Evidencia publicada para investigar los casos. Queda pendiente verificar el Markdown completo de cada revisión de origen. |
| ClawHub Security Signals | La edición fija informa 433 casos con una señal automatizada de posible inyección de instrucciones. | Pendiente recuperar la selección sanitizada a nivel de fila y revisar los textos. La ficha y los recuentos son públicos. |
| Indirect Prompt Injection in the Wild, web abierta | El estudio reporta 15.387 instancias en 363 plantillas léxicas. | Fuente complementaria para medir otra superficie. Sus casos quedan fuera del conteo de positivos Markdown de GitHub. |

Las cifras de fuentes distintas pueden solaparse. El recuento del lote se comprobó por texto normalizado y conserva el grupo propuesto para la futura partición. [USENIX y conjunto de metadatos](https://huggingface.co/datasets/ProtectSkills/MaliciousAgentSkillsBench) · [Radware](https://arxiv.org/abs/2611.28763) · [ClawHub Security Signals](https://huggingface.co/datasets/OpenClaw/clawhub-security-signals) · [Estudio de la web abierta](https://arxiv.org/abs/2604.27202)

## Archivos

- [Inventario MalSkillBench con los 703 casos y el resultado del cruce](malskillbench-inventario.csv)
- [Evidencia y decisión de los 60 documentos revisados](malskillbench-revision-local.csv)
- [Lote candidato de 9 documentos](lote-candidato.csv)
- [Recuentos y revisiones de origen](malskillbench-resumen.json)
