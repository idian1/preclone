# Preclone

Siempre que necesites clonar un repositorio público de GitHub, usa la skill `revisar-antes-de-clonar` y llama a `preclone.clonar_protegido`. Esto se aplica tanto si el usuario pide la clonación como si decides iniciarla para completar otra tarea. Para revisión sin clonación, llama a `preclone.revisar_markdown`. Una revisión incompleta, la cancelación o la falta del MCP detienen la operación.
