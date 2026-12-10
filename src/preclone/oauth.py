"""Autorización MCP con PKCE e invitaciones del panel de Preclone."""

from base64 import urlsafe_b64decode, urlsafe_b64encode
from hashlib import sha256
from hmac import compare_digest, digest
from html import escape
import json
import re
from secrets import token_urlsafe
from time import time
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.provider import (
    AuthorizationCode, AuthorizationParams, AuthorizeError, TokenError, construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl

from .tokens import RegistroTokens


CLIENTE_CODEX = "preclone-codex"
ALCANCE = "preclone:revision"
RETORNO_CODEX = "https://chatgpt.com/connector_platform_oauth_redirect"
METADATOS_RECURSO = "/.well-known/oauth-protected-resource/mcp"
RUTAS_OAUTH = frozenset({METADATOS_RECURSO, "/.well-known/oauth-protected-resource",
                       "/.well-known/oauth-authorization-server", "/authorize", "/oauth/conectar", "/token"})
INVITACION = re.compile(r"[A-Za-z0-9_-]{43}")


class ClienteCodex(OAuthClientInformationFull):
    def validate_redirect_uri(self, redirect_uri: AnyUrl | None) -> AnyUrl:
        if redirect_uri:
            url = urlsplit(str(redirect_uri))
            if (url.scheme == "http" and url.hostname == "127.0.0.1" and url.port
                    and url.path == "/callback" and not (url.username or url.password or url.query or url.fragment)):
                return redirect_uri
        return super().validate_redirect_uri(redirect_uri)


class OAuthPreclone:
    def __init__(self, dominio: str, token_admin: str, registro: RegistroTokens):
        self.emisor = f"https://{dominio}"
        self.recurso = self.emisor + "/mcp"
        self.registro = registro
        self._clave = digest(token_admin.encode(), b"Preclone OAuth v1", "sha256")
        self._cliente = ClienteCodex(
            client_id=CLIENTE_CODEX, redirect_uris=[AnyUrl(RETORNO_CODEX)],
            token_endpoint_auth_method="none", grant_types=["authorization_code"],
            response_types=["code"], scope=ALCANCE,
        )

    @property
    def desafio(self) -> str:
        return f'Bearer resource_metadata="{self.emisor}{METADATOS_RECURSO}", scope="{ALCANCE}"'

    def firmar(self, clase: str, datos: dict) -> str:
        carga = urlsafe_b64encode(json.dumps(datos, separators=(",", ":")).encode()).decode().rstrip("=")
        mensaje = f"{clase}.{carga}"
        firma = digest(self._clave, mensaje.encode(), "sha256").hex()
        return f"{mensaje}.{firma}"

    def abrir(self, clase: str, credencial: str) -> dict | None:
        partes = credencial.split(".") if len(credencial) <= 4096 else []
        if len(partes) != 3 or partes[0] != clase or not re.fullmatch(r"[a-f0-9]{64}", partes[2]):
            return None
        carga = partes[1]
        esperado = digest(self._clave, f"{clase}.{carga}".encode(), "sha256").hex()
        if not compare_digest(partes[2], esperado):
            return None
        datos = json.loads(urlsafe_b64decode(carga + "=" * (-len(carga) % 4)))
        if datos["vence"] <= time() or datos["recurso"] != self.recurso:
            return None
        return datos

    def huella_acceso(self, credencial: str) -> bytes | None:
        datos = self.abrir("pco1", credencial)
        return bytes.fromhex(datos["huella"]) if datos and datos["alcance"] == ALCANCE else None

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return self._cliente if client_id == CLIENTE_CODEX else None

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if params.resource not in (None, self.recurso):
            raise AuthorizeError("invalid_request", "El recurso debe ser el MCP de Preclone.")
        if not INVITACION.fullmatch(params.code_challenge) or len(params.state or "") > 1024:
            raise AuthorizeError("invalid_request", "La solicitud PKCE no es válida.")
        datos = params.model_dump(mode="json")
        datos.update(vence=int(time()) + 300, recurso=self.recurso)
        return self.emisor + "/oauth/conectar?" + urlencode({"solicitud": self.firmar("solicitud", datos)})

    async def load_authorization_code(self, client, authorization_code: str) -> AuthorizationCode | None:
        if not INVITACION.fullmatch(authorization_code):
            return None
        registro = await self.registro.leer_codigo_oauth(sha256(authorization_code.encode()).digest())
        if not registro:
            return None
        return AuthorizationCode(code=authorization_code, expires_at=float(registro["vencimiento"]),
                                 **registro["datos"])

    async def exchange_authorization_code(self, client, authorization_code: AuthorizationCode) -> OAuthToken:
        acceso = await self.registro.consumir_codigo_oauth(sha256(authorization_code.code.encode()).digest())
        if not acceso:
            raise TokenError("invalid_grant", "El código ya fue usado o el acceso dejó de estar vigente.")
        vence = int(acceso["vencimiento"])
        credencial = self.firmar("pco1", {"huella": bytes(acceso["huella"]).hex(), "vence": vence,
                                        "recurso": self.recurso, "alcance": ALCANCE})
        return OAuthToken(access_token=credencial, token_type="Bearer", scope=ALCANCE,
                          expires_in=max(0, vence - int(time())))

    def respuesta_autorizacion(self, retorno: str, **datos: str | None) -> RedirectResponse:
        return RedirectResponse(construct_redirect_uri(retorno, iss=self.emisor, **datos), status_code=303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    def rutas(self) -> APIRouter:
        rutas = APIRouter(include_in_schema=False)
        autorizar = AuthorizationHandler(self)
        intercambio = TokenHandler(self, ClientAuthenticator(self))

        @rutas.get(METADATOS_RECURSO)
        @rutas.get("/.well-known/oauth-protected-resource")
        def recurso_protegido():
            return {"resource": self.recurso, "resource_name": "Preclone",
                    "authorization_servers": [self.emisor], "scopes_supported": [ALCANCE],
                    "bearer_methods_supported": ["header"]}

        @rutas.get("/.well-known/oauth-authorization-server")
        def descubrimiento():
            return {"issuer": self.emisor, "authorization_endpoint": self.emisor + "/authorize",
                    "token_endpoint": self.emisor + "/token", "response_types_supported": ["code"],
                    "grant_types_supported": ["authorization_code"], "scopes_supported": [ALCANCE],
                    "token_endpoint_auth_methods_supported": ["none"], "code_challenge_methods_supported": ["S256"],
                    "authorization_response_iss_parameter_supported": True}

        @rutas.get("/authorize")
        async def iniciar(peticion: Request):
            respuesta = await autorizar.handle(peticion)
            destino = respuesta.headers.get("location")
            if destino and not destino.startswith(self.emisor + "/oauth/conectar?"):
                return self.respuesta_autorizacion(destino)
            return respuesta

        @rutas.get("/oauth/conectar")
        async def mostrar(solicitud: str):
            if not self.abrir("solicitud", solicitud):
                return pagina("", "La solicitud caducó. Vuelve a abrir la conexión en Codex.", 400)
            return pagina(solicitud)

        @rutas.post("/oauth/conectar")
        async def conectar(peticion: Request):
            if peticion.headers.get("origin") not in (None, self.emisor):
                return pagina("", "La solicitud no proviene de Preclone.", 403)
            formulario = await peticion.form()
            solicitud = str(formulario.get("solicitud", ""))
            datos = self.abrir("solicitud", solicitud)
            if not datos:
                return pagina("", "La solicitud caducó. Vuelve a abrir la conexión en Codex.", 400)
            retorno = datos["redirect_uri"]
            if formulario.get("accion") == "cancelar":
                return self.respuesta_autorizacion(retorno, error="access_denied", state=datos["state"])
            invitacion = str(formulario.get("invitacion", "")).strip()
            if not INVITACION.fullmatch(invitacion):
                return pagina(solicitud, "Ingresa el token de revisión vigente.", 400)
            codigo = token_urlsafe(32)
            parametros = {k: datos[k] for k in ("code_challenge", "redirect_uri", "redirect_uri_provided_explicitly")}
            parametros.update(client_id=CLIENTE_CODEX, scopes=[ALCANCE], resource=self.recurso)
            if not await self.registro.crear_codigo_oauth(sha256(codigo.encode()).digest(),
                                                          sha256(invitacion.encode()).digest(), parametros):
                return pagina(solicitud, "El token venció, fue revocado o es incorrecto.", 401)
            return self.respuesta_autorizacion(retorno, code=codigo, state=datos["state"])

        @rutas.post("/token")
        async def canjear(peticion: Request):
            datos = await peticion.form()
            if datos.get("resource") not in (None, self.recurso):
                return JSONResponse({"error": "invalid_target"}, status_code=400,
                                    headers={"Cache-Control": "no-store"})
            return await intercambio.handle(peticion)

        return rutas


def pagina(solicitud: str, mensaje: str = "", estado: int = 200) -> HTMLResponse:
    formulario = f"""
      <form action="/oauth/conectar" method="post">
        <input type="hidden" name="solicitud" value="{escape(solicitud)}">
        <label for="invitacion">Token de revisión</label>
        <input type="password" id="invitacion" name="invitacion" autocomplete="off" required>
        <button type="submit" name="accion" value="conectar">Conectar con Codex</button>
        <button type="submit" name="accion" value="cancelar" formnovalidate>Cancelar</button>
      </form>""" if solicitud else ""
    return HTMLResponse(f"""<!doctype html><html lang="es"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Conectar Preclone</title>
    <style>body{{font-family:system-ui;max-width:40rem;margin:4rem auto;padding:0 1rem}}
    input{{display:block;margin:.4rem 0 1rem;width:100%;box-sizing:border-box;padding:.6rem}}</style>
    <main><h1>Conectar Preclone</h1><p>Usa el token de revisión que te entregó tu equipo.
    Codex podrá revisar repositorios hasta que el acceso venza o sea revocado.</p>
    <p role="status">{escape(mensaje)}</p>{formulario}</main></html>""", status_code=estado, headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
    })
