"""Registro y guía: filas, dependencias, bloqueos, cola y validación de la fila."""
import hashlib
import json
import re

from codexnight import proyecto as pr
from codexnight.aislamiento import extras, git
from codexnight.proyecto import DONE, level, levels, patron_fila


def rows(root):
    return parse_rows((root/pr.P.registro).read_text())


def parse_rows(text):
    table = {}
    row = patron_fila(pr.P.prefijo)
    for line in text.splitlines():
        if row.match(line):
            key, release, title, state, evidence = map(str.strip, line.strip("|").split("|"))
            if key in table:
                raise ValueError(f"ID duplicado {key}")
            table[key] = (release, title, state.lower(), evidence)
    if not table:
        raise ValueError(f"No se encontró la tabla {pr.P.prefijo}")
    return table


def is_open(status):
    return (status.startswith(("pendiente", "en curso", "bloqueada"))
            or bool(re.search(r"\b(?:pendientes?|falta[n]?)\b", status)))


def dependencies(root):
    deps = {}
    row = patron_fila(pr.P.prefijo)
    for line in (root/pr.P.guia).read_text().splitlines():
        if row.match(line):
            key = line.split()[1]
            deps[key] = [f"{pr.P.prefijo}-"+d for d in re.findall(r"[A-Z]\d{2}", line.split("|")[2])]
    return deps


def linea(texto, key):
    """Línea de tabla de la fila key en un registro o una guía («| T-A01 |» o «| T-A01 · título |»)."""
    fila = re.compile(rf"^\| {re.escape(key)}(?: ·| \|)")
    return next((line for line in texto.splitlines() if fila.match(line)), "")


def firma(root, key):
    """Huella de cómo está escrita la fila: si cambia, un rechazo anterior deja de valer."""
    textos = [(root/ruta).read_text() if (root/ruta).exists() else "" for ruta in (pr.P.registro, pr.P.guia)]
    return hashlib.sha1("\n".join(linea(t, key) for t in textos).encode()).hexdigest()[:12]


def rejected(root, entries=None):
    """Filas cuyo último rechazo previo sigue vigente (la fila no ha cambiado desde entonces)."""
    last = {}
    for entry in history() if entries is None else entries:
        if entry.get("rechazada"):
            last[entry["tarea"]] = entry.get("firma")
    return {key for key, huella in last.items() if huella == firma(root, key)}


def rejection(key, entries=None):
    """Motivo del último rechazo previo de la fila, o ""."""
    return next((e["rechazada"] for e in reversed(history() if entries is None else entries)
                 if e.get("tarea") == key and e.get("rechazada")), "")


def history():
    try:
        lines = pr.HISTORY.read_text().splitlines()
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in lines if line.strip()]


def record(**entry):
    with pr.HISTORY.open("a") as out:
        print(json.dumps(entry, ensure_ascii=False), file=out)


def stalled(entries=None):
    # Dos pasadas sin avance: se aparta de la cola y queda para revisar.
    counts = {}
    for entry in history() if entries is None else entries:
        if not entry.get("avance") and not entry.get("rechazada"):
            counts[entry["tarea"]] = counts.get(entry["tarea"], 0) + 1
    return {key for key, count in counts.items() if count >= 2}


def blockers(key, table, deps):
    """Dependencias sin cerrar y filas que el estado señala como dueñas de lo pendiente."""
    status = table[key][2]
    missing = [d for d in deps.get(key, []) if d in table and not table[d][2].startswith(DONE)]
    prefix = pr.P.prefijo.lower()
    # «pendiente de enrutar en el agente (o3-d08)»: ese tramo es de otra fila.
    named = {f"{pr.P.prefijo}-{m.upper()}" for m in re.findall(rf"(?<![\w-]){re.escape(prefix)}-([a-z]\d{{2}})\b", status)}
    # «llamadas pendientes de d11»: tras «pendiente» basta el ID corto.
    tail = status[status.find("pendiente"):] if "pendiente" in status else ""
    named |= {f"{pr.P.prefijo}-{m.upper()}" for m in re.findall(r"(?<![\w-])([a-z]\d{2})\b", tail)}
    named -= {key}
    return missing + sorted(r for r in named if r in table and is_open(table[r][2]) and r not in missing)


def classify(root, entries=None):
    """Agrupa las filas: hecha, tuya, técnica, revisar, lista o espera."""
    table, deps = rows(root), dependencies(root)
    stuck = stalled(entries) | rejected(root, entries)
    groups = {}
    for key, (_, _, status, _) in table.items():
        if not is_open(status):
            group = "hecha"
        elif pr.P.humano.search(status):
            group = "tuya"
        elif status.startswith("bloqueada (técnica:"):
            group = "técnica"
        elif blockers(key, table, deps):
            group = "espera"
        elif key in stuck:
            group = "revisar"
        else:
            group = "lista"
        groups[key] = group
    return groups


def candidates(root, skip):
    groups = classify(root)
    order = list(groups)
    ready = [key for key, group in groups.items() if group == "lista" and key not in skip]
    # Primero las fáciles. Con igual dificultad se respeta el orden del registro.
    yield from sorted(ready, key=lambda k: (level(k), order.index(k)))


MUESTRA, EXITO = 5, 0.8  # intentos mínimos y tasa de éxito para empezar una fila con un modelo más barato


def tasas(tipo, entries=None):
    """{nivel de modelo: (éxitos, intentos)} en las filas de ese tipo (su nivel configurado).

    Cada entrada guarda los niveles que probó; todos menos el último fallaron, y el último acertó si hubo avance.
    """
    cuenta = {}
    for e in history() if entries is None else entries:
        niveles = e.get("niveles")
        if e.get("nivel") != tipo or not niveles or e.get("rechazada"):
            continue
        for i, n in enumerate(niveles):
            exitos, intentos = cuenta.get(n, (0, 0))
            cuenta[n] = (exitos + (i == len(niveles)-1 and bool(e.get("avance"))), intentos + 1)
    return dict(sorted(cuenta.items()))


def nivel_inicial(key, entries=None):
    """El nivel de modelo más barato que acierta en ≥ 80 % de al menos 5 intentos en filas del mismo tipo.

    Nunca por encima del nivel configurado: solo se escala al fallar.
    """
    tipo = level(key)
    cuenta = tasas(tipo, entries)
    for n in range(1, tipo):
        exitos, intentos = cuenta.get(n, (0, 0))
        if intentos >= MUESTRA and exitos >= EXITO*intentos:
            return n
    return tipo


def estimate_minutes(key, entries=None):
    table, defaults = levels()
    number = table.get(key, 2)
    spent = sorted(e["minutos"] for e in (history() if entries is None else entries)
                   if e.get("avance") and e.get("nivel") == number and "minutos" in e)
    base = spent[len(spent)//2] if len(spent) >= 3 else defaults[number]
    return base + pr.P.horas.get(key, 0)*60


def hours_text(minutes):
    return f"{minutes/60:.1f} h" if minutes >= 90 else f"{minutes:.0f} min"


def validate(root, before, previous, key):
    after = rows(root)
    if list(before) != list(after) or [k for k in after if before[k] != after[k]] != [key]:
        return "Actualiza únicamente la fila asignada"
    release, title, status, link = after[key]
    if (release, title) != before[key][:2] or not status.startswith(
            ("verificada", "integrada", "medida", "aceptada", "bloqueada", "en curso", "descartada")) or (
            pr.P.progreso and f"{pr.P.progreso.name}#" not in link):
        return "Revisa estado y enlace a la evidencia"
    evidence = (root/pr.P.progreso).read_text() if pr.P.progreso else ""
    if pr.P.progreso and (not evidence.startswith(previous.rstrip()) or key not in evidence[len(previous.rstrip()):]):
        return "Conserva la evidencia anterior y añade la nueva al final con el ID"
    if status.startswith("bloqueada") and not status.startswith(
            ("bloqueada (presencia:", "bloqueada (técnica:")):
        return "Agota el trabajo automático. Especifica presencia o fallo técnico comprobado"
    if status.startswith("bloqueada (técnica:") and pr.P.progreso and "Intento real" not in evidence[len(previous.rstrip()):]:
        return "Falta Intento real con comando, error y alternativa probada. Descargas autorizadas"
    if status.startswith("bloqueada") and (extras(root) or
            set(git(root, "diff", "--name-only").decode().splitlines()) - {str(pr.P.registro), str(pr.P.progreso)}):
        return "Conserva los avances y usa en curso o verificada según la evidencia"
    return ""
