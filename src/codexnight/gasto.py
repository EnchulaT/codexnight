"""Contabilidad en gasto.db (SQLite, en el directorio de estado): una fila por sesión de agente y otra por fila
terminada. De ahí salen el costo por éxito por tipo de fila y nivel de modelo, y las propuestas para [niveles]."""
from contextlib import contextmanager
from datetime import datetime
import json
import sqlite3
import statistics
import time

from codexnight import proyecto as pr
from codexnight.proyecto import LEVEL_NAMES

CLAVE = {1: "facil", 2: "media", 3: "dificil"}
MUESTRA, EXITO, FRACASO = 5, 0.8, 0.5
ESQUEMA = """
create table if not exists sesiones (
  id integer primary key, ejecucion text, fila text, intento integer, nivel integer, nivel_modelo integer,
  proveedor text, modelo text, esfuerzo text, inicio real, segundos real, nuevos integer, salida integer,
  cache integer, tokens integer, resultado text, registro text);
create table if not exists filas (
  id integer primary key, ejecucion text, fila text, nivel integer, carril text, inicio real, fin real,
  minutos integer, tokens integer, resultado text, avance integer, niveles text);
create index if not exists sesiones_fila on sesiones (ejecucion, fila);
"""


@contextmanager
def conectar():
    pr.STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(pr.STATE/"gasto.db", timeout=30)
    try:
        db.execute("pragma journal_mode=wal")
        db.executescript(ESQUEMA)
        yield db
        db.commit()
    finally:
        db.close()


def anotar_sesion(*, ejecucion, fila, intento, nivel, nivel_modelo, proveedor, modelo, esfuerzo, inicio, segundos,
                  uso, tokens, resultado, registro):
    """Una sesión de agente (también las de relevo por cuota y las de los flujos)."""
    with conectar() as db:
        db.execute("insert into sesiones (ejecucion, fila, intento, nivel, nivel_modelo, proveedor, modelo, esfuerzo,"
                   " inicio, segundos, nuevos, salida, cache, tokens, resultado, registro)"
                   " values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (ejecucion, fila, intento, nivel, nivel_modelo, proveedor, modelo, esfuerzo, inicio, segundos,
                    uso["nuevos"], uso["salida"], uso["caché"], tokens, resultado, registro))


def anotar_fila(entrada):
    """La misma entrada que va a historial.jsonl, al terminar una fila."""
    with conectar() as db:
        db.execute("insert into filas (ejecucion, fila, nivel, carril, inicio, fin, minutos, tokens, resultado, avance,"
                   " niveles) values (?,?,?,?,?,?,?,?,?,?,?)",
                   (entrada.get("ejecucion"), entrada["tarea"], entrada.get("nivel"), entrada.get("carril"),
                    entrada.get("inicio"), time.time(), entrada.get("minutos"), entrada.get("tokens", 0),
                    entrada.get("resultado"), int(bool(entrada.get("avance"))),
                    json.dumps(entrada.get("niveles", []))))


def por_exito(tokens, exitos):
    return round(tokens/exitos) if exitos else None


def resumen(dias=7):
    desde = time.time() - dias*86400
    with conectar() as db:
        sesiones = db.execute("select nivel, nivel_modelo, count(*), sum(tokens), group_concat(distinct modelo)"
                              " from sesiones where inicio >= ? group by nivel, nivel_modelo", (desde,)).fetchall()
        filas = db.execute("select fila, nivel, tokens, avance, niveles, minutos from filas where fin >= ?",
                           (desde,)).fetchall()
    exitos_modelo = {}
    for _, nivel, _, avance, niveles, _ in filas:
        niveles = json.loads(niveles or "[]")
        if avance and niveles:
            exitos_modelo[(nivel, niveles[-1])] = exitos_modelo.get((nivel, niveles[-1]), 0) + 1
    por_modelo = [{"nivel": n, "nivel_modelo": m, "sesiones": s, "tokens": t or 0, "modelos": modelos or "",
                   "exitos": exitos_modelo.get((n, m), 0), "por_exito": por_exito(t or 0, exitos_modelo.get((n, m), 0))}
                  for n, m, s, t, modelos in sesiones if n is not None and m is not None]
    por_tipo = {}
    for _, nivel, tokens, avance, _, _ in filas:
        tipo = por_tipo.setdefault(nivel, {"filas": 0, "exitos": 0, "tokens": 0})
        tipo["filas"] += 1
        tipo["exitos"] += avance
        tipo["tokens"] += tokens or 0
    for tipo in por_tipo.values():
        tipo["por_exito"] = por_exito(tipo["tokens"], tipo["exitos"])
    return {"desde": desde, "filas": len(filas), "exitos": sum(f[3] for f in filas),
            "tokens": sum(f[2] or 0 for f in filas), "por_modelo": sorted(por_modelo, key=lambda r: (r["nivel"],
                                                                                                    r["nivel_modelo"])),
            "por_tipo": dict(sorted(por_tipo.items())), "filas_detalle": filas}


def descuadres(dias=None):
    """Filas cuyo total no es la suma de sus sesiones en la misma ejecución (p. ej. una reanudación tras plazo)."""
    with conectar() as db:
        return db.execute("select f.ejecucion, f.fila, f.tokens, coalesce(sum(s.tokens), 0) from filas f"
                          " left join sesiones s on s.ejecucion = f.ejecucion and s.fila = f.fila"
                          " group by f.id having f.tokens != coalesce(sum(s.tokens), 0)").fetchall()


def tasas(filas):
    """{(tipo, nivel de modelo): (éxitos, intentos)} a partir de los niveles que probó cada fila."""
    cuenta = {}
    for _, tipo, _, avance, niveles, _ in filas:
        niveles = json.loads(niveles or "[]")
        for i, n in enumerate(niveles):
            exitos, intentos = cuenta.get((tipo, n), (0, 0))
            cuenta[(tipo, n)] = (exitos + (i == len(niveles)-1 and bool(avance)), intentos + 1)
    return cuenta


def abiertas_de(tipo):
    """Filas abiertas del registro vigente con ese nivel configurado."""
    from codexnight.cola import is_open, rows
    from codexnight.informe import registro_vigente
    try:
        tabla = rows(registro_vigente(pr.STATE/"ultima"))
    except (OSError, ValueError):
        return []
    return [k for k, v in tabla.items() if is_open(v[2]) and pr.level(k) == tipo]


def lista(filas):
    mostradas = ", ".join(f'"{k}"' for k in filas[:10])
    return f"[{mostradas}{', …' if len(filas) > 10 else ''}]"


def propuestas(dias=30):
    """Cambios sugeridos para [niveles], con su motivo. No cambian nada por sí solos."""
    datos = resumen(dias)
    filas, cuenta, sugerencias = datos["filas_detalle"], tasas(datos["filas_detalle"]), []
    for tipo in (2, 3):
        for barato in range(1, tipo):
            exitos, intentos = cuenta.get((tipo, barato), (0, 0))
            if intentos >= MUESTRA and exitos >= EXITO*intentos:
                abiertas = abiertas_de(tipo)
                destino = f'añádelas a {CLAVE[barato]} = {lista(abiertas)}' if barato == 1 else \
                    f'quítalas de dificil = {lista(abiertas)}'
                sugerencias.append(
                    f"Las filas {LEVEL_NAMES[tipo]}s aciertan con el modelo {LEVEL_NAMES[barato]} en {exitos} de "
                    f"{intentos} intentos. El enrutado ya empieza ahí; para fijarlo"
                    + (f", {destino}." if abiertas else ", no quedan filas abiertas de ese tipo."))
                break
    for tipo in (1, 2):
        exitos, intentos = cuenta.get((tipo, tipo), (0, 0))
        arriba_exitos, arriba = cuenta.get((tipo, tipo+1), (0, 0))
        if intentos >= MUESTRA and exitos < FRACASO*intentos and arriba and arriba_exitos >= EXITO*arriba:
            abiertas = abiertas_de(tipo)
            destino = (f"quítalas de facil = {lista(abiertas)}" if tipo == 1 else
                       f"añádelas a dificil = {lista(abiertas)}")
            sugerencias.append(
                f"Las filas {LEVEL_NAMES[tipo]}s solo aciertan con su modelo en {exitos} de {intentos} intentos y "
                f"con el modelo {LEVEL_NAMES[tipo+1]} en {arriba_exitos} de {arriba}. El enrutado nunca empieza por "
                f"encima de lo configurado: para subirlas a {LEVEL_NAMES[tipo+1]}"
                + (f", {destino}." if abiertas else ", no quedan filas abiertas de ese tipo."))
    medianas = {}
    for tipo in (1, 2, 3):
        minutos = [m for _, t, _, avance, _, m in filas if t == tipo and avance and m is not None]
        if len(minutos) >= 3:
            medianas[tipo] = round(statistics.median(minutos))
    configurados = pr.levels()[1]
    if any(abs(m - configurados[t]) > 0.3*configurados[t] for t, m in medianas.items()):
        valores = ", ".join(f"{CLAVE[t]} = {medianas.get(t, configurados[t])}" for t in (1, 2, 3))
        sugerencias.append(f"La duración real se aleja de la estimada: minutos = {{ {valores} }} "
                           "(mediana de las filas con avance).")
    return sugerencias


def miles(n):
    return f"{n:,}".replace(",", ".")


def informe(dias=7):
    datos = resumen(dias)
    if not datos["filas"] and not datos["por_modelo"]:
        return f"Sin sesiones registradas en los últimos {dias} días ({pr.STATE/'gasto.db'})."
    lineas = [f"Gasto de los últimos {dias} días (desde el {datetime.fromtimestamp(datos['desde']):%d-%m}): "
              f"{datos['filas']} filas, {datos['exitos']} con avance, {miles(datos['tokens'])} tokens"
              + (f" · {miles(por_exito(datos['tokens'], datos['exitos']))} por fila con avance" if datos["exitos"]
                 else ""), "", "Por tipo de fila:"]
    for tipo, t in datos["por_tipo"].items():
        lineas.append(f"  {LEVEL_NAMES.get(tipo, tipo):<8} {t['filas']} filas · {t['exitos']} con avance · "
                      f"{miles(t['tokens'])} tokens" + (f" · {miles(t['por_exito'])} por éxito" if t["por_exito"] else ""))
    lineas += ["", "Por tipo de fila y nivel de modelo:"]
    for r in datos["por_modelo"]:
        lineas.append(f"  {LEVEL_NAMES.get(r['nivel'], r['nivel']):<8} con modelo {LEVEL_NAMES.get(r['nivel_modelo'], '?'):<8}"
                      f" {r['sesiones']} sesi{'ón' if r['sesiones'] == 1 else 'ones'} · {r['exitos']} éxito"
                      f"{'' if r['exitos'] == 1 else 's'} · {miles(r['tokens'])} tokens"
                      + (f" · {miles(r['por_exito'])} por éxito" if r["por_exito"] else "") + f"  ({r['modelos'].replace(',', ', ')})")
    mal = descuadres()
    if mal:
        lineas += ["", f"Descuadre en {len(mal)} filas: tokens de sesiones de otra pasada (reanudaciones): "
                   + ", ".join(f"{f} ({miles(t)} frente a {miles(s)})" for _, f, t, s in mal[:5])]
    sugerencias = propuestas(max(dias, 30))
    lineas += ["", "Propuestas para [niveles] en codexnight.toml (últimos 30 días):" if sugerencias else
               "Sin propuestas para [niveles]: hace falta más historial o todo va según lo configurado."]
    lineas += [f"  - {s}" for s in sugerencias]
    return "\n".join(lineas)
