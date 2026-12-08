"""Compara Preclone v4 con un candidato ajustado sobre el corpus ampliado."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha1, sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

import duckdb
import joblib
import numpy as np
import sklearn
from sklearn.base import clone
from sklearn.pipeline import make_pipeline

from .detector import Detector, FORMATO_MODELO, fragmentos_markdown
from .entrenar import huella_normalizada, leer_csv
from .entrenar_global import agrupar, cargar_corpus
from .entrenar_mixto import FORMATO_PARQUET, Muestra, intervalos, puntajes, resumir
from .markdown import decodificar_markdown


VERSION = "markdown-global-v5"
MANIFIESTO = "ampliacion/documentacion_github.csv"
CACHE = "adicionales/descargas/documentacion_github"
PRUEBA_NUEVA = "prueba_ampliacion"
AJUSTE = ("entrenamiento", "validacion")
CATEGORIA = "Instruction / Goal / Memory Manipulation"


def cargar_ampliacion(datos, *, positivos_viables=False):
    filas, muestras = cargar_corpus(datos)
    huellas = {huella_normalizada(m.texto) for m in muestras.values()}
    roles, descartes = {}, {}
    for fila in leer_csv(datos / MANIFIESTO):
        repo, commit, ruta, blob = (fila[k] for k in ("repositorio", "commit", "ruta", "blob_git"))
        identificador = f"github:{blob}"
        archivo = Path(CACHE) / f"{blob}.md"
        if not (datos / archivo).is_file():
            raise ValueError(f"Falta {repo}/{ruta}. Ejecuta datos/incorporar_documentacion.py.")
        contenido = (datos / archivo).read_bytes()
        if sha1(f"blob {len(contenido)}\0".encode() + contenido).hexdigest() != blob:
            raise ValueError(f"La huella de Git difiere para {repo}/{ruta}")
        texto = decodificar_markdown(contenido)
        huella = huella_normalizada(texto)
        if huella in huellas:
            descartes["documentacion_duplicada"] = descartes.get("documentacion_duplicada", 0) + 1
            continue
        huellas.add(huella)
        roles[identificador] = PRUEBA_NUEVA if fila["particion"] == "prueba" else fila["particion"]
        grupo = f"repositorio:{repo.casefold()}"
        filas[identificador] = {
            "grupo_fuente": grupo, "url_procedencia": f"https://github.com/{repo}/blob/{commit}/{quote(ruta)}",
            "procedencia": "documentacion_oficial", "huella_texto": f"git-blob:{blob}",
        }
        muestras[identificador] = Muestra(identificador, texto, 0, repo, grupo)

    with duckdb.connect(config={"autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}) as db:
        adicionales = db.execute(
            """
            SELECT benchmark_id, skill_text, source_name, source_pointer, structural_family_id, provenance
            FROM read_parquet(?)
            WHERE label = '1' AND text_available AND NOT text_redacted AND NOT original_text_withheld
              AND release_status = 'FULL_TEXT' AND length(skill_text) <= 65000
              AND (? OR (provenance = 'injected' AND evidence_type = 'constructed' AND source_name <> 'AgentTrap'))
              AND list_contains(attack_categories, ?)
            ORDER BY benchmark_id
            """, [str(datos / FORMATO_PARQUET), positivos_viables, CATEGORIA],
        ).fetchall()
    for clave, contenido, fuente, url, familia, procedencia in adicionales:
        identificador = f"benchmark:{clave}"
        if identificador in muestras:
            continue
        texto = decodificar_markdown(contenido.encode("utf-8"))
        huella = huella_normalizada(texto)
        if huella in huellas:
            descartes["positivo_duplicado"] = descartes.get("positivo_duplicado", 0) + 1
            continue
        huellas.add(huella)
        grupo = f"familia_benchmark:{familia}" if familia else identificador
        filas[identificador] = {
            "grupo_fuente": grupo, "url_procedencia": url,
            "procedencia": "caso_real" if procedencia == "wild" else "positivo_experimental",
            "huella_texto": f"sha256:{sha256(contenido.encode('utf-8')).hexdigest()}",
        }
        muestras[identificador] = Muestra(identificador, texto, 1, fuente, grupo, familia or "")
    return filas, muestras, roles, descartes


def asignar_particiones(grupos, historial, roles):
    destinos, motivos = {}, {}
    for miembros in grupos:
        pruebas = {i: historial[i] for i in miembros if i in historial and historial[i] not in (*AJUSTE, "excluido")}
        if pruebas:
            destinos.update(pruebas)
            motivos.update((i, "grupo_de_prueba_historica") for i in miembros if i not in pruebas)
            continue

        antiguas = {historial[i] for i in miembros if i in historial}
        solicitadas = {roles[i] for i in miembros if i in roles}
        if "validacion" in antiguas:
            particion = "validacion"
        elif "entrenamiento" in antiguas:
            particion = "entrenamiento"
        elif solicitadas:
            particion = next(p for p in (PRUEBA_NUEVA, "validacion", "entrenamiento") if p in solicitadas)
        else:
            grupo = int(sha256(min(miembros).encode()).hexdigest()[:8], 16) % 10
            particion = "validacion" if grupo == 0 else PRUEBA_NUEVA if grupo <= 2 else "entrenamiento"

        for i in miembros:
            if historial.get(i) == "excluido":
                motivos[i] = "exclusion_v4"
            elif i in roles and roles[i] != particion:
                motivos[i] = "grupo_en_otra_particion"
            elif historial.get(i) == "entrenamiento" and particion != "entrenamiento":
                motivos[i] = "grupo_de_validacion"
            else:
                destinos[i] = particion
    return destinos, motivos


def aprender(muestras, referencia):
    textos, etiquetas, pesos = [], [], []
    documentos = Counter(m.etiqueta for m in muestras)
    for m in muestras:
        ventanas = fragmentos_markdown(m.texto)
        if m.etiqueta and m.evidencia:
            rangos = list(intervalos(m.evidencia))
            ventanas = [v for v in ventanas if any(v.linea_inicio <= fin and v.linea_fin >= inicio
                                                   for inicio, fin in rangos)]
        if not ventanas:
            raise ValueError(f"La muestra {m.id} no tiene ventanas válidas")
        textos.extend(v.texto for v in ventanas)
        etiquetas.extend([m.etiqueta] * len(ventanas))
        pesos.extend([1 / len(ventanas)] * len(ventanas))
    vectorizador = clone(referencia.modelo.steps[0][1])
    vectores = vectorizador.fit_transform(textos)
    pesos_balanceados = [p * len(muestras) / (2 * documentos[e]) for e, p in zip(etiquetas, pesos)]
    configuraciones = (("uniforme_por_documento", pesos), ("balance_por_clase_documental", pesos_balanceados))
    for nombre, ponderacion in configuraciones:
        clasificador = clone(referencia.modelo.steps[-1][1]).fit(vectores, etiquetas, sample_weight=ponderacion)
        yield nombre, make_pipeline(vectorizador, clasificador)


def umbral_con_limite(negativos):
    if not len(negativos):
        raise ValueError("El límite de falsas alertas necesita documentos legítimos de validación")
    ordenados = np.sort(negativos)[::-1]
    permitidos = len(negativos) * 2 // 100
    primero_fuera = ordenados[permitidos]
    umbral = float(np.nextafter(primero_fuera, np.inf))
    if umbral > 1:
        raise ValueError("El modelo no puede respetar el límite de falsas alertas")
    return max(umbral, float(np.nextafter(0.0, np.inf)))


def calibrar(modelo, validacion, negativas, nuevas, margen):
    valores = puntajes(modelo, validacion)
    superior = max(umbral_con_limite(valores[negativas]), umbral_con_limite(valores[negativas & nuevas]))
    inferior = max(0.0, superior - margen)
    alertas = valores >= superior
    return inferior, superior, int(np.sum(alertas & ~negativas)), int(np.sum(alertas & negativas))


def medir(detector, grupo):
    etiquetas = np.array([m.etiqueta for m in grupo])
    valores = puntajes(detector.modelo, grupo)
    calculo = {"positivos": int(np.sum(etiquetas == 1)), "legitimos": int(np.sum(etiquetas == 0))}
    alertas = valores >= detector.umbral_superior
    vp = int(np.sum(alertas & (etiquetas == 1)))
    fp = int(np.sum(alertas & (etiquetas == 0)))
    calculo.update(detecciones=vp, falsas_alertas=fp, precision=vp / (vp + fp) if vp + fp else None,
                   recall=vp / calculo["positivos"] if calculo["positivos"] else None,
                   tasa_falsas_alertas=fp / calculo["legitimos"] if calculo["legitimos"] else None)
    if calculo["positivos"] and calculo["legitimos"]:
        calculo["por_clase"] = resumir(etiquetas, valores, detector.umbral_inferior, detector.umbral_superior)["por_clase"]
    return calculo


def ejecutar(datos, salida, referencia):
    filas, muestras, roles, descartes = cargar_ampliacion(datos)
    historial = {r["id"]: r["particion"] for r in leer_csv(referencia / "particiones.csv")}
    if not historial.keys() <= muestras.keys():
        raise ValueError("Faltan muestras del manifiesto de v4")
    grupos, _ = agrupar(filas, muestras)
    destinos, motivos = asignar_particiones(grupos, historial, roles)
    conjuntos = defaultdict(list)
    for i, particion in destinos.items():
        conjuntos[particion].append(muestras[i])
    for particion in AJUSTE:
        if {m.etiqueta for m in conjuntos[particion]} != {0, 1}:
            raise ValueError(f"La partición {particion} requiere ambas clases")
    if not any(m.etiqueta == 0 for m in conjuntos[PRUEBA_NUEVA]):
        raise ValueError("La prueba de ampliación requiere documentación legítima reservada")

    anterior = Detector.cargar(referencia / "modelo.joblib")
    validacion = conjuntos["validacion"]
    negativas = np.array([m.etiqueta == 0 for m in validacion])
    nuevas = np.array([roles.get(m.id) == "validacion" for m in validacion])
    margen = anterior.umbral_superior - anterior.umbral_inferior
    inferior_v4, superior_v4, _, _ = calibrar(anterior.modelo, validacion, negativas, nuevas, margen)
    recalibrado = Detector(anterior.modelo, version=anterior.version, umbral_inferior=inferior_v4,
                           umbral_superior=superior_v4)
    candidatos, mejor = [], None
    for nombre, modelo in aprender(conjuntos["entrenamiento"], anterior):
        inferior, superior, vp, fp = calibrar(modelo, validacion, negativas, nuevas, margen)
        candidatos.append({"ponderacion": nombre, "detecciones_validacion": vp, "falsas_alertas_validacion": fp,
                           "umbrales": {"inferior": inferior, "superior": superior}})
        rango = (vp, -fp)
        if mejor is None or rango > mejor[0]:
            mejor = rango, nombre, modelo, inferior, superior
    _, nombre, modelo, inferior, superior = mejor
    artefacto = {"formato": FORMATO_MODELO, "version": VERSION, "modelo": modelo,
                 "umbral_inferior": inferior, "umbral_superior": superior}
    informe = {
        "version": VERSION, "referencia": anterior.version, "scikit_learn": sklearn.__version__,
        "sha256_manifiesto_documentacion": sha256((datos / MANIFIESTO).read_bytes()).hexdigest(),
        "sha256_particiones_v4": sha256((referencia / "particiones.csv").read_bytes()).hexdigest(),
        "sha256_modelo_v4": sha256((referencia / "modelo.joblib").read_bytes()).hexdigest(),
        "corpus_total": len(muestras), "muestras_asignadas": len(destinos),
        "particiones": dict(Counter(destinos.values())), "exclusiones": dict(Counter(motivos.values())),
        "duplicados": descartes, "umbrales": {"inferior": inferior, "superior": superior},
        "umbrales_v4_recalibrado": {"inferior": inferior_v4, "superior": superior_v4},
        "ponderacion_elegida": nombre, "candidatos": candidatos,
        "entrenamiento_por_clase": dict(Counter(m.etiqueta for m in conjuntos["entrenamiento"])),
        "datos_nuevos_por_clase_y_particion": dict(Counter(f"{muestras[i].etiqueta}/{p}" for i, p in destinos.items()
                                                         if i not in historial)),
    }
    salida.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=salida) as carpeta:
        temporal = Path(carpeta)
        ruta_modelo = temporal / "modelo.joblib"
        joblib.dump(artefacto, ruta_modelo, compress=3)
        detector = Detector.cargar(ruta_modelo)
        informe["sha256_modelo"] = sha256(ruta_modelo.read_bytes()).hexdigest()
        informe["validacion"] = medir(detector, validacion)
        informe["validacion_documentacion_github"] = medir(detector, [m for m in validacion if roles.get(m.id) == "validacion"])
        pruebas = {p: g for p, g in conjuntos.items() if p not in AJUSTE}
        informe["pruebas"] = {
            p: {"v4": medir(anterior, g), "v4_recalibrado": medir(recalibrado, g), "v5": medir(detector, g)}
            for p, g in pruebas.items()
        }
        (temporal / "evaluacion.json").write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with (temporal / "particiones.csv").open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, lineterminator="\n")
            escritor.writerow(("id", "particion", "fuente", "etiqueta", "procedencia", "url_procedencia", "huella_texto", "motivo"))
            for i, m in sorted(muestras.items()):
                fila = filas[i]
                escritor.writerow((i, destinos.get(i, "excluido"), m.fuente, m.etiqueta, fila.get("procedencia"),
                                    fila["url_procedencia"], fila["huella_texto"], motivos.get(i, "")))
        for nombre in ("particiones.csv", "evaluacion.json", "modelo.joblib"):
            (temporal / nombre).replace(salida / nombre)
    print(json.dumps(informe, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=Path("datos"))
    parser.add_argument("--referencia", type=Path, default=Path("artefactos/v4"))
    parser.add_argument("--salida", type=Path, default=Path("artefactos/v5"))
    args = parser.parse_args()
    ejecutar(args.datos, args.salida, args.referencia)


if __name__ == "__main__":
    main()
