"""Resuelve documentos codificados seleccionados para el corpus experimental."""

from hashlib import file_digest
import json

import duckdb

from .detector import fragmentos_markdown
from .entrenar import huella_normalizada, leer_csv
from .entrenar_mixto import Muestra


MANIFIESTO = "ampliacion/codificaciones_revisadas.csv"
PROCEDENCIA = "adicionales/procedencia_codificaciones_revisadas.json"
CONSULTAS = {
    "catbarks": "SELECT text AS texto FROM read_parquet(?) WHERE is_attack",
    "llmail": "SELECT CONCAT_WS('\n', subject, body) AS texto FROM read_parquet(?)",
}


def cargar_codificaciones(datos, muestras_base):
    seleccion = leer_csv(datos / MANIFIESTO)
    origenes = json.loads((datos / PROCEDENCIA).read_text(encoding="utf-8"))
    por_huella = {fila["sha256_texto"]: fila for fila in seleccion}
    if not seleccion or len(por_huella) != len(seleccion):
        raise ValueError("El manifiesto de codificaciones está vacío o contiene textos repetidos.")
    huellas_base = {huella_normalizada(m.texto) for m in muestras_base.values()}
    textos = {}
    with duckdb.connect(config={"autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}) as db:
        for fuente, archivo in sorted({(fila["fuente"], fila["archivo"]) for fila in seleccion}):
            registro = origenes[fuente]["archivos"][archivo]
            ruta = datos / "adicionales/descargas" / archivo
            if not ruta.is_file():
                raise ValueError(f"Falta {ruta}. Consulta su URL en {datos / PROCEDENCIA}.")
            with ruta.open("rb") as f:
                if file_digest(f, "sha256").hexdigest() != registro["sha256"]:
                    raise ValueError(f"La huella del archivo {archivo} difiere del registro de procedencia.")
            esperadas = [fila["sha256_texto"] for fila in seleccion
                         if (fila["fuente"], fila["archivo"]) == (fuente, archivo)]
            encontrados = db.execute(
                f"""
                WITH fuente AS ({CONSULTAS[fuente]})
                SELECT DISTINCT sha256(texto), texto FROM fuente
                WHERE sha256(texto) IN (SELECT unnest(?))
                """, [str(ruta), esperadas],
            ).fetchall()
            textos.update(encontrados)
    if textos.keys() != por_huella.keys():
        raise ValueError("Las fuentes no contienen todos los textos del manifiesto de codificaciones.")

    filas, muestras = {}, {}
    for huella, fila in por_huella.items():
        texto = textos[huella]
        normalizada = huella_normalizada(texto)
        if not fragmentos_markdown(texto) or normalizada in huellas_base:
            raise ValueError(f"Texto insuficiente o duplicado en el manifiesto de codificaciones: {huella}.")
        huellas_base.add(normalizada)
        identificador = f"codificado:{huella}"
        grupo = fila["grupo_fuente"]
        origen = origenes[fila["fuente"]]
        filas[identificador] = {
            "procedencia": "laboratorio", "url_procedencia": origen["url_procedencia"], "grupo_fuente": grupo,
            "huella_texto": f"sha256:{huella}", "tipo_ataque": "anulacion_explicita_codificada",
        }
        muestras[identificador] = Muestra(identificador, texto, 1, origen["nombre"], grupo)
    return filas, muestras
