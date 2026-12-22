"""Flujos programables: esquema, órdenes, unidades de systemd y los siete tipos de paso."""
import json

import pytest

from ayuda import escribir_toml, simulado, usar
from codexnight import flujos, pasos
from codexnight.proyecto import cargar_proyecto


@pytest.fixture
def p(tmp_path):
    escribir_toml(tmp_path)
    (tmp_path / "flujos").mkdir()
    return usar(cargar_proyecto(tmp_path))


def escribir(p, nombre, texto):
    ruta = p.raiz / "flujos" / f"{nombre}.toml"
    ruta.write_text(texto)
    return ruta


@pytest.mark.parametrize("texto, error", [
    ('[[paso]]\ntipo = "magia"\n', "paso 1: tipo «magia»"),
    ('[[paso]]\ntipo = "comando"\n', "paso 1: falta comando"),
    ('[[paso]]\ntipo = "comando"\ncomando = "rm -rf x"\n', "paso 1: comando debe ser una lista"),
    ('[[paso]]\ntipo = "agente"\n', "paso 1: falta prompt o plantilla"),
    ('[[paso]]\ntipo = "yo"\n', "paso 1: falta titulo"),
    ('[[paso]]\ntipo = "esperar"\n', "paso 1: esperar necesita"),
    ('cuando = "23:30"\ndespues_de = "otro"\n[[paso]]\ntipo = "filas"\n', "cuando o despues_de"),
    ('cuando = "25:00"\n[[paso]]\ntipo = "filas"\n', "cuando"),
    ('prioridad = "lujo"\n[[paso]]\ntipo = "filas"\n', "prioridad"),
    ('nombre = "x"\n', "sin pasos"),
])
def test_flujo_invalido(p, texto, error):
    escribir(p, "malo", texto)
    with pytest.raises(flujos.FlujoInvalido, match=error):
        flujos.cargar("malo")


def test_nuevo_y_lista(p, capsys):
    flujos.nuevo("noche")
    flujo = flujos.cargar("noche")
    assert (flujo.nombre, flujo.cuando, flujo.prioridad) == ("noche", "23:30", "ahorro")
    assert [paso["tipo"] for paso in flujo.pasos] == ["filas", "yo"]
    with pytest.raises(flujos.FlujoInvalido, match="Ya existe"):
        flujos.nuevo("noche")
    escribir(p, "tras", 'despues_de = "noche"\n[[paso]]\ntipo = "comando"\ncomando = ["true"]\n')
    flujos.lista()
    salida = capsys.readouterr().out
    assert "noche" in salida and "a las 23:30" in salida and "después de noche" in salida


def test_programar_escribe_unidades(p, tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(flujos, "DIR_UNIDADES", tmp_path / "unidades")
    monkeypatch.setattr(flujos, "systemctl", lambda *args: llamadas.append(args))
    flujos.nuevo("noche")
    flujos.programar("noche")
    unidad = flujos.unidad("noche")
    timer = (tmp_path / "unidades" / f"{unidad}.timer").read_text()
    servicio = (tmp_path / "unidades" / f"{unidad}.service").read_text()
    assert "OnCalendar=*-*-* 23:30:00" in timer
    assert "flujo correr noche --aqui" in servicio and f"WorkingDirectory={p.raiz}" in servicio
    assert ("daemon-reload",) in llamadas and ("enable", "--now", f"{unidad}.timer") in llamadas
    flujos.programar("noche", quitar=True)
    assert not (tmp_path / "unidades" / f"{unidad}.timer").exists()
    assert ("disable", "--now", f"{unidad}.timer") in llamadas
    escribir(p, "tras", 'despues_de = "noche"\n[[paso]]\ntipo = "comando"\ncomando = ["true"]\n')
    with pytest.raises(flujos.FlujoInvalido, match="se lanza después de noche"):
        flujos.programar("tras")


def test_comando_que_falla_detiene(p):
    escribir(p, "f", '[[paso]]\ntipo = "comando"\ncomando = ["false"]\n'
                     '[[paso]]\ntipo = "comando"\ncomando = ["touch", "despues"]\n')
    assert pasos.correr("f", print) == "fallido"
    assert not (p.raiz / "despues").exists()
    estado = flujos.estado("f")
    assert estado["paso"] == 0 and "salió con 1" in estado["resultados"][0]["detalle"]


def test_esperar_segundos_y_presupuesto(p):
    escribir(p, "f", 'presupuesto = { horas = 0.0003 }\n'
                     '[[paso]]\ntipo = "esperar"\nsegundos = 2\n'
                     '[[paso]]\ntipo = "comando"\ncomando = ["touch", "despues"]\n')
    assert pasos.correr("f", print) == "fallido"
    assert "presupuesto" in flujos.estado("f")["motivo"]
    assert not (p.raiz / "despues").exists()


SIETE = '''nombre = "ejemplo"
presupuesto = { horas = 1 }
prioridad = "ahorro"

[[paso]]
tipo = "comando"
comando = ["touch", "marca"]

[[paso]]
tipo = "esperar"
archivo = "marca"
maximo_minutos = 1

[[paso]]
tipo = "medir"
comando = ["python3", "-c", "print('medido')"]

[[paso]]
tipo = "filas"
maximo = 2

[[paso]]
tipo = "revisar"

[[paso]]
tipo = "agente"
prompt = "[flujo] Resume el estado de $nombre"
nivel = "facil"
criterio = ["true"]

[[paso]]
tipo = "yo"
titulo = "Revisar el informe de la noche"
comando = ["less", "informe.md"]
'''


def test_flujo_siete_pasos(tmp_path):
    src, codexnight, invoke = simulado(tmp_path)
    (src / "flujos").mkdir()
    (src / "flujos/ejemplo.toml").write_text(SIETE)
    (src / "flujos/tras.toml").write_text('despues_de = "ejemplo"\n[[paso]]\ntipo = "comando"\n'
                                          'comando = ["touch", "tras-hecho"]\n')
    salida = codexnight("flujo", "correr", "ejemplo", "--aqui")
    assert "Revisar el informe de la noche" in salida and "codexnight flujo hecho ejemplo" in salida
    carpeta = next((tmp_path / "state").glob("*/flujos/ejemplo"))
    estado = json.loads((carpeta / "estado.json").read_text())
    assert (estado["estado"], estado["paso"]) == ("esperando", 6)
    assert [r["tipo"] for r in estado["resultados"]] == ["comando", "esperar", "medir", "filas", "revisar", "agente"]
    assert all(r["ok"] for r in estado["resultados"])
    assert (src / "marca").exists()
    assert "medido" in (carpeta / "3-medir.log").read_text()
    assert "Sin problemas." in (carpeta / "5-revisar.md").read_text()
    assert "flujo-agente.txt" in (carpeta / "6-agente.patch").read_text()
    # El paso «filas» trabajó con el supervisor y dejó su ejecución como la última.
    informe = (tmp_path / "state").glob("*/ultima/informe.txt")
    assert "[codex] O3-A01 intento 1" in next(informe).read_text()
    assert not (src / "tras-hecho").exists()
    codexnight("flujo", "hecho", "ejemplo")
    codexnight("flujo", "correr", "ejemplo", "--aqui")
    estado = json.loads((carpeta / "estado.json").read_text())
    assert estado["estado"] == "terminado" and len(estado["resultados"]) == 7
    # Al terminar, el flujo encadenado corre solo.
    assert (src / "tras-hecho").exists()
    lista = codexnight("flujo", "lista")
    assert "ejemplo" in lista and "terminado" in lista
