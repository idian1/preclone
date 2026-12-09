# Preclone

Preclone revisa los archivos Markdown de un repositorio público de GitHub. Si pides clonar, te muestra el resultado y solicita tu autorización antes de guardar el clon.

La instalación usa el modelo **`markdown-global-v6-breachlab`** con un umbral de alerta de **56,11 %**. [Procedencia del modelo](artefactos/oficial/procedencia.json)

## Instalar en Windows

Necesitas Windows x64, Git, un cliente MCP local y conexión a internet para la instalación.

1. Clona la rama `main` o descarga y extrae su ZIP completo. [Rama principal en GitHub](https://github.com/idian1/preclone/tree/main)
2. Abre `Instalar-Preclone.exe` junto a `AGENTS.md`. Cuando termine, abre `Datos-MCP.txt` en esa misma carpeta.
3. En Codex de escritorio, abre **Ajustes → Servidores MCP** y agrega o edita `preclone`. Elige `stdio`, pega el comando y el único argumento de `Datos-MCP.txt`, guarda la entrada y reinicia la conexión. [Registro en Claude Code, Cursor y VS Code](docs/mcp.md#otros-agentes)

## Usar desde el chat

En cualquier chat local, escribe **Usa Preclone para revisar el Markdown de** seguido de la URL pública de GitHub. Si quieres guardar el repositorio, escribe **Usa Preclone para clonar** seguido de la URL. Después de la revisión, la ventana de autorización te permite aceptar o cancelar.

Para instalar en Linux, registrar el servidor por CLI o resolver problemas, consulta la [guía del MCP](docs/mcp.md). La preparación del corpus, el entrenamiento y los resultados de evaluación se explican en la [metodología del detector](docs/metodologia.md).

La [guía de la API local](docs/api.md) explica cómo revisar por REST o conectar Codex por MCP sobre HTTP.
