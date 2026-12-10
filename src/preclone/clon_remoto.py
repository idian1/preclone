"""Revisión, aprobación humana y entrega de un checkout Git verificable."""

from contextvars import ContextVar
from dataclasses import dataclass
from html import escape
from pathlib import Path
import re
from secrets import compare_digest, token_urlsafe
from shutil import rmtree
from tempfile import mkdtemp
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs
from zipfile import ZIP_STORED, ZipFile

from anyio import move_on_after
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from mcp.server.fastmcp import Context
from mcp.shared.exceptions import McpError
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .detector import Detector
from .mcp import InformeRevision, proteger, texto_visible
from .repositorio import ProblemaRepositorio, git, obtener_commit, verificar_commit
from .tokens import RegistroTokens


propietario_mcp: ContextVar[bytes | None] = ContextVar("propietario_mcp", default=None)
_CAPACIDAD = re.compile(r"[A-Za-z0-9_-]{32}")
_PAQUETE_MAXIMO = 48 * 1024 * 1024
_CABECERAS_WEB = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                               "form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
}


class SolicitudRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repositorio: str = Field(min_length=1, max_length=250, examples=["octocat/Spoon-Knife"])
    ref: str | None = Field(default=None, min_length=1, max_length=250)


@dataclass
class SolicitudClon:
    identificador: str
    propietario: bytes
    informe: dict
    vence: float
    estado: str = "pendiente"
    descarga: str | None = None
    fallos: int = 0


def preparar_paquete(solicitud: SolicitudClon, temporales: Path) -> tuple[Path, Path]:
    """Empaqueta objetos Git del commit aprobado, sin incluir configuración externa."""
    temporal = Path(mkdtemp(prefix="preclone-clon-", dir=temporales))
    try:
        repositorio = temporal / "git"
        repositorio.mkdir()
        commit = solicitud.informe["commit"]
        nombre = solicitud.informe["repositorio"]
        if obtener_commit(repositorio, nombre, commit) != commit:
            raise ProblemaRepositorio("Git devolvió un commit distinto del aprobado.")
        git(repositorio, "update-ref", "refs/heads/preclone", commit)
        git(repositorio, "repack", "-a", "-d", tiempo=60)
        if verificar_commit(repositorio, "refs/heads/preclone") != commit:
            raise ProblemaRepositorio("No se pudo verificar el commit antes de empaquetar.")

        interno = repositorio / ".git"
        archivos = [interno / "config"]
        if (interno / "shallow").is_file():
            archivos.append(interno / "shallow")
        packs = sorted((interno / "objects" / "pack").glob("*.pack"))
        if len(packs) != 1 or not packs[0].with_suffix(".idx").is_file():
            raise ProblemaRepositorio("Git no generó un paquete de objetos completo.")
        archivos.extend((packs[0], packs[0].with_suffix(".idx")))
        if sum(p.stat().st_size for p in archivos) > _PAQUETE_MAXIMO:
            raise ProblemaRepositorio("El clon supera el límite de descarga de 48 MiB.")
        salida = temporal / "preclone.zip"
        with ZipFile(salida, "w", compression=ZIP_STORED) as paquete:
            paquete.writestr(".git/HEAD", commit + "\n")
            paquete.writestr(".git/refs/heads/preclone", commit + "\n")
            for archivo in archivos:
                paquete.write(archivo, archivo.relative_to(repositorio).as_posix())
        return salida, temporal
    except BaseException:
        rmtree(temporal, ignore_errors=True)
        raise


class Clonaciones:
    def __init__(self, detector: Detector, temporales: Path, base_url: str, registro: RegistroTokens):
        self.detector = detector
        self.temporales = temporales
        self.base_url = base_url
        self.registro = registro
        self.solicitudes: dict[str, SolicitudClon] = {}
        self.cerrojo = Lock()
        self.preparando = Lock()

    def solicitar_clon(self, repositorio: str, ref: str | None = None) -> InformeRevision:
        """Revisa un commit y devuelve la página donde la persona autoriza o cancela el clon."""
        propietario = propietario_mcp.get()
        if propietario is None:
            return {"estado": "detenido", "motivo": "Se requiere un token de revisión para clonar."}
        informe = proteger(self.detector, self.temporales, repositorio, ref, clonar=False, informe_web=True)
        if informe["estado"] != "revisado":
            return informe
        ahora = monotonic()
        with self.cerrojo:
            self.solicitudes = {i: s for i, s in self.solicitudes.items() if s.vence > ahora}
            if len(self.solicitudes) >= 64 or sum(s.propietario == propietario for s in self.solicitudes.values()) >= 8:
                return {"estado": "detenido", "motivo": "Hay demasiadas solicitudes abiertas. Intenta más tarde."}
            identificador = token_urlsafe(24)
            solicitud = SolicitudClon(identificador, propietario, informe, ahora + 20 * 60)
            self.solicitudes[identificador] = solicitud
        return self._estado(solicitud)

    async def clonar_protegido(self, repositorio: str, ctx: Context, ref: str | None = None) -> InformeRevision:
        """Revisa el repositorio y pide una decisión en el cliente antes de entregar el clon del commit."""
        parametros = ctx.session.client_params
        capacidad = parametros.capabilities.elicitation if parametros else None
        if capacidad is None or (capacidad.form is None and capacidad.url is not None):
            return {"estado": "detenido", "motivo": "Este cliente MCP no admite la confirmación de clonación."}

        revision = await run_in_threadpool(self.solicitar_clon, repositorio, ref)
        if revision["estado"] != "pendiente":
            return revision
        solicitud = self.por_identificador(str(revision["solicitud"]))
        informe = solicitud.informe
        mensaje = (
            f"¿Autorizas clonar {informe['repositorio']}?\n"
            f"Commit revisado: {informe['commit']}\n"
            f"{informe['clasificacion']} · {informe['markdown_revisados']} Markdown revisados · "
            f"{informe['alertas']} alertas · {informe['sin_identificar']} sin identificar."
        )
        hallazgos = informe["hallazgos"]
        if hallazgos:
            ubicaciones = []
            for hallazgo in hallazgos[:8]:
                ruta = texto_visible(hallazgo["ruta"], 150)
                inicio, fin = hallazgo["linea_inicio"], hallazgo["linea_fin"]
                lugar = hallazgo["motivo"]
                if inicio is not None:
                    lugar = f"línea {inicio}" if inicio == fin else f"líneas {inicio}–{fin}"
                ubicaciones.append(f"• {hallazgo['estado']} · {ruta} · {lugar}")
            mensaje += "\n\n" + "\n".join(ubicaciones)
            if len(hallazgos) > len(ubicaciones):
                mensaje += f"\nOtros {len(hallazgos) - len(ubicaciones)} hallazgos en el informe de Codex."
        esquema = {
            "type": "object",
            "properties": {"decision": {"type": "string", "title": "Clonación protegida",
                                         "enum": ["Aprobar", "Cancelar"]}},
            "required": ["decision"],
        }
        respuesta = None
        try:
            with move_on_after(90):
                respuesta = await ctx.session.elicit_form(mensaje, esquema, related_request_id=ctx.request_context.request_id)
        except McpError:
            pass

        aprobada = (respuesta is not None and respuesta.action == "accept"
                    and (respuesta.content or {}).get("decision") == "Aprobar")
        if not aprobada:
            self.decidir(solicitud, True, "cancelar")
            return self._estado(solicitud)
        if not await self.registro.vigente_por_huella(solicitud.propietario):
            self.decidir(solicitud, True, "cancelar")
            return {"estado": "detenido", "motivo": "El token venció o fue revocado."}
        self.decidir(solicitud, True, "aprobar")
        return self._estado(solicitud)

    def _estado(self, solicitud: SolicitudClon) -> InformeRevision:
        informe = {k: v for k, v in solicitud.informe.items() if k not in {"evidencias", "destino"}}
        informe.update(estado=solicitud.estado, solicitud=solicitud.identificador)
        if solicitud.estado == "pendiente":
            informe["url_aprobacion"] = f"{self.base_url}/aprobar/{solicitud.identificador}"
            informe["paso_siguiente"] = "Abre el enlace y espera la decisión de la persona. Luego, llama a obtener_clon."
        elif solicitud.estado == "aprobado":
            informe["url_descarga"] = f"{self.base_url}/descargas/{solicitud.descarga}"
            informe["paso_siguiente"] = (
                "Descarga el ZIP, extráelo en una carpeta nueva y vacía conservando .git. "
                "Ejecuta git -C <carpeta> reset --hard HEAD para materializar el árbol Git y "
                "comprueba con git -C <carpeta> rev-parse HEAD que coincide con el commit aprobado. "
                "Para el checkout, desactiva la configuración global y del sistema de Git "
                "(GIT_CONFIG_GLOBAL y core.hooksPath al dispositivo nulo del sistema, GIT_CONFIG_NOSYSTEM=1), "
                "y fija submodule.recurse=false. No ejecutes archivos del repositorio durante la clonación."
            )
        return informe

    def obtener_clon(self, solicitud: str) -> InformeRevision:
        """Consulta la decisión y devuelve la descarga si la persona autorizó el commit revisado."""
        with self.cerrojo:
            registro = self.solicitudes.get(solicitud)
            if not registro or registro.vence <= monotonic() or registro.propietario != propietario_mcp.get():
                return {"estado": "detenido", "motivo": "La solicitud no existe o ha vencido."}
            return self._estado(registro)

    def por_identificador(self, identificador: str) -> SolicitudClon:
        with self.cerrojo:
            solicitud = self.solicitudes.get(identificador)
            if not solicitud or solicitud.vence <= monotonic():
                raise HTTPException(404, "La solicitud no existe o ha vencido.")
            return solicitud

    def decidir(self, solicitud: SolicitudClon, correcta: bool, decision: str) -> None:
        with self.cerrojo:
            if solicitud.vence <= monotonic() or solicitud.estado != "pendiente":
                raise HTTPException(409, "La solicitud ya no está pendiente.")
            if not correcta:
                solicitud.fallos += 1
                if solicitud.fallos >= 8:
                    solicitud.estado = "rechazado"
                raise HTTPException(403, "Clave de aprobación inválida o acceso vencido.")
            if decision == "aprobar":
                solicitud.descarga = token_urlsafe(24)
                solicitud.estado = "aprobado"
            else:
                solicitud.estado = "rechazado"

    def para_descarga(self, ticket: str) -> SolicitudClon:
        with self.cerrojo:
            for solicitud in self.solicitudes.values():
                if solicitud.descarga == ticket and solicitud.estado == "aprobado" and solicitud.vence > monotonic():
                    return solicitud
            raise HTTPException(404, "La descarga no existe o ha vencido.")


def pagina_aprobacion(solicitud: SolicitudClon, mensaje: str = "", codigo: int = 200) -> HTMLResponse:
    informe = solicitud.informe
    estado = escape(solicitud.estado)
    evidencias = "".join(
        f"<details><summary>{escape(e['ruta'])} · líneas {e['linea_inicio']}–{e['linea_fin']}</summary>"
        f"<pre>{escape(e['texto'])}</pre></details>" for e in informe.get("evidencias", [])
    )
    lista_hallazgos = "".join(
        f"<li><a href=\"{escape(h['url'], quote=True)}\">{escape(h['ruta'])}</a> · "
        f"{escape(h['estado'])} · {escape(h['motivo'])}</li>" for h in informe["hallazgos"]
    )
    form = ""
    if estado == "pendiente":
        form = """<form method="post">
          <label>Clave de aprobación <input name="clave" type="password" required maxlength="160"></label>
          <button name="decision" value="aprobar">Aprobar clonación</button>
          <button class="secundario" name="decision" value="cancelar">Cancelar</button>
        </form>"""
    html = f"""<!doctype html><html lang="es"><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1"><title>Aprobar clonación · Preclone</title>
      <style>
        body {{font: 1rem system-ui; background: #f4f6fa; color: #17233b}}
        main {{max-width: 44rem; margin: 3rem auto; background: white; padding: 1.8rem; border-radius: .8rem}}
        code, pre {{overflow-wrap: anywhere; white-space: pre-wrap}}
        form {{margin-top: 1.5rem}} input {{font: inherit; display: block; padding: .45rem; margin: .4rem 0 .8rem}}
        button {{font: inherit; background: #214788; color: white; padding: .5rem .8rem; border: 1px solid #214788; border-radius: .4rem}}
        .secundario {{background: white; color: #214788}}
      </style><main><h1>Aprobar clonación</h1>
      <p>Repositorio <strong>{escape(informe['repositorio'])}</strong></p>
      <p>Commit revisado <code>{escape(informe['commit'])}</code></p>
      <p><strong>{escape(informe['clasificacion'])}</strong></p>
      <p>{informe['markdown_revisados']} Markdown revisados · {informe['alertas']} alertas ·
         {informe['sin_identificar']} sin identificar</p>
      <ul>{lista_hallazgos}</ul>{evidencias}
      <p>Estado <strong>{estado}</strong></p><p role="status">{escape(mensaje)}</p>{form}</main></html>"""
    return HTMLResponse(html, status_code=codigo, headers=_CABECERAS_WEB)


def crear_rutas_clonacion(clones: Clonaciones, registro: RegistroTokens, token_admin: str) -> APIRouter:
    rutas = APIRouter()

    @rutas.post("/v1/clonaciones")
    def solicitar(solicitud: SolicitudRevision):
        return clones.solicitar_clon(solicitud.repositorio, solicitud.ref)

    @rutas.get("/v1/clonaciones/{identificador}")
    def consulta_clon(identificador: str):
        return clones.obtener_clon(identificador)

    @rutas.get("/aprobar/{identificador}", include_in_schema=False)
    async def mostrar_aprobacion(identificador: str):
        solicitud = clones.por_identificador(identificador)
        if not await registro.vigente_por_huella(solicitud.propietario):
            raise HTTPException(404, "La solicitud ya no está disponible.")
        return pagina_aprobacion(solicitud)

    @rutas.post("/aprobar/{identificador}", include_in_schema=False)
    async def aprobar(identificador: str, peticion: Request):
        solicitud = clones.por_identificador(identificador)
        if peticion.headers.get("content-type", "").split(";", 1)[0] != "application/x-www-form-urlencoded":
            raise HTTPException(415, "Usa el formulario de aprobación.")
        cuerpo = bytearray()
        async for fragmento in peticion.stream():
            if len(cuerpo) + len(fragmento) > 1024:
                raise HTTPException(413, "Solicitud demasiado grande.")
            cuerpo.extend(fragmento)
        try:
            datos = parse_qs(cuerpo.decode("ascii"), strict_parsing=True, max_num_fields=2)
            clave, = datos["clave"]
            decision, = datos["decision"]
            if not (32 <= len(clave) <= 160) or decision not in {"aprobar", "cancelar"}:
                raise ValueError
        except (KeyError, ValueError) as exc:
            raise HTTPException(422, "Completa el formulario de aprobación.") from exc
        admin = compare_digest(clave.encode("utf-8"), token_admin.encode("utf-8"))
        correcta = await registro.vigente_por_huella(solicitud.propietario, None if admin else clave)
        try:
            clones.decidir(solicitud, correcta, decision)
        except HTTPException as exc:
            return pagina_aprobacion(solicitud, exc.detail, exc.status_code)
        return pagina_aprobacion(solicitud, "Vuelve a Codex para continuar.")

    @rutas.get("/descargas/{ticket}", include_in_schema=False)
    async def descargar(ticket: str):
        solicitud = clones.para_descarga(ticket)
        if not await registro.vigente_por_huella(solicitud.propietario):
            raise HTTPException(404, "La descarga ya no está disponible.")
        if not clones.preparando.acquire(blocking=False):
            raise HTTPException(503, "Se está preparando otro clon. Intenta de nuevo.")
        try:
            salida, temporal = await run_in_threadpool(preparar_paquete, solicitud, clones.temporales)
        except (ProblemaRepositorio, OSError) as exc:
            raise HTTPException(502, str(exc) if isinstance(exc, ProblemaRepositorio)
                                else "No se pudo preparar el paquete Git.") from exc
        finally:
            clones.preparando.release()
        try:
            if solicitud.vence <= monotonic() or not await registro.vigente_por_huella(solicitud.propietario):
                raise HTTPException(404, "La descarga ya no está disponible.")
        except BaseException:
            rmtree(temporal, ignore_errors=True)
            raise
        nombre = solicitud.informe["repositorio"].split("/")[1]
        return FileResponse(salida, filename=f"{nombre}-{solicitud.informe['commit'][:12]}.zip",
                            media_type="application/zip", headers={"Cache-Control": "no-store"},
                            background=BackgroundTask(rmtree, temporal, ignore_errors=True))

    return rutas


def ruta_de_accion(ruta: str) -> bool:
    _, accion, capacidad = ruta.split("/", 2) if ruta.count("/") == 2 else ("", "", "")
    return accion in {"aprobar", "descargas"} and _CAPACIDAD.fullmatch(capacidad) is not None
