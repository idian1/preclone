"""Prepara el artefacto que se distribuye con esta rama."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory


NOMBRE_MODELO = "modelo.joblib"


def huella(ruta: Path) -> str:
    with ruta.open("rb") as archivo:
        return file_digest(archivo, "sha256").hexdigest()


def preparar_modelo(directorio: Path) -> Path:
    registro = json.loads((directorio / "procedencia.json").read_text(encoding="utf-8"))
    esperado = registro["sha256_modelo"]
    modelo = directorio / NOMBRE_MODELO
    if modelo.is_file() and huella(modelo) == esperado:
        return modelo

    with TemporaryDirectory(dir=directorio) as temporal:
        ensamblado = Path(temporal) / NOMBRE_MODELO
        with ensamblado.open("wb") as salida:
            for indice in range(1, registro["partes"] + 1):
                parte = directorio / f"{NOMBRE_MODELO}.{indice:03d}"
                with parte.open("rb") as entrada:
                    copyfileobj(entrada, salida)
        if huella(ensamblado) != esperado:
            raise ValueError("La huella del modelo ensamblado no coincide con el registro de procedencia.")
        ensamblado.replace(modelo)
    return modelo


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directorio", type=Path, nargs="?", default=Path("artefactos/oficial"))
    print(preparar_modelo(parser.parse_args().directorio))


if __name__ == "__main__":
    main()
