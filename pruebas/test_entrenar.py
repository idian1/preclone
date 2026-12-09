"""Comprueba el comando único y la reserva de la prueba real."""

from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if not find_spec("duckdb"):
    raise unittest.SkipTest("Instala el extra de evaluación para probar el entrenamiento.")

import numpy as np

from preclone.corpus import separar_prueba
from preclone.entrenar import REFERENCIA_V4, calibrar, main


class PruebasEntrenamiento(unittest.TestCase):
    def test_comando_incluye_breachlab_por_defecto(self):
        with patch("sys.argv", ["entrenar"]), patch("preclone.entrenar.ejecutar") as ejecutar:
            main()

        ejecutar.assert_called_once_with(Path("datos"), Path("artefactos/v6-breachlab"),
                                         REFERENCIA_V4, breachlab=True)

    def test_comando_conserva_la_comparacion_sin_breachlab(self):
        with patch("sys.argv", ["entrenar", "--no-breachlab"]), patch("preclone.entrenar.ejecutar") as ejecutar:
            main()

        ejecutar.assert_called_once_with(Path("datos"), Path("artefactos/v6"), REFERENCIA_V4, breachlab=False)

    def test_prueba_reserva_un_decimo_por_clase_real_y_no_separa_grupos_mixtos(self):
        reales = {f"{clase}-{i}" for clase in (0, 1) for i in range(10)}
        muestras = {i: SimpleNamespace(etiqueta=int(i[0])) for i in reales}
        muestras["sintetica"] = SimpleNamespace(etiqueta=1)
        grupos = [[i] for i in reales - {"1-0"}] + [["1-0", "sintetica"]]

        prueba, total, objetivos = separar_prueba(grupos, reales, muestras)

        self.assertEqual(dict(total), {0: 10, 1: 10})
        self.assertEqual(objetivos, {0: 1, 1: 1})
        self.assertEqual(sorted(muestras[i].etiqueta for i in prueba), [0, 1])
        self.assertTrue(prueba.isdisjoint({"1-0", "sintetica"}))

    def test_calibracion_acepta_un_presupuesto_de_cero_alertas(self):
        negativos = np.array([0.25, 0.70, 0.70])
        corte = calibrar(negativos, maximas=0)
        self.assertEqual(int(np.sum(negativos >= corte)), 0)
        self.assertEqual(int(np.sum(negativos >= np.nextafter(corte, -np.inf))), 2)
