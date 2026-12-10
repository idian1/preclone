import os
import unittest
from base64 import urlsafe_b64encode
from hashlib import sha256
from importlib.util import find_spec
import json
from urllib.parse import parse_qs, urlsplit

if not all(find_spec(paquete) for paquete in ("fastapi", "mcp", "uvicorn", "psycopg")):
    raise unittest.SkipTest("Instala el extra api para probar OAuth.")

from fastapi.testclient import TestClient

from preclone.api import crear_app
from preclone.oauth import ALCANCE, CLIENTE_CODEX, RETORNO_CODEX, METADATOS_RECURSO
from preclone.tokens import RegistroTokens


@unittest.skipUnless(os.getenv("PRECLONE_TEST_DATABASE_URL"), "Requiere una base PostgreSQL de pruebas.")
class PruebasOAuth(unittest.TestCase):
    emisor = "https://preclone.ejemplo.test"
    admin = {"Authorization": "Bearer administracion-exclusiva-para-pruebas"}
    verificador = "a" * 48

    def setUp(self):
        app = crear_app(object(), dominio="preclone.ejemplo.test", token_admin=self.admin["Authorization"][7:],
                        registro=RegistroTokens(os.environ["PRECLONE_TEST_DATABASE_URL"]))
        self.cliente = self.enterContext(TestClient(app, base_url=self.emisor, follow_redirects=False))
        creada = self.cliente.post("/admin/tokens", headers=self.admin, json={"nombre": "Invitado OAuth"})
        self.assertEqual(creada.status_code, 201)
        self.invitacion = creada.json()

    def solicitud(self, **cambios):
        prueba = urlsafe_b64encode(sha256(self.verificador.encode()).digest()).decode().rstrip("=")
        params = {"response_type": "code", "client_id": CLIENTE_CODEX, "redirect_uri": RETORNO_CODEX,
                  "state": "estado-de-prueba", "code_challenge": prueba, "code_challenge_method": "S256",
                  "resource": self.emisor + "/mcp", "scope": ALCANCE}
        return self.cliente.get("/authorize", params={**params, **cambios})

    def aprobar(self, **cambios):
        respuesta = self.solicitud()
        formulario = self.cliente.get(respuesta.headers["Location"])
        self.assertEqual(formulario.status_code, 200)
        peticion = parse_qs(urlsplit(str(formulario.url)).query)["solicitud"][0]
        datos = {"solicitud": peticion, "invitacion": self.invitacion["token"], "accion": "conectar"}
        return self.cliente.post("/oauth/conectar", data={**datos, **cambios}, headers={"Origin": self.emisor})

    def cambiar(self, codigo, **cambios):
        datos = {"grant_type": "authorization_code", "client_id": CLIENTE_CODEX, "code": codigo,
                 "code_verifier": self.verificador, "redirect_uri": RETORNO_CODEX,
                 "resource": self.emisor + "/mcp"}
        return self.cliente.post("/token", data={**datos, **cambios})

    def iniciar_mcp(self, token=None):
        headers = {"Accept": "application/json, text/event-stream"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return self.cliente.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25",
            "clientInfo": {"name": "prueba", "version": "1.0"}, "capabilities": {"elicitation": {"form": {}}}},
        })

    def test_codex_pide_la_invitacion_una_vez_y_la_revocacion_corta_el_acceso(self):
        sin_acceso = self.iniciar_mcp()
        self.assertEqual(sin_acceso.status_code, 401)
        self.assertIn(self.emisor + METADATOS_RECURSO, sin_acceso.headers["WWW-Authenticate"])
        self.assertEqual(self.cliente.get(METADATOS_RECURSO).json()["authorization_servers"], [self.emisor])
        oidc = self.cliente.get("/.well-known/oauth-authorization-server").json()
        self.assertEqual(oidc["issuer"], self.emisor)
        self.assertEqual(oidc["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(self.aprobar(invitacion="incorrecto").status_code, 400)
        aprobada = self.aprobar()
        self.assertEqual(aprobada.status_code, 303)
        retorno = parse_qs(urlsplit(aprobada.headers["Location"]).query)
        self.assertEqual(retorno["iss"], [self.emisor])
        self.assertEqual(retorno["state"], ["estado-de-prueba"])
        codigo = retorno["code"][0]
        self.assertEqual(self.cambiar(codigo, code_verifier="b" * 48).status_code, 400)
        self.assertEqual(self.cambiar(codigo, resource="https://ajeno.test/mcp").status_code, 400)
        emitido = self.cambiar(codigo)
        self.assertEqual(emitido.status_code, 200, emitido.text)
        acceso = emitido.json()["access_token"]
        self.assertNotEqual(acceso, self.invitacion["token"])
        self.assertEqual(self.cambiar(codigo).status_code, 400)
        for _ in range(2):
            sesion = self.iniciar_mcp(acceso)
            self.assertEqual(sesion.status_code, 200)
            headers = {"Authorization": f"Bearer {acceso}", "Accept": "application/json, text/event-stream",
                       "Mcp-Session-Id": sesion.headers["Mcp-Session-Id"], "MCP-Protocol-Version": "2025-11-25"}
            iniciado = self.cliente.post("/mcp", headers=headers,
                                          json={"jsonrpc": "2.0", "method": "notifications/initialized"})
            self.assertEqual(iniciado.status_code, 202)
            herramientas = self.cliente.post("/mcp", headers=headers,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            self.assertEqual(herramientas.status_code, 200)
            datos = next(linea[6:] for linea in herramientas.text.splitlines() if linea.startswith("data: "))
            self.assertEqual({x["name"] for x in json.loads(datos)["result"]["tools"]},
                             {"clonar_protegido", "revisar_markdown"})
        self.assertEqual(self.iniciar_mcp(self.invitacion["token"]).status_code, 200)
        self.assertEqual(self.cliente.post("/v1/revisiones", headers={"Authorization": f"Bearer {acceso}"},
                                           json={"repositorio": "octocat/Spoon-Knife"}).status_code, 401)
        self.assertEqual(self.cliente.delete(f"/admin/tokens/{self.invitacion['id']}", headers=self.admin).status_code, 204)
        self.assertEqual(self.iniciar_mcp(acceso).status_code, 401)

    def test_redireccion_invalida_y_cancelacion(self):
        self.assertEqual(self.solicitud(redirect_uri="https://ajeno.test/callback").status_code, 400)
        local = self.solicitud(redirect_uri="http://127.0.0.1:39857/callback")
        self.assertEqual(local.status_code, 302)
        cancelada = self.aprobar(accion="cancelar")
        datos = parse_qs(urlsplit(cancelada.headers["Location"]).query)
        self.assertEqual(datos["iss"], [self.emisor])
        self.assertEqual(datos["error"], ["access_denied"])
        self.assertNotIn("code", datos)
