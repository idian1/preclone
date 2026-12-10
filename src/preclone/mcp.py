"""Servidor MCP local que analiza con el modelo entrenado y protege el checkout."""

import argparse
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import category
from urllib.parse import quote
from uuid import uuid4

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from .aprobacion import confirmar
from .detector import Detector, Resultado
from .repositorio import ProblemaRepositorio, git, github, obtener_commit, revisar_commit, verificar_commit


class Hallazgo(BaseModel):
    ruta: str
    estado: str
    linea_inicio: int | None
    linea_fin: int | None
    motivo: str
    url: str


InformeRevision = dict[str, str | int | list[Hallazgo]]


def texto_visible(texto: str, limite: int, *, multilinea: bool = False) -> str:
    saltos = "\n\t" if multilinea else ""
    limpio = "".join(c if c in saltos or not category(c).startswith("C") else " " for c in texto)
    return limpio[:limite] + ("…" if len(limpio) > limite else "")


def localizar_hallazgos(resultados: list[tuple[str, Resultado]], repositorio: str, commit: str) -> list[dict]:
    hallazgos = []
    for ruta, resultado in resultados:
        if resultado.estado not in {"No seguro", "No identificado"}:
            continue
        url = f"https://github.com/{repositorio}/blob/{commit}/{quote(ruta)}"
        inicio = fin = None
        if resultado.fragmento:
            inicio = resultado.fragmento.linea_inicio
            fin = resultado.fragmento.linea_fin
            url += f"#L{inicio}" if inicio == fin else f"#L{inicio}-L{fin}"
        motivo = resultado.motivo or (
            "El fragmento alcanzó el umbral de alerta." if resultado.estado == "No seguro"
            else "El puntaje del fragmento quedó en la zona sin identificar."
        )
        hallazgos.append({"ruta": texto_visible(ruta, 400), "estado": resultado.estado,
                          "linea_inicio": inicio, "linea_fin": fin, "motivo": motivo, "url": url})
    return sorted(hallazgos, key=lambda item: (item["estado"] != "No seguro", item["ruta"]))


def detalle_aprobacion(informe: dict, resultados: list[tuple[str, Resultado]], destino: Path) -> dict:
    evidencias = [(ruta, r) for ruta, r in resultados if r.fragmento]
    evidencias.sort(key=lambda item: (item[1].estado != "No seguro", -(item[1].puntaje or 0)))
    return {
        **informe,
        "destino": texto_visible(str(destino), 1024),
        "evidencias": [
            {
                "ruta": texto_visible(ruta, 240),
                "linea_inicio": r.fragmento.linea_inicio,
                "linea_fin": r.fragmento.linea_fin,
                "texto": texto_visible(r.fragmento.texto, 1200, multilinea=True),
                "alerta": r.estado == "No seguro",
            }
            for ruta, r in evidencias[:3]
        ],
        "total_evidencias": len(evidencias),
    }


def proteger(
    detector: Detector, destinos: Path, repositorio: str, ref: str | None, *, clonar: bool,
    informe_web: bool = False,
) -> dict:
    informe = {"modelo": detector.version}
    try:
        nombre = github(repositorio)
        informe["repositorio"] = nombre
        destinos.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".revision-", dir=destinos) as temporal:
            revision = Path(temporal) / "repositorio"
            revision.mkdir()
            commit = obtener_commit(revision, nombre, ref)
            informe["commit"] = commit
            resultados = revisar_commit(revision, commit, detector)
            estados = Counter(r.estado for _, r in resultados)
            clasificacion = "No identificado"
            if estados["No seguro"]:
                clasificacion = "No seguro"
            elif resultados and not estados["No identificado"]:
                clasificacion = "Sin indicios detectados"
            informe.update(
                clasificacion=clasificacion, markdown_revisados=len(resultados),
                alertas=estados["No seguro"], sin_identificar=estados["No identificado"],
            )
            if not clonar:
                informe["hallazgos"] = localizar_hallazgos(resultados, nombre, commit)
                if informe_web:
                    return {**detalle_aprobacion(informe, resultados, destinos), "estado": "revisado"}
                return {**informe, "estado": "revisado"}
            destino = destinos / f"{nombre.split('/')[1]}-{uuid4().hex[:12]}"
            if not confirmar(detalle_aprobacion(informe, resultados, destino)):
                return {**informe, "estado": "rechazado"}
            git(revision, "checkout", "--detach", "--no-recurse-submodules", commit, tiempo=60)
            head = verificar_commit(revision, "HEAD")
            if head != commit:
                raise ProblemaRepositorio("HEAD no coincide con el commit revisado.")
            revision.rename(destino)
            return {**informe, "estado": "clonado", "destino": str(destino), "head_verificado": head}
    except ProblemaRepositorio as exc:
        return {**informe, "estado": "detenido", "motivo": str(exc)}
    except (OSError, ValueError):
        return {**informe, "estado": "detenido", "motivo": "No se pudo completar el análisis o guardar el clon local."}


def crear_servidor(
    detector: Detector, destinos: Path, *, solo_revision: bool = False,
    seguridad_http: TransportSecuritySettings | None = None,
    herramientas_remotas: tuple[Callable, ...] = (),
) -> FastMCP:
    instrucciones_revision = (
        "Si la persona pide revisar un repositorio público de GitHub, usa revisar_markdown. "
        "En el informe muestra cada hallazgo con su archivo, el rango de líneas si está disponible y su enlace."
    )
    instrucciones_clonacion = (
        "Si la persona pide clonar un repositorio público de GitHub, usa clonar_protegido. "
        "La decisión se recoge en la ventana local. Si la respuesta es detenido o rechazado, termina la operación."
    )
    if herramientas_remotas:
        instrucciones_clonacion = (
            "Para clonar un repositorio público de GitHub usa clonar_protegido. "
            "La herramienta solicita la aprobación en el cliente y devuelve la descarga al aprobarse. "
            "Materializa únicamente el paquete aprobado, verifica su HEAD y reporta la carpeta local. "
            "Si la solicitud se detiene o cancela, termina sin intentar clonar con otra herramienta."
        )
    servidor = FastMCP(
        "Preclone",
        instructions=(f"{instrucciones_revision} {instrucciones_clonacion}"
                      if herramientas_remotas or not solo_revision else instrucciones_revision),
        stateless_http=solo_revision and not herramientas_remotas,
        json_response=solo_revision and not herramientas_remotas,
        transport_security=seguridad_http,
    )

    @servidor.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def revisar_markdown(repositorio: str, ref: str | None = None) -> InformeRevision:
        """Revisa el Markdown de un commit público de GitHub, sin hacer checkout."""
        return proteger(detector, destinos, repositorio, ref, clonar=False)

    def clonar_protegido(repositorio: str, ref: str | None = None) -> dict[str, str | int]:
        """Revisa GitHub y pide autorización en el escritorio antes de clonar el commit."""
        return proteger(detector, destinos, repositorio, ref, clonar=True)

    if not solo_revision:
        servidor.add_tool(clonar_protegido, annotations=ToolAnnotations(destructiveHint=False, openWorldHint=True))
    for herramienta in herramientas_remotas:
        servidor.add_tool(herramienta, annotations=ToolAnnotations(destructiveHint=False, openWorldHint=True))

    return servidor


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modelo", type=Path, required=True, help="Artefacto local de origen confiable.")
    parser.add_argument("--destinos", type=Path, required=True, help="Carpeta para los clones aprobados.")
    args = parser.parse_args()
    detector = Detector.cargar(args.modelo)
    crear_servidor(detector, args.destinos.resolve()).run(transport="stdio")


if __name__ == "__main__":
    main()
