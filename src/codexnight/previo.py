"""Antes de gastar: comprobación previa sin modelo y paquete de contexto mínimo de cada fila."""
import re

from codexnight import proyecto as pr
from codexnight.cola import linea
from codexnight.proyecto import patron_fila

LIMITE_SECCION = 8000  # caracteres; una sección mayor se recorta a su introducción y las filas que importan
LIMITE_FIJA = 6000  # cada sección que siempre va (Contratos, Interfaces…)
# Señales de un criterio comprobable: una orden, una cifra, una comparación, otra fila o un verbo de resultado.
SENAL = re.compile(
    r"`[^`]+`|\d|[≥≤<>=]|\b[A-Z]\d{2}\b|"
    r"\b(?:pruebas?|tests?|pytest|falla[n]?|pasa[n]?|sale[n]? con|mide|medid[ao]s?|comprueba|verifica|demuestra|"
    r"reproduce|devuelve|rechaza|lanza|aparece|existe[n]?|error(?:es)?|igual(?:es)?|ningún|ninguna|sin)\b", re.I)
# Un criterio vago: vacío, de relleno o solo subjetivo.
VACIO = {"", "—", "-", "–", "…", "...", "?", "tbd", "todo", "pendiente", "por definir", "n/a"}
SUBJETIVO = re.compile(r"\b(?:mejor(?:es|a)?|bonit[ao]s?|bien|limpi[ao]s?|adecuad[ao]s?|correct[ao]s?|agradable|"
                       r"fluid[ao]s?|intuitiv[ao]s?|elegante|apropiad[ao]s?|buen[ao]?s?|más (?:rápid|clar|simple))",
                       re.I)


def vago(criterio):
    """Motivo si el criterio no deja comprobar la fila, o "" si sí."""
    limpio = criterio.strip().strip(".").strip()
    if limpio.lower() in VACIO:
        return "sin criterio"
    if pr.P.criterio:
        return "" if pr.P.criterio.search(criterio) else "el criterio no cumple [contexto] criterio"
    if SENAL.search(criterio):
        return ""
    palabras = len(re.findall(r"\w+", criterio))
    if SUBJETIVO.search(criterio) and palabras < 8:  # en un criterio largo, «mejor» suele ser parte de algo medible
        return "criterio subjetivo"
    if palabras < 4:
        return "criterio demasiado corto"
    return ""


RUTA = re.compile(r"`([\w.\-/]+(?:/|\.\w{1,6}))`")


def leer(root, ruta):
    try:
        return (root/ruta).read_text()
    except (FileNotFoundError, IsADirectoryError):
        return ""


def secciones(texto):
    """[(nivel, título, inicio, fin)] con fin la línea donde empieza la siguiente sección de igual o mayor rango."""
    lineas = texto.splitlines()
    cabeceras, bloque = [], False
    for i, line in enumerate(lineas):
        if line.startswith("```"):
            bloque = not bloque
        m = None if bloque else re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            cabeceras.append((len(m.group(1)), m.group(2).strip(), i))
    resultado = []
    for n, (nivel, titulo, inicio) in enumerate(cabeceras):
        fin = next((i for nv, _, i in cabeceras[n+1:] if nv <= nivel), len(lineas))
        resultado.append((nivel, titulo, inicio, fin))
    return resultado


def celdas(fila):
    return [c.strip() for c in fila.strip().strip("|").split("|")]


def comprobar(root, key):
    """Motivo para no gastar en la fila, o "" si está bien formada y tiene un criterio verificable."""
    fila = linea(leer(root, pr.P.guia), key)
    if not fila:
        return f"la fila no está en la guía ({pr.P.guia}): añade «| {key} · título | dependencias | qué | criterio |»"
    criterio = criterio_de(root, key)
    motivo = vago(criterio)
    if motivo:
        return (f"{motivo}, no verificable («{criterio[:80]}»): di qué prueba, orden o medida demuestra que "
                "está hecha")
    return ""


def criterio_de(root, key):
    """Columna de criterio de la fila en la guía (o la fila entera si no tiene cuatro columnas)."""
    partes = celdas(linea(leer(root, pr.P.guia), key))
    return partes[-1] if len(partes) >= 4 else " ".join(partes[1:])


def recortar(lineas, key, deps):
    """Introducción de una sección enorme, la cabecera de su tabla, la fila y las filas de sus dependencias."""
    tabla = next((i for i, line in enumerate(lineas) if line.startswith("|")), len(lineas))
    intro = "\n".join(lineas[:tabla])[:3000]
    claves = (key, *deps)
    filas = [line for line in lineas if line.startswith("|") and any(linea(line, k) for k in claves)]
    cabecera = lineas[tabla:tabla+2] if tabla < len(lineas) else []
    return "\n".join([intro, "", *cabecera, *filas])


def paquete(p, root, key):
    """La fila, su sección de la guía, las secciones fijas y el estado de sus dependencias."""
    guia = leer(root, p.guia)
    registro = leer(root, p.registro)
    lineas = guia.splitlines()
    fila = linea(guia, key)
    partes = [f"Fila en {p.registro}:\n{linea(registro, key) or '(no encontrada)'}"]
    deps = [f"{p.prefijo}-{d}" for d in re.findall(r"[A-Z]\d{2}", celdas(fila)[1])] if len(celdas(fila)) > 1 else []
    patron = patron_fila(p.prefijo)
    tabla = {c[0]: c for c in (celdas(line) for line in registro.splitlines() if patron.match(line)) if len(c) >= 4}
    propia = None
    if fila:
        n = lineas.index(fila)
        todas = secciones(guia)
        propia = max((s for s in todas if s[2] <= n < s[3]), key=lambda s: s[2], default=None)
        inicio, fin = (propia[2], propia[3]) if propia else (max(0, n-20), min(len(lineas), n+1))
        texto = "\n".join(lineas[inicio:fin]).strip()
        if len(texto) > LIMITE_SECCION:
            texto = recortar(lineas[inicio:fin], key, deps)
        padres = [s[1] for s in todas if propia and s[2] < propia[2] < s[3] and s[0] < propia[0]]
        donde = " › ".join(padres) + " › " if padres else ""
        partes.append(f"Su sección en {p.guia} ({donde}{propia[1] if propia else 'sin título'}):\n{texto}")
    else:
        partes.append(f"No está en {p.guia}: busca allí su sección.")
    for nivel, titulo, inicio, fin in secciones(guia):
        if any(s.lower() in titulo.lower() for s in p.secciones) and (nivel, titulo, inicio, fin) != propia:
            partes.append("\n".join(lineas[inicio:fin]).strip()[:LIMITE_FIJA])
    if deps:
        estados = [f"{d} ({tabla[d][2]}): {tabla[d][3]}" for d in deps if d in tabla]
        partes.append("Dependencias: " + "; ".join(estados))
    faltan = sorted({r for r in RUTA.findall(fila) if not (root/r).exists()})
    if faltan:
        partes.append("Archivos citados en la fila que no existen todavía: " + ", ".join(faltan))
    return "\n\n".join(partes)


def medida(p, key):
    """(antes, ahora) en caracteres de lo que lee el agente para empezar la fila.

    Antes: el prompt, AGENTS.md, la guía entera y su línea del registro. Ahora: el prompt con el paquete y AGENTS.md.
    """
    from codexnight.proveedores import armar_prompt
    agentes = leer(p.raiz, "AGENTS.md")
    antes = len(armar_prompt(p, key, "", contexto=False)) + len(agentes) + len(leer(p.raiz, p.guia)) + \
        len(linea(leer(p.raiz, p.registro), key))
    ahora = len(armar_prompt(p, key, "")) + len(agentes)
    return antes, ahora
