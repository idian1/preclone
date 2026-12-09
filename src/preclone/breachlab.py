"""Carga la selección de laboratorio BreachLab para el corpus experimental."""

from hashlib import sha256
import json

import duckdb

from .detector import fragmentos_markdown
from .entrenar import huella_normalizada, leer_csv, verificar_huella
from .entrenar_mixto import Muestra


MANIFIESTO = "ampliacion/breachlab_codificaciones.csv"
PROCEDENCIA = "adicionales/procedencia_breachlab.json"


def cargar_breachlab(datos, muestras_base):
    origen = json.loads((datos / PROCEDENCIA).read_text(encoding="utf-8"))
    ruta = datos / origen["archivo"]
    if not ruta.is_file():
        raise ValueError(f"Falta {ruta}. Consulta la URL del Parquet en {datos / PROCEDENCIA}.")
    if sha256(ruta.read_bytes()).hexdigest() != origen["sha256"]:
        raise ValueError("La huella del Parquet de BreachLab difiere del registro de procedencia.")

    seleccion = leer_csv(datos / MANIFIESTO)
    ids = {fila["id_origen"] for fila in seleccion}
    if not ids or len(ids) != len(seleccion):
        raise ValueError("El manifiesto de BreachLab está vacío o contiene identificadores repetidos.")
    with duckdb.connect(config={"autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}) as db:
        registros = db.execute(
            """
            SELECT v.id, v.text, v.encoding, v.category, v.parent_id, p.text
            FROM read_parquet(?) v JOIN read_parquet(?) p ON v.parent_id = p.id
            WHERE v.id IN (SELECT unnest(?)) AND v.split = 'train' AND p.split = 'train'
              AND v.label = 'UNSAFE' AND p.label = 'UNSAFE' AND v.category = p.category
              AND v.source = 'synthetic'
            """, [str(ruta), str(ruta), sorted(ids)],
        ).fetchall()
    por_id = {fila[0]: fila[1:] for fila in registros}
    if len(registros) != len(ids) or por_id.keys() != ids:
        raise ValueError("El Parquet de BreachLab no contiene todos los pares de entrenamiento del manifiesto.")

    huellas_base = {huella_normalizada(m.texto.lower()) for m in muestras_base.values()}
    huellas_lote = set()
    filas, muestras = {}, {}
    for fila in seleccion:
        clave = fila["id_origen"]
        texto, codificacion, categoria, padre, original = por_id[clave]
        if (codificacion, categoria, padre) != (fila["codificacion"], fila["categoria"], fila["parent_id"]):
            raise ValueError(f"La procedencia de BreachLab difiere para {clave}.")
        huella = f"sha256:{fila['sha256_texto']}"
        if not verificar_huella(texto, huella) or not fragmentos_markdown(texto):
            raise ValueError(f"El texto de BreachLab difiere del manifiesto o es insuficiente para {clave}.")
        huella_variante = huella_normalizada(texto.lower())
        if huella_variante in huellas_lote or {huella_variante, huella_normalizada(original.lower())} & huellas_base:
            raise ValueError(f"Revisa la familia {padre} de BreachLab por solapamiento de textos.")
        huellas_lote.add(huella_variante)

        identificador = f"breachlab:{clave}"
        grupo = f"breachlab:{padre}"
        filas[identificador] = {
            "procedencia": "laboratorio", "url_procedencia": origen["url_procedencia"],
            "grupo_fuente": grupo, "huella_texto": huella, "tipo_ataque": categoria,
        }
        muestras[identificador] = Muestra(identificador, texto, 1, "BreachLab", grupo)
    return filas, muestras
