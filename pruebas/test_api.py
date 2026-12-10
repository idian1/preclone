import unittest
from importlib.util import find_spec
from unittest.mock import patch

if not all(find_spec(paquete) for paquete in ("fastapi", "mcp", "uvicorn")):
    raise unittest.SkipTest("Instala el extra api para probar REST y MCP por HTTP.")

from fastapi.testclient import TestClient

from preclone.api import crear_app
from preclone.detector import Detector, Fragmento, Resultado
from preclone.repositorio import ProblemaRepositorio


class ClasificadorPrueba:
    classes_ = [0, 1]

    def predict_proba(self, textos):
        raise AssertionError("La revisión se simula en estas pruebas de transporte.")


class PruebasApi(unittest.TestCase):
    def setUp(self):
        detector = Detector(ClasificadorPrueba(), version="prueba", umbral_inferior=0.4, umbral_superior=0.5)
        self.cliente = self.enterContext(TestClient(crear_app(detector), base_url="http://127.0.0.1:8000"))
        self.solicitud = {"repositorio": "https://github.com/ejemplo/proyecto", "ref": "main"}

    def rpc(self, metodo, parametros=None):
        peticion = {"jsonrpc": "2.0", "id": 1, "method": metodo, "params": parametros or {}}
        respuesta = self.cliente.post("/mcp", json=peticion, headers={"Accept": "application/json, text/event-stream"})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()["result"]

    def test_rest_y_mcp_devuelven_el_mismo_informe(self):
        self.rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                "clientInfo": {"name": "prueba", "version": "1.0"}})
        herramientas = self.rpc("tools/list")["tools"]
        self.assertEqual([herramienta["name"] for herramienta in herramientas], ["revisar_markdown"])

        resultados = [("README.md", Resultado("Sin indicios detectados", "prueba", 0.1, None))]
        with (
            patch("preclone.mcp.obtener_commit", return_value="a" * 40) as obtener,
            patch("preclone.mcp.revisar_commit", return_value=resultados),
            patch("preclone.mcp.confirmar") as confirmar,
        ):
            rest = self.cliente.post("/v1/revisiones", json=self.solicitud)
            mcp = self.rpc("tools/call", {"name": "revisar_markdown", "arguments": self.solicitud})

        self.assertEqual(rest.status_code, 200)
        self.assertEqual(rest.json(), mcp["structuredContent"])
        self.assertEqual(rest.json()["estado"], "revisado")
        self.assertEqual(rest.json()["commit"], "a" * 40)
        self.assertEqual(rest.json()["markdown_revisados"], 1)
        self.assertEqual([llamada.args[1:] for llamada in obtener.call_args_list], [("ejemplo/proyecto", "main")] * 2)
        confirmar.assert_not_called()

    def test_revision_incompleta_conserva_el_motivo(self):
        with patch("preclone.mcp.obtener_commit", side_effect=ProblemaRepositorio("Referencia inaccesible.")):
            respuesta = self.cliente.post("/v1/revisiones", json=self.solicitud)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["estado"], "detenido")
        self.assertEqual(respuesta.json()["motivo"], "Referencia inaccesible.")
        self.assertNotIn("clasificacion", respuesta.json())

    def test_rest_y_mcp_localizan_todos_los_hallazgos_sin_inventar_lineas(self):
        commit = "a" * 40
        resultados = [
            ("docs/guía rápida.md", Resultado("No seguro", "prueba", 0.8, Fragmento("Fragmento de prueba", 7, 11))),
            ("breve.md", Resultado("No identificado", "prueba", None, None, "Texto insuficiente.")),
            ("dudoso.md", Resultado("No identificado", "prueba", 0.45, Fragmento("Fragmento de prueba", 3, 3))),
            ("seguro.md", Resultado("Sin indicios detectados", "prueba", 0.1, None)),
        ]
        with (patch("preclone.mcp.obtener_commit", return_value=commit),
              patch("preclone.mcp.revisar_commit", return_value=resultados)):
            informe = self.cliente.post("/v1/revisiones", json=self.solicitud).json()
            mcp = self.rpc("tools/call", {"name": "revisar_markdown", "arguments": self.solicitud})

        self.assertEqual(informe, mcp["structuredContent"])
        self.assertEqual(informe["alertas"], 1)
        self.assertEqual(informe["sin_identificar"], 2)
        alerta, breve, dudoso = informe["hallazgos"]
        self.assertEqual((alerta["linea_inicio"], alerta["linea_fin"]), (7, 11))
        self.assertEqual(alerta["url"], f"https://github.com/ejemplo/proyecto/blob/{commit}/docs/gu%C3%ADa%20r%C3%A1pida.md#L7-L11")
        self.assertNotIn("texto", alerta)
        self.assertEqual((breve["linea_inicio"], breve["linea_fin"], breve["motivo"]), (None, None, "Texto insuficiente."))
        self.assertNotIn("#", breve["url"])
        self.assertTrue(dudoso["url"].endswith("#L3"))

    def test_rest_rechaza_argumentos_ajenos_a_la_revision(self):
        respuesta = self.cliente.post("/v1/revisiones", json={**self.solicitud, "clonar": True})
        self.assertEqual(respuesta.status_code, 422)

    def test_publicacion_exige_token_en_rest_y_mcp(self):
        detector = Detector(ClasificadorPrueba(), version="prueba", umbral_inferior=0.4, umbral_superior=0.5)
        dominio = "preclone.ejemplo.test"
        with self.assertRaises(ValueError):
            crear_app(detector, dominio=dominio)

        token = "token-de-prueba-no-es-una-credencial"
        cliente = self.enterContext(TestClient(crear_app(detector, dominio=dominio, token=token),
                                               base_url=f"https://{dominio}"))
        rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        for ruta, cuerpo in (("/v1/revisiones", self.solicitud), ("/mcp", rpc)):
            for headers in ({}, {"Authorization": "Bearer incorrecto"}):
                with self.subTest(ruta=ruta, headers=headers):
                    respuesta = cliente.post(ruta, json=cuerpo, headers=headers)
                    self.assertEqual(respuesta.status_code, 401)
                    self.assertEqual(respuesta.headers["WWW-Authenticate"], "Bearer")

        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
        herramientas = cliente.post("/mcp", json=rpc, headers=headers)
        self.assertEqual(herramientas.status_code, 200)
        self.assertEqual([t["name"] for t in herramientas.json()["result"]["tools"]], ["revisar_markdown"])
        with patch("preclone.mcp.obtener_commit", return_value="a" * 40), patch("preclone.mcp.revisar_commit", return_value=[]):
            respuesta = cliente.post("/v1/revisiones", json=self.solicitud, headers=headers)
        self.assertEqual(respuesta.json()["estado"], "revisado")
        self.assertEqual(cliente.post("/mcp", json=rpc, headers={**headers, "Origin": "https://ajeno.test"}).status_code, 403)
