"""Ventana de revisión y autorización de Preclone."""

import tkinter as tk
from tkinter import font, ttk


FONDO = "#171d2a"
PANEL = "#20283a"
BORDE = "#39465d"
TEXTO = "#eef2fa"
SECUNDARIO = "#b9c5da"


def estado_dialogo(detalle: dict) -> tuple[str, str, bool]:
    alertas = detalle["alertas"]
    if alertas:
        titulo = "Se detectó 1 alerta" if alertas == 1 else f"Se detectaron {alertas} alertas"
        return titulo, "Preclone señaló instrucciones potencialmente manipuladoras.", True
    if not detalle["markdown_revisados"]:
        return "Sin archivos Markdown", "El commit revisado carece de archivos Markdown.", True
    if detalle["sin_identificar"]:
        return "Hay archivos sin clasificar", "Preclone no pudo clasificar todos los Markdown revisados.", True
    return "Sin alertas en los Markdown revisados", "", False


def etiqueta(padre, texto, *, color=TEXTO, fondo=FONDO, fuente="TkDefaultFont", ancho=0):
    return tk.Label(
        padre, text=texto, fg=color, bg=fondo, font=fuente, wraplength=ancho,
        anchor="w", justify="left", highlightthickness=0, padx=0, pady=0,
    )


def boton(padre, texto, accion, *, fondo=PANEL):
    control = tk.Button(
        padre, text=texto, command=accion, bg=fondo, fg=TEXTO,
        activebackground="#3b4962", activeforeground=TEXTO, relief="flat",
        highlightthickness=1, highlightbackground=BORDE, highlightcolor="#a6c4f2",
        padx=13, pady=6, takefocus=True,
    )

    def ejecutar(_):
        control.invoke()
        return "break"

    control.bind("<Return>", ejecutar)
    return control


def fila_evidencia(padre, evidencia, ancho):
    fila = tk.Frame(padre, bg=PANEL, highlightthickness=1, highlightbackground=BORDE)
    fila.pack(fill="x", pady=(0, 6))
    cabecera = tk.Frame(fila, bg=PANEL)
    cabecera.pack(fill="x", padx=12, pady=8)
    informacion = tk.Frame(cabecera, bg=PANEL)
    informacion.pack(side="left", fill="x", expand=True)
    etiqueta(informacion, evidencia["ruta"], fondo=PANEL, fuente="TkFixedFont", ancho=ancho - 250).pack(anchor="w")
    inicio, fin = evidencia["linea_inicio"], evidencia["linea_fin"]
    lineas = f"Línea {inicio}" if inicio == fin else f"Líneas {inicio} a {fin}"
    clasificacion = "Alerta" if evidencia["alerta"] else "Sin clasificar"
    etiqueta(informacion, f"{clasificacion} · {lineas}", color=SECUNDARIO, fondo=PANEL).pack(anchor="w")

    detalle = tk.Frame(fila, bg=PANEL)
    texto = tk.Text(
        detalle, height=5, width=1, wrap="char", bg=FONDO, fg=TEXTO,
        selectbackground="#40577a", font="TkFixedFont", padx=9, pady=7,
        borderwidth=0, highlightthickness=0,
    )
    texto.insert("1.0", evidencia["texto"])
    texto.configure(state="disabled")
    barra = ttk.Scrollbar(detalle, orient="vertical", command=texto.yview)
    texto.configure(yscrollcommand=barra.set)
    barra.pack(side="right", fill="y")
    texto.pack(side="left", fill="both", expand=True)

    def alternar():
        abierto = bool(detalle.winfo_manager())
        if abierto:
            detalle.pack_forget()
        else:
            detalle.pack(fill="x", padx=12, pady=(0, 9))
        ver.configure(text="Ver fragmento" if abierto else "Ocultar fragmento")

    ver = boton(cabecera, "Ver fragmento", alternar)
    ver.pack(side="right", padx=(8, 0), before=informacion)


def mostrar_dialogo(raiz, detalle: dict) -> bool:
    titulo, descripcion, precaucion = estado_dialogo(detalle)
    paleta = ("#2b251d", "#765d36", "#ffdaa0") if precaucion else ("#20312e", "#4b6d61", "#b8ebd0")
    fondo_estado, borde_estado, color_estado = paleta
    familia = font.nametofont("TkDefaultFont", root=raiz).actual("family")

    ancho_pantalla, alto_pantalla = raiz.winfo_screenwidth(), raiz.winfo_screenheight()
    ancho = min(760, ancho_pantalla - 48)
    raiz.title("Preclone")
    raiz.configure(bg=FONDO)
    raiz.attributes("-topmost", True)
    raiz.resizable(False, True)
    raiz.minsize(ancho, min(360, alto_pantalla - 100))

    aprobado = False

    def cerrar(aceptar=False):
        nonlocal aprobado
        aprobado = aceptar
        raiz.quit()

    raiz.protocol("WM_DELETE_WINDOW", cerrar)
    raiz.bind("<Escape>", lambda _: cerrar())

    pie = tk.Frame(raiz, bg="#151a26", highlightthickness=1, highlightbackground=BORDE)
    pie.pack(side="bottom", fill="x")
    accion = "Clonar de todas formas" if precaucion else "Clonar repositorio"
    clonar = boton(pie, accion, lambda: cerrar(True), fondo="#2b3a54" if not precaucion else PANEL)
    clonar.pack(side="right", padx=(0, 20), pady=13)
    cancelar = boton(pie, "Cancelar", cerrar, fondo="#323f58")
    cancelar.pack(side="right", padx=10, pady=13)
    nota = "Se clonará el commit revisado."
    etiqueta(pie, nota, color=SECUNDARIO, fondo="#151a26", ancho=max(100, ancho - 350)).pack(
        side="left", padx=(20, 0), pady=10,
    )

    vista = tk.Frame(raiz, bg=FONDO)
    vista.pack(fill="both", expand=True)
    vista.rowconfigure(0, weight=1)
    vista.columnconfigure(0, weight=1)
    lienzo = tk.Canvas(vista, bg=FONDO, borderwidth=0, highlightthickness=0)
    lienzo.grid(row=0, column=0, sticky="nsew")
    barra = ttk.Scrollbar(vista, orient="vertical", command=lienzo.yview)
    barra.grid(row=0, column=1, sticky="ns")
    barra.grid_remove()
    contenido = tk.Frame(lienzo, bg=FONDO, padx=25, pady=22)
    interior = lienzo.create_window(0, 0, anchor="nw", window=contenido)

    def actualizar_barra(inicio, fin):
        barra.set(inicio, fin)
        if float(inicio) == 0 and float(fin) == 1:
            barra.grid_remove()
        else:
            barra.grid()

    lienzo.configure(yscrollcommand=actualizar_barra)

    def actualizar_vista(_):
        lienzo.itemconfigure(interior, width=lienzo.winfo_width())
        lienzo.configure(scrollregion=lienzo.bbox("all"))

    lienzo.bind("<Configure>", actualizar_vista)
    contenido.bind("<Configure>", actualizar_vista)

    def desplazar(evento):
        if evento.widget.winfo_class() != "Text":
            arriba = evento.num == 4 or evento.delta > 0
            lienzo.yview_scroll(-1 if arriba else 1, "units")

    raiz.bind("<MouseWheel>", desplazar)
    if raiz.tk.call("tk", "windowingsystem") == "x11" and tk.TkVersion < 8.7:
        raiz.bind("<Button-4>", desplazar)
        raiz.bind("<Button-5>", desplazar)

    etiqueta(contenido, "Revisión previa a la clonación", fuente=(familia, 20, "bold"), ancho=ancho - 90).pack(anchor="w")
    etiqueta(contenido, detalle["repositorio"], color=SECUNDARIO, fuente="TkFixedFont", ancho=ancho - 90).pack(
        anchor="w", pady=(5, 17),
    )
    aviso = tk.Frame(contenido, bg=fondo_estado, highlightthickness=1, highlightbackground=borde_estado)
    aviso.pack(fill="x")
    icono = "!" if precaucion else "✓"
    etiqueta(aviso, icono, color=color_estado, fondo=fondo_estado, fuente=(familia, 15, "bold")).pack(
        side="left", anchor="n", padx=(13, 9), pady=10,
    )
    mensaje = tk.Frame(aviso, bg=fondo_estado)
    mensaje.pack(side="left", fill="x", expand=True, padx=(0, 13), pady=10)
    etiqueta(mensaje, titulo, color=color_estado, fondo=fondo_estado, fuente=(familia, 13, "bold"),
             ancho=ancho - 120).pack(anchor="w")
    if descripcion:
        etiqueta(mensaje, descripcion, fondo=fondo_estado, ancho=ancho - 120).pack(anchor="w", pady=(4, 0))

    metricas = tk.Frame(contenido, bg=FONDO)
    metricas.pack(fill="x", pady=(13, 17))
    for columna, (clave, nombre) in enumerate((
        ("markdown_revisados", "Markdown revisados"),
        ("alertas", "Archivos con alerta"),
        ("sin_identificar", "Archivos sin clasificar"),
    )):
        metricas.columnconfigure(columna, weight=1, uniform="metricas")
        tarjeta = tk.Frame(metricas, bg=PANEL, highlightthickness=1, highlightbackground=BORDE)
        tarjeta.grid(row=0, column=columna, sticky="nsew", padx=(0 if columna == 0 else 8, 0))
        color = color_estado if clave == "alertas" and detalle[clave] else TEXTO
        etiqueta(tarjeta, str(detalle[clave]), color=color, fondo=PANEL, fuente=(familia, 17, "bold")).pack(
            anchor="w", padx=10, pady=(7, 1),
        )
        etiqueta(tarjeta, nombre, color=SECUNDARIO, fondo=PANEL, ancho=(ancho - 145) // 3).pack(
            anchor="w", padx=10, pady=(0, 8),
        )

    if detalle["evidencias"]:
        visibles, total = len(detalle["evidencias"]), detalle["total_evidencias"]
        encabezado = "Archivo señalado" if total == 1 else "Archivos señalados"
        if visibles < total:
            encabezado += f" · {visibles} de {total}"
        etiqueta(contenido, encabezado, fuente=(familia, 10, "bold")).pack(anchor="w", pady=(0, 6))
        for evidencia in detalle["evidencias"]:
            fila_evidencia(contenido, evidencia, ancho)

    datos = tk.Frame(contenido, bg=FONDO)
    datos.pack(fill="x", pady=(7, 0))
    for fila, (clave, nombre) in enumerate((("commit", "Commit"), ("destino", "Destino"), ("modelo", "Modelo"))):
        etiqueta(datos, nombre, color=SECUNDARIO).grid(row=fila, column=0, sticky="nw", padx=(0, 13), pady=2)
        etiqueta(datos, detalle[clave], fuente="TkFixedFont", ancho=ancho - 145).grid(
            row=fila, column=1, sticky="nw", pady=2,
        )

    raiz.update_idletasks()
    alto = min(contenido.winfo_reqheight() + pie.winfo_reqheight(), alto_pantalla - 100)
    raiz.geometry(f"{ancho}x{alto}+{(ancho_pantalla - ancho) // 2}+{(alto_pantalla - alto) // 2}")
    raiz.deiconify()
    cancelar.focus_force()
    raiz.mainloop()
    return aprobado
