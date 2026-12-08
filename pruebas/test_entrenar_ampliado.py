"""Comprueba las reservas del corpus y el límite de falsas alertas."""

from importlib.util import find_spec
import unittest

if not find_spec("duckdb"):
    raise unittest.SkipTest("Instala el extra de evaluación para probar el entrenamiento.")

import numpy as np

from preclone.entrenar_ampliado import PRUEBA_NUEVA, asignar_particiones, umbral_con_limite


class PruebasAmpliacion(unittest.TestCase):
    def test_reserva_historica_conserva_sus_muestras_y_excluye_vecinas(self):
        historial = {"prueba-original": "transferencia_real", "ajuste-original": "entrenamiento"}
        destinos, motivos = asignar_particiones(
            [["prueba-original", "ajuste-original", "positivo-nuevo"]], historial, {},
        )
        self.assertEqual(destinos, {"prueba-original": "transferencia_real"})
        self.assertEqual(motivos, {
            "ajuste-original": "grupo_de_prueba_historica",
            "positivo-nuevo": "grupo_de_prueba_historica",
        })

    def test_un_grupo_nuevo_permanece_en_la_prueba_solicitada(self):
        destinos, motivos = asignar_particiones(
            [["doc-prueba", "otro-doc", "positivo"]], {},
            {"doc-prueba": PRUEBA_NUEVA, "otro-doc": "entrenamiento"},
        )
        self.assertEqual(destinos, {"doc-prueba": PRUEBA_NUEVA, "positivo": PRUEBA_NUEVA})
        self.assertEqual(motivos, {"otro-doc": "grupo_en_otra_particion"})

    def test_umbral_minimo_respeta_el_limite_con_empates(self):
        negativos = np.array([0.95, 0.8, 0.8] + [0.1] * 97)
        umbral = umbral_con_limite(negativos)
        self.assertEqual(int(np.sum(negativos >= umbral)), 1)
        self.assertGreater(int(np.sum(negativos >= np.nextafter(umbral, -np.inf))), 2)
