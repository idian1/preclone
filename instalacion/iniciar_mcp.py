"""Inicia el servidor con rutas relativas a la instalación de Windows."""

import os
from pathlib import Path

from preclone.detector import Detector
from preclone.mcp import crear_servidor
from preclone.modelo_oficial import preparar_modelo


def main() -> None:
    raiz = Path(__file__).resolve().parents[1]
    local = raiz / ".preclone"
    os.environ["PRECLONE_GIT"] = (local / "git.txt").read_text(encoding="utf-8").strip()
    detector = Detector.cargar(preparar_modelo(raiz / "artefactos/oficial"))
    crear_servidor(detector, local / "clones").run(transport="stdio")


if __name__ == "__main__":
    main()
