"""Ajusta y evalúa el detector de Preclone con el corpus preparado."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import joblib
import numpy as np
from sklearn.base import clone
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline

from .corpus import MANIFIESTO, MANIFIESTO_BREACHLAB, PROCEDENCIA_BREACHLAB, leer_csv, preparar_corpus
from .detector import Detector, FORMATO_MODELO, fragmentos_markdown
from .modelo_oficial import preparar_modelo


VERSION = "markdown-global-v6"
SEMILLA = 42
REFERENCIA_V4 = Path("artefactos/v4")


def intervalos(valor):
    for intervalo in re.split(r"[,;|]", valor):
        if intervalo.strip():
            extremos = [int(n) for n in re.split(r"[-–]", intervalo)]
            yield extremos[0], extremos[-1]


def aprender(muestras, referencia):
    textos, etiquetas, pesos = [], [], []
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
    clasificador = clone(referencia.modelo.steps[-1][1]).fit(vectores, etiquetas, sample_weight=pesos)
    return make_pipeline(vectorizador, clasificador)


def puntajes(modelo, muestras):
    por_doc = [fragmentos_markdown(muestra.texto) for muestra in muestras]
    textos = [ventana.texto for ventanas in por_doc for ventana in ventanas]
    predicciones = modelo.predict_proba(textos)[:, 1]
    posicion = 0
    salida = []
    for ventanas in por_doc:
        siguiente = posicion + len(ventanas)
        salida.append(float(max(predicciones[posicion:siguiente])) if ventanas else -1.0)
        posicion = siguiente
    return np.array(salida)


def resumir(etiquetas, valores, inferior, superior):
    aciertos, resumen = [], {}
    for etiqueta in (0, 1):
        grupo = valores[etiquetas == etiqueta]
        alarmas = int(np.sum(grupo >= superior))
        benignos = int(np.sum((grupo >= 0) & (grupo <= inferior)))
        total = len(grupo)
        aciertos.append((alarmas if etiqueta else benignos) / total)
        resumen[str(etiqueta)] = {"alerta": alarmas, "sin_indicios": benignos,
                                  "abstencion": total - alarmas - benignos, "total": total}
    return {"exactitud_balanceada": sum(aciertos) / 2, "deteccion": aciertos[1],
            "benignos_correctos": aciertos[0], "por_clase": resumen}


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


def puntajes_cruzados(muestras, grupos, reales, ids_base, referencia):
    etiquetas = np.array([m.etiqueta for m in muestras])
    es_real = np.array([m.id in reales for m in muestras])
    puntajes_base = np.empty(len(muestras))
    puntajes_ampliados = np.empty(len(muestras))
    pliegues = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=SEMILLA)
    for numero, (ajuste, prediccion) in enumerate(pliegues.split(etiquetas, etiquetas, grupos), 1):
        documentos = [muestras[i] for i in ajuste]
        anteriores = [m for m in documentos if m.id in ids_base]
        indices = prediccion[es_real[prediccion]]
        evaluables = [muestras[i] for i in indices]
        if not evaluables:
            continue
        print(f"Calibración cruzada {numero}/3: {len(documentos)} muestras de ajuste", flush=True)
        puntajes_base[indices] = puntajes(aprender(anteriores, referencia), evaluables)
        puntajes_ampliados[indices] = puntajes(aprender(documentos, referencia), evaluables)
    return etiquetas[es_real], puntajes_base[es_real], puntajes_ampliados[es_real]


def calibrar(negativos, maximas):
    if not len(negativos) or not 0 <= maximas < len(negativos):
        raise ValueError("Presupuesto de falsas alertas inválido")
    borde = np.sort(negativos)[::-1][maximas]
    umbral = max(float(np.nextafter(0.0, np.inf)), float(np.nextafter(borde, np.inf)))
    if umbral > 1:
        raise ValueError("El presupuesto de falsas alertas no se puede cumplir")
    return umbral


def contar(etiquetas, valores, umbral):
    alertas = valores >= umbral
    return {"detecciones": int(np.sum(alertas & (etiquetas == 1))),
            "falsas_alertas": int(np.sum(alertas & (etiquetas == 0)))}


def cargar_referencia(referencia):
    ruta = referencia / "modelo.joblib"
    if referencia.resolve() == REFERENCIA_V4.resolve() and not ruta.is_file():
        # Los estimadores de BreachLab conservan los parámetros de v4. El
        # entrenamiento clona su configuración y ajusta pesos nuevos.
        ruta = preparar_modelo(Path("artefactos/oficial"))
    return Detector.cargar(ruta)


def ejecutar(datos, salida, referencia, *, breachlab=True):
    corpus = preparar_corpus(datos, breachlab=breachlab)
    entrenamiento, evaluacion = corpus.entrenamiento, corpus.prueba
    version = VERSION
    candidato = "v6"
    if breachlab:
        version += "-breachlab"
        candidato += "-breachlab"
    print(f"Corpus elegible: {len(corpus.grupos)}. Entrenamiento: {len(entrenamiento)}. "
          f"Prueba real: {len(evaluacion)}.", flush=True)

    modelo_ref = cargar_referencia(referencia)
    ids_base = {r["id"] for r in leer_csv(referencia / "particiones.csv") if r["particion"] != "excluido"}
    grupos_ajuste = [corpus.grupos[m.id] for m in entrenamiento]
    etiquetas, puntajes_base, puntajes_nuevos = puntajes_cruzados(
        entrenamiento, grupos_ajuste, corpus.reales, ids_base, modelo_ref,
    )
    negativas = etiquetas == 0
    cap = int(np.sum(negativas)) * 2 // 100
    corte_base = calibrar(puntajes_base[negativas], cap)
    cuentas_base = contar(etiquetas, puntajes_base, corte_base)
    corte = calibrar(puntajes_nuevos[negativas], max(0, cuentas_base["falsas_alertas"] - 1))
    cuentas_nuevas = contar(etiquetas, puntajes_nuevos, corte)
    margen = modelo_ref.umbral_superior - modelo_ref.umbral_inferior
    print("Ajustando la base y el candidato con todas sus muestras de entrenamiento", flush=True)
    base = aprender([m for m in entrenamiento if m.id in ids_base], modelo_ref)
    modelo = aprender(entrenamiento, modelo_ref)
    detector_base = Detector(base, version="v4-reentrenado", umbral_inferior=max(0, corte_base - margen),
                             umbral_superior=corte_base)
    inferior = max(0, corte - margen)
    artefacto = {"formato": FORMATO_MODELO, "version": version, "modelo": modelo,
                 "umbral_inferior": inferior, "umbral_superior": corte}
    informe = {
        "version": version, "total_real_por_clase": dict(corpus.total_real), "objetivo_prueba_por_clase": corpus.objetivos,
        "prueba_real_por_clase": dict(Counter(m.etiqueta for m in evaluacion)),
        "entrenamiento_por_clase": dict(Counter(m.etiqueta for m in entrenamiento)),
        "entrenamiento_base_por_clase": dict(Counter(m.etiqueta for m in entrenamiento if m.id in ids_base)),
        "exclusiones": dict(Counter(corpus.exclusiones.values())), "duplicados_ampliacion": corpus.duplicados_ampliacion,
        "calibracion_cruzada": {"muestras_por_clase": dict(Counter(int(e) for e in etiquetas)),
                               "v4_reentrenado": cuentas_base, candidato: cuentas_nuevas},
        "umbrales_alerta": {"v4_reentrenado": corte_base, candidato: corte},
        "sha256_archivos": {"catalogo": hashlib.sha256((datos / "catalogo.csv").read_bytes()).hexdigest(),
                           "documentacion": hashlib.sha256((datos / MANIFIESTO).read_bytes()).hexdigest(),
                           "particiones_v4": hashlib.sha256((referencia / "particiones.csv").read_bytes()).hexdigest()},
    }
    if breachlab:
        informe["entrenamiento_breachlab"] = corpus.variantes_breachlab
        for nombre, ruta in (("breachlab", MANIFIESTO_BREACHLAB), ("procedencia_breachlab", PROCEDENCIA_BREACHLAB)):
            informe["sha256_archivos"][nombre] = hashlib.sha256((datos / ruta).read_bytes()).hexdigest()
    salida.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=salida) as carpeta:
        temporal = Path(carpeta)
        ruta_modelo = temporal / "modelo.joblib"
        joblib.dump(artefacto, ruta_modelo, compress=3)
        v6 = Detector.cargar(ruta_modelo)
        r_base, r_v6 = medir(detector_base, evaluacion), medir(v6, evaluacion)
        informe["prueba_real"] = {"v4_reentrenado": r_base, candidato: r_v6}
        informe["mejoran_ambos"] = (r_v6["detecciones"] > r_base["detecciones"]
                                   and r_v6["falsas_alertas"] < r_base["falsas_alertas"])
        informe["sha256_modelo"] = hashlib.sha256(ruta_modelo.read_bytes()).hexdigest()
        (temporal / "evaluacion.json").write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with (temporal / "particiones.csv").open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, lineterminator="\n")
            escritor.writerow(("id", "particion", "etiqueta", "real_segun_origen", "grupo", "motivo",
                                "fuente", "url_procedencia"))
            ids_prueba = {m.id for m in evaluacion}
            for i, m in sorted(corpus.muestras.items()):
                particion = "prueba_real" if i in ids_prueba else "entrenamiento" if i in corpus.grupos else "excluido"
                escritor.writerow((i, particion, m.etiqueta, int(i in corpus.reales), corpus.grupos.get(i, ""),
                                    corpus.exclusiones.get(i, ""), m.fuente, corpus.filas[i]["url_procedencia"]))
        for nombre in ("particiones.csv", "evaluacion.json", "modelo.joblib"):
            (temporal / nombre).replace(salida / nombre)
    print(json.dumps(informe, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=Path("datos"))
    parser.add_argument("--referencia", type=Path, default=REFERENCIA_V4)
    parser.add_argument("--breachlab", action=argparse.BooleanOptionalAction, default=True,
                        help="Incluye las variantes verificadas de BreachLab por defecto.")
    parser.add_argument("--salida", type=Path, help="Destino de los artefactos del entrenamiento.")
    argumentos = parser.parse_args()
    salida = argumentos.salida or Path("artefactos/v6-breachlab" if argumentos.breachlab else "artefactos/v6")
    ejecutar(argumentos.datos, salida, argumentos.referencia, breachlab=argumentos.breachlab)


if __name__ == "__main__":
    main()
