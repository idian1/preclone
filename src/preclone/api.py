"""Expone la revisión de Preclone por REST y MCP sobre HTTP."""

import argparse
from contextlib import asynccontextmanager
import os
from pathlib import Path
import re
from secrets import compare_digest
from tempfile import gettempdir

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from .detector import Detector
from .mcp import crear_servidor, proteger
from .modelo_oficial import preparar_modelo


class SolicitudRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repositorio: str = Field(min_length=1, max_length=250, examples=["octocat/Spoon-Knife"])
    ref: str | None = Field(default=None, min_length=1, max_length=250)


def crear_app(detector: Detector, *, dominio: str | None = None, token: str | None = None) -> FastAPI:
    if dominio and not token:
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
    servidor_mcp = crear_servidor(detector, temporales, solo_revision=True, seguridad_http=seguridad)
    aplicacion_mcp = servidor_mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with servidor_mcp.session_manager.run():
            yield

    app = FastAPI(title="Preclone", version="1.0.0", lifespan=lifespan)
    if token:
        esperado = token.encode("utf-8")

        @app.middleware("http")
        async def verificar_token(peticion: Request, continuar):
            esquema, _, credencial = peticion.headers.get("authorization", "").partition(" ")
            if esquema.lower() == "bearer" and compare_digest(credencial.encode("utf-8"), esperado):
                return await continuar(peticion)
            return JSONResponse(
                {"detail": "Se requiere un token válido."}, status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.post("/v1/revisiones")
    def revisar(solicitud: SolicitudRevision) -> dict[str, str | int]:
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
    token = os.getenv("PRECLONE_API_TOKEN")
    if args.publicar:
        dominio = os.getenv("PRECLONE_API_DOMINIO", "").lower()
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", dominio):
            parser.error("PRECLONE_API_DOMINIO debe contener el dominio público, sin esquema ni ruta.")
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{32,}", token):
            parser.error("PRECLONE_API_TOKEN debe contener un token URL-safe de al menos 32 caracteres.")

    detector = Detector.cargar(preparar_modelo(Path("artefactos/oficial")))
    uvicorn.run(
        crear_app(detector, dominio=dominio, token=token),
        host="0.0.0.0" if args.publicar else "127.0.0.1", port=args.puerto,
        workers=1, limit_concurrency=4 if args.publicar else None,
    )


if __name__ == "__main__":
    main()
