# Instalar Preclone como servidor MCP

Clona la rama `main` con el comando de abajo o usa **Code → Download ZIP** en GitHub y extrae el archivo completo. Abre la carpeta que contiene `AGENTS.md` y las partes del modelo en `artefactos/oficial/`. La instalación une las partes y verifica la huella del modelo oficial, que usa un umbral de alerta de **56,11 %**. [Rama principal en GitHub](https://github.com/idian1/preclone/tree/main)

```sh
git clone --branch main https://github.com/idian1/preclone.git
```

## Windows

### Instalador independiente para Codex

El paquete de distribución se llama `Preclone-Setup.exe`. Ejecútalo para instalar el modelo oficial, el servidor MCP y MinGit en tu perfil de Windows. El instalador registra la conexión local en Codex. Si ya tienes una conexión llamada `preclone`, la nueva aparece como `preclone-local`.

Reinicia Codex si estaba abierto y, en un chat local, escribe «Usa Preclone local para clonar https://github.com/octocat/Spoon-Knife». La ventana de Preclone muestra el resultado antes de pedir autorización. Los clones aprobados se guardan en `%LOCALAPPDATA%\Preclone\clones`. Puedes desinstalar el servidor desde **Aplicaciones instaladas** de Windows. Los repositorios que hayas clonado se conservan.

Para compilar el instalador desde el repositorio, ejecuta `instalacion/empaquetar-windows.ps1` en PowerShell 7 con Python 3.12 x64 y NSIS instalados. GitHub Actions también compila el `.exe`, prueba el registro y la revisión por MCP y guarda el ejecutable como artefacto. La compilación de prueba carece de firma digital.

### Instalador desde la carpeta del repositorio

En Windows x64 con Git instalado, abre **`Instalar-Preclone.exe`** con doble clic. La instalación descarga Python 3.12.10 con Tk y prepara el entorno en `.preclone/`. Necesita conexión a internet.

Cuando el instalador indique que Preclone está listo, abre `Datos-MCP.txt` junto al ejecutable. Usa sus valores para registrar el servidor en el cliente que prefieras.

### Codex de escritorio

En Codex ve a **Ajustes → Servidores MCP** y agrega un servidor local. Si ya tienes un servidor `preclone`, edítalo y sustituye sus valores por los del archivo. [Configuración de servidores MCP](https://learn.chatgpt.com/docs/extend/mcp)

| Campo en Codex | Valor |
| --- | --- |
| Nombre | `preclone` |
| Transporte | `stdio` |
| Comando | La ruta de `.preclone\venv\Scripts\python.exe` que aparece en el archivo. |
| Argumentos | Solo la ruta de `instalacion\iniciar_mcp.py` que aparece en el archivo. |

Guarda la entrada y reinicia la conexión del servidor. La primera prueba se hace desde un [chat local](#probar-desde-el-chat).

Si mueves la carpeta de Preclone, ejecuta el instalador de nuevo y actualiza el comando y el argumento en tu cliente.

## Instalación manual

Sigue esta opción para instalar en Linux o preparar tu propio entorno en Windows. Necesitas Git, Python 3.11 a 3.13 y un cliente MCP con ejecución local. La ventana de autorización necesita Tk y una sesión de escritorio. El modelo usa scikit-learn 1.6.1. [Compatibilidad de scikit-learn](https://scikit-learn.org/stable/install.html)

### Windows

Si tienes el administrador de Python para Windows y aún te falta la versión 3.12, ejecuta `py install 3.12`. Luego, desde la carpeta de Preclone, crea el entorno e instala las dependencias.

En PowerShell:

```powershell
py -3.12 -m venv .venv-mcp
.\.venv-mcp\Scripts\python.exe -m pip install -e ".[mcp]"
.\.venv-mcp\Scripts\python.exe -m preclone.modelo_oficial
```

En Git Bash:

```bash
py -3.12 -m venv .venv-mcp
./.venv-mcp/Scripts/python.exe -m pip install -e '.[mcp]'
./.venv-mcp/Scripts/python.exe -m preclone.modelo_oficial
```

### Linux

En Debian o Ubuntu puedes instalar Tk, `venv` y Git para el Python del sistema con `sudo apt install python3-tk python3-venv git`.

Comprueba la versión con `python3 --version`. Si queda fuera del rango indicado, usa el ejecutable de una versión compatible instalada en tu equipo.

```sh
python3 -m venv .venv-mcp
./.venv-mcp/bin/python -m pip install -e ".[mcp]"
./.venv-mcp/bin/python -m preclone.modelo_oficial
```

### Registrar el MCP manualmente

Con el entorno manual `.venv-mcp` listo, registra el servidor desde la app de escritorio o el CLI. Si usaste el ejecutable de Windows, usa en su lugar los valores de `Datos-MCP.txt`.

#### Codex de escritorio

En Ajustes, abre Servidores MCP y añade un servidor local con el nombre `preclone` y el tipo `stdio`. En **Comando** pon la ruta absoluta del Python del entorno. En Windows termina en `.venv-mcp\Scripts\python.exe` y en Linux, en `.venv-mcp/bin/python`.

En **Argumentos** agrega cada línea por separado. Este ejemplo usa rutas de Windows. Sustitúyelas por las rutas absolutas de tu equipo.

```text
-B
-m
preclone.mcp
--modelo
C:\ruta\preclone\artefactos\oficial\modelo.joblib
--destinos
C:\ruta\preclone\.preclone\clones
```

Para usar otro cliente, sigue los [pasos de registro de tu agente](#otros-agentes).

#### CLI de Codex

En PowerShell:

```powershell
$preclonePython = (Resolve-Path ".venv-mcp/Scripts/python.exe").Path
$precloneModel = (Resolve-Path "artefactos/oficial/modelo.joblib").Path
$precloneClones = Join-Path (Get-Location).Path ".preclone/clones"
codex mcp add preclone -- $preclonePython -B -m preclone.mcp --modelo $precloneModel --destinos $precloneClones
```

En Linux:

```sh
preclone_dir="$(pwd -P)"
codex mcp add preclone -- "$preclone_dir/.venv-mcp/bin/python" -B -m preclone.mcp \
  --modelo "$preclone_dir/artefactos/oficial/modelo.joblib" \
  --destinos "$preclone_dir/.preclone/clones"
```

## Otros agentes

Registra `preclone` como servidor `stdio` en el cliente que usas. Si ejecutaste el instalador de Windows, copia el comando de `Datos-MCP.txt` y usa la ruta de `iniciar_mcp.py` como un solo argumento. Si instalaste el entorno manualmente, usa el Python de `.venv-mcp` y la lista completa de argumentos de la sección anterior. El cliente debe iniciar el servidor en el equipo donde instalaste Preclone. La ventana de autorización aparece en esa sesión de escritorio.

### Claude Code

Cambia las dos rutas del ejemplo por los valores de `Datos-MCP.txt`. El registro con `--scope user` queda disponible para tu cuenta en Claude Code. [Documentación de Claude Code](https://code.claude.com/docs/en/mcp)

```powershell
claude mcp add --scope user --transport stdio preclone -- "C:\ruta\preclone\.preclone\venv\Scripts\python.exe" "C:\ruta\preclone\instalacion\iniciar_mcp.py"
```

### Cursor

Agrega la entrada `preclone` dentro de `mcpServers` en `~/.cursor/mcp.json`. Usa las rutas de `Datos-MCP.txt` y escribe cada barra invertida de Windows como `\\` en JSON. [Documentación de Cursor](https://cursor.com/docs/mcp)

```json
{
  "mcpServers": {
    "preclone": {
      "type": "stdio",
      "command": "C:\\ruta\\preclone\\.preclone\\venv\\Scripts\\python.exe",
      "args": ["C:\\ruta\\preclone\\instalacion\\iniciar_mcp.py"]
    }
  }
}
```

### VS Code

Abre la paleta de comandos y selecciona **MCP: Open User Configuration**. Agrega la misma entrada `preclone` del ejemplo de Cursor dentro de `servers`, la clave que usa el archivo `mcp.json` de VS Code. Usa los valores de tu `Datos-MCP.txt`. [Documentación de VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)

## Probar desde el chat

1. En un chat local, comprueba que tu cliente muestra `preclone` con `revisar_markdown` y `clonar_protegido`. En Codex puedes consultarlo con `/mcp`.
2. Escribe `Usa Preclone para revisar el Markdown de https://github.com/octocat/Spoon-Knife`. La respuesta indica el commit revisado, la clasificación y cuántos archivos se revisaron.
3. Para probar la autorización, escribe `Usa Preclone para clonar https://github.com/octocat/Spoon-Knife`. Al completar la revisión, Preclone abre una ventana con el resultado y los recuentos. Si se señala un archivo, **Ver fragmento** muestra las líneas y la evidencia. Pulsa **Cancelar** para terminar o **Clonar repositorio** para guardar el commit revisado. Si hay alertas, archivos sin clasificar o el commit carece de Markdown, el botón dice **Clonar de todas formas**.

Si falla la vista detallada, Preclone intenta mostrar un diálogo nativo con el resumen y la opción **Cancelar**. Si tampoco logra abrir ese diálogo, devuelve `detenido` con el diagnóstico disponible. La solicitud de autorización se cierra al cumplirse 90 segundos sin respuesta.

La [skill incluida](../.agents/skills/revisar-antes-de-clonar/SKILL.md) indica al agente qué herramienta usar cuando escribes **Clona** y una URL. Codex la detecta como skill de proyecto en la carpeta de Preclone. Si quieres usarla en otros proyectos, puedes copiarla a la carpeta de skills de tu usuario. El registro del servidor se hace por separado. [Cómo carga skills Codex](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

## Interpretar el resultado

Preclone usa Git para leer los archivos `.md` y `.markdown` de un commit de un repositorio público. El modelo BreachLab analiza ese texto. Las estrellas y los comentarios de GitHub quedan fuera del análisis. La revisión admite hasta 256 archivos Markdown en UTF-8, 512 KiB por archivo y 8 MiB en total. Los submódulos quedan fuera del árbol revisado.

| Clasificación | Significado |
| --- | --- |
| Sin indicios detectados | El detector no señaló fragmentos en los Markdown revisados. |
| No identificado | El detector no pudo clasificar con suficiente claridad o el commit carece de Markdown. |
| No seguro | Al menos un fragmento alcanzó o superó el umbral de alerta. En la ventana de clonación puedes revisar el archivo y las líneas señaladas. |

El detector puede alertar sobre documentación legítima. Revisa las líneas señaladas antes de decidir si quieres clonar. El resultado cubre los Markdown que analizó.

Si la revisión queda incompleta, por ejemplo por un archivo ilegible o por superar un límite, el servidor devuelve `detenido`. Si cancelas en la ventana, devuelve `rechazado`. Tras la autorización, devuelve `clonado` si guardó el repositorio y verificó que su commit coincide con el revisado.

## Si el servidor no aparece o la revisión tarda

- Comprueba que guardaste `preclone` en los ajustes generales de Codex y que el comando y sus argumentos apuntan a archivos que siguen en su carpeta original. Abre un chat local nuevo y vuelve a consultar `/mcp`.
- Si el instalador termina con un error, comprueba que abriste el ejecutable desde la carpeta completa del repositorio y que Git e internet están disponibles. Revisa el mensaje del instalador antes de usar `Datos-MCP.txt`.
- El instalador no tiene firma digital. Windows puede mostrar un aviso al abrirlo.
- Si Codex agota el tiempo de espera durante la revisión o mientras decides en la ventana, añade `tool_timeout_sec = 420` a la tabla existente `[mcp_servers.preclone]` de `config.toml`. [Configuración MCP de Codex](https://learn.chatgpt.com/docs/extend/mcp)
