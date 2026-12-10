# API de Preclone

El servidor revisa el Markdown de un commit público de GitHub con el modelo oficial. La publicación con PostgreSQL permite aprobar y descargar clones del commit revisado.

| Ruta | Uso |
| --- | --- |
| `POST /v1/revisiones` | API REST con petición y respuesta JSON. |
| `POST /v1/clonaciones` | Crea una solicitud de clonación y devuelve el enlace para aprobarla. |
| `GET /v1/clonaciones/{solicitud}` | Consulta el resultado y obtiene el enlace de descarga si se aprobó. |
| `/mcp` | MCP por Streamable HTTP. El servidor publicado con PostgreSQL ofrece `revisar_markdown`, `clonar_protegido` y `obtener_clon`. |
| `GET /admin` | Panel para crear y revocar tokens de revisión cuando se configura PostgreSQL. |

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

El [servidor MCP local por `stdio`](mcp.md) conserva la clonación con confirmación en la ventana de escritorio.

### Clonar desde el MCP publicado

1. Pide a Codex que ejecute `clonar_protegido` con el repositorio. La herramienta revisa el Markdown y entrega la URL de aprobación.
2. Abre esa URL en tu navegador, revisa el resultado y autoriza o cancela usando la clave de aprobación que acompaña a tu token. Los tokens anteriores a esta función admiten la clave de administrador como aprobación.
3. Cuando hayas aprobado, dile a Codex que continúe. `obtener_clon` devuelve el ZIP con los objetos Git del commit aprobado. Codex lo extrae en una carpeta nueva, materializa los archivos con Git y comprueba que `HEAD` coincide con lo aprobado.

Las solicitudes caducan en 20 minutos o si la app se reinicia. Los paquetes admiten hasta 48 MiB y contienen una copia Git superficial del commit aprobado. La revocación del token invalida sus descargas.

## DigitalOcean App Platform

Crea un **Web Service** desde el repositorio `idian1/preclone`, rama `api-rest`. Usa el `Dockerfile` de la raíz y el puerto HTTP `8080`. Para las pruebas de este proyecto se eligió una instancia de 1 GiB. [Crear una aplicación en App Platform](https://docs.digitalocean.com/products/app-platform/how-to/create-apps/)

| Variable de ejecución | Valor |
| --- | --- |
| `PRECLONE_API_DOMINIO` | Dominio exacto asignado por DigitalOcean, sin `https://` ni barra final. Para el primer despliegue usa `preclone-inicial.invalid` si el dominio aún no aparece. |
| `PRECLONE_DATABASE_URL` | URL de conexión `postgresql://…`. Activa **Encrypt**. |
| `PRECLONE_API_ADMIN_TOKEN` | Clave del panel. Genérala con `python -c "import secrets; print(secrets.token_urlsafe(32))"` y activa **Encrypt**. |

El contenedor inicia `preclone.api --publicar`. Usa la comprobación TCP en el puerto del servicio. Configura `PRECLONE_DATABASE_URL` y `PRECLONE_API_ADMIN_TOKEN` juntas para habilitar el panel. Para publicar con un token fijo, configura el dominio y `PRECLONE_API_TOKEN`. [Variables de entorno en App Platform](https://docs.digitalocean.com/products/app-platform/how-to/use-environment-variables/)

DigitalOcean asigna el dominio inicial después de un despliegue exitoso. Si usaste `preclone-inicial.invalid`, abre **Overview** cuando termine el primer despliegue y sustituye ese valor en **Settings → Environment variables** por el dominio asignado. Con el valor provisional, la verificación TCP puede completar el despliegue y Preclone sigue requiriendo el dominio configurado para aceptar solicitudes HTTP. [Dominios en App Platform](https://docs.digitalocean.com/products/app-platform/how-to/manage-domains/)

### Administrar los accesos de la demo

Abre `https://TU-DOMINIO/admin` e introduce la clave de administración. Crea un acceso con un nombre como `Profesor`. La validez inicial es de 60 minutos. El token se configura en el cliente y la clave de aprobación se introduce en el navegador para autorizar clones. Copia ambos al crearlos. **Revocar** invalida el acceso desde la siguiente solicitud. El registro de PostgreSQL conserva las huellas y las fechas de vencimiento y revocación.

En Postman, elige **Bearer Token**, pega el token de revisión y envía la solicitud a `https://TU-DOMINIO/v1/revisiones`.

Para conectar Codex, guarda el token en la variable de entorno `PRECLONE_API_TOKEN` del equipo cliente y referencia su nombre en la configuración. Sustituye `TU-DOMINIO` por el dominio asignado. [Configuración de MCP en Codex](https://learn.chatgpt.com/docs/extend/mcp)

```toml
[mcp_servers.preclone-http]
url = "https://TU-DOMINIO/mcp"
bearer_token_env_var = "PRECLONE_API_TOKEN"
```
