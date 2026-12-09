# API local de Preclone

El servidor usa el modelo oficial de Preclone para revisar el Markdown de un commit de un repositorio público de GitHub. Ofrece dos conexiones para la misma operación.

| Ruta | Uso |
| --- | --- |
| `POST /v1/revisiones` | API REST con petición y respuesta JSON. |
| `/mcp` | MCP por Streamable HTTP para clientes como Codex. Expone la herramienta `revisar_markdown`. |

## Iniciar el servidor

Desde la raíz del repositorio, en un entorno Python con Git disponible, ejecuta:

```sh
python -m pip install -e ".[api]"
python -m preclone.api
```

El servidor usa `127.0.0.1:8000`, reconstruye el modelo oficial si hace falta y verifica su huella antes de cargarlo. Usa `--puerto` si necesitas otro puerto.

## Revisar por REST

En `http://127.0.0.1:8000/docs` puedes probar la operación desde la documentación interactiva. En PowerShell puedes enviar la misma petición con:

```powershell
$solicitud = @{ repositorio = 'https://github.com/octocat/Spoon-Knife' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/v1/revisiones' -ContentType 'application/json' -Body $solicitud
```

`repositorio` acepta una URL HTTPS de GitHub o un identificador `dueño/repositorio`. El campo opcional `ref` permite elegir una rama, etiqueta o SHA. Una revisión completa devuelve `estado: revisado` junto con `modelo`, `repositorio`, `commit`, `clasificacion`, `markdown_revisados`, `alertas` y `sin_identificar`. Si Preclone no logra completar la revisión, devuelve `estado: detenido` con el motivo. Un cuerpo que incumple el esquema recibe HTTP `422`.

## Conectar Codex

Con el servidor activo en el mismo equipo, abre **Ajustes → Servidores MCP**, agrega `preclone-http` con transporte **Streamable HTTP** y usa `http://127.0.0.1:8000/mcp`. Reinicia la conexión y pídele a Codex que use la herramienta `revisar_markdown` de `preclone-http` para revisar un repositorio. [Configuración de MCP en Codex](https://learn.chatgpt.com/docs/extend/mcp)

Las rutas HTTP permiten revisar. Para la clonación con confirmación en la ventana de Preclone, puedes usar el [servidor MCP local por `stdio`](mcp.md).
