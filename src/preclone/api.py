"""Expone la revisión de Preclone por REST y MCP sobre HTTP local."""

import argparse
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import gettempdir

from fastapi import FastAPI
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


def crear_app(detector: Detector) -> FastAPI:
    temporales = Path(gettempdir())
    servidor_mcp = crear_servidor(detector, temporales, solo_revision=True)
    aplicacion_mcp = servidor_mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with servidor_mcp.session_manager.run():
            yield

    app = FastAPI(title="Preclone", version="1.0.0", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.post("/v1/revisiones")
    def revisar(solicitud: SolicitudRevision) -> dict[str, str | int]:
        """Revisa el Markdown de un repositorio público de GitHub."""
        return proteger(detector, temporales, solicitud.repositorio, solicitud.ref, clonar=False)

    app.mount("/", aplicacion_mcp)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--puerto", type=int, default=8000, help="Puerto HTTP local.")
    args = parser.parse_args()
    if not 1 <= args.puerto <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535.")

    detector = Detector.cargar(preparar_modelo(Path("artefactos/oficial")))
    uvicorn.run(crear_app(detector), host="127.0.0.1", port=args.puerto)


if __name__ == "__main__":
    main()
