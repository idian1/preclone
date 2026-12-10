"""Expone la revisión de Preclone por REST y MCP sobre HTTP."""

import argparse
from contextlib import asynccontextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
from secrets import compare_digest
from tempfile import gettempdir

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
import psycopg
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from .administracion import crear_rutas_administracion
from .clon_remoto import Clonaciones, SolicitudRevision, crear_rutas_clonacion, propietario_mcp, ruta_de_accion
from .detector import Detector
from .mcp import InformeRevision, crear_servidor, proteger
from .modelo_oficial import preparar_modelo
from .oauth import INVITACION, OAuthPreclone, RUTAS_OAUTH
from .tokens import RegistroTokens


def crear_app(
    detector: Detector, *, dominio: str | None = None, token: str | None = None,
    registro: RegistroTokens | None = None, token_admin: str | None = None,
) -> FastAPI:
    if bool(registro) != bool(token_admin) or (registro and token):
        raise ValueError("Configura el registro con una clave de administración separada.")
    if dominio and not (token or registro):
        raise ValueError("El servicio remoto requiere un token.")

    temporales = Path(gettempdir())
    hosts = ["127.0.0.1", "localhost"]
    origenes = ["http://127.0.0.1:*", "http://localhost:*"]
    if dominio:
        hosts.append(dominio)
        origenes.append(f"https://{dominio}")
    seguridad = TransportSecuritySettings(
        allowed_hosts=hosts + [f"{host}:*" for host in hosts], allowed_origins=origenes,
    )
    clones = Clonaciones(detector, temporales, f"https://{dominio}" if dominio else "", registro) if registro else None
    herramientas = (clones.clonar_protegido,) if clones else ()
    servidor_mcp = crear_servidor(detector, temporales, solo_revision=True, seguridad_http=seguridad,
                                 herramientas_remotas=herramientas)
    aplicacion_mcp = servidor_mcp.streamable_http_app()
    sesiones_mcp: dict[str, bytes] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if registro:
            try:
                await registro.preparar()
            except psycopg.Error:
                raise RuntimeError("No se pudo preparar el registro de tokens en PostgreSQL.") from None
        async with servidor_mcp.session_manager.run():
            yield

    app = FastAPI(title="Preclone", version="1.0.0", lifespan=lifespan)
    oauth = OAuthPreclone(dominio, token_admin, registro) if dominio and registro and token_admin else None
    if registro and token_admin:
        app.include_router(crear_rutas_administracion(registro, token_admin))
        app.include_router(crear_rutas_clonacion(clones, registro, token_admin))
    if oauth:
        app.include_router(oauth.rutas())

    @app.exception_handler(psycopg.Error)
    async def registro_no_disponible(_peticion: Request, _error: psycopg.Error) -> JSONResponse:
        return JSONResponse({"detail": "El registro de tokens no está disponible."}, status_code=503)

    if token or registro:
        esperado = token.encode("utf-8") if token else None

        @app.middleware("http")
        async def verificar_token(peticion: Request, continuar):
            ruta = peticion.url.path
            if registro and (ruta == "/admin" or ruta.startswith("/admin/")):
                respuesta = await continuar(peticion)
                respuesta.headers["Cache-Control"] = "no-store"
                return respuesta
            if clones and ruta_de_accion(ruta):
                return await continuar(peticion)
            if oauth and ruta in RUTAS_OAUTH:
                return await continuar(peticion)

            es_mcp = clones is not None and ruta == "/mcp"
            esquema, _, credencial = peticion.headers.get("authorization", "").partition(" ")
            if esquema.lower() == "bearer":
                if esperado and compare_digest(credencial.encode("utf-8"), esperado):
                    return await continuar(peticion)
                huella = None
                if registro and INVITACION.fullmatch(credencial):
                    huella = sha256(credencial.encode("ascii")).digest()
                elif es_mcp and oauth:
                    huella = oauth.huella_acceso(credencial)
                if registro and huella:
                    try:
                        vigente = await registro.vigente_por_huella(huella)
                    except psycopg.Error as error:
                        return await registro_no_disponible(peticion, error)
                    if vigente:
                        sesion = peticion.headers.get("mcp-session-id") if es_mcp else None
                        if sesion is not None and sesiones_mcp.get(sesion) != huella:
                            return JSONResponse({"detail": "La sesión MCP no está disponible."}, status_code=404)
                        anterior = propietario_mcp.set(huella)
                        try:
                            respuesta = await continuar(peticion)
                        finally:
                            propietario_mcp.reset(anterior)
                        if es_mcp and respuesta.status_code < 300:
                            nueva = respuesta.headers.get("mcp-session-id")
                            if sesion is None and nueva:
                                sesiones_mcp[nueva] = huella
                            if sesion and peticion.method == "DELETE":
                                sesiones_mcp.pop(sesion, None)
                        return respuesta
            return JSONResponse(
                {"detail": "Se requiere un token válido."}, status_code=401,
                headers={"WWW-Authenticate": oauth.desafio if oauth and es_mcp else "Bearer"},
            )

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.post("/v1/revisiones")
    def revisar(solicitud: SolicitudRevision) -> InformeRevision:
        """Revisa el Markdown de un repositorio público de GitHub."""
        return proteger(detector, temporales, solicitud.repositorio, solicitud.ref, clonar=False)

    app.mount("/", aplicacion_mcp)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--puerto", type=int, default=os.getenv("PORT", "8000"), help="Puerto HTTP.")
    parser.add_argument("--publicar", action="store_true", help="Escucha en la red con dominio y token configurados.")
    args = parser.parse_args()
    if not 1 <= args.puerto <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535.")

    dominio = None
    base_datos = os.getenv("PRECLONE_DATABASE_URL")
    token_admin = os.getenv("PRECLONE_API_ADMIN_TOKEN")
    if base_datos and not base_datos.startswith(("postgresql://", "postgres://")):
        parser.error("PRECLONE_DATABASE_URL debe contener la URL de conexión a PostgreSQL.")
    if token_admin and not re.fullmatch(r"[A-Za-z0-9_-]{32,}", token_admin):
        parser.error("PRECLONE_API_ADMIN_TOKEN debe contener un token URL-safe de al menos 32 caracteres.")
    if bool(base_datos) != bool(token_admin):
        parser.error("Configura PRECLONE_DATABASE_URL y PRECLONE_API_ADMIN_TOKEN juntos.")

    token = os.getenv("PRECLONE_API_TOKEN") if not base_datos else None
    if args.publicar:
        dominio = os.getenv("PRECLONE_API_DOMINIO", "").lower()
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", dominio):
            parser.error("PRECLONE_API_DOMINIO debe contener el dominio público, sin esquema ni ruta.")
        if not base_datos and (not token or not re.fullmatch(r"[A-Za-z0-9_-]{32,}", token)):
            parser.error("PRECLONE_API_TOKEN debe contener un token URL-safe de al menos 32 caracteres.")

    detector = Detector.cargar(preparar_modelo(Path("artefactos/oficial")))
    uvicorn.run(
        crear_app(detector, dominio=dominio, token=token, token_admin=token_admin,
                  registro=RegistroTokens(base_datos) if base_datos else None),
        host="0.0.0.0" if args.publicar else "127.0.0.1", port=args.puerto,
        workers=1, limit_concurrency=16 if args.publicar else None,
    )


if __name__ == "__main__":
    main()
