"""Lo propio de cada proyecto, leído de su codexnight.toml."""
from dataclasses import dataclass, field
from pathlib import Path
import re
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
    )
