"""Flujos programables: pasos de los agentes y de la usuaria escritos en flujos/*.toml."""
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shlex
import subprocess as sp
import tomllib

from codexnight import proyecto as pr

TIPOS = {  # claves que admite cada tipo de paso, además de «tipo»
    "filas": {"maximo", "solo_claude"},
    "agente": {"prompt", "plantilla", "nivel", "criterio", "intentos"},
    "comando": {"comando", "minutos"},
    "medir": {"comando", "minutos"},
    "revisar": {"parche", "nivel"},
    "yo": {"titulo", "instrucciones", "comando"},
    "esperar": {"hasta", "segundos", "archivo", "flujo", "maximo_minutos"},
}
CLAVES = {"nombre", "cuando", "despues_de", "presupuesto", "prioridad", "paso"}
# Carriles del paso «filas». Dos carriles no gastan más por fila: solo reparten el trabajo.
PRIORIDADES = {"ahorro": 1, "equilibrio": 2, "rapidez": 2}
NIVELES = {"facil": 1, "fácil": 1, "media": 2, "dificil": 3, "difícil": 3}
HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
NOMBRE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DIR_UNIDADES = Path.home()/".config/systemd/user"

PLANTILLA = """\
# Flujo «{nombre}». Los pasos corren en orden; si uno falla, el flujo se detiene.
nombre = "{nombre}"
cuando = "23:30"  # hora diaria (codexnight flujo programar {nombre}); o bien: despues_de = "otro-flujo"
presupuesto = {{ tokens = 400000, horas = 7 }}  # tokens = 0: sin tope
prioridad = "ahorro"  # ahorro (1 carril) | equilibrio | rapidez (2 carriles)

[[paso]]
tipo = "filas"  # filas elegibles del registro, con el supervisor
maximo = 8

[[paso]]
tipo = "yo"  # paso tuyo: el flujo espera a «codexnight flujo hecho {nombre}»
titulo = "Revisar el informe de la noche"
comando = ["codexnight", "status"]

# Otros tipos de paso:
# [[paso]]
# tipo = "agente"  # una sesión de agente en una copia; deja un parche, no toca el proyecto
# prompt = "Actualiza el changelog de $nombre"  # o: plantilla = "docs/prompt.md"
# nivel = "facil"  # facil | media | dificil
# criterio = ["python3", "-m", "pytest", "-q"]  # debe pasar en la copia, sin red
# [[paso]]
# tipo = "comando"  # sin shell, en la raíz del proyecto
# comando = ["make", "docs"]
# [[paso]]
# tipo = "medir"  # como comando, con el equipo en exclusiva
# comando = ["python3", "bench.py"]
# [[paso]]
# tipo = "revisar"  # revisión barata del último parche validado
# [[paso]]
# tipo = "esperar"  # hasta = "07:00" | segundos = 600 | archivo = "listo" | flujo = "otro"
# hasta = "07:00"
"""


class FlujoInvalido(Exception):
    """Flujo que no existe, mal escrito o que no se puede ejecutar ahora."""


@dataclass(frozen=True)
class Flujo:
    nombre: str
    ruta: Path
    cuando: str | None = None
    despues_de: str | None = None
    tokens: int = 0
    horas: float = 9
    prioridad: str = "ahorro"
    pasos: list[dict] = field(default_factory=list)


def carpeta():
    return pr.P.raiz/pr.P.flujos


def ruta(nombre):
    if not NOMBRE.match(nombre):
        raise FlujoInvalido(f"Nombre de flujo «{nombre}»: usa minúsculas, cifras y guiones")
    return carpeta()/f"{nombre}.toml"


def es_orden(valor):
    return isinstance(valor, list) and valor and all(isinstance(x, str) for x in valor)


def validar_paso(n, paso):
    tipo = paso.get("tipo")
    if tipo not in TIPOS:
        return f"paso {n}: tipo «{tipo}»; usa {', '.join(TIPOS)}"
    sobran = set(paso) - TIPOS[tipo] - {"tipo"}
    if sobran:
        return f"paso {n}: clave desconocida «{sorted(sobran)[0]}» para {tipo}"
    for clave in ("comando", "criterio"):
        if clave in paso and not es_orden(paso[clave]):
            return f"paso {n}: {clave} debe ser una lista de textos (sin shell)"
    if tipo in ("comando", "medir") and "comando" not in paso:
        return f"paso {n}: falta comando"
    if tipo == "agente" and not (paso.get("prompt") or paso.get("plantilla")):
        return f"paso {n}: falta prompt o plantilla"
    if tipo == "yo" and not paso.get("titulo"):
        return f"paso {n}: falta titulo"
    if tipo == "esperar" and not {"hasta", "segundos", "archivo", "flujo"} & set(paso):
        return f"paso {n}: esperar necesita hasta, segundos, archivo o flujo"
    if "hasta" in paso and not HORA.match(str(paso["hasta"])):
        return f"paso {n}: hasta debe ser HH:MM"
    if "nivel" in paso and paso["nivel"] not in NIVELES:
        return f"paso {n}: nivel «{paso['nivel']}»; usa facil, media o dificil"
    return ""


def cargar(nombre):
    archivo = ruta(nombre)
    try:
        datos = tomllib.loads(archivo.read_text())
    except FileNotFoundError:
        raise FlujoInvalido(f"No existe {archivo}. Créalo con: codexnight flujo nuevo {nombre}") from None
    except tomllib.TOMLDecodeError as exc:
        raise FlujoInvalido(f"{archivo.name}: TOML no válido: {exc}") from None
    pasos = datos.get("paso", [])
    errores = [f"clave desconocida «{k}»" for k in sorted(set(datos) - CLAVES)]
    if not pasos:
        errores.append("sin pasos: añade al menos un [[paso]]")
    errores += [e for e in (validar_paso(n, p) for n, p in enumerate(pasos, 1)) if e]
    if datos.get("cuando") and datos.get("despues_de"):
        errores.append("usa cuando o despues_de, no los dos")
    if "cuando" in datos and not HORA.match(str(datos["cuando"])):
        errores.append("cuando debe ser HH:MM")
    prioridad = datos.get("prioridad", "ahorro")
    if prioridad not in PRIORIDADES:
        errores.append(f"prioridad «{prioridad}»: usa ahorro, equilibrio o rapidez")
    if errores:
        raise FlujoInvalido(f"{archivo.name}: " + "; ".join(errores))
    presupuesto = datos.get("presupuesto", {})
    return Flujo(nombre=datos.get("nombre", nombre), ruta=archivo, cuando=datos.get("cuando"),
                 despues_de=datos.get("despues_de"), tokens=int(presupuesto.get("tokens", 0)),
                 horas=float(presupuesto.get("horas", 9)), prioridad=prioridad, pasos=pasos)


def nombres():
    return sorted(p.stem for p in carpeta().glob("*.toml"))


def nuevo(nombre):
    archivo = ruta(nombre)
    if archivo.exists():
        raise FlujoInvalido(f"Ya existe {archivo}; no se toca.")
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(PLANTILLA.format(nombre=nombre))
    return archivo


def unidad(nombre):
    return f"{pr.UNIT}-flujo-{nombre}"


def dir_flujo(nombre):
    return pr.STATE/"flujos"/nombre


def estado(nombre):
    try:
        return json.loads((dir_flujo(nombre)/"estado.json").read_text())
    except FileNotFoundError:
        return {}


def guardar(nombre, datos):
    tmp = dir_flujo(nombre)/"estado.tmp"
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1))
    tmp.replace(tmp.with_suffix(".json"))


def lista():
    if not nombres():
        print(f"No hay flujos en {carpeta()}. Crea uno con: codexnight flujo nuevo <nombre>")
        return
    print(f"Flujos en {carpeta()}:")
    for nombre in nombres():
        try:
            flujo = cargar(nombre)
        except FlujoInvalido as exc:
            print(f"  {nombre:<14} ✗ {exc}")
            continue
        disparo = (f"a las {flujo.cuando}" if flujo.cuando else
                   f"después de {flujo.despues_de}" if flujo.despues_de else "a mano")
        programado = " · programado" if (DIR_UNIDADES/f"{unidad(nombre)}.timer").exists() else ""
        st = estado(nombre)
        cuando = datetime.fromtimestamp(st.get("fin") or st.get("inicio", 0)).strftime("%d-%m %H:%M") if st else ""
        situacion = f" · {st['estado']} ({cuando})" if st else ""
        pasos = len(flujo.pasos)
        print(f"  {nombre:<14} {disparo} · {pasos} paso{'s' if pasos != 1 else ''} · {flujo.prioridad}"
              f"{programado}{situacion}")


def systemctl(*args):
    sp.run(["systemctl", "--user", *args], check=True)


def escapar(texto):
    return str(texto).replace("%", "%%")  # los % son especificadores en las unidades de systemd


def programar(nombre, quitar=False):
    """Instala (o quita) un temporizador de systemd de usuario que corre el flujo cada día a su hora."""
    flujo = cargar(nombre)
    base = DIR_UNIDADES/unidad(nombre)
    timer, servicio = base.with_name(base.name + ".timer"), base.with_name(base.name + ".service")
    if quitar:
        if timer.exists():
            systemctl("disable", "--now", timer.name)
        timer.unlink(missing_ok=True)
        servicio.unlink(missing_ok=True)
        systemctl("daemon-reload")
        return
    if flujo.despues_de:
        raise FlujoInvalido(f"{nombre} se lanza después de {flujo.despues_de}: programa ese flujo")
    if not flujo.cuando:
        raise FlujoInvalido(f"{nombre} no tiene cuando = \"HH:MM\"")
    orden = ["systemd-inhibit", "--what=sleep:idle", "--why=Codexnight", *pr.LANZADOR,
             "flujo", "correr", nombre, "--aqui"]
    DIR_UNIDADES.mkdir(parents=True, exist_ok=True)
    servicio.write_text(f"""[Unit]
Description=codexnight: flujo {escapar(nombre)} de {escapar(pr.P.nombre)}

[Service]
Type=oneshot
WorkingDirectory={escapar(pr.P.raiz)}
Environment={escapar(shlex.quote("PATH=" + os.environ.get("PATH", "")))}
UMask=0077
ExecStart={escapar(shlex.join(orden))}
""")
    timer.write_text(f"""[Unit]
Description=codexnight: flujo {escapar(nombre)} cada día a las {flujo.cuando}

[Timer]
OnCalendar=*-*-* {flujo.cuando}:00

[Install]
WantedBy=timers.target
""")
    systemctl("daemon-reload")
    systemctl("enable", "--now", timer.name)


def hecho(nombre):
    pendiente = dir_flujo(nombre)/"yo.json"
    if not pendiente.exists():
        raise FlujoInvalido(f"{nombre} no espera nada de ti")
    datos = json.loads(pendiente.read_text())
    datos["hecho"] = True
    pendiente.write_text(json.dumps(datos, ensure_ascii=False))
    print(f"Hecho: {datos['titulo']}. Sigue con: codexnight flujo correr {nombre}")
