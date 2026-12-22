"""Pruebas selectivas en la sesión y suite completa al cerrar el lote y antes de apply."""
import dataclasses
import json
import subprocess as sp
import time
import types

import pytest

from codexnight import aislamiento, control, selectivas
from codexnight import proyecto as pr

SELECTIVAS = ["./venv/bin/python", "-m", "pytest", "-q", "$pruebas"]


@pytest.fixture
def repo(p30, monkeypatch):
    raiz = p30.raiz
    archivos = {
        "src/pkg/__init__.py": "", "src/pkg/corte.py": "def cortar(): pass\n", "src/pkg/voz.py": "",
        "src/pkg/sin_pruebas.py": "", "src/pkg/ui/__init__.py": "",
        "tests/test_corte.py": "from pkg.corte import cortar\n", "tests/test_varios.py": "from pkg import voz\n",
        "tests/test_otro.py": "import os\n", "tests/test_ui.py": "import pkg.ui\n",
        "tests/conftest.py": "", "docs/nota.md": "", "datos/x.json": "{}",
    }
    for ruta, texto in archivos.items():
        (raiz/ruta).parent.mkdir(parents=True, exist_ok=True)
        (raiz/ruta).write_text(texto)
    monkeypatch.setattr(pr, "P", dataclasses.replace(pr.P, selectivas=SELECTIVAS))
    return raiz


def test_elegir(repo):
    assert selectivas.elegir(repo, ["src/pkg/corte.py"]) == ["tests/test_corte.py"]
    assert selectivas.elegir(repo, ["src/pkg/voz.py"]) == ["tests/test_varios.py"]  # from pkg import voz
    assert selectivas.elegir(repo, ["src/pkg/ui/__init__.py"]) == ["tests/test_ui.py"]
    assert selectivas.elegir(repo, ["tests/test_otro.py", "src/pkg/corte.py"]) == ["tests/test_corte.py",
                                                                                   "tests/test_otro.py"]
    assert selectivas.elegir(repo, ["docs/nota.md"]) == []  # solo documentación: nada que probar
    registro = str(pr.P.registro)
    assert selectivas.elegir(repo, [registro, "src/pkg/corte.py"]) == ["tests/test_corte.py"]
    for todo in ("pyproject.toml", "tests/conftest.py", "src/pkg/sin_pruebas.py", "datos/x.json",
                 "requirements-dev.txt"):
        assert selectivas.elegir(repo, [todo]) is None, todo  # en la duda, la suite entera


def test_orden(repo):
    assert selectivas.orden(["a", "b"]) == ["./venv/bin/python", "-m", "pytest", "-q", "a", "b"]
    pr.P = dataclasses.replace(pr.P, selectivas=["pytest", "-x"])
    assert selectivas.orden(["a"]) == ["pytest", "-x", "a"]


def test_cambiados(repo):
    sp.run(["git", "init", "-q"], cwd=repo, check=True)
    sp.run(["git", "add", "-A"], cwd=repo, check=True)
    sp.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "x"], cwd=repo, check=True)
    (repo/"src/pkg/corte.py").write_text("def cortar(): return 1\n")
    (repo/"tests/test_nuevo.py").write_text("")
    assert selectivas.cambiados(repo) == ["src/pkg/corte.py", "tests/test_nuevo.py"]


def test_run_suite_selectiva(repo, monkeypatch):
    corridas = []

    def run(cmd, root, log, deadline):
        corridas.append(cmd[cmd.index("--")+1:])
        log.write_text("1 passed")
        return 0
    monkeypatch.setattr(aislamiento, "run", run)
    notas = []
    error = aislamiento.run_suite(repo, repo/"intento", time.monotonic()+10, notas.append,
                                  pruebas=["tests/test_corte.py"])
    assert error == "" and corridas == [selectivas.orden(["tests/test_corte.py"])]  # sin «aparte» ni suite
    assert aislamiento.run_suite(repo, repo/"intento", time.monotonic()+10, notas.append, pruebas=[]) == ""
    assert len(corridas) == 1 and any("ninguna prueba afectada" in n for n in notas)
    aislamiento.run_suite(repo, repo/"intento", time.monotonic()+10, notas.append)
    assert corridas[-1] == pr.P.suite  # sin lista: la suite entera


def test_suite_final_y_apply(repo, monkeypatch, tmp_path):
    folder = pr.STATE/"20261221-000000-000000"
    raiz = folder/"repo"
    raiz.mkdir(parents=True)
    sp.run(["git", "init", "-q"], cwd=raiz, check=True)
    sp.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-q", "--allow-empty", "-m", "x"],
           cwd=raiz, check=True)
    resultados = iter(["pytest salió con 1. FAILED tests/test_corte.py", "", ""])
    llamadas = []
    monkeypatch.setattr(selectivas, "run_suite", lambda root, prefix, deadline, note: llamadas.append(root)
                        or next(resultados))
    assert not selectivas.suite_final(folder, time.monotonic()+10, print)
    assert not selectivas.comprobada(folder)
    assert selectivas.suite_final(folder, time.monotonic()+10, print)
    assert selectivas.comprobada(folder) and json.loads((folder/"suite.json").read_text())["ok"]
    pr.marcar_ultima(folder)
    (folder/"cambios.patch").write_text("")
    aplicados = []
    monkeypatch.setattr(control, "git", lambda root, *args: aplicados.append(args))
    monkeypatch.setattr(control, "sp", types.SimpleNamespace(run=lambda *a, **k: sp.CompletedProcess(a, 0, "", "")))
    control.aplicar()  # suite ya comprobada para este HEAD: no la repite
    assert len(llamadas) == 2 and aplicados
    sp.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-q", "--allow-empty", "-m", "y"],
           cwd=raiz, check=True)
    control.aplicar()  # HEAD nuevo: corre la suite antes de aplicar
    assert len(llamadas) == 3
    (folder/"suite.json").unlink()
    monkeypatch.setattr(selectivas, "run_suite", lambda *a: "pytest salió con 1. FAILED x")
    with pytest.raises(RuntimeError, match="suite"):
        control.aplicar()


def test_sin_selectivas_nada_cambia(p30):
    assert pr.P.selectivas is None
    assert selectivas.comprobada(pr.STATE/"no-existe")  # sin selectivas, apply no exige la suite final


def test_punta_a_punta(tmp_path):
    """Servicio simulado con selectivas: la sesión corre solo la prueba del módulo; el cierre, la suite entera."""
    from ayuda import simulado
    src, codexnight, invoke = simulado(tmp_path)
    toml = src/"codexnight.toml"
    toml.write_text(toml.read_text().replace("[pruebas]\n", '[pruebas]\nselectivas = ["pytest", "-q", "$pruebas"]\n'))
    (src/"tests").mkdir()
    (src/"tests/test_new.py").write_text("from new import passed\n")
    registro = src/"docs/orion/TAREAS.md"
    registro.write_text(registro.read_text().replace("O3-A01 | 1 | X | pendiente | —",
                                                     "O3-A01 | 1 | X | verificada | [x](PROGRESO.md#x)"))
    codexnight("start", "--una-vez", "--carriles", "1", "--tasks", "1")
    for _ in range(300):
        if "detenido" in codexnight("status").splitlines()[0]:
            break
        time.sleep(.1)
    log = codexnight("log")
    assert "O3-A02 comprobando pytest · 1 archivos de prueba afectados" in log, log
    suites = (tmp_path/"suites.log").read_text().splitlines()
    sesion = [s for s in suites if s.startswith("pytest -q")]
    assert sesion and set(sesion) == {"pytest -q tests/test_new.py"}, suites
    assert "Suite completa: bien" in log
    assert suites[-1] == " ".join(pr.cargar_proyecto(src).suite)  # la última corrida, la suite entera
    folder = next((tmp_path/"state").glob("*/ultima")).resolve()
    assert json.loads((folder/"suite.json").read_text())["ok"]
    antes = len(suites)
    codexnight("apply")  # ya comprobada sobre este HEAD: no la repite
    assert len((tmp_path/"suites.log").read_text().splitlines()) == antes
    assert (src/"new.py").read_text() == "passed=True"
