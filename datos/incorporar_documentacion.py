"""Recupera los Markdown públicos que registra el manifiesto de ampliación."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha1
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


DATOS = Path(__file__).resolve().parent
MANIFIESTO = "ampliacion/documentacion_github.csv"
CACHE = "adicionales/descargas/documentacion_github"
MAX_BYTES = 65536
SHA = re.compile(r"[0-9a-f]{40}")
REPOSITORIO = re.compile(r"[\w.-]+/[\w.-]+", re.ASCII)


def huella_git(contenido):
    return sha1(f"blob {len(contenido)}\0".encode("ascii") + contenido).hexdigest()


def recuperar(fila, carpeta):
    repo, commit, ruta, huella = (fila[k] for k in ("repositorio", "commit", "ruta", "blob_git"))
    if (not REPOSITORIO.fullmatch(repo) or not SHA.fullmatch(commit) or not SHA.fullmatch(huella)
            or any(p in ("", ".", "..") for p in ruta.split("/"))
            or not ruta.lower().endswith((".md", ".markdown"))):
        raise ValueError(f"Referencia de documentación inválida: {repo}/{ruta}")
    destino = carpeta / f"{huella}.md"
    if destino.is_file() and huella_git(destino.read_bytes()) == huella:
        return
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{quote(ruta, safe='/')}"
    error = None
    for _ in range(3):
        try:
            peticion = Request(url, headers={"User-Agent": "Preclone-corpus-documental"})
            with urlopen(peticion, timeout=15) as respuesta:
                contenido = respuesta.read(MAX_BYTES + 1)
            break
        except (URLError, TimeoutError) as exc:
            error = exc
    else:
        raise OSError(f"No se pudo leer {repo}/{ruta}") from error
    if len(contenido) > MAX_BYTES or huella_git(contenido) != huella:
        raise ValueError(f"El archivo no coincide con la referencia de Git: {repo}/{ruta}")
    with NamedTemporaryFile(dir=carpeta, delete=False) as archivo:
        temporal = Path(archivo.name)
        archivo.write(contenido)
    temporal.replace(destino)


def descargar(datos, trabajos):
    with (datos / MANIFIESTO).open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    carpeta = datos / CACHE
    carpeta.mkdir(parents=True, exist_ok=True)
    errores = []

    def descargar_una(fila):
        try:
            recuperar(fila, carpeta)
        except (OSError, ValueError) as exc:
            return str(exc)
        return None

    with ThreadPoolExecutor(max_workers=trabajos) as ejecutor:
        for indice, error in enumerate(ejecutor.map(descargar_una, filas), 1):
            if error:
                errores.append(error)
            if indice % 400 == 0:
                print(f"{indice}/{len(filas)} referencias procesadas", flush=True)
    if errores:
        for error in errores[:10]:
            print(error, flush=True)
        raise SystemExit(f"{len(errores)} referencias pendientes")
    print(f"{len(filas)} Markdown recuperados con huella de Git verificada")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=DATOS)
    parser.add_argument("--trabajos", type=int, default=24, choices=range(1, 41), metavar="1-40")
    argumentos = parser.parse_args()
    descargar(argumentos.datos, argumentos.trabajos)
