"""Punto de entrada del servidor MCP distribuido para Windows."""

import argparse
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

import tomlkit

from preclone.aprobacion import ejecutar_dialogo
from preclone.detector import Detector
from preclone.mcp import crear_servidor
from preclone.modelo_oficial import preparar_modelo
from preclone.repositorio import git


def configurar_codex(archivo: Path, ejecutable: Path, *, quitar: bool = False) -> str | None:
    original = archivo.read_bytes() if archivo.exists() else b""
    documento = tomlkit.parse(original.decode("utf-8"))
    servidores = documento.get("mcp_servers")
    if servidores is None:
        if quitar:
            return None
        servidores = documento["mcp_servers"] = tomlkit.table(is_super_table=True)
    if not isinstance(servidores, dict):
        raise ValueError("mcp_servers debe ser una tabla en la configuración de Codex.")

    disponibles = ("preclone", "preclone-local")
    instalado = next((nombre for nombre in disponibles
                      if isinstance(servidores.get(nombre), dict)
                      and servidores[nombre].get("command") == str(ejecutable)), None)
    if quitar:
        if instalado is None:
            return None
        del servidores[instalado]
        nombre = instalado
    else:
        if instalado:
            return instalado
        nombre = next((candidato for candidato in disponibles if candidato not in servidores), None)
        if nombre is None:
            raise ValueError("Los nombres preclone y preclone-local ya están ocupados en Codex.")
        servidores[nombre] = {"command": str(ejecutable), "tool_timeout_sec": 420}

    archivo.parent.mkdir(parents=True, exist_ok=True)
    destino_temporal = None
    try:
        with NamedTemporaryFile(dir=archivo.parent, prefix=".preclone-", delete=False) as temporal:
            destino_temporal = Path(temporal.name)
            temporal.write(tomlkit.dumps(documento).encode("utf-8"))
        vigente = archivo.read_bytes() if archivo.exists() else b""
        if vigente != original:
            raise OSError("Codex modificó su configuración durante la instalación. Cierra Codex y vuelve a intentarlo.")
        destino_temporal.replace(archivo)
    finally:
        if destino_temporal:
            destino_temporal.unlink(missing_ok=True)
    return nombre


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group()
    modos.add_argument("--autorizar-clon", action="store_true", help=argparse.SUPPRESS)
    modos.add_argument("--verificar", action="store_true")
    modos.add_argument("--registrar-codex", action="store_true")
    modos.add_argument("--desregistrar-codex", action="store_true")
    args = parser.parse_args()
    if args.autorizar_clon:
        return ejecutar_dialogo()

    ejecutable = Path(sys.executable).resolve()
    instalacion = ejecutable.parents[1]
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    if args.desregistrar_codex:
        configurar_codex(codex, ejecutable, quitar=True)
        return 0

    os.environ["PRECLONE_GIT"] = str(instalacion / "git" / "cmd" / "git.exe")
    detector = Detector.cargar(preparar_modelo(instalacion / "modelo"))
    if args.verificar or args.registrar_codex:
        import tkinter

        tkinter.Tcl().eval("info patchlevel")
        git(instalacion, "--version")
        if args.registrar_codex:
            print(configurar_codex(codex, ejecutable))
        return 0

    destinos = Path(os.environ["LOCALAPPDATA"]) / "Preclone" / "clones"
    crear_servidor(detector, destinos).run(transport="stdio")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2) from None
