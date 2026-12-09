from importlib.util import find_spec
from subprocess import CompletedProcess
import unittest
from unittest.mock import Mock, patch

from preclone.aprobacion import confirmar, main
from preclone.repositorio import ProblemaRepositorio


class PruebasAprobacion(unittest.TestCase):
    def test_reporta_el_error_del_proceso_de_autorizacion(self):
        respuesta = CompletedProcess([], 2, b"", b'"TclError: no display available"\n')
        with patch("preclone.aprobacion.subprocess.run", return_value=respuesta):
            with self.assertRaisesRegex(ProblemaRepositorio, "TclError: no display available"):
                confirmar({})

    @unittest.skipUnless(find_spec("tkinter") and find_spec("_tkinter"), "Tk no está instalado.")
    def test_un_error_de_la_vista_detallada_aun_requiere_una_decision(self):
        from tkinter import TclError

        detalle = {"repo": "prueba/ejemplo"}
        for autorizado in (False, True):
            with self.subTest(autorizado=autorizado):
                raiz = Mock()
                with (
                    patch("tkinter.Tk", return_value=raiz),
                    patch("preclone.aprobacion.json.load", return_value=detalle),
                    patch("preclone.ventana.mostrar_dialogo", side_effect=TclError("falló el diseño")),
                    patch("preclone.aprobacion.confirmar_nativo", return_value=autorizado) as confirmar_respaldo,
                ):
                    self.assertEqual(main(), 0 if autorizado else 1)
                raiz.destroy.assert_called_once()
                confirmar_respaldo.assert_called_once_with(detalle, "TclError: falló el diseño")
