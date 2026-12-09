from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from preclone.modelo_oficial import preparar_modelo


class TestModeloOficial(unittest.TestCase):
    def preparar_partes(self, directorio):
        partes = (b"primera parte ", b"segunda parte")
        for indice, parte in enumerate(partes, 1):
            (directorio / f"modelo.joblib.{indice:03d}").write_bytes(parte)
        registro = {"partes": len(partes), "sha256_modelo": sha256(b"".join(partes)).hexdigest()}
        (directorio / "procedencia.json").write_text(json.dumps(registro), encoding="utf-8")
        return b"".join(partes)

    def test_ensambla_y_reutiliza_el_modelo_verificado(self):
        with TemporaryDirectory() as temporal:
            directorio = Path(temporal)
            esperado = self.preparar_partes(directorio)

            modelo = preparar_modelo(directorio)
            self.assertEqual(modelo.read_bytes(), esperado)
            (directorio / "modelo.joblib.001").unlink()
            self.assertEqual(preparar_modelo(directorio).read_bytes(), esperado)

    def test_conserva_el_archivo_si_las_partes_son_incorrectas(self):
        with TemporaryDirectory() as temporal:
            directorio = Path(temporal)
            self.preparar_partes(directorio)
            modelo = directorio / "modelo.joblib"
            modelo.write_bytes(b"modelo distinto")
            (directorio / "modelo.joblib.002").write_bytes(b"parte modificada")

            with self.assertRaisesRegex(ValueError, "huella"):
                preparar_modelo(directorio)
            self.assertEqual(modelo.read_bytes(), b"modelo distinto")
