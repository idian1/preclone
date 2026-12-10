"""Administra los tokens de revisión mediante una credencial separada."""

from datetime import datetime
from pathlib import Path as Ruta
from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response, Security
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .tokens import RegistroTokens

PANEL = Ruta(__file__).with_name("panel")


class SolicitudToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    minutos: int = Field(default=60, ge=1, le=1440)


class TokenRegistrado(BaseModel):
    id: int
    nombre: str
    creado_en: datetime
    vence_en: datetime
    revocado_en: datetime | None


class TokenCreado(TokenRegistrado):
    token: str
    clave_aprobacion: str


def crear_rutas_administracion(registro: RegistroTokens, token_admin: str) -> APIRouter:
    esperado = token_admin.encode("utf-8")
    bearer = HTTPBearer(auto_error=False)

    def comprobar_admin(credencial: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]) -> None:
        if credencial is None or not compare_digest(credencial.credentials.encode("utf-8"), esperado):
            raise HTTPException(401, "Se requiere la clave de administración.", headers={"WWW-Authenticate": "Bearer"})

    rutas = APIRouter(prefix="/admin")

    @rutas.get("", include_in_schema=False)
    async def panel():
        return FileResponse(PANEL / "tokens.html", headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
                                       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        })

    @rutas.get("/panel.js", include_in_schema=False)
    async def script_panel():
        return FileResponse(PANEL / "tokens.js", media_type="text/javascript")

    @rutas.get("/tokens", response_model=list[TokenRegistrado], dependencies=[Depends(comprobar_admin)])
    async def listar_tokens():
        return await registro.listar()

    @rutas.post("/tokens", response_model=TokenCreado, status_code=201, dependencies=[Depends(comprobar_admin)])
    async def crear_token(solicitud: SolicitudToken):
        return await registro.crear(solicitud.nombre, solicitud.minutos)

    @rutas.delete("/tokens/{identificador}", status_code=204, dependencies=[Depends(comprobar_admin)])
    async def revocar_token(identificador: Annotated[int, Path(ge=1, le=2**63 - 1)]):
        if not await registro.revocar(identificador):
            raise HTTPException(404, "Ese token no existe.")
        return Response(status_code=204)

    return rutas
