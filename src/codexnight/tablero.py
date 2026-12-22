"""Tablero de terminal (Textual): cola, carriles, gasto y lo tuyo, con teclas para pausar, detener y aplicar."""
import subprocess as sp

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Static

from codexnight.informe import etiqueta_carril
from codexnight import flujos
from codexnight import proyecto as pr
from codexnight.cola import hours_text
from codexnight.control import aplicar, detener, pausar
from codexnight.informe import datos_tablero
from codexnight.selectivas import comprobada

NOMBRE_CARRIL = {"codex": "Agente 1", "claude": "Agente 2"}


def esta_activo():
    return sp.run(["systemctl", "--user", "is-active", "--quiet", pr.UNIT]).returncode == 0


def miles(n):
    return f"{n:,}".replace(",", ".")


class Panel(Static):
    """Un recuadro con título. Guarda el texto que muestra en .texto (lo leen las pruebas)."""

    texto = ""

    def __init__(self, titulo, texto="", **kwargs):
        super().__init__(texto, markup=False, **kwargs)
        self.border_title = titulo
        self.texto = texto

    def mostrar(self, texto):
        self.texto = texto
        self.update(texto)


def texto_cola(d):
    if not d["cola"]:
        lineas = ["Nada listo para los agentes."]
    else:
        lineas = [f"{c['fila']:<8} {c['titulo'][:26]:<26} {c['nivel']:<8} ~{hours_text(c['minutos'])}"
                  for c in d["cola"]]
    if d["mas_cola"]:
        lineas.append(f"… y {d['mas_cola']} más")
    lineas.append(f"\n{d['espera']} esperan a otra fila")
    return "\n".join(lineas)


def texto_carriles(d):
    if not d["activo"]:
        return "codexnight está detenido.\nPara empezar: codexnight start"
    if not d["carriles"]:
        return "Preparando las copias del proyecto…"
    lineas = []
    for c in d["carriles"]:
        nombre = etiqueta_carril(c["carril"])
        if not c["fila"]:
            lineas.append(f"{nombre}: {c['fase'] or 'sin tarea'}")
            continue
        intento = f" · intento {c['intento']} de 3" if c["intento"] > 1 else ""
        lineas.append(f"{nombre}: {c['fila']} {c['titulo']}\n  {c['fase']} con {c['modelo'] or '—'}{intento}\n"
                      f"  lleva {hours_text(c['segundos']/60)} · {miles(c['tokens'])} tokens")
    if d["eventos"]:
        lineas.append("\nÚltimo: " + d["eventos"][-1])
    return "\n".join(lineas)


def texto_gasto(d):
    lineas = []
    for proveedor, g in d["gasto"].items():
        sesiones = f"{g['sesiones']} sesi{'ón' if g['sesiones'] == 1 else 'ones'}"
        cuota = f"\n        sin cuota hasta las {g['cuota_hasta']}" if g["cuota_hasta"] else ""
        lineas.append(f"{proveedor.capitalize():<7} {miles(g['tokens']):>10} tokens · {sesiones}\n"
                      f"        {miles(g['nuevos'])} nuevos · {miles(g['salida'])} de salida · "
                      f"{miles(g['caché'])} de caché{cuota}")
    return "Esta ejecución:\n" + "\n".join(lineas)


def texto_tuyo(d):
    lineas = [f"{t['fila']} {t['titulo']}: {t['accion']}" for t in d["tuyo"]]
    lineas += [f"flujo {f['flujo']}: {f['titulo']} → codexnight flujo hecho {f['flujo']}" for f in d["flujos_tuyos"]]
    return "\n".join(lineas) or "Nada te espera por ahora."


def texto_flujos():
    try:
        nombres = flujos.nombres()
    except OSError:
        nombres = []
    if not nombres:
        return "No hay flujos. Crea uno con: codexnight flujo nuevo <nombre>"
    lineas = []
    for nombre in nombres:
        try:
            f = flujos.cargar(nombre)
            disparo = f"a las {f.cuando}" if f.cuando else f"después de {f.despues_de}" if f.despues_de else "a mano"
        except flujos.FlujoInvalido as exc:
            lineas.append(f"{nombre}: ✗ {exc}")
            continue
        estado = flujos.estado(nombre).get("estado", "sin correr")
        lineas.append(f"{nombre:<14} {disparo:<20} {len(f.pasos)} pasos · {estado}")
    return "\n".join(lineas) + "\n\nCorrer: codexnight flujo correr <nombre>"


class Detalle(ModalScreen):
    """Pantalla de detalle (lo tuyo o flujos). Escape vuelve."""

    BINDINGS = [Binding("escape,q", "app.pop_screen", "Volver")]

    def __init__(self, titulo, texto):
        super().__init__()
        self.titulo, self.contenido = titulo, texto

    def compose(self) -> ComposeResult:
        yield Panel(self.titulo, self.contenido, id="detalle")


class Tablero(App):
    CSS = """
    Grid { grid-size: 2 2; grid-gutter: 1; padding: 0 1; }
    Panel { border: round $accent; padding: 0 1; height: 100%; }
    #aviso { height: 1; padding: 0 1; color: $warning; }
    Detalle { align: center middle; }
    Detalle Panel { width: 80%; height: 80%; background: $panel; }
    """
    BINDINGS = [
        Binding("p", "pausa", "Pausa"), Binding("d", "detener", "Detener"), Binding("a", "aplicar", "Aplicar"),
        Binding("y", "tuyo", "Lo tuyo"), Binding("f", "flujos", "Flujos"), Binding("r", "refrescar", "Refrescar"),
        Binding("q", "quit", "Salir"),
    ]
    aviso = ""

    def __init__(self):
        super().__init__()
        self.confirmar = ""
        self.datos = {}

    def compose(self) -> ComposeResult:
        yield Header()
        with Grid():
            yield Panel("Cola", id="cola")
            yield Panel("Carriles", id="carriles")
            yield Panel("Gasto por proveedor", id="gasto")
            yield Panel("Lo tuyo", id="tuyo")
        yield Static("", id="aviso", markup=False)
        yield Footer()

    def on_mount(self):
        self.action_refrescar()
        self.set_interval(2, self.action_refrescar)

    def avisar(self, texto):
        self.aviso = texto
        self.query_one("#aviso", Static).update(texto)

    def action_refrescar(self):
        d = self.datos = datos_tablero(pr.STATE/"ultima", esta_activo())
        estado = "trabajando" if d["activo"] else "detenido"
        self.title = f"codexnight · {d['proyecto']}"
        self.sub_title = f"{estado}{' · en pausa' if d['pausa'] else ''} · {d['avance']} % ({d['hechas']}/{d['total']})"
        for nombre, texto in (("cola", texto_cola), ("carriles", texto_carriles), ("gasto", texto_gasto),
                              ("tuyo", texto_tuyo)):
            self.query_one(f"#{nombre}", Panel).mostrar(texto(d))

    def doble(self, tecla, pregunta):
        """Las acciones que cambian algo piden pulsar la tecla dos veces seguidas."""
        if self.confirmar == tecla:
            self.confirmar = ""
            return True
        self.confirmar = tecla
        self.avisar(f"{pregunta} Pulsa {tecla} otra vez para confirmar.")
        return False

    def action_pausa(self):
        self.confirmar = ""
        activa = not (pr.STATE/"pausa").exists()
        pausar(activa)
        self.avisar("En pausa: terminan lo que tienen y no empiezan filas nuevas." if activa else "Pausa quitada.")
        self.action_refrescar()

    def action_detener(self):
        if self.doble("d", "¿Detener el servicio ahora? El avance se conserva."):
            self.avisar(detener())
            self.action_refrescar()

    def action_aplicar(self):
        if self.datos.get("activo"):
            self.confirmar = ""
            self.avisar("Detén el servicio antes de aplicar el parche.")
        elif (pr.STATE/"ultima").exists() and not comprobada((pr.STATE/"ultima").resolve()):
            self.confirmar = ""
            self.avisar("Falta la suite completa sobre lo integrado: usa codexnight apply en la terminal.")
        elif self.doble("a", "¿Aplicar el parche validado a tu proyecto (sin commit)?"):
            try:
                self.avisar(aplicar())
            except RuntimeError as exc:
                self.avisar(str(exc))

    def action_tuyo(self):
        self.confirmar = ""
        d = self.datos
        lineas = [f"{t['fila']} {t['titulo']}\n  {t['accion']}" for t in d.get("tuyo", [])]
        lineas += [f"Flujo {f['flujo']}: {f['titulo']}\n  cuando termines: codexnight flujo hecho {f['flujo']}"
                   for f in d.get("flujos_tuyos", [])]
        texto = "\n\n".join(lineas) + "\n\nPaso a paso, con el comando y la marca de hecho: codexnight yo" if lineas \
            else "Nada te espera por ahora."
        self.push_screen(Detalle("Lo tuyo", texto))

    def action_flujos(self):
        self.confirmar = ""
        self.push_screen(Detalle("Flujos", texto_flujos()))


def abrir():
    Tablero().run()
