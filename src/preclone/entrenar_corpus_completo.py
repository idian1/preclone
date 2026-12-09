"""Entrena con el corpus ampliado y reserva hasta el 10 % de cada clase real."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import joblib
import numpy as np
from sklearn.model_selection import StratifiedGroupKFold

from .breachlab import MANIFIESTO as MANIFIESTO_BREACHLAB, PROCEDENCIA as PROCEDENCIA_BREACHLAB, cargar_breachlab
from .codificaciones import MANIFIESTO as MANIFIESTO_CODIFICACIONES, PROCEDENCIA as PROCEDENCIA_CODIFICACIONES
from .codificaciones import cargar_codificaciones
from .detector import Detector, FORMATO_MODELO, fragmentos_markdown
from .entrenar import leer_csv
from .entrenar_ampliado import CATEGORIA, MANIFIESTO, aprender, cargar_ampliacion, medir
from .entrenar_global import REVISION_PENDIENTE, agrupar
from .entrenar_mixto import FORMATO_PARQUET, puntajes


VERSION = "markdown-global-v6"
PROCEDENCIAS_REALES = {"caso_real", "documentacion_oficial", "documentacion_real"}
SEMILLA = 42


def ids_reales(datos, filas):
    reales = {i for i, fila in filas.items() if fila.get("procedencia") in PROCEDENCIAS_REALES}
    with duckdb.connect(config={"autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}) as db:
        registrados = db.execute(
            """
            SELECT benchmark_id FROM read_parquet(?)
            WHERE provenance = 'wild' AND text_available AND NOT text_redacted
              AND NOT original_text_withheld AND (label = '0' OR list_contains(attack_categories, ?))
            """, [str(datos / FORMATO_PARQUET), CATEGORIA],
        ).fetchall()
    reales.update(f"benchmark:{clave}" for (clave,) in registrados)
    return reales


def depurar(filas, muestras, reales):
    grupos, huellas = agrupar(filas, muestras)
    por_huella = defaultdict(list)
    motivos = {}
    for m in muestras.values():
        if filas[m.id].get("estado_revision") in REVISION_PENDIENTE:
            motivos[m.id] = "etiqueta_pendiente_de_aclaracion"
        elif not fragmentos_markdown(m.texto):
            motivos[m.id] = "texto_insuficiente"
        else:
            por_huella[huellas[m.id]].append(m.id)

    aptos = set()
    for ids in por_huella.values():
        if len({muestras[i].etiqueta for i in ids}) > 1:
            motivos.update((i, "etiquetas_en_conflicto") for i in ids)
            continue
        canonico = min(ids, key=lambda i: (i not in reales, i))
        aptos.add(canonico)
        motivos.update((i, "texto_duplicado_normalizado") for i in ids if i != canonico)

    grupos_aptos = [sorted(i for i in grupo if i in aptos) for grupo in grupos]
    return [grupo for grupo in grupos_aptos if grupo], motivos


def separar_prueba(grupos, reales, muestras):
    total_real = Counter(muestras[i].etiqueta for grupo in grupos for i in grupo if i in reales)
    objetivos = {clase: total_real[clase] // 10 for clase in (0, 1)}
    if not all(objetivos.values()):
        raise ValueError("La prueba requiere suficientes ejemplos reales de las dos clases")

    candidatos = []
    for grupo in grupos:
        if all(i in reales for i in grupo):
            conteos = Counter(muestras[i].etiqueta for i in grupo)
            peso = sum(conteos[c] / objetivos[c] for c in objetivos)
            orden = sha256(grupo[0].encode()).hexdigest()
            candidatos.append((-peso, orden, grupo, conteos))

    seleccion, acumuladas = set(), Counter()
    for _, _, grupo, conteos in sorted(candidatos):
        if all(acumuladas[c] + conteos[c] <= objetivos[c] for c in objetivos):
            seleccion.update(grupo)
            acumuladas.update(conteos)
    if not all(acumuladas.values()):
        raise ValueError("Los grupos reales disponibles no permiten reservar una prueba de ambas clases")
    return seleccion, total_real, objetivos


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
        puntajes_base[indices] = puntajes(next(aprender(anteriores, referencia))[1], evaluables)
        puntajes_ampliados[indices] = puntajes(next(aprender(documentos, referencia))[1], evaluables)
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


def ejecutar(datos, salida, referencia, *, breachlab=False, codificaciones=False):
    filas, muestras, _, descartes = cargar_ampliacion(datos, positivos_viables=True)
    reales = ids_reales(datos, filas)
    grupos, motivos = depurar(filas, muestras, reales)
    prueba, total_real, objetivos = separar_prueba(grupos, reales, muestras)
    por_grupo = {i: grupo[0] for grupo in grupos for i in grupo}
    lotes = (
        (breachlab, "breachlab", cargar_breachlab, MANIFIESTO_BREACHLAB, PROCEDENCIA_BREACHLAB),
        (codificaciones, "codificaciones", cargar_codificaciones, MANIFIESTO_CODIFICACIONES, PROCEDENCIA_CODIFICACIONES),
    )
    nombres_lotes = []
    recuentos, huellas_lotes = {}, {}
    for activo, nombre, cargar, manifiesto, procedencia in lotes:
        if not activo:
            continue
        filas_lote, muestras_lote = cargar(datos, muestras)
        filas.update(filas_lote)
        muestras.update(muestras_lote)
        por_grupo.update((m.id, m.grupo) for m in muestras_lote.values())
        nombres_lotes.append(nombre)
        recuentos[f"entrenamiento_{nombre}"] = len(muestras_lote)
        huellas_lotes[nombre] = sha256((datos / manifiesto).read_bytes()).hexdigest()
        huellas_lotes[f"procedencia_{nombre}"] = sha256((datos / procedencia).read_bytes()).hexdigest()
    version = "-".join((VERSION, *nombres_lotes))
    candidato = "-".join(("v6", *nombres_lotes))
    salida = salida or Path("artefactos") / candidato
    entrenamiento = [m for i, m in sorted(muestras.items()) if i in por_grupo and i not in prueba]
    evaluacion = [muestras[i] for i in sorted(prueba)]
    assert {m.id for m in entrenamiento} | prueba == set(por_grupo)
    print(f"Corpus elegible: {len(por_grupo)}. Entrenamiento: {len(entrenamiento)}. Prueba real: {len(prueba)}.", flush=True)

    modelo_ref = Detector.cargar(referencia / "modelo.joblib")
    ids_base = {r["id"] for r in leer_csv(referencia / "particiones.csv") if r["particion"] != "excluido"}
    grupos_ajuste = [por_grupo[m.id] for m in entrenamiento]
    etiquetas, puntajes_base, puntajes_nuevos = puntajes_cruzados(
        entrenamiento, grupos_ajuste, reales, ids_base, modelo_ref,
    )
    negativas = etiquetas == 0
    cap = int(np.sum(negativas)) * 2 // 100
    corte_base = calibrar(puntajes_base[negativas], cap)
    cuentas_base = contar(etiquetas, puntajes_base, corte_base)
    corte = calibrar(puntajes_nuevos[negativas], max(0, cuentas_base["falsas_alertas"] - 1))
    cuentas_nuevas = contar(etiquetas, puntajes_nuevos, corte)
    margen = modelo_ref.umbral_superior - modelo_ref.umbral_inferior
    print("Ajustando la base y el candidato con todas sus muestras de entrenamiento", flush=True)
    base = next(aprender([m for m in entrenamiento if m.id in ids_base], modelo_ref))[1]
    modelo = next(aprender(entrenamiento, modelo_ref))[1]
    detector_base = Detector(base, version="v4-reentrenado", umbral_inferior=max(0, corte_base - margen),
                             umbral_superior=corte_base)
    inferior = max(0, corte - margen)
    artefacto = {"formato": FORMATO_MODELO, "version": version, "modelo": modelo,
                 "umbral_inferior": inferior, "umbral_superior": corte}
    informe = {
        "version": version, "total_real_por_clase": dict(total_real), "objetivo_prueba_por_clase": objetivos,
        **recuentos,
        "prueba_real_por_clase": dict(Counter(m.etiqueta for m in evaluacion)),
        "entrenamiento_por_clase": dict(Counter(m.etiqueta for m in entrenamiento)),
        "entrenamiento_base_por_clase": dict(Counter(m.etiqueta for m in entrenamiento if m.id in ids_base)),
        "exclusiones": dict(Counter(motivos.values())), "duplicados_ampliacion": descartes,
        "calibracion_cruzada": {"muestras_por_clase": dict(Counter(int(e) for e in etiquetas)),
                               "v4_reentrenado": cuentas_base, candidato: cuentas_nuevas},
        "umbrales_alerta": {"v4_reentrenado": corte_base, candidato: corte},
        "sha256_archivos": {"catalogo": sha256((datos / "catalogo.csv").read_bytes()).hexdigest(),
                           "documentacion": sha256((datos / MANIFIESTO).read_bytes()).hexdigest(),
                           "particiones_v4": sha256((referencia / "particiones.csv").read_bytes()).hexdigest(),
                           **huellas_lotes},
    }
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
        informe["sha256_modelo"] = sha256(ruta_modelo.read_bytes()).hexdigest()
        (temporal / "evaluacion.json").write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with (temporal / "particiones.csv").open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, lineterminator="\n")
            escritor.writerow(("id", "particion", "etiqueta", "real_segun_origen", "grupo", "motivo",
                                "fuente", "url_procedencia"))
            for i, m in sorted(muestras.items()):
                particion = "prueba_real" if i in prueba else "entrenamiento" if i in por_grupo else "excluido"
                escritor.writerow((i, particion, m.etiqueta, int(i in reales), por_grupo.get(i, ""),
                                    motivos.get(i, ""), m.fuente, filas[i]["url_procedencia"]))
        for nombre in ("particiones.csv", "evaluacion.json", "modelo.joblib"):
            (temporal / nombre).replace(salida / nombre)
    print(json.dumps(informe, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=Path("datos"))
    parser.add_argument("--referencia", type=Path, default=Path("artefactos/v4"))
    parser.add_argument("--breachlab", action="store_true", help="Añade las variantes verificadas de BreachLab.")
    parser.add_argument("--codificaciones", action="store_true", help="Añade las codificaciones revisadas de CatBarks y LLMail.")
    parser.add_argument("--salida", type=Path, help="Destino de los artefactos del entrenamiento.")
    argumentos = parser.parse_args()
    ejecutar(argumentos.datos, argumentos.salida, argumentos.referencia,
             breachlab=argumentos.breachlab, codificaciones=argumentos.codificaciones)


if __name__ == "__main__":
    main()
