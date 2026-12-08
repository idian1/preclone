"""Comprueba las reservas del corpus y el límite de falsas alertas."""

from importlib.util import find_spec
from types import SimpleNamespace
import unittest

if not find_spec("duckdb"):
    raise unittest.SkipTest("Instala el extra de evaluación para probar el entrenamiento.")

import numpy as np

from preclone.entrenar_ampliado import PRUEBA_NUEVA, asignar_particiones, umbral_con_limite
from preclone.entrenar_corpus_completo import calibrar, separar_prueba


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
