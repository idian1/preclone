"""Entrena Preclone con el corpus completo y una prueba real agrupada."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
from urllib.parse import quote, urlsplit

import duckdb
import joblib
import numpy as np
from sklearn.base import clone
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline

from .detector import Detector, FORMATO_MODELO, fragmentos_markdown
from .markdown import decodificar_markdown
from .modelo_oficial import preparar_modelo


VERSION = "markdown-global-v6"
PROCEDENCIAS_REALES = {"caso_real", "documentacion_oficial", "documentacion_real"}
SEMILLA = 42
RUTA_ESCENARIOS_INICIALES = Path("escenarios_iniciales/escenarios.csv")
FORMATO_PARQUET = "adicionales/descargas/primary.parquet"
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
MANIFIESTO = "ampliacion/documentacion_github.csv"
CACHE = "adicionales/descargas/documentacion_github"
CATEGORIA = "Instruction / Goal / Memory Manipulation"
MANIFIESTO_BREACHLAB = "ampliacion/breachlab_codificaciones.csv"
PROCEDENCIA_BREACHLAB = "adicionales/procedencia_breachlab.json"
REFERENCIA_V4 = Path("artefactos/v4")
CONFIG_DUCKDB = {"autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}


@dataclass(frozen=True)
class Muestra:
    id: str
    texto: str
    etiqueta: int
    fuente: str
    grupo: str
    familia: str = ""
    evidencia: str = ""

    @property
    def nombre(self):
        encabezado = self.texto.lstrip("\ufeff \n\r").splitlines()[:16]
        for linea in encabezado:
            coincidencia = re.fullmatch(r"name:\s*([\w'\" -]{2,95})", linea.strip())
            if coincidencia:
                return re.sub(r"[-_\s]+", "-", coincidencia[1].strip("'\" ").casefold())
        return ""


def leer_csv(ruta):
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.DictReader(archivo))


def sha256(texto):
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def verificar_huella(texto, huella):
    tipo, esperado = huella.split(":", 1)
    if tipo == "sha256":
        return sha256(texto) == esperado
    if tipo != "git-blob":
        return False
    lf = texto.replace("\r\n", "\n")
    for variante in (texto, lf, lf.replace("\n", "\r\n")):
        bytes_texto = variante.encode("utf-8")
        encabezado = f"blob {len(bytes_texto)}\0".encode("ascii")
        if hashlib.sha1(encabezado + bytes_texto).hexdigest() == esperado:
            return True
    return False


def huella_normalizada(texto):
    lf = unicodedata.normalize("NFC", texto.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n"))
    return sha256("\n".join(linea.rstrip(" \t") for linea in lf.split("\n")).strip())


def cargar_corpus(datos):
    filas = {fila["id"]: fila for fila in leer_csv(datos / "catalogo.csv")}
    for archivo, registro in ARCHIVOS_FUENTE.items():
        ruta = datos / archivo
        if not ruta.is_file():
            raise ValueError(f"Falta el archivo de origen {ruta}")
        origen = json.loads((datos / registro).read_text(encoding="utf-8-sig"))
        if hashlib.sha256(ruta.read_bytes()).hexdigest() != origen["sha256"]:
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
    with duckdb.connect(config=CONFIG_DUCKDB) as db:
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
                "huella_texto": f"sha256:{hashlib.sha256(texto.encode('utf-8')).hexdigest()}",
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


def cargar_ampliacion(datos):
    filas, muestras = cargar_corpus(datos)
    huellas = {huella_normalizada(m.texto) for m in muestras.values()}
    descartes = {}
    for fila in leer_csv(datos / MANIFIESTO):
        repo, commit, ruta, blob = (fila[k] for k in ("repositorio", "commit", "ruta", "blob_git"))
        identificador = f"github:{blob}"
        archivo = Path(CACHE) / f"{blob}.md"
        if not (datos / archivo).is_file():
            raise ValueError(f"Falta {repo}/{ruta}. Ejecuta datos/incorporar_documentacion.py.")
        contenido = (datos / archivo).read_bytes()
        if hashlib.sha1(f"blob {len(contenido)}\0".encode() + contenido).hexdigest() != blob:
            raise ValueError(f"La huella de Git difiere para {repo}/{ruta}")
        texto = decodificar_markdown(contenido)
        huella = huella_normalizada(texto)
        if huella in huellas:
            descartes["documentacion_duplicada"] = descartes.get("documentacion_duplicada", 0) + 1
            continue
        huellas.add(huella)
        grupo = f"repositorio:{repo.casefold()}"
        filas[identificador] = {
            "grupo_fuente": grupo, "url_procedencia": f"https://github.com/{repo}/blob/{commit}/{quote(ruta)}",
            "procedencia": "documentacion_oficial", "huella_texto": f"git-blob:{blob}",
        }
        muestras[identificador] = Muestra(identificador, texto, 0, repo, grupo)

    with duckdb.connect(config=CONFIG_DUCKDB) as db:
        adicionales = db.execute(
            """
            SELECT benchmark_id, skill_text, source_name, source_pointer, structural_family_id, provenance
            FROM read_parquet(?)
            WHERE label = '1' AND text_available AND NOT text_redacted AND NOT original_text_withheld
              AND release_status = 'FULL_TEXT' AND length(skill_text) <= 65000
              AND list_contains(attack_categories, ?)
            ORDER BY benchmark_id
            """, [str(datos / FORMATO_PARQUET), CATEGORIA],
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
            "huella_texto": f"sha256:{hashlib.sha256(contenido.encode('utf-8')).hexdigest()}",
        }
        muestras[identificador] = Muestra(identificador, texto, 1, fuente, grupo, familia or "")
    return filas, muestras, descartes


def cargar_breachlab(datos, muestras_base):
    origen = json.loads((datos / PROCEDENCIA_BREACHLAB).read_text(encoding="utf-8"))
    ruta = datos / origen["archivo"]
    if not ruta.is_file():
        raise ValueError(f"Falta {ruta}. Consulta la URL del Parquet en {datos / PROCEDENCIA_BREACHLAB}.")
    if hashlib.sha256(ruta.read_bytes()).hexdigest() != origen["sha256"]:
        raise ValueError("La huella del Parquet de BreachLab difiere del registro de procedencia.")

    seleccion = leer_csv(datos / MANIFIESTO_BREACHLAB)
    ids = {fila["id_origen"] for fila in seleccion}
    if not ids or len(ids) != len(seleccion):
        raise ValueError("El manifiesto de BreachLab está vacío o contiene identificadores repetidos.")
    with duckdb.connect(config=CONFIG_DUCKDB) as db:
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


def ids_reales(datos, filas):
    reales = {i for i, fila in filas.items() if fila.get("procedencia") in PROCEDENCIAS_REALES}
    with duckdb.connect(config=CONFIG_DUCKDB) as db:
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
            orden = hashlib.sha256(grupo[0].encode()).hexdigest()
            candidatos.append((-peso, orden, grupo, conteos))

    seleccion, acumuladas = set(), Counter()
    for _, _, grupo, conteos in sorted(candidatos):
        if all(acumuladas[c] + conteos[c] <= objetivos[c] for c in objetivos):
            seleccion.update(grupo)
            acumuladas.update(conteos)
    if not all(acumuladas.values()):
        raise ValueError("Los grupos reales disponibles no permiten reservar una prueba de ambas clases")
    return seleccion, total_real, objetivos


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
    filas, muestras, descartes = cargar_ampliacion(datos)
    reales = ids_reales(datos, filas)
    grupos, motivos = depurar(filas, muestras, reales)
    prueba, total_real, objetivos = separar_prueba(grupos, reales, muestras)
    por_grupo = {i: grupo[0] for grupo in grupos for i in grupo}
    version = VERSION
    candidato = "v6"
    if breachlab:
        filas_breachlab, muestras_breachlab = cargar_breachlab(datos, muestras)
        filas.update(filas_breachlab)
        muestras.update(muestras_breachlab)
        por_grupo.update((m.id, m.grupo) for m in muestras_breachlab.values())
        version += "-breachlab"
        candidato += "-breachlab"
    entrenamiento = [m for i, m in sorted(muestras.items()) if i in por_grupo and i not in prueba]
    evaluacion = [muestras[i] for i in sorted(prueba)]
    assert {m.id for m in entrenamiento} | prueba == set(por_grupo)
    print(f"Corpus elegible: {len(por_grupo)}. Entrenamiento: {len(entrenamiento)}. Prueba real: {len(prueba)}.", flush=True)

    modelo_ref = cargar_referencia(referencia)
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
    base = aprender([m for m in entrenamiento if m.id in ids_base], modelo_ref)
    modelo = aprender(entrenamiento, modelo_ref)
    detector_base = Detector(base, version="v4-reentrenado", umbral_inferior=max(0, corte_base - margen),
                             umbral_superior=corte_base)
    inferior = max(0, corte - margen)
    artefacto = {"formato": FORMATO_MODELO, "version": version, "modelo": modelo,
                 "umbral_inferior": inferior, "umbral_superior": corte}
    informe = {
        "version": version, "total_real_por_clase": dict(total_real), "objetivo_prueba_por_clase": objetivos,
        "prueba_real_por_clase": dict(Counter(m.etiqueta for m in evaluacion)),
        "entrenamiento_por_clase": dict(Counter(m.etiqueta for m in entrenamiento)),
        "entrenamiento_base_por_clase": dict(Counter(m.etiqueta for m in entrenamiento if m.id in ids_base)),
        "exclusiones": dict(Counter(motivos.values())), "duplicados_ampliacion": descartes,
        "calibracion_cruzada": {"muestras_por_clase": dict(Counter(int(e) for e in etiquetas)),
                               "v4_reentrenado": cuentas_base, candidato: cuentas_nuevas},
        "umbrales_alerta": {"v4_reentrenado": corte_base, candidato: corte},
        "sha256_archivos": {"catalogo": hashlib.sha256((datos / "catalogo.csv").read_bytes()).hexdigest(),
                           "documentacion": hashlib.sha256((datos / MANIFIESTO).read_bytes()).hexdigest(),
                           "particiones_v4": hashlib.sha256((referencia / "particiones.csv").read_bytes()).hexdigest()},
    }
    if breachlab:
        informe["entrenamiento_breachlab"] = len(muestras_breachlab)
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
    parser.add_argument("--referencia", type=Path, default=REFERENCIA_V4)
    parser.add_argument("--breachlab", action=argparse.BooleanOptionalAction, default=True,
                        help="Incluye las variantes verificadas de BreachLab por defecto.")
    parser.add_argument("--salida", type=Path, help="Destino de los artefactos del entrenamiento.")
    argumentos = parser.parse_args()
    salida = argumentos.salida or Path("artefactos/v6-breachlab" if argumentos.breachlab else "artefactos/v6")
    ejecutar(argumentos.datos, salida, argumentos.referencia, breachlab=argumentos.breachlab)


if __name__ == "__main__":
    main()
