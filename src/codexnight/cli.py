"""codexnight: supervisor nocturno de agentes de código sobre un plan en tablas Markdown (Linux)."""
import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import subprocess as sp
import sys

from codexnight import gasto, pasos, yo
from codexnight import proyecto as pr
from codexnight.cola import classify
from codexnight.informe import notify, overview, registro_vigente, show_mine, show_plan, show_status
from codexnight.control import aplicar, detener
from codexnight.integracion import Supervisor, merge_rows
from codexnight.proveedores import EXEC
from codexnight.proyecto import buscar_raiz, cargar_proyecto, configurar, marcar_ultima, nueva_ejecucion, SinProyecto


def worker(folder, args):
    """Una ejecución, o ciclos encadenados en modo continuo hasta que no quede trabajo del agente."""
    while True:
        reason = Supervisor(folder, args).run()
        if not args.continuo or reason != "plazo":
            return reason
        new, _ = nueva_ejecucion()
        with (folder/"informe.txt").open("a") as out:
            print(datetime.now().strftime("%F %T"), f"Ciclo terminado. Continúa en {new.name}", file=out)
        marcar_ultima(new)
        args.previous, folder = folder, new


ACTIONS = ["start", "status", "stop", "plan", "yo", "log", "resume", "apply", "init", "flujo", "tablero", "gasto",
           "observatorio", "preview", "help"]
TOML_INICIAL = """\
[plan]
nombre = {nombre}  # aparece en el prompt de los agentes
registro = "docs/tareas.md"  # tabla | ID | Versión | Unidad | Estado | Evidencia |
guia = "docs/plan.md"  # tabla | ID · unidad | Dependencias | Qué hacer | Criterio |
prefijo = "T"  # las filas se llaman T-A01, T-A02, T-B01…
# progreso = "docs/progreso.md"  # opcional: la evidencia se enlaza y se añade aquí
# prompt = "docs/codexnight-prompt.md"  # opcional: párrafo propio del proyecto para los agentes

[pruebas]
suite = ["python3", "-m", "pytest", "-q"]  # se ejecuta sin red en bubblewrap

# [contexto]
# secciones = ["Interfaces", "Contratos"]  # secciones de la guía que van siempre con cada fila
"""
AYUDA_INICIAL = """\
Creado codexnight.toml. Faltan los dos archivos del plan:

docs/tareas.md (registro; el agente actualiza el estado y la evidencia):
| ID | Versión | Unidad | Estado | Evidencia |
|---|---|---|---|---|
| T-A01 | 0.1 | Primera tarea | pendiente | — |

docs/plan.md (guía; dependencias y criterio de cada fila):
| Fila | Dependencias | Qué hacer | Pruebas y criterio |
|---|---|---|---|
| T-A01 · Primera tarea | — | Qué hay que hacer. | Qué prueba u orden demuestra que está hecha. |
"""


def init(folder):
    """Escribe un codexnight.toml de partida. No sobrescribe uno existente."""
    target = folder/"codexnight.toml"
    if target.exists():
        print(f"Ya existe {target}; no se toca.", file=sys.stderr)
        sys.exit(1)
    target.write_text(TOML_INICIAL.format(nombre=json.dumps(folder.name, ensure_ascii=False)))
    print(AYUDA_INICIAL, end="")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        prog="codexnight", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, epilog="""Sin acción: el tablero en una terminal; status en texto si la salida no es una terminal;
start si se pasan opciones de ejecución (--until, --hours, --una-vez…).

acciones:
  gasto   costo por éxito por tipo de fila y modelo, y propuestas para [niveles] (--dias, 7 por defecto)
  tablero tablero de terminal: cola, carriles, gasto y lo tuyo (p pausa, d detener, a aplicar)
  observatorio  terminal curses: carriles en vivo, plan, actividad y consumo (sin Textual)
  start   ejecución nueva; arrastra lo validado y lo pendiente de la anterior.
          Sin --hours ni --until sigue en ciclos de 9 h hasta que solo quede lo tuyo
  status  progreso, tarea en curso, cuotas, estimado y últimos eventos
  plan    cola ordenada por dificultad, con modelo y estimado de cada fila
  yo      lo que solo puedes hacer tú (pruebas físicas, escucha, voz); en una terminal, guiado:
          instrucciones, comando, resultado y marca de hecho. yo hecho <fila> [--nota "…"] la marca directa
  log     informe completo de la última ejecución
  stop    detiene el servicio
  resume  continúa la última copia con presupuestos nuevos
  apply   aplica al proyecto lo validado (sin commit)
  init    crea un codexnight.toml de partida en la carpeta actual
  flujo   flujos/*.toml: flujo lista | nuevo <n> | correr <n> [--aqui] | programar <n> [--quitar]
          | hecho <n> (marca hecho el paso tuyo que espera)""")
    parser.add_argument("action", nargs="?", metavar="acción")
    parser.add_argument("extra", nargs="*", metavar="argumentos", help=argparse.SUPPRESS)
    parser.add_argument("--hours", type=float)
    parser.add_argument("--until", metavar="HH:MM")
    parser.add_argument("--tasks", type=int, default=30)
    parser.add_argument("--tokens", type=int, default=0, help="límite entre turnos, 0 sin límite")
    parser.add_argument("--limpio", action="store_true", help="no arrastrar el trabajo de la ejecución anterior")
    parser.add_argument("--carriles", type=int, default=2, choices=[1, 2],
                        help="agentes en paralelo: codex y claude (por defecto 2)")
    parser.add_argument("--claude-extra", type=int, default=0, choices=[0, 1, 2, 3],
                        help="carriles extra de Claude que solo toman filas fáciles o medias que no miden")
    parser.add_argument("--solo-claude", action="store_true",
                        help="un solo carril con Claude; no usa Codex (para cuando no hay sesión de Codex)")
    parser.add_argument("--una-vez", action="store_true", help="un solo ciclo, sin encadenar")
    parser.add_argument("--nota", default="", help="yo hecho: cómo fue, para la evidencia")
    parser.add_argument("--dias", type=int, default=7, help="gasto: días que abarca el informe")
    parser.add_argument("--texto", action="store_true", help="status: salida plana, para scripts")
    parser.add_argument("--aqui", action="store_true", help="flujo correr: en esta terminal, sin systemd")
    parser.add_argument("--quitar", action="store_true", help="flujo programar: quita el temporizador")
    parser.add_argument("--de-nuevo", action="store_true", help="flujo correr: desde el primer paso")
    parser.add_argument("--continuo", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--previous", type=Path, help=argparse.SUPPRESS)
    if sys.argv[1:2] == ["--merge-rows"]:
        base, ours, theirs = (Path(x).read_text() for x in sys.argv[2:5])
        merged = merge_rows(base, ours, theirs, sys.argv[5])
        if merged is None:
            sys.exit(1)
        Path(sys.argv[3]).write_text(merged)
        return
    args = parser.parse_args()
    if args.action is None:
        ejecucion = (args.hours is not None or args.until or args.una_vez or args.limpio or args.tokens
                     or args.tasks != 30 or args.carriles != 2 or args.solo_claude or args.claude_extra)
        args.action = "start" if ejecucion else "observatorio" if sys.stdout.isatty() else "status"
    if not args.worker:
        matches = [a for a in ACTIONS if a.startswith(args.action.rstrip(",."))]
        if len(matches) != 1:
            parser.error(f"acción desconocida «{args.action}». Usa: {', '.join(ACTIONS[:-2])}")
        args.action = matches[0]
        if args.action == "help":
            parser.print_help()
            return
        if args.action == "init":
            init(Path.cwd())
            return
    try:
        configurar(cargar_proyecto(buscar_raiz(Path.cwd())))
    except SinProyecto as exc:
        parser.exit(2, f"codexnight: {exc}\n")
    if args.worker:
        try:
            worker(args.worker, args)
        except Exception as exc:
            with (args.worker/"informe.txt").open("a") as out:
                print("Error", exc, file=out)
            notify(f"Se detuvo por un error: {exc}")
            raise
        root = (pr.STATE/"ultima").resolve()/"repo"
        try:
            groups = classify(root)
            ready = sum(g == "lista" for g in groups.values())
            mine = sum(g == "tuya" for g in groups.values())
            done = sum(g == "hecha" for g in groups.values())
            notify(f"Terminó. {done}/{len(groups)} hechas · {ready} listas para el agente · {mine} te esperan")
        except Exception:
            notify("Terminó la ejecución. Consulta codexnight status")
        return
    if args.action == "gasto":
        print(gasto.informe(args.dias))
        return
    if args.action == "flujo":
        sys.exit(pasos.orden(args.extra, args))
    if args.action == "observatorio":
        from codexnight import observatorio
        observatorio.abrir()
        return
    if args.action == "tablero":
        try:
            from codexnight import tablero
        except ImportError:
            print("El tablero necesita Textual (pip install textual). Mientras, codexnight status:\n")
            args.action = "status"
        else:
            tablero.abrir()
            return
    current = pr.STATE/"ultima"
    latest = registro_vigente(current)
    if args.action in ("plan", "preview"):
        print(f"Registro de {latest}")
        overview(latest)
        print()
        show_plan(latest)
        return
    if args.action == "yo":
        if args.extra[:1] == ["hecho"]:
            if len(args.extra) < 2:
                parser.error("Uso: codexnight yo hecho <fila> [--nota \"cómo fue\"]")
            try:
                print(f"{args.extra[1]}: {yo.marcar_fila(args.extra[1], args.nota)}. Evidencia anotada.")
            except yo.NadaQueMarcar as exc:
                parser.error(str(exc))
        elif sys.stdin.isatty() and sys.stdout.isatty():
            yo.guiado()
        else:
            show_mine(latest)
        return
    if args.action == "log":
        report = current/"informe.txt"
        print(report.read_text() if report.exists() else "Sin informe", end="")
        return
    ctl = ["systemctl", "--user"]
    if args.action == "stop":
        print(detener())
        return
    active = sp.run(ctl+["is-active", "--quiet", pr.UNIT]).returncode == 0
    if args.action == "status":
        relay = sp.run(ctl+["is-active", "--quiet", pr.UNIT+"-relevo"]).returncode == 0
        show_status(current, active, relay)
        return
    if active:
        parser.error("Ya está en ejecución. Usa codexnight status")
    if args.action == "apply":
        try:
            print(aplicar())
        except RuntimeError as exc:
            parser.error(str(exc))
        return
    if args.until:
        now = datetime.now()
        cutoff = datetime.combine(now.date(), datetime.strptime(args.until, "%H:%M").time())
        if cutoff <= now:
            cutoff += timedelta(days=1)
        args.hours = (cutoff-now).total_seconds()/3600
    # Sin plazo explícito: ciclos encadenados de 9 h hasta que no quede trabajo del agente.
    args.continuo = args.hours is None and not args.until and not args.una_vez
    if args.hours is None:
        args.hours = 9
    if not 0 < args.hours <= 24 or args.tasks < 1 or args.tokens < 0:
        parser.error("Usa hasta 24 horas, tareas positivas y tokens no negativos")
    previous = []
    if args.action == "resume":
        if not current.exists():
            parser.error("Todavía no hay ninguna ejecución")
        folder = current.resolve(strict=True)
    else:
        folder, last = nueva_ejecucion(args.limpio)
        previous = ["--previous", str(last)] if last else []
    if not args.solo_claude:
        sp.run(EXEC+["--version"], check=True)
    sp.run(["systemd-run", "--user", "--collect", "--unit="+pr.UNIT, "--working-directory="+str(pr.P.raiz),
            "--setenv=PATH="+os.environ["PATH"], "-p", "UMask=0077", "-p", "TimeoutStopSec=10",
            "systemd-inhibit", "--what=sleep:idle", "--why=Codexnight", *pr.LANZADOR, "--worker", str(folder), "--hours", str(args.hours),
            "--tasks", str(args.tasks), "--tokens", str(args.tokens), "--carriles", str(args.carriles),
            *(["--claude-extra", str(args.claude_extra)] if args.claude_extra else []),
            *(["--continuo"] if args.continuo else []), *(["--solo-claude"] if args.solo_claude else []),
            *previous], check=True)
    marcar_ultima(folder)
    mode = "continua hasta que solo quede lo tuyo" if args.continuo else f"de {args.hours:.1f} h"
    extra = f" y {args.claude_extra} extra de Claude" if args.claude_extra else ""
    print(f"Ejecución {mode} con {args.carriles} carriles{extra} en segundo plano", folder, "\nConsulta codexnight status")


if __name__ == "__main__":
    main()
