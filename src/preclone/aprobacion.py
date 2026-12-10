"""Recoge una decisión en el escritorio local sin usar el stdio del MCP."""

import json
import subprocess
import sys

from .repositorio import ProblemaRepositorio


def confirmar(detalle: dict) -> bool:
    argumentos = ["--autorizar-clon"] if getattr(sys, "frozen", False) else ["-B", "-m", "preclone.aprobacion"]
    try:
        respuesta = subprocess.run(
            [sys.executable, *argumentos],
            input=json.dumps(detalle, ensure_ascii=True).encode("utf-8"), capture_output=True, timeout=90,
        )
    except subprocess.TimeoutExpired:
        return False
    except OSError as exc:
        raise ProblemaRepositorio("No se pudo iniciar la ventana de autorización local.") from exc
    if respuesta.returncode not in (0, 1):
        motivo = "No se pudo abrir la ventana de autorización local."
        lineas = respuesta.stderr.splitlines()
        if lineas:
            try:
                diagnostico = json.loads(lineas[-1])
            except ValueError:
                diagnostico = None
            if isinstance(diagnostico, str) and diagnostico:
                motivo += f" {' '.join(diagnostico.split())[:400]}"
        raise ProblemaRepositorio(motivo)
    return respuesta.returncode == 0


def confirmar_nativo(detalle: dict, motivo: str) -> bool:
    import tkinter as tk
    from tkinter import messagebox

    lineas = [
        f"Repositorio: {detalle['repositorio']}",
        f"Resultado: {detalle['clasificacion']}",
        f"Markdown revisados: {detalle['markdown_revisados']}",
        f"Archivos con alerta: {detalle['alertas']} · Sin clasificar: {detalle['sin_identificar']}",
        f"Commit: {detalle['commit']}",
        f"Destino: {detalle['destino'][:200]}",
    ]
    for evidencia in detalle["evidencias"]:
        lineas.append(f"{evidencia['ruta']} · Líneas {evidencia['linea_inicio']} a {evidencia['linea_fin']}")
        lineas.append(" ".join(evidencia["texto"].split())[:150])
    lineas.extend(("", "¿Deseas clonar el commit revisado?", "", f"Vista detallada no disponible. {motivo}"))

    raiz = tk.Tk()
    try:
        raiz.withdraw()
        return messagebox.askokcancel(
            title="Preclone — Autorizar clonación", message="\n".join(lineas),
            icon=messagebox.WARNING, default=messagebox.CANCEL, parent=raiz,
        )
    finally:
        raiz.destroy()


def main() -> int:
    import tkinter as tk

    detalle = json.load(sys.stdin.buffer)
    raiz = tk.Tk()
    try:
        raiz.withdraw()
        from .ventana import mostrar_dialogo

        return 0 if mostrar_dialogo(raiz, detalle) else 1
    except (ImportError, tk.TclError) as exc:
        motivo = f"{type(exc).__name__}: {' '.join(str(exc).split())[:250]}"
    finally:
        raiz.destroy()
    return 0 if confirmar_nativo(detalle, motivo) else 1


def ejecutar_dialogo() -> int:
    try:
        return main()
    except Exception as exc:
        # Se reserva 1 para una decisión humana negativa.
        print(json.dumps(f"{type(exc).__name__}: {exc}", ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(ejecutar_dialogo())
