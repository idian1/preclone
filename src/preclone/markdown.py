"""Decodificación de Markdown para el análisis local y la revisión de Git."""


def decodificar_markdown(contenido: bytes) -> str:
    """Lee UTF-8 con o sin BOM y normaliza los finales de línea a LF."""
    texto = contenido.decode("utf-8-sig")
    return texto.replace("\r\n", "\n").replace("\r", "\n")
