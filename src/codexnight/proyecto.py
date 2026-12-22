"""Lo propio de cada proyecto, leído de su codexnight.toml."""
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import os
from pathlib import Path
import re
import sys
import tomllib

ARCHIVO = "codexnight.toml"
NIVELES = {"facil": 1, "fácil": 1, "media": 2, "dificil": 3, "difícil": 3}


class SinProyecto(Exception):
    """No hay codexnight.toml o le falta algo obligatorio."""


@dataclass(frozen=True, eq=False)
class Proyecto:
    raiz: Path
    nombre: str
    registro: Path  # rutas relativas a la raíz: también valen en las copias
    guia: Path
    progreso: Path | None
    prefijo: str
    niveles: dict[str, int] = field(default_factory=dict)
    minutos: dict[int, int] = field(default_factory=dict)
    mide: set[str] = field(default_factory=set)
    horas: dict[str, int] = field(default_factory=dict)
    margen: dict[str, int] = field(default_factory=dict)
    humano: re.Pattern = re.compile("presencia:")
    prompt: Path | None = None
    suite: list[str] = field(default_factory=list)
    aparte: list[list[str]] = field(default_factory=list)
    entorno: dict[str, str] = field(default_factory=dict)
    entorno_agentes: dict[str, str] = field(default_factory=dict)
    venv: str | None = None
    enlaces: list[str] = field(default_factory=list)
    flujos: Path = Path("flujos")
    secciones: tuple = ("Interfaces", "Contratos")
    criterio: re.Pattern | None = None
    revisor: dict | None = None
    selectivas: list | None = None


def buscar_raiz(desde: Path) -> Path:
    """Sube por las carpetas hasta la que tiene codexnight.toml."""
    desde = Path(desde).resolve()
    for carpeta in (desde, *desde.parents):
        if (carpeta / ARCHIVO).is_file():
            return carpeta
    raise SinProyecto(f"No hay {ARCHIVO} desde {desde} hacia arriba. Créalo con `codexnight init`.")


def patron_fila(prefijo: str) -> re.Pattern:
    return re.compile(rf"^\| {re.escape(prefijo)}-[A-Z]\d+ ")


def cargar_proyecto(raiz: Path) -> Proyecto:
    raiz = Path(raiz).resolve()
    ruta = raiz / ARCHIVO
    try:
        datos = tomllib.loads(ruta.read_text())
    except FileNotFoundError:
        raise SinProyecto(f"No existe {ruta}. Créalo con `codexnight init`.") from None
    except tomllib.TOMLDecodeError as exc:
        raise SinProyecto(f"{ruta} no es TOML válido: {exc}") from None
    plan, niveles = datos.get("plan", {}), datos.get("niveles", {})
    medicion, pruebas = datos.get("medicion", {}), datos.get("pruebas", {})
    copias, agentes = datos.get("copias", {}), datos.get("agentes", {})
    contexto = datos.get("contexto", {})
    faltan = [k for k in ("registro", "guia", "prefijo") if not plan.get(k)]
    if not pruebas.get("suite"):
        faltan.append("suite")
    if faltan:
        raise SinProyecto(f"A {ruta} le falta: {', '.join(faltan)} (ver `codexnight init`).")
    tabla = {fila: numero for nombre, numero in NIVELES.items() for fila in niveles.get(nombre, [])}
    minutos = {1: 25, 2: 50, 3: 100}
    for nombre, valor in niveles.get("minutos", {}).items():
        minutos[NIVELES[nombre]] = int(valor)
    try:
        humano = re.compile(plan.get("humano", "presencia:"))
    except re.error as exc:
        raise SinProyecto(f"El patrón humano de {ruta} no es válido: {exc}") from None
    try:
        criterio = re.compile(contexto["criterio"], re.I) if contexto.get("criterio") else None
    except re.error as exc:
        raise SinProyecto(f"El patrón [contexto] criterio de {ruta} no es válido: {exc}") from None
    revisor = datos.get("revisor") or None
    if revisor:
        from codexnight.revisor import RevisorInvalido, validar
        try:
            validar(revisor)
        except RevisorInvalido as exc:
            raise SinProyecto(f"{ruta}: {exc}") from None
    return Proyecto(
        raiz=raiz,
        nombre=plan.get("nombre", raiz.name),
        registro=Path(plan["registro"]),
        guia=Path(plan["guia"]),
        progreso=Path(plan["progreso"]) if plan.get("progreso") else None,
        prefijo=plan["prefijo"],
        niveles=tabla,
        minutos=minutos,
        mide=set(niveles.get("mide", [])),
        horas={k: int(v) for k, v in medicion.get("horas", {}).items()},
        margen={k: int(v) for k, v in medicion.get("margen", {}).items()},
        humano=humano,
        prompt=Path(plan["prompt"]) if plan.get("prompt") else None,
        suite=list(pruebas["suite"]),
        aparte=[list(orden) for orden in pruebas.get("aparte", [])],
        entorno={k: str(v) for k, v in pruebas.get("entorno", {}).items()},
        entorno_agentes={k: str(v) for k, v in agentes.get("entorno", {}).items()},
        venv=copias.get("venv"),
        enlaces=list(copias.get("enlaces", [])),
        flujos=Path(datos.get("flujos", {}).get("carpeta", "flujos")),
        secciones=tuple(contexto.get("secciones", ("Interfaces", "Contratos"))),
        criterio=criterio,
        revisor=revisor,
        selectivas=list(pruebas["selectivas"]) if pruebas.get("selectivas") else None,
    )


# Estado del proyecto actual: main() lo fija con configurar(); los demás módulos lo leen como pr.X.
# Proyecto actual (codexnight.toml). main() lo carga; las pruebas lo fijan a mano.
P: Proyecto | None = None
BASE_ESTADO = Path.home()/".local/state/codexnight"
STATE = BASE_ESTADO
# Cómo se relanza codexnight a sí mismo (servicio de systemd y controlador de merge).
LANZADOR = [sys.executable, "-I", "-m", "codexnight"]
UNIT = "codexnight"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
HISTORY = STATE/"historial.jsonl"
LEVEL_NAMES = {1: "fácil", 2: "media", 3: "difícil"}
DONE = ("verificada", "integrada", "medida", "aceptada")


def dir_estado(raiz):
    """Un directorio de estado por raíz de proyecto, con la misma fórmula que en Orión 3.0."""
    return BASE_ESTADO/hashlib.sha256(bytes(Path(raiz).resolve())).hexdigest()[:12]


def configurar(proyecto):
    """Fija el proyecto y lo que depende de él: estado, historial, unidad y entorno de los agentes."""
    global P, STATE, HISTORY, UNIT
    P = proyecto
    STATE = dir_estado(P.raiz)
    HISTORY = STATE/"historial.jsonl"
    UNIT = "codexnight-" + STATE.name
    ENV.update(P.entorno_agentes)


def levels():
    return P.niveles, P.minutos


def level(key):
    return levels()[0].get(key, 2)


def measures(key, status=""):
    """Filas que miden: necesitan el equipo para ellas solas."""
    return key in P.mide or key in P.horas or "pendiente de medición" in status


def effective_level(key, attempt, nivel=None):
    # Cada intento fallido sube un nivel de modelo y esfuerzo. nivel fija el de partida (pasos de un flujo).
    return min(3, (nivel or level(key)) + attempt - 1)


def nueva_ejecucion(limpia=False):
    """Carpeta para una ejecución nueva y la anterior de la que arrastrar el trabajo (o None)."""
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    current = STATE/"ultima"
    folder = STATE/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(mode=0o700)
    return folder, (current.resolve() if current.exists() and not limpia else None)


def marcar_ultima(folder):
    """Apunta «ultima» a esta ejecución: status, log, apply y la siguiente ejecución la usan."""
    link = folder/"enlace"
    link.symlink_to(folder)
    link.replace(STATE/"ultima")


def timeout_seconds(key):
    # Duración de la medición y margen para preparar y analizar el ensayo.
    return (P.horas.get(key, 0) + P.margen.get(key, 1)) * 3600

