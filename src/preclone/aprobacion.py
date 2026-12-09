"""Recoge una decisión en el escritorio local sin usar el stdio del MCP."""

import json
import subprocess
import sys

from .repositorio import ProblemaRepositorio


def confirmar(detalle: dict) -> bool:
    try:
        respuesta = subprocess.run(
            [sys.executable, "-B", "-m", "preclone.aprobacion"],
            input=json.dumps(detalle, ensure_ascii=True).encode("utf-8"), capture_output=True, timeout=90,
        )
    except subprocess.TimeoutExpired:
        return False
    except OSError as exc:
        raise ProblemaRepositorio("No se pudo iniciar la ventana de autorización local.") from exc
    if respuesta.returncode not in (0, 1):
        raise ProblemaRepositorio("No se pudo abrir la ventana. Comprueba Tk y la sesión de escritorio.")
    return respuesta.returncode == 0


def main() -> int:
    import tkinter as tk

    from .ventana import mostrar_dialogo

    detalle = json.load(sys.stdin.buffer)
    raiz = tk.Tk()
    raiz.withdraw()
    try:
        return 0 if mostrar_dialogo(raiz, detalle) else 1
    finally:
        raiz.destroy()


if __name__ == "__main__":
    try:
        codigo = main()
    except Exception:
        # Se reserva 1 para una decisión humana negativa.
        codigo = 2
    raise SystemExit(codigo)
