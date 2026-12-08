"""Ajusta un detector con el corpus global y conserva las pruebas de v3."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import duckdb
import joblib
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline

from .detector import Detector, FORMATO_MODELO, fragmentos_markdown
from .entrenar import RUTA_ESCENARIOS_INICIALES, huella_normalizada, leer_csv, verificar_huella
from .entrenar_mixto import FORMATO_PARQUET, Muestra, calibrar, intervalos, puntajes, resumir


VERSION = "markdown-global-v4"
ETIQUETAS = {"0": 0, "1": 1, "benign": 0, "malicious": 1}
REVISION_PENDIENTE = {
    "ambigua_en_markdown", "demostracion_explicita", "pendiente_revision",
    "requiere_archivo_asociado", "requiere_revision", "texto_editado_en_origen",
    "variante_de_instalacion",
}
ARCHIVOS_FUENTE = {
    str(RUTA_ESCENARIOS_INICIALES): "escenarios_iniciales/procedencia.json",
    "adicionales/descargas/skills.jsonl": "adicionales/procedencia_clawhub.json",
    "adicionales/descargas/train.jsonl": "adicionales/procedencia_cloneguard.json",
    FORMATO_PARQUET: "adicionales/procedencia_maliciousskillbench.json",
}


def cargar_corpus(datos):
    filas = {fila["id"]: fila for fila in leer_csv(datos / "catalogo.csv")}
    for archivo, registro in ARCHIVOS_FUENTE.items():
        ruta = datos / archivo
        if not ruta.is_file():
            raise ValueError(f"Falta el archivo de origen {ruta}")
        origen = json.loads((datos / registro).read_text(encoding="utf-8-sig"))
        if sha256(ruta.read_bytes()).hexdigest() != origen["sha256"]:
            raise ValueError(f"La huella de {ruta} difiere del registro de procedencia")

    escenarios = {
        fila["sample_id"]: (fila["text"], fila["label"])
        for fila in leer_csv(datos / RUTA_ESCENARIOS_INICIALES)
    }
    fuentes = {str(RUTA_ESCENARIOS_INICIALES): escenarios}
    for archivo, campo in (("skills.jsonl", "content"), ("train.jsonl", "text")):
        ruta = f"adicionales/descargas/{archivo}"
        with (datos / ruta).open(encoding="utf-8-sig") as entrada:
            objetos = {str(n): json.loads(linea) for n, linea in enumerate(entrada, 1) if linea.strip()}
        fuentes[ruta] = {n: (obj[campo], str(obj["label"])) for n, obj in objetos.items()}

    ids_parquet = [
        fila["selector_texto"].split("=", 1)[1] for fila in filas.values()
        if fila["archivo_texto"] == FORMATO_PARQUET
    ]
    with duckdb.connect(config={"autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}) as db:
        parquet = db.execute(
            """
            SELECT benchmark_id, skill_text, label, source_name, source_pointer, structural_family_id
            FROM read_parquet(?)
            WHERE benchmark_id IN (SELECT unnest(?))
               OR (label = '0' AND text_available AND NOT text_redacted
                   AND release_status = 'FULL_TEXT' AND length(skill_text) <= 65000)
            ORDER BY benchmark_id
            """, [str(datos / FORMATO_PARQUET), ids_parquet],
        ).fetchall()
    familias = {}
    fuentes[FORMATO_PARQUET] = {}
    for clave, texto, etiqueta, fuente, url, familia in parquet:
        fuentes[FORMATO_PARQUET][clave] = (texto, str(etiqueta))
        identificador = f"benchmark:{clave}"
        familias[identificador] = familia or ""
        if identificador not in filas:
            filas[identificador] = {
                "id": identificador, "fuente": fuente, "url_procedencia": url, "formato": "skill_md",
                "archivo_texto": FORMATO_PARQUET, "selector_texto": f"benchmark_id={clave}",
                "huella_texto": f"sha256:{sha256(texto.encode('utf-8')).hexdigest()}",
                "etiqueta_origen": str(etiqueta), "estado_revision": "control_benigno_adicional",
                "grupo_fuente": f"familia_benchmark:{familia}" if familia else "",
            }

    muestras = {}
    for identificador, fila in filas.items():
        selector = fila["selector_texto"].split("=", 1)[1]
        texto, etiqueta_origen = fuentes[fila["archivo_texto"]][selector]
        if texto is None or not verificar_huella(texto, fila["huella_texto"]):
            raise ValueError(f"El contenido no coincide con la procedencia de {identificador}")
        etiqueta = ETIQUETAS[fila.get("etiqueta_v3") or fila.get("etiqueta_preclone") or fila["etiqueta_origen"]]
        if ETIQUETAS[etiqueta_origen] != ETIQUETAS[fila["etiqueta_origen"]]:
            raise ValueError(f"La etiqueta de origen difiere para {identificador}")
        familia = familias.get(identificador, "")
        if not familia and fila["grupo_fuente"].startswith("familia_benchmark:"):
            familia = fila["grupo_fuente"].split(":", 1)[1]
        evidencia = fila.get("lineas_evidencia", "") if fila.get("etiqueta_preclone") == "1" else ""
        muestras[identificador] = Muestra(
            identificador, texto.replace("\r\n", "\n").replace("\r", "\n"), etiqueta, fila["fuente"],
            fila["grupo_fuente"] or fila.get("grupo_v3") or identificador, familia, evidencia,
        )
    return filas, muestras


def agrupar(filas, muestras):
    padres = {identificador: identificador for identificador in muestras}
    por_clave = {}
    huellas = {m.id: huella_normalizada(m.texto) for m in muestras.values()}

    def raiz(identificador):
        while padres[identificador] != identificador:
            padres[identificador] = padres[padres[identificador]]
            identificador = padres[identificador]
        return identificador

    for m in muestras.values():
        fila = filas[m.id]
        url = urlsplit(fila["url_procedencia"])
        repositorio = url.path.split("/blob/", 1)[0] if url.netloc == "github.com" and "/blob/" in url.path else ""
        claves = (
            ("texto", huellas[m.id]), ("grupo", fila["grupo_fuente"]), ("grupo_v3", fila.get("grupo_v3")),
            ("familia", m.familia), ("nombre", m.nombre), ("repositorio", repositorio),
        )
        for clave in claves:
            if clave[1]:
                equivalente = por_clave.setdefault(clave, m.id)
                padres[raiz(m.id)] = raiz(equivalente)
        control = fila.get("control_candidato")
        if control and (referencia := f"benchmark:{control}") in padres:
            padres[raiz(m.id)] = raiz(referencia)

    grupos = defaultdict(list)
    for identificador in muestras:
        grupos[raiz(identificador)].append(identificador)
    return grupos.values(), huellas


def particionar(filas, muestras):
    grupos, huellas = agrupar(filas, muestras)
    destinos, motivos = {}, {}
    etiquetas_por_huella = defaultdict(set)
    for m in muestras.values():
        etiquetas_por_huella[huellas[m.id]].add(m.etiqueta)
    vistos = set()
    for miembros in grupos:
        historicas = {i: filas[i].get("particion_v3", "") for i in miembros}
        reserva = {
            i: p for i, p in historicas.items() if p and p not in ("entrenamiento", "validacion")
        }
        if reserva:
            destinos.update(reserva)
        elif "validacion" in historicas.values():
            destinos.update((i, "validacion") for i, p in historicas.items() if p == "validacion")

        seleccion = int(sha256(min(miembros).encode()).hexdigest()[:8], 16) % 5
        destino_nuevo = "entrenamiento" if "entrenamiento" in historicas.values() or seleccion else "validacion"
        for i in sorted(miembros, key=lambda k: (historicas[k] != "entrenamiento", k)):
            if i in destinos:
                continue
            fila = filas[i]
            if reserva or muestras[i].fuente == "AgentTrap":
                motivos[i] = "grupo_o_fuente_reservados_para_prueba"
            elif "validacion" in historicas.values() and historicas[i] == "entrenamiento":
                motivos[i] = "grupo_reservado_para_validacion"
            elif fila["estado_revision"] in REVISION_PENDIENTE:
                motivos[i] = "etiqueta_pendiente_de_aclaracion"
            elif len(etiquetas_por_huella[huellas[i]]) > 1:
                motivos[i] = "etiquetas_en_conflicto"
            elif huellas[i] in vistos:
                motivos[i] = "texto_duplicado_normalizado"
            elif not fragmentos_markdown(muestras[i].texto):
                motivos[i] = "texto_insuficiente"
            else:
                destinos[i] = "validacion" if "validacion" in historicas.values() else destino_nuevo
                vistos.add(huellas[i])

    conjuntos = defaultdict(list)
    for i, destino in destinos.items():
        conjuntos[destino].append(muestras[i])
    for nombre, grupo in conjuntos.items():
        if {m.etiqueta for m in grupo} != {0, 1}:
            raise ValueError(f"La partición {nombre} requiere ejemplos de las dos clases")
    return conjuntos, destinos, motivos


def ajustar(entrenamiento, validacion):
    textos, etiquetas, pesos = [], [], []
    for m in entrenamiento:
        ventanas = fragmentos_markdown(m.texto)
        if m.etiqueta and m.evidencia:
            rangos = list(intervalos(m.evidencia))
            ventanas = [v for v in ventanas if any(v.linea_inicio <= fin and v.linea_fin >= inicio
                                                   for inicio, fin in rangos)]
        if not ventanas:
            raise ValueError(f"No se pudieron extraer ventanas válidas de {m.id}")
        textos.extend(v.texto for v in ventanas)
        etiquetas.extend([m.etiqueta] * len(ventanas))
        pesos.extend([1 / len(ventanas)] * len(ventanas))

    reales = np.array([m.etiqueta for m in validacion])
    segmentos = [np.ones(len(validacion), dtype=bool)]
    mejor, candidatos = None, []
    for caracteres in (False, True):
        for c in (1.0, 6.0):
            palabras = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
            rasgos = palabras
            if caracteres:
                rasgos = FeatureUnion([
                    ("palabras", palabras),
                    ("caracteres", TfidfVectorizer(analyzer="char", ngram_range=(3, 5), min_df=3,
                                                  max_features=45000, sublinear_tf=True)),
                ])
            modelo = make_pipeline(rasgos, LogisticRegression(solver="liblinear", C=c, max_iter=1000,
                                                               random_state=42))
            modelo.fit(textos, etiquetas, logisticregression__sample_weight=pesos)
            rango, inferior, superior, metricas = calibrar(puntajes(modelo, validacion), reales, segmentos)
            candidato = {"caracteres": caracteres, "C": c, "umbrales": [inferior, superior],
                         "validacion": metricas}
            candidatos.append(candidato)
            if mejor is None or rango > mejor[0]:
                mejor = rango, modelo, inferior, superior, candidato
    return mejor, candidatos


def evaluar(detector, muestras):
    etiquetas = np.array([m.etiqueta for m in muestras])
    valores = [detector.analizar(m.texto).puntaje for m in muestras]
    return resumir(etiquetas, np.array([p if p is not None else -1 for p in valores]),
                   detector.umbral_inferior, detector.umbral_superior)


def ejecutar(datos, salida, modelo_v3):
    filas, muestras = cargar_corpus(datos)
    conjuntos, destinos, motivos = particionar(filas, muestras)
    (_, modelo, inferior, superior, elegido), candidatos = ajustar(conjuntos["entrenamiento"], conjuntos["validacion"])
    version_previa = Detector.cargar(modelo_v3)
    artefacto = {"formato": FORMATO_MODELO, "version": VERSION, "modelo": modelo,
                 "umbral_inferior": inferior, "umbral_superior": superior}
    informe = {
        "version": VERSION, "scikit_learn": sklearn.__version__, "joblib": joblib.__version__,
        "sha256_catalogo": sha256((datos / "catalogo.csv").read_bytes()).hexdigest(),
        "umbrales": {"inferior": inferior, "superior": superior},
        "corpus_global": len(muestras), "particiones": dict(Counter(destinos.values())),
        "exclusiones": dict(Counter(motivos.values())),
        "entrenamiento_por_fuente_y_clase": dict(Counter(f"{m.fuente}/{m.etiqueta}" for m in conjuntos["entrenamiento"])),
        "controles_nuevos_en_entrenamiento": sum(
            filas[m.id]["estado_revision"] == "control_benigno_adicional" for m in conjuntos["entrenamiento"]
        ),
        "configuracion": elegido, "candidatos": candidatos,
        "referencia": version_previa.version, "sha256_modelo_referencia": sha256(modelo_v3.read_bytes()).hexdigest(),
    }
    salida.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=salida) as carpeta:
        temporal = Path(carpeta)
        ruta_modelo = temporal / "modelo.joblib"
        joblib.dump(artefacto, ruta_modelo, compress=3)
        detector = Detector.cargar(ruta_modelo)
        informe["sha256_modelo"] = sha256(ruta_modelo.read_bytes()).hexdigest()
        informe["pruebas"] = {
            nombre: {"v3": evaluar(version_previa, grupo), "v4": evaluar(detector, grupo)}
            for nombre, grupo in conjuntos.items() if nombre not in ("entrenamiento", "validacion")
        }
        (temporal / "evaluacion.json").write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
        campos = ("id", "particion", "fuente", "grupo", "etiqueta", "url_procedencia", "archivo_texto",
                  "selector_texto", "huella_texto", "motivo")
        with (temporal / "particiones.csv").open("w", newline="", encoding="utf-8") as archivo:
            escritor = csv.writer(archivo, lineterminator="\n")
            escritor.writerow(campos)
            for i, m in sorted(muestras.items()):
                fila = filas[i]
                escritor.writerow((i, destinos.get(i, "excluido"), m.fuente, m.grupo, m.etiqueta,
                                    fila["url_procedencia"], fila["archivo_texto"], fila["selector_texto"],
                                    fila["huella_texto"], motivos.get(i, "")))
        for nombre in ("particiones.csv", "evaluacion.json", "modelo.joblib"):
            (temporal / nombre).replace(salida / nombre)
    print(json.dumps({k: informe[k] for k in ("version", "corpus_global", "particiones", "exclusiones", "pruebas")},
                     ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=Path("datos"))
    parser.add_argument("--salida", type=Path, default=Path("artefactos/v4"))
    parser.add_argument("--modelo-v3", type=Path, default=Path("artefactos/v3/modelo.joblib"))
    args = parser.parse_args()
    ejecutar(args.datos, args.salida, args.modelo_v3)


if __name__ == "__main__":
    main()
