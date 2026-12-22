"""Prueba de integración con un Codex y un Claude simulados, sin consumir tokens."""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess as sp
import sys
import threading
import time

import pytest

from ayuda import escribir_toml, usar
from codexnight import aislamiento, cola, integracion, proveedores
from codexnight import proyecto as pr
from codexnight.proyecto import cargar_proyecto

FAKE = '''#!/usr/bin/env python3
import sys
from pathlib import Path
if "--version" in sys.argv:
    sys.exit()
if "sandbox" in sys.argv:
    flag = Path("RETRYFLAG")
    if not flag.exists():
        flag.touch()
        sys.exit(1)
    print("1 passed")
    sys.exit()
claude = "claude-fake" in sys.argv
if not claude:
    assert "sandbox_workspace_write.network_access=true" in sys.argv
    assert "gpt-6.2-sol" in sys.argv and 'model_reasoning_effort="high"' in sys.argv
    assert Path(".artefactos").resolve() == Path(sys.argv[sys.argv.index("--add-dir")+1])
assert Path("models/existing").read_text() == "local"
assert Path("benchmarks/corpus/example.wav").is_symlink()
assert Path("venv").is_symlink()
key = sys.argv[-1].split()[3]
import time
time.sleep(1.5)  # Que los dos carriles se solapen.
Path(".artefactos/"+key).write_text("pesos")
plan = Path("docs/orion/TAREAS.md")
status = "bloqueada (presencia: voz nueva)" if key == "O3-A01" else "verificada"
plan.write_text(plan.read_text().replace(key+" | 1 | X | pendiente | —",key+" | 1 | X | "+status+" | [x](PROGRESO.md#x)"))
with Path("docs/orion/PROGRESO.md").open("a") as f:
    print(key, file=f)
if key == "O3-A02":
    Path("new.py").write_text("passed=True")
    Path("binding.lua").write_text("return true")
if claude:
    print('{"type":"result","subtype":"success","is_error":false,"usage":{"input_tokens":20,"output_tokens":5}}')
else:
    print('{"type":"turn.completed","usage":{"input_tokens":22,"output_tokens":3}}')
'''


@pytest.fixture
def p30(tmp_path):
    """Proyecto con el codexnight.toml de Orión 3.0 en tmp_path."""
    escribir_toml(tmp_path)
    p = usar(cargar_proyecto(tmp_path))
    (tmp_path/p.registro).parent.mkdir(parents=True, exist_ok=True)
    return p


def test_partial_status_and_dependencies(tmp_path, p30):
    root = tmp_path
    states = {
        "A04": "verificada (pruebas)",
        "A05": "verificada (simulación), pendiente física",
        "A06": "medida (rutas de salida), pendiente acústica",
        "B04": "integrada (pendiente teclado físico)",
        "A07": "pendiente",
        "B05": "integrada, pendiente de presencia: voz nueva",
        "C01": "en curso",
        "C02": "pendiente",
    }
    (root/p30.registro).write_text("".join(f"| O3-{k} | 1 | X | {v} | — |\n" for k, v in states.items()))
    deps = {"A05": "A04", "C02": "C01"}
    (root/p30.guia).write_text("".join(f"| O3-{k} · X | {deps.get(k, '—')} |\n" for k in states))
    # Lo físico o de presencia pasa al usuario; C02 espera a C01.
    assert list(cola.candidates(root, set())) == ["O3-A07", "O3-C01"]
    assert next(cola.candidates(root, {"O3-A07"})) == "O3-C01"
    assert sum(cola.is_open(s) for s in states.values()) == 7
    groups = cola.classify(root)
    assert [k for k, g in groups.items() if g == "tuya"] == ["O3-A05", "O3-A06", "O3-B04", "O3-B05"]
    assert groups["O3-C02"] == "espera"
    # Dos pasadas sin avance apartan la fila para revisarla.
    for _ in range(2):
        cola.record(tarea="O3-A07", nivel=2, avance=False)
    assert cola.classify(root)["O3-A07"] == "revisar"
    assert list(cola.candidates(root, set())) == ["O3-C01"]


def test_easy_first_and_escalation(tmp_path, p30):
    keys = ["O3-A06", "O3-D04", "O3-I01"]
    (tmp_path/p30.registro).write_text("".join(f"| {k} | 1 | X | pendiente | — |\n" for k in keys))
    (tmp_path/p30.guia).write_text("".join(f"| {k} · X | — |\n" for k in keys))
    assert list(cola.candidates(tmp_path, set())) == ["O3-I01", "O3-D04", "O3-A06"]
    assert [proveedores.codex_choice("O3-I01", a) for a in (1, 2, 3)] == [
        ("gpt-6.2-sol", "medium"), ("gpt-6.2-sol", "high"), ("gpt-6.3-astra", "medium")]
    assert proveedores.codex_choice("O3-A06", 1) == ("gpt-6.3-astra", "medium")
    assert [proveedores.claude_model("O3-I01", a) for a in (1, 2, 3)] == [
        proveedores.HAIKU, proveedores.SONNET, proveedores.OPUS]
    assert proveedores.claude_model("O3-A06", 1) == proveedores.OPUS
    assert proveedores.claude_effort("O3-A06", 1) == "high"
    assert aislamiento.allowed("benchmarks/results/presencia_a07.jsonl")


def test_carry_pending_and_set_aside(tmp_path, p30):
    src = tmp_path/"src"
    (src/"venv").mkdir(parents=True)
    (src/"a.py").write_text("uno\n")
    sp.check_call(["git", "init", "-q"], cwd=src)
    sp.check_call(["git", "add", "a.py"], cwd=src)
    sp.check_call(["git", "-c", "user.name=t", "-c", "user.email=t@l", "commit", "-qm", "i"], cwd=src)
    prev, new = tmp_path/"prev", tmp_path/"new"
    prev.mkdir()
    new.mkdir()
    aislamiento.snapshot(src, prev/"repo")
    (prev/"repo/a.py").write_text("dos\n")
    (prev/"repo/medida.jsonl").write_text("{}\n")
    (prev/"pendiente").write_text("O3-A07")
    notes = []
    aislamiento.snapshot(src, new/"repo")
    carried = integracion.carry_over(prev, new/"repo", notes.append)
    root = new/"repo"
    assert integracion.apply_patch(root, carried["O3-A07"][0])
    assert (root/"a.py").read_text() == "dos\n"
    assert (root/"medida.jsonl").exists()
    assert aislamiento.git(root, "diff", "--cached", "--name-only") == b""
    integracion.set_aside(root, new, "O3-A07", notes.append)
    assert aislamiento.git(root, "status", "--porcelain") == b""
    assert b"medida.jsonl" in (new/"fallidas/O3-A07.patch").read_bytes()
    assert (root/"venv").is_symlink()


def test_graph_points_to_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(proveedores, "GRAPH", "/usr/bin/code-review-graph")
    root = Path("/tmp/copia")
    codex = " ".join(proveedores.agent_command(root, root, "tarea", "gpt-6.2-sol", "high"))
    assert 'mcp_servers.code-review-graph.args=["serve", "--repo", "/tmp/copia"]' in codex
    assert 'mcp_servers.code-review-graph.cwd="/tmp/copia"' in codex
    claude = proveedores.claude_command(root, root, proveedores.SONNET, "tarea")
    config = json.loads(claude[claude.index("--mcp-config")+1])
    assert config["mcpServers"]["code-review-graph"]["args"] == ["serve", "--repo", "/tmp/copia"]
    assert "mcp__code-review-graph" in claude[claude.index("--allowedTools")+1]
    log = tmp_path/"log"
    log.write_text("\n".join([
        '{"type":"item.completed","item":{"type":"mcp_tool_call","server":"code-review-graph","tool":"query_graph_tool"}}',
        '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"mcp__code-review-graph__query_graph_tool"},{"type":"tool_use","name":"Read"}]}}']))
    assert proveedores.graph_calls(log) == 2


def test_merge_rows(p30):
    row = lambda k, s: f"| O3-{k} | 1 | X | {s} | — |\n"
    base = "# Registro\n" + row("A01", "pendiente") + row("A02", "pendiente")
    ours = "# Registro\n" + row("A01", "verificada") + row("A02", "pendiente")
    theirs = "# Registro\n" + row("A01", "pendiente") + row("A02", "medida")
    # Filas vecinas cambiadas en ramas distintas: git choca, el controlador no.
    assert integracion.merge_rows(base, ours, theirs) == "# Registro\n" + row("A01", "verificada") + row("A02", "medida")
    assert integracion.merge_rows(base, ours, "# Registro\n" + row("A01", "medida") + row("A02", "pendiente")) is None
    assert integracion.merge_rows(base, ours, "# Otro\n" + row("A01", "pendiente") + row("A02", "medida")) is None


def test_named_blocker_waits(tmp_path, p30):
    (tmp_path/p30.registro).write_text(
        "| O3-D04 | 1 | X | medida (x), pendiente de enrutar en el agente (o3-d08) | — |\n"
        "| O3-D08 | 1 | X | pendiente | — |\n"
        "| O3-E03 | 1 | X | medida (x), llamadas pendientes de D11 | — |\n"
        "| O3-D11 | 1 | X | pendiente | — |\n")
    (tmp_path/p30.guia).write_text("| O3-D04 · X | — |\n| O3-D08 · X | D04 |\n")
    groups = cola.classify(tmp_path)
    assert (groups["O3-D04"], groups["O3-D08"]) == ("espera", "lista")
    assert groups["O3-E03"] == "espera"


def test_both_lanes_work_and_lock_guards_measurements(tmp_path, p30, monkeypatch):
    folder = tmp_path
    sup = integracion.Supervisor(folder, argparse.Namespace(hours=1, tokens=0, tasks=30, carriles=2,
                                                            solo_claude=False))
    sup.poll = 0.02
    queue = ["O3-A06", "O3-F01"]  # mide, código: ya no se esperan entre sí
    monkeypatch.setattr(integracion, "candidates", lambda root, skip: iter([k for k in queue if k not in skip]))

    class Dummy:
        def __init__(self, name):
            self.name, self.pending, self.state = name, folder/f"{name}.pendiente", {}

        def note(self, _):
            pass

        def phase(self, **fields):
            self.state.update(fields)
    a, b = Dummy("codex"), Dummy("claude")
    sup.lanes = [a, b]
    assert (sup.acquire(a), sup.acquire(b)) == ("O3-A06", "O3-F01")
    # Una medición con el candado exclusivo detiene lo pesado (pytest) hasta que termina.
    lock = aislamiento.equipment_lock()
    lock.parent.mkdir(parents=True, exist_ok=True)
    measuring = open(lock, "a")
    fcntl.flock(measuring, fcntl.LOCK_EX)
    done, notes = [], []

    def heavy():
        with aislamiento.heavy_work(notes.append):
            done.append(1)
    worker = threading.Thread(target=heavy)
    worker.start()
    time.sleep(.2)
    assert (done, notes) == ([], ["Espera a que termine una medición del otro agente"])
    fcntl.flock(measuring, fcntl.LOCK_UN)
    worker.join(2)
    assert done == [1]
    # Lo pesado es compartido: dos a la vez no se bloquean.
    with aislamiento.heavy_work(), aislamiento.heavy_work():
        pass
    measuring.close()


def test_timeouts(p30):
    for key, hours in (("O3-A05", 2), ("O3-I04", 10), ("O3-D04", 1)):
        assert pr.timeout_seconds(key) == hours * 3600
    assert "1 h de reloj real" in proveedores.prompt("O3-A05", "")


def test_real_quota_events_only(tmp_path):
    log = tmp_path/"events"
    for item in [
        '{"type":"item.completed","item":{"text":"usage limit"}}',
        '{"type":"turn.failed","error":{"message":"Connection reset"}}',
        '{"type":"result","is_error":false,"result":"usage limit"}',
        '{"type":"error","message":"429 Too Many Requests"}',
    ]:
        log.write_text(item)
        assert proveedores.quota(log) == 0
    log.write_text('{"type":"turn.failed","error":{"code":"usage_limit_reached","resets_in_seconds":120}}')
    assert proveedores.quota(log) == 125
    log.write_text('{"type":"result","is_error":true,"result":"You’ve hit your session limit"}')
    assert proveedores.quota(log) > 0


def test_fallback_and_recovery(tmp_path, p30, monkeypatch):
    calls = []

    def simulate(cmd, cwd, log, deadline):
        model = cmd[cmd.index("--model" if "claude" in cmd else "-m")+1]
        calls.append(model)
        if len(calls) == 1:
            (cwd/"partial").write_text("avance")
            log.write_text('{"type":"error","message":"You hit your usage limit"}')
            return 1
        assert (cwd/"partial").read_text() == "avance"
        if "claude" not in cmd:
            log.write_text('{"type":"turn.completed","usage":{"output_tokens":3}}')
        else:
            log.write_text('{"type":"result","subtype":"success","is_error":false,"usage":{"input_tokens":1,"cache_read_input_tokens":1,"output_tokens":1}}')
        return 0
    monkeypatch.setattr(proveedores, "run", simulate)
    monkeypatch.setattr(proveedores, "check_subscription", lambda: None)
    root = tmp_path/"copia"
    root.mkdir()
    cooldown = {"codex": 0, "claude": 0}
    for i, key in enumerate(["O3-C08", "O3-A05", "O3-D08", "O3-F01"]):
        if i == 3:
            cooldown["codex"] = 0
        result = proveedores.dispatch(root, root, root, key, 1, "task", time.monotonic()+10, cooldown, lambda _: None)
        assert result == ("ok", [2, 2, 2, 3][i])  # Claude pesa la caché a 0,1; Codex no la usa
    assert calls == ["gpt-6.2-sol", proveedores.HAIKU, proveedores.OPUS, proveedores.OPUS, "gpt-6.2-sol"]
    assert proveedores.claude_model("O3-C08", 3) == proveedores.OPUS


def test_persistent_pytest_error_does_not_request_new_measurement(tmp_path, p30, monkeypatch):
    def fail(cmd, root, log, deadline):
        log.write_text("FAILED tests/test_remoto.py::test_https")
        return 1
    monkeypatch.setattr(aislamiento, "run", fail)
    root = tmp_path/"copia"
    root.mkdir()
    error = aislamiento.run_suite(root, root/"attempt", time.monotonic()+10, lambda _: None)
    assert "test_https" in error
    assert len(list(root.glob("*.recursos"))) == 3
    repair = proveedores.prompt("O3-A05", error, validation_only=True)
    assert "Ejecuta la prueba de resistencia" not in repair
    assert "No repitas el ensayo" in repair


# El servicio real se lanza con este envoltorio: los agentes y la suite son el FAKE de arriba.
SHIM = """import sys
from pathlib import Path
from codexnight import aislamiento, cli, integracion, proveedores, proyecto
proyecto.BASE_ESTADO = Path({estado!r})
proyecto.LANZADOR = [sys.executable, {shim!r}]
proveedores.CODEX = proveedores.EXEC[0] = {fake!r}
proveedores.GRAPH = integracion.GRAPH = None
aislamiento.test_command = lambda root, order, apart=False: [{fake!r}, "sandbox"]
# Claude simulado: mismo agente falso, sin bubblewrap ni suscripción.
proveedores.claude_command = lambda root, cache, model, task, effort="medium": [{fake!r}, "claude-fake", "--model", model, task]
proveedores.check_subscription = lambda: None
cli.main()
"""


def test_systemd(tmp_path):
    src = tmp_path/"project"
    src.mkdir()
    escribir_toml(src)
    fake = tmp_path/"fake"
    fake.write_text(FAKE.replace("RETRYFLAG", f"{tmp_path}/retry"))
    fake.chmod(0o700)
    shim = tmp_path/"lanzador.py"
    shim.write_text(SHIM.format(estado=str(tmp_path/"state"), shim=str(shim), fake=str(fake)))

    def invoke(*cmd):
        return sp.check_output(cmd, cwd=src, text=True)

    def codexnight(*args):
        return invoke(sys.executable, shim, *args)
    invoke("git", "init", "-q")
    invoke("git", "-c", "user.name=test", "-c", "user.email=test@localhost", "commit", "--allow-empty", "-qm", "init")
    (src/"venv").mkdir()
    (src/"models").mkdir()
    (src/"models/existing").write_text("local")
    (src/"benchmarks/corpus").mkdir(parents=True)
    (src/"benchmarks/corpus/example.wav").touch()
    docs = src/"docs/orion"
    docs.mkdir(parents=True)
    (docs/"PROGRESO.md").write_text("previo\n")
    (src/"private.db").write_text("personal")
    (src/"ORION-3.0-GUIA-DE-IMPLEMENTACION.md").write_text(
        "| O3-A01 · X | — |\n| O3-A02 · X | — |\n| O3-A03 · X | A01 |\n")
    (docs/"TAREAS.md").write_text("".join(f"| O3-A0{i} | 1 | X | pendiente | — |\n" for i in range(1, 4)))

    def start(*args):
        codexnight(*args)
        for _ in range(300):
            status = codexnight("status")
            if "detenido" in status.splitlines()[0]:
                return codexnight("log")
            time.sleep(.1)
        pytest.fail(status)
    log = start("--tokens", "20", "--una-vez")
    assert "Límite de tiempo o tokens" in log
    log = start("resume")
    assert "Reintentando solo pytest" in log
    assert "Sin más filas" in log
    assert "O3-A03 intento" not in log
    # Los dos carriles trabajaron a la vez y sus filas vecinas se combinaron.
    assert "[codex] O3-A01 intento 1" in log
    assert "[claude] O3-A02 intento 1" in log
    folder = next((tmp_path/"state").glob("*/ultima"))
    repo = folder/"repo"
    plan = (repo/"docs/orion/TAREAS.md").read_text()
    assert "O3-A01 | 1 | X | bloqueada (presencia: voz nueva)" in plan
    assert "O3-A02 | 1 | X | verificada" in plan
    assert sorted((repo/"docs/orion/PROGRESO.md").read_text().split()) == ["O3-A01", "O3-A02", "previo"]
    assert not (repo/"private.db").exists()
    assert not (src/"new.py").exists()
    changes = invoke("git", "-C", repo, "diff", "--name-only", "base", "HEAD")
    assert set(changes.splitlines()) == {"new.py", "binding.lua", "docs/orion/TAREAS.md", "docs/orion/PROGRESO.md"}
    # Simular un carril interrumpido durante la validación de un turno ya completo.
    lane = folder/"carriles/codex"
    lrepo = lane/"repo"
    invoke("git", "-C", lrepo, "reset", "-q", "--hard", invoke("git", "-C", repo, "rev-parse", "HEAD").strip())
    task = "O3-A03"
    previous = (lrepo/"docs/orion/TAREAS.md").read_text()
    (lrepo/"docs/orion/TAREAS.md").write_text(previous.replace(
        "O3-A03 | 1 | X | pendiente | —", "O3-A03 | 1 | X | medida | [x](PROGRESO.md#x)"))
    with (lrepo/"docs/orion/PROGRESO.md").open("a") as file:
        print(task, file=file)
    (lane/"pendiente").write_text(task)
    (folder/"O3-A03-1.jsonl").write_text('{"type":"turn.completed","usage":{}}')
    head = invoke("git", "-C", lrepo, "rev-parse", "HEAD").strip()
    (lane/"validacion.json").write_text(json.dumps({"task": task, "base": head}))
    log = start("resume")
    assert "O3-A03 validando los cambios pendientes" in log
    assert "O3-A03 intento" not in log
    assert not (lane/"validacion.json").exists()
    assert "O3-A03 | 1 | X | medida" in (repo/"docs/orion/TAREAS.md").read_text()
    invoke("git", "apply", "--check", folder/"cambios.patch")
    codexnight("apply")
    assert (src/"new.py").read_text() == "passed=True"
    assert "Avance del plan" in codexnight("status")
    assert "O3-A01" in codexnight("yo")
    # Una ejecución nueva arrastra lo validado de la anterior y no repite filas.
    invoke("git", "apply", "-R", folder/"cambios.patch")
    assert not (src/"new.py").exists()
    log = start("start", "--una-vez")
    assert "Arrastradas 3 tareas validadas" in log
    assert "Sin más filas" in log
    assert "intento" not in log.split("Arrastradas")[1]
    assert (folder/"repo/new.py").read_text() == "passed=True"
