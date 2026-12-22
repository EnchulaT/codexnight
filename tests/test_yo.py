"""codexnight yo guiado: instrucciones, comando, resultado y marca de hecho."""
import json
import subprocess as sp

import pytest

from codexnight import cola, yo
from codexnight import proyecto as pr

REGISTRO = ("| O3-A01 | 1 | Voz | verificada, pendiente de presencia: escuchar la voz nueva con `echo hola` | — |\n"
            "| O3-A02 | 1 | Micro | bloqueada (presencia: conectar el micrófono USB) | — |\n"
            "| O3-A03 | 1 | Mezcla | pendiente de a01: necesita la voz escuchada | — |\n")
GUIA = "".join(f"| O3-{k} · X | {d} | Hace X. | `pytest` pasa. |\n" for k, d in (("A01", "—"), ("A02", "—"),
                                                                              ("A03", "—")))


@pytest.fixture
def plan(p30, monkeypatch):
    (p30.raiz/p30.registro).write_text(REGISTRO)
    (p30.raiz/p30.guia).write_text(GUIA)
    (p30.raiz/p30.progreso).write_text("# Progreso\n")
    monkeypatch.setattr(yo, "esta_activo", lambda: False)
    return p30


def test_estado_hecho():
    assert yo.estado_hecho("verificada, pendiente de presencia: escuchar") == "verificada"
    assert yo.estado_hecho("integrada (pendiente de presencia: probar en el coche)") == "integrada"
    assert yo.estado_hecho("bloqueada (presencia: conectar el micro)") == "pendiente"
    assert yo.estado_hecho("medida; pendiente de presencia: confirmar") == "medida"


def test_pendientes(plan):
    cosas = {c["clave"]: c for c in yo.pendientes()}
    assert set(cosas) == {"O3-A01", "O3-A02"}
    assert cosas["O3-A01"]["accion"] == "escuchar la voz nueva con `echo hola`"
    assert cosas["O3-A01"]["comando"] == ["echo", "hola"] and cosas["O3-A02"]["comando"] is None


def test_hecho_desbloquea_la_fila_que_esperaba(plan):
    assert cola.classify(plan.raiz)["O3-A03"] == "espera"
    yo.marcar_fila("O3-A01", "se oye clara")
    tabla = cola.rows(plan.raiz)
    assert tabla["O3-A01"][2] == "verificada" and "progreso.md#" in tabla["O3-A01"][3].lower()
    assert cola.classify(plan.raiz)["O3-A03"] == "lista"  # ya no espera
    evidencia = (plan.raiz/plan.progreso).read_text()
    assert "O3-A01" in evidencia and "escuchar la voz nueva" in evidencia and "se oye clara" in evidencia
    yo.marcar_fila("O3-A02", "conectado")
    assert cola.rows(plan.raiz)["O3-A02"][2] == "pendiente"  # vuelve a la cola del agente
    assert cola.classify(plan.raiz)["O3-A02"] == "lista"
    with pytest.raises(yo.NadaQueMarcar):
        yo.marcar_fila("O3-A03", "x")


def test_en_la_copia_de_la_ejecucion(plan, monkeypatch):
    """Si la fila vive en la copia de la última ejecución, se marca allí y el parche y la suite siguen al día."""
    folder = pr.STATE/"20261221-000000-000000"
    repo = folder/"repo"
    (repo/"docs/orion").mkdir(parents=True)
    for ruta in (plan.registro, plan.guia, plan.progreso):
        (repo/ruta).parent.mkdir(parents=True, exist_ok=True)
        (repo/ruta).write_text((plan.raiz/ruta).read_text())
    (plan.raiz/plan.registro).write_text(REGISTRO.replace("verificada, pendiente de presencia: escuchar la voz nueva "
                                                          "con `echo hola`", "pendiente"))
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@localhost"]
    sp.run(["git", "init", "-q"], cwd=repo, check=True)
    sp.run(["git", "add", "-A"], cwd=repo, check=True)
    sp.run([*git, "commit", "-qm", "base"], cwd=repo, check=True)
    sp.run(["git", "tag", "base"], cwd=repo, check=True)
    head = sp.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    (folder/"suite.json").write_text(json.dumps({"head": head, "ok": True}))
    pr.marcar_ultima(folder)
    monkeypatch.setattr(pr, "P", __import__("dataclasses").replace(pr.P, selectivas=["pytest"]))
    yo.marcar_fila("O3-A01", "bien")
    assert cola.rows(repo)["O3-A01"][2] == "verificada"
    assert cola.rows(plan.raiz)["O3-A01"][2] == "pendiente"  # el proyecto no se toca
    assert "O3-A01" in sp.run(["git", "log", "-1", "--format=%s"], cwd=repo, capture_output=True, text=True).stdout
    assert "verificada" in (folder/"cambios.patch").read_text()
    from codexnight import selectivas
    assert selectivas.comprobada(folder)  # solo cambiaron el registro y la evidencia
    monkeypatch.setattr(yo, "esta_activo", lambda: True)
    with pytest.raises(yo.NadaQueMarcar, match="detén"):
        yo.marcar_fila("O3-A02", "x")


def test_guiado(plan, monkeypatch, capsys):
    respuestas = iter(["1", "c", "s", "h", "s", "q"])
    monkeypatch.setattr("builtins.input", lambda *_: next(respuestas))
    yo.guiado()
    salida = capsys.readouterr().out
    assert "escuchar la voz nueva" in salida and "hola" in salida  # la salida del comando
    assert cola.rows(plan.raiz)["O3-A01"][2] == "verificada"
    evidencia = (plan.raiz/plan.progreso).read_text()
    assert "salió bien" in evidencia and "echo hola" in evidencia
    logs = list((pr.STATE/"yo").glob("O3-A01-*.log"))
    assert logs and "hola" in logs[0].read_text()


def test_guiado_flujo(plan, monkeypatch, capsys):
    espera = pr.STATE/"flujos/noche"
    espera.mkdir(parents=True)
    (espera/"yo.json").write_text(json.dumps({"paso": 0, "hecho": False, "titulo": "Revisar el informe",
                                              "comando": ["echo", "informe"]}))
    cosas = [c for c in yo.pendientes() if c["tipo"] == "flujo"]
    assert cosas == [{"tipo": "flujo", "clave": "noche", "titulo": "Revisar el informe", "accion": "Revisar el informe",
                      "comando": ["echo", "informe"], "instrucciones": None}]
    respuestas = iter(["3", "h", "s", "q"])
    monkeypatch.setattr("builtins.input", lambda *_: next(respuestas))
    yo.guiado()
    assert json.loads((espera/"yo.json").read_text())["hecho"]


def test_orden_hecho(plan, monkeypatch, capsys):
    from codexnight import cli
    monkeypatch.setattr(cli, "buscar_raiz", lambda _: plan.raiz)
    monkeypatch.setattr("sys.argv", ["codexnight", "yo", "hecho", "O3-A01", "--nota", "listo"])
    pr.BASE_ESTADO = plan.raiz/"base"
    cli.main()
    assert "verificada" in capsys.readouterr().out
    assert cola.rows(plan.raiz)["O3-A01"][2] == "verificada"
