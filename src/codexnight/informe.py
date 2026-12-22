"""Salida para la usuaria: status, plan, yo, eventos y notificaciones."""
from datetime import datetime, timedelta
import json
import re
import subprocess as sp
import sys
import time

from codexnight import proyecto as pr
from codexnight.aislamiento import git
from codexnight.cola import candidates, classify, dependencies, estimate_minutes, history, hours_text, rejection, rows
from codexnight.proveedores import claude_model, codex_choice, parse_usage, weighted
from codexnight.proyecto import DONE, LEVEL_NAMES, level


def overview(root, entries=None):
    groups = classify(root, entries)
    total = len(groups)
    count = {name: [k for k, g in groups.items() if g == name]
             for name in ("hecha", "lista", "espera", "tuya", "técnica", "revisar")}
    done = len(count["hecha"])
    table = rows(root)
    # Avance ponderado: una fila medida o verificada a la que le falta un tramo vale 3/4.
    partial = [k for k, g in groups.items() if g != "hecha" and table[k][2].startswith(DONE)]
    started = [k for k, g in groups.items() if g != "hecha" and table[k][2].startswith("en curso")]
    score = (done + .75*len(partial) + .4*len(started)) / total
    full, half = round(20*done/total), round(20*score) - round(20*done/total)
    bar = "█"*full + "▓"*half + "░"*(20-full-half)
    print(f"Progreso  {bar}  avance {100*score:.0f} % · {done} cerradas · {len(partial)} con un tramo"
          f" pendiente · {len(started)} en curso · de {total}")
    recent = [e for e in (history() if entries is None else entries)
              if e.get("avance") and e.get("inicio", 0) > time.time()-86400]
    if recent:
        print(f"Últimas 24 h: {len(recent)} filas avanzaron ({' '.join(e['tarea'] for e in recent[-8:])})")
    ready = count["lista"]
    by_level = " · ".join(f"{LEVEL_NAMES[n]} {sum(level(k) == n for k in ready)}" for n in LEVEL_NAMES)
    ready_min = sum(estimate_minutes(k, entries) for k in ready)
    wait_min = sum(estimate_minutes(k, entries) for k in count["espera"])
    print(f"  Listas para el agente   {len(ready):2}  ({by_level}) ≈ {hours_text(ready_min)}")
    print(f"  Esperan dependencias    {len(count['espera']):2}  ≈ {hours_text(wait_min)}")
    print(f"  Te necesitan a ti       {len(count['tuya']):2}  → codexnight yo")
    if count["técnica"]:
        print(f"  Bloqueo técnico         {len(count['técnica']):2}  {' '.join(count['técnica'])}")
    if count["revisar"]:
        print(f"  Para revisar            {len(count['revisar']):2}  {' '.join(count['revisar'])}"
              " (dos pasadas sin avance)")
    print(f"Trabajo automático restante ≈ {hours_text(ready_min+wait_min)} de agente")
    nxt = list(candidates(root, set()))[:5]
    if nxt:
        print("Siguientes", " · ".join(f"{k} {LEVEL_NAMES[level(k)]} ~{hours_text(estimate_minutes(k, entries))}"
                                       for k in nxt))
    return groups


def notify(message):
    try:
        sp.run(["notify-send", "-a", "codexnight", "codexnight", message], timeout=10,
               stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    except (OSError, sp.TimeoutExpired):
        pass


def quotas(report):
    """Cuotas agotadas todavía vigentes, leídas del informe."""
    now = datetime.now()
    found = {}
    for line in report.read_text().splitlines() if report.exists() else []:
        hit = re.match(r"(\S+ \S+) (?:\[\w+\] )?Cuota agotada de (\w+)\. Nuevo intento disponible en (\d+) s", line)
        if hit:
            found[hit[2]] = datetime.strptime(hit[1], "%Y-%m-%d %H:%M:%S") + timedelta(seconds=int(hit[3]))
    return {k: v for k, v in found.items() if v > now}


def lane_states(folder):
    states = {}
    for path in sorted((folder/"carriles").glob("*/estado.json")):
        try:
            states[path.parent.name] = json.loads(path.read_text())
        except ValueError:
            pass
    return states


def copy_ready(root):
    # Mientras se arma la copia hay archivos sin commit base.
    return (root/pr.P.registro).exists() and sp.run(["git", "rev-parse", "-q", "--verify", "base"], cwd=root,
                                           capture_output=True).returncode == 0


def registro_vigente(folder):
    """La copia de una ejecución si sirve para el plan actual; si no (copia a medias o de otro
    plan, por ejemplo tras cambiar el prefijo), la raíz del proyecto."""
    root = folder/"repo"
    if copy_ready(root):
        try:
            rows(root)
            dependencies(root)
            return root
        except (ValueError, OSError):
            pass
    return pr.P.raiz


LANE_LABEL = {"codex": "Agente 1", "claude": "Agente 2"}


def etiqueta_carril(nombre):
    """codex → Agente 1, claude → Agente 2, claude-2 → Agente 3 (los extra siguen la cuenta)."""
    if nombre in LANE_LABEL:
        return LANE_LABEL[nombre]
    base, _, numero = nombre.partition("-")
    return f"Agente {int(numero) + 1}" if base == "claude" and numero.isdigit() else nombre
PHASE_TEXT = {"sesión": "trabajando", "pytest": "corriendo todas las pruebas", "integrando":
              "juntando su trabajo con lo ya terminado", "preparando": "preparándose",
              "esperando cuota": "esperando que vuelva la cuota"}


def bold(text):
    return f"\033[1m{text}\033[0m" if sys.stdout.isatty() else text


def friendly_model(model):
    """«claude-sonnet-5-5 medium» → «Claude Sonnet»; «gpt-6.2-sol high» → «Codex gpt-6.2-sol»."""
    name = model.split()[0] if model else ""
    if name.startswith("claude-"):
        return "Claude " + name.split("-")[1].capitalize()
    return f"Codex {name}" if name else ""


def ago(stamp):
    return hours_text(max(0, time.time()-stamp)/60) if stamp else ""


def friendly_event(line, titles):
    """Traduce una línea del informe a una frase corta, o None si es ruido interno."""
    clock, text = line[11:16], line[20:]
    lane = re.match(r"\[([\w-]+)\] ", text)
    who = etiqueta_carril(lane[1]).split(" (")[0] if lane else ""
    text = text[lane.end():] if lane else text
    name = lambda key: f"{key} {titles.get(key, '')}".strip()
    k = re.escape(pr.P.prefijo) + r"-\w+"
    rules = [
        (rf"({k}) intento (\d+) · \w+ · (\S+ \S+) ·", lambda m: f"{who} empezó {name(m[1])}"
         + (f" (intento {m[2]})" if m[2] != "1" else "") + f" con {friendly_model(m[3])}"),
        (r"Cuota agotada de (\w+)\. Nuevo intento disponible en (\d+) s",
         lambda m: f"{m[1].capitalize()} se quedó sin cuota hasta las "
                   f"{datetime.strptime(line[:19], '%Y-%m-%d %H:%M:%S')+timedelta(seconds=int(m[2])):%H:%M};"
                   " sigue con el otro proveedor"),
        (r"Ambas cuotas agotadas", lambda m: "Codex y Claude sin cuota: espera a que vuelva una"),
        (rf"({k}) comprobando pytest sobre lo integrado", lambda m: f"{who} prueba {m[1]} junto con lo ya terminado"),
        (rf"({k}) comprobando pytest", lambda m: f"{who} corre todas las pruebas de {m[1]}"),
        (r"(\d+) passed", lambda m: f"{who}: pruebas bien ({m[1]} pasaron)"),
        (r"pytest salió con", lambda m: f"{who}: falló una prueba; la repite por si fue casualidad"),
        (r"Reintentando solo pytest", lambda m: None),
        (rf"({k}) sin validar · (.*)", lambda m: f"{who}: {m[1]} no pasó la revisión ({m[2][:70]}); lo corrige"),
        (rf"({k}) apartada", lambda m: f"{who} apartó {name(m[1])} tras tres intentos fallidos"),
        (rf"({k}) no se pudo integrar", lambda m: f"{who}: {m[1]} chocó con otro trabajo; lo rehace encima"),
        (r"Espera a que termine una medición", lambda m: f"{who} espera a que el otro termine de medir"),
        (rf"({k}) diferida", lambda m: f"{m[1]} queda para otro ciclo: no alcanza el tiempo para medir"),
        (r"Arrastradas (\d+) tareas", lambda m: f"Retomó {m[1]} filas ya terminadas del ciclo anterior"),
        (rf"Arrastrado el avance sin validar de ({k})", lambda m: f"{who} retoma {m[1]} donde quedó"),
        (rf"No se pudo arrastrar el avance sin validar de ({k})",
         lambda m: f"{m[1]} empieza de nuevo: su avance anterior ya no encaja"),
        (r"Sin más filas", lambda m: "No quedan filas para los agentes: lo que falta te necesita a ti"),
        (r"Plazo del ciclo cumplido", lambda m: "Terminó el ciclo de 9 h; el siguiente sigue donde quedó"),
        (r"Ciclo terminado", lambda m: "Empieza un ciclo nuevo con lo último del proyecto"),
        (r"Límite de", lambda m: "Se alcanzó el límite fijado de tiempo, tokens o tareas"),
        (rf"({k}) (\S.*) · [0-9a-f]{{7}}$", lambda m: f"✓ {who} terminó {name(m[1])}: {m[2]}"),
        (r"Error", lambda m: f"Error: {text[:110]}"),
    ]
    for pattern, render in rules:
        hit = re.search(pattern, text)
        if hit:
            sentence = render(hit)
            return f"{clock}  {sentence}" if sentence else None
    return None  # Detalles internos: grafo, tokens, rutas. Están en codexnight log.


def show_status(current, active, relay):
    if not current.exists():
        print("codexnight no ha trabajado todavía. Empieza con: codexnight")
        return
    folder = current.resolve()
    report = folder/"informe.txt"
    mode = {}
    if (folder/"modo.json").exists():
        mode = json.loads((folder/"modo.json").read_text())
    started = datetime.fromtimestamp(mode["inicio"]).strftime("%H:%M") if mode.get("inicio") else ""
    if active:
        until = "sigue hasta que solo quede lo tuyo" if mode.get("continuo") else \
            f"hasta las {datetime.fromtimestamp(mode['inicio']+mode['horas']*3600):%H:%M}" if mode else ""
        print(bold("codexnight está trabajando") + (f" · desde las {started}" if started else "")
              + (f" · {until}" if until else ""))
    else:
        print(bold("codexnight está detenido") + " · para seguir: codexnight")
    if relay:
        print("Además sigue activo el relevo de una ejecución anterior")
    if (pr.STATE/"pausa").exists():
        print("En pausa: los agentes terminan lo que tienen y no empiezan filas nuevas")
    root = folder/"repo"
    plan_root = registro_vigente(folder)
    try:
        titles = {k: v[1] for k, v in rows(plan_root).items()}
    except (KeyError, ValueError, OSError):
        titles = {}

    if active:
        print("\n" + bold("Ahora"))
        states = lane_states(folder)
        if not states:
            print("  Preparando las copias del proyecto…")
        for name, state in states.items():
            label = f"  {etiqueta_carril(name):<10} "
            key = state.get("tarea")
            phase = state.get("fase", "libre")
            if phase == "sin tarea":
                print(f"{label}sin tarea ({ago(state.get('desde'))}): {state.get('motivo', '')}")
            elif not key:
                print(f"{label}{'sin tarea' if phase == 'libre' else phase}")
            else:
                level_text = state.get("nivel", "")
                print(f"{label}{key} {titles.get(key, '')} · {level_text}"
)
                doing = PHASE_TEXT.get(phase, phase)
                model = friendly_model(state.get("modelo", ""))
                attempt = state.get("intento", 1)
                print(" "*13 + f"{doing}" + (f" con {model}" if model else "")
                      + (f" · intento {attempt} de 3" if attempt > 1 else "")
                      + f" · lleva {ago(state.get('inicio'))} en esta fila")
        for provider, until in quotas(report).items():
            print(f"  {provider.capitalize()} no tiene cuota hasta las {until:%H:%M}; mientras, los agentes usan "
                  + ("Claude" if provider == "codex" else "Codex"))

    if active and not copy_ready(root):
        print("\nPreparando la copia del proyecto…")
        return
    try:
        groups = classify(plan_root)
        table = rows(plan_root)
    except (KeyError, ValueError, OSError):
        print("\nUn agente está guardando su trabajo en este momento; vuelve a mirar en unos segundos.")
        return
    total = len(groups)
    done = [k for k, g in groups.items() if g == "hecha"]
    partial = [k for k, g in groups.items() if g != "hecha" and table[k][2].startswith(DONE)]
    begun = [k for k, g in groups.items() if g != "hecha" and table[k][2].startswith("en curso")]
    rest = total - len(done) - len(partial) - len(begun)
    score = (len(done) + .75*len(partial) + .4*len(begun)) / total
    full, half = round(20*len(done)/total), round(20*score) - round(20*len(done)/total)
    print("\n" + bold("Avance del plan") + f"  {'█'*full}{'▓'*half}{'░'*(20-full-half)}  {100*score:.0f} %")
    print(f"  {len(done)} terminadas · {len(partial)} casi (les falta un paso) · {len(begun)} en curso"
          f" · {rest} sin empezar · de {total}")
    recent = [e for e in history() if e.get("avance") and e.get("inicio", 0) > time.time()-86400]
    if recent:
        names = list(dict.fromkeys(e["tarea"] for e in recent))
        print(f"  Últimas 24 h avanzaron {len(names)}: {', '.join(names[-8:])}")

    ready = [k for k, g in groups.items() if g == "lista"]
    waiting = [k for k, g in groups.items() if g == "espera"]
    mine = [k for k, g in groups.items() if g == "tuya"]
    blocked = [k for k, g in groups.items() if g in ("técnica", "revisar")]
    ready_min = sum(estimate_minutes(k) for k in ready)
    wait_min = sum(estimate_minutes(k) for k in waiting)
    print("\n" + bold("Qué falta"))
    print(f"  {len(ready):2} listas para los agentes            ≈ {hours_text(ready_min)}")
    print(f"  {len(waiting):2} esperan a que termine otra fila    ≈ {hours_text(wait_min)}")
    print(f"  {len(mine):2} necesitan que hagas algo tú       → codexnight yo")
    if blocked:
        print(f"  {len(blocked):2} trabadas, para revisar contigo     → codexnight yo")
    print(f"  En total quedan ≈ {hours_text(ready_min+wait_min)} de trabajo de agente")
    nxt = [k for k in candidates(plan_root, set(s.get('tarea') for s in lane_states(folder).values()))][:4]
    if nxt:
        print("  Siguen: " + " · ".join(f"{k} {titles.get(k, '')}" for k in nxt))

    unapplied = git(root, "log", "--format=%s", "base..HEAD", "--", ".").decode().splitlines() \
        if copy_ready(root) else []
    failed = sorted(p.stem for p in (folder/"fallidas").glob("*.patch"))
    if unapplied or failed:
        print()
    if unapplied:
        print(f"{len(unapplied)} filas terminadas esperan a pasar a tu proyecto → codexnight apply")
    if failed:
        print(f"Apartadas tras tres intentos: {', '.join(failed)} (detalle en codexnight log)")

    if report.exists():
        events = [e for e in (friendly_event(l, titles) for l in report.read_text().splitlines()
                              if re.match(r"\d{4}-\d\d-\d\d ", l)) if e]
        events = [e for i, e in enumerate(events) if i == 0 or e != events[i-1]]
        if events:
            print("\n" + bold("Lo último que pasó") + "  (detalle técnico: codexnight log)")
            for line in events[-7:]:
                print("  " + line)


_USO = {}  # (ruta, mtime) → (completa, uso): los registros terminados no se releen


def uso_registro(log):
    clave = (log, log.stat().st_mtime)
    if clave not in _USO:
        _USO[clave] = parse_usage(log)
    return _USO[clave]


def gasto(folder):
    """Sesiones y tokens por proveedor en una ejecución, con la cuota agotada si sigue vigente."""
    total = {p: {"sesiones": 0, "tokens": 0, "nuevos": 0, "salida": 0, "caché": 0, "cuota_hasta": ""}
             for p in ("codex", "claude")}
    for log in sorted(folder.glob("*.jsonl")) if folder.exists() else []:
        provider = log.stem.rsplit("-", 1)[-1]
        if provider not in total:
            continue
        _, use = uso_registro(log)
        cuenta = total[provider]
        cuenta["sesiones"] += 1
        cuenta["tokens"] += weighted(use)
        for campo in ("nuevos", "salida", "caché"):
            cuenta[campo] += use[campo]
    for provider, until in quotas(folder/"informe.txt").items():
        if provider in total:
            total[provider]["cuota_hasta"] = f"{until:%H:%M}"
    return total


def flujos_tuyos():
    """Flujos parados en un paso tuyo, con lo que piden."""
    tuyos = []
    for pendiente in sorted((pr.STATE/"flujos").glob("*/yo.json")):
        try:
            datos = json.loads(pendiente.read_text())
        except ValueError:
            continue
        if not datos.get("hecho"):
            tuyos.append({"flujo": pendiente.parent.name, "titulo": datos.get("titulo", "")})
    return tuyos


def datos_tablero(current, activo):
    """Todo lo que muestra el tablero, leído del estado en disco."""
    folder = current.resolve() if current.exists() else current
    root = registro_vigente(folder)
    table, groups = rows(root), classify(root)
    states = lane_states(folder) if activo else {}
    busy = {s.get("tarea") for s in states.values()}
    cola = [{"fila": k, "titulo": table[k][1], "nivel": LEVEL_NAMES[level(k)], "minutos": estimate_minutes(k)}
            for k in candidates(root, busy)]
    carriles = [{"carril": name, "fila": s.get("tarea", ""), "titulo": table.get(s.get("tarea"), ("", ""))[1],
                 "modelo": friendly_model(s.get("modelo", "")), "fase": PHASE_TEXT.get(s.get("fase"), s.get("fase", "")),
                 "segundos": time.time() - s["inicio"] if s.get("tarea") and s.get("inicio") else 0,
                 "tokens": s.get("tokens", 0) if s.get("tarea") else 0, "intento": s.get("intento", 1)}
                for name, s in states.items()]
    tuyo = []
    for key, group in groups.items():
        if group in ("tuya", "técnica", "revisar"):
            status = table[key][2]
            accion = status.split("presencia:", 1)[1].strip().removesuffix(")") if "presencia:" in status else status
            if group == "revisar" and rejection(key):
                accion = f"precisa la fila en {pr.P.guia}: {rejection(key)}"
            tuyo.append({"fila": key, "titulo": table[key][1], "accion": accion, "grupo": group})
    report = folder/"informe.txt"
    titles = {k: v[1] for k, v in table.items()}
    eventos = [e for e in (friendly_event(line, titles) for line in report.read_text().splitlines()
                           if re.match(r"\d{4}-\d\d-\d\d ", line)) if e] if report.exists() else []
    hechas = sum(g == "hecha" for g in groups.values())
    return {"activo": activo, "pausa": (pr.STATE/"pausa").exists(), "proyecto": pr.P.nombre,
            "avance": round(100*hechas/len(groups)) if groups else 0, "hechas": hechas, "total": len(groups),
            "cola": cola[:8], "mas_cola": max(0, len(cola) - 8),
            "espera": sum(g == "espera" for g in groups.values()), "carriles": carriles,
            "gasto": gasto(folder), "tuyo": tuyo, "flujos_tuyos": flujos_tuyos(), "eventos": eventos[-6:]}


def show_mine(root):
    groups = classify(root)
    table = rows(root)
    mine = [k for k, g in groups.items() if g == "tuya"]
    if not mine:
        print("Nada te espera por ahora.")
    else:
        print("Te necesitan a ti (el agente ya hizo lo automatizable):")
        for key in mine:
            _, title, status, link = table[key]
            action = status.split("presencia:", 1)[1].strip().removesuffix(")") if "presencia:" in status else status
            anchor = re.search(re.escape(pr.P.progreso.name) + r"#[^)\s]+", link) if pr.P.progreso else None
            print(f"  {key} {title}: {action}")
            if anchor:
                print(f"      evidencia: {pr.P.progreso.parent/anchor[0]}")
    blocked = [k for k, g in groups.items() if g in ("técnica", "revisar")]
    if blocked:
        print("Para revisar contigo (bloqueo técnico, dos pasadas sin avance o fila sin criterio):")
        for key in blocked:
            motivo = rejection(key)
            print(f"  {key} {table[key][1]}: " + (f"precisa la fila en {pr.P.guia}: {motivo}" if motivo
                                                   else table[key][2]))


def show_plan(root):
    groups = classify(root)
    deps = dependencies(root)
    table = rows(root)
    print("Cola del agente (fáciles primero):")
    for key in candidates(root, set()):
        print(f"  {key} {table[key][1]:<22} {LEVEL_NAMES[level(key)]:<8} ~{hours_text(estimate_minutes(key))}"
              f" · codex {' '.join(codex_choice(key, 1))} / {claude_model(key, 1)}")
    waiting = [k for k, g in groups.items() if g == "espera"]
    if waiting:
        print("Esperando dependencias:")
        for key in waiting:
            missing = [d for d in deps.get(key, []) if not table[d][2].startswith(DONE)]
            print(f"  {key} {table[key][1]:<22} {LEVEL_NAMES[level(key)]:<8} espera {' '.join(missing)}")
