"""Prueba de integración con un Codex simulado, sin consumir tokens."""
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import tempfile
import time
import atexit
import json
import sys
import unittest

from ayuda import ORION30, escribir_toml, usar
from codexnight.proyecto import cargar_proyecto

CLI = Path(__file__).resolve().parents[1] / "src/codexnight/cli.py"
_CARPETAS = []
atexit.register(lambda: [c.cleanup() for c in _CARPETAS])


def cargar(raiz=None):
    """El módulo recién cargado, con el proyecto de Orión 3.0 escrito en raiz (o en una carpeta temporal)."""
    m = runpy.run_path(str(CLI))
    if raiz is None:
        _CARPETAS.append(tempfile.TemporaryDirectory())
        raiz = _CARPETAS[-1].name
    escribir_toml(raiz)
    m["P"] = usar(m, cargar_proyecto(raiz))["P"]
    return m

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

class Night(unittest.TestCase):
    def test_partial_status_and_dependencies(self):
        runner = cargar()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner["classify"].__globals__["HISTORY"] = root/"historial.jsonl"
            plan = root/runner["P"].registro
            plan.parent.mkdir(parents=True)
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
            plan.write_text("".join(f"| O3-{k} | 1 | X | {v} | — |\n" for k,v in states.items()))
            deps = {"A05": "A04", "C02": "C01"}
            (root/runner["P"].guia).write_text("".join(
                f"| O3-{k} · X | {deps.get(k, '—')} |\n" for k in states))
            # Lo físico o de presencia pasa al usuario; C02 espera a C01.
            self.assertEqual(list(runner["candidates"](root, set())), ["O3-A07", "O3-C01"])
            self.assertEqual(next(runner["candidates"](root, {"O3-A07"})), "O3-C01")
            self.assertEqual(sum(runner["is_open"](s) for s in states.values()), 7)
            groups = runner["classify"](root)
            self.assertEqual([k for k, g in groups.items() if g == "tuya"],
                             ["O3-A05", "O3-A06", "O3-B04", "O3-B05"])
            self.assertEqual(groups["O3-C02"], "espera")
            # Dos pasadas sin avance apartan la fila para revisarla.
            for _ in range(2):
                runner["record"](tarea="O3-A07", nivel=2, avance=False)
            self.assertEqual(runner["classify"](root)["O3-A07"], "revisar")
            self.assertEqual(list(runner["candidates"](root, set())), ["O3-C01"])

    def test_easy_first_and_escalation(self):
        m = cargar()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m["classify"].__globals__["HISTORY"] = root/"historial.jsonl"
            (root/m["P"].registro).parent.mkdir(parents=True)
            keys = ["O3-A06", "O3-D04", "O3-I01"]
            (root/m["P"].registro).write_text("".join(f"| {k} | 1 | X | pendiente | — |\n" for k in keys))
            (root/m["P"].guia).write_text("".join(f"| {k} · X | — |\n" for k in keys))
            self.assertEqual(list(m["candidates"](root, set())), ["O3-I01", "O3-D04", "O3-A06"])
        self.assertEqual([m["codex_choice"]("O3-I01", a) for a in (1, 2, 3)],
                         [("gpt-6.2-sol", "medium"), ("gpt-6.2-sol", "high"), ("gpt-6.3-astra", "medium")])
        self.assertEqual(m["codex_choice"]("O3-A06", 1), ("gpt-6.3-astra", "medium"))
        self.assertEqual([m["claude_model"]("O3-I01", a) for a in (1, 2, 3)],
                         [m["HAIKU"], m["SONNET"], m["OPUS"]])
        self.assertEqual(m["claude_model"]("O3-A06", 1), m["OPUS"])
        self.assertEqual(m["claude_effort"]("O3-A06", 1), "high")
        self.assertTrue(m["allowed"]("benchmarks/results/presencia_a07.jsonl"))

    def test_carry_pending_and_set_aside(self):
        m = cargar()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp/"src"
            (src/"venv").mkdir(parents=True)
            (src/"a.py").write_text("uno\n")
            sp.check_call(["git","init","-q"], cwd=src)
            sp.check_call(["git","add","a.py"], cwd=src)
            sp.check_call(["git","-c","user.name=t","-c","user.email=t@l","commit","-qm","i"], cwd=src)
            prev, new = tmp/"prev", tmp/"new"
            prev.mkdir(); new.mkdir()
            m["snapshot"](src, prev/"repo")
            (prev/"repo/a.py").write_text("dos\n")
            (prev/"repo/medida.jsonl").write_text("{}\n")
            (prev/"pendiente").write_text("O3-A07")
            notes = []
            m["snapshot"](src, new/"repo")
            carried = m["carry_over"](prev, new/"repo", notes.append)
            root = new/"repo"
            self.assertTrue(m["apply_patch"](root, carried["O3-A07"][0]))
            self.assertEqual((root/"a.py").read_text(), "dos\n")
            self.assertTrue((root/"medida.jsonl").exists())
            self.assertEqual(m["git"](root, "diff", "--cached", "--name-only"), b"")
            m["set_aside"](root, new, "O3-A07", notes.append)
            self.assertEqual(m["git"](root, "status", "--porcelain"), b"")
            self.assertIn(b"medida.jsonl", (new/"fallidas/O3-A07.patch").read_bytes())
            self.assertTrue((root/"venv").is_symlink())

    def test_graph_points_to_copy(self):
        m = cargar()
        if not m["GRAPH"]:
            self.skipTest("code-review-graph no instalado")
        root = Path("/tmp/copia")
        codex = " ".join(m["agent_command"](root, root, "tarea", "gpt-6.2-sol", "high"))
        self.assertIn('mcp_servers.code-review-graph.args=["serve", "--repo", "/tmp/copia"]', codex)
        self.assertIn('mcp_servers.code-review-graph.cwd="/tmp/copia"', codex)
        claude = m["claude_command"](root, root, m["SONNET"], "tarea")
        config = json.loads(claude[claude.index("--mcp-config")+1])
        self.assertEqual(config["mcpServers"]["code-review-graph"]["args"], ["serve", "--repo", "/tmp/copia"])
        self.assertIn("mcp__code-review-graph", claude[claude.index("--allowedTools")+1])
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp)/"log"
            log.write_text("\n".join([
                '{"type":"item.completed","item":{"type":"mcp_tool_call","server":"code-review-graph","tool":"query_graph_tool"}}',
                '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"mcp__code-review-graph__query_graph_tool"},{"type":"tool_use","name":"Read"}]}}']))
            self.assertEqual(m["graph_calls"](log), 2)

    def test_merge_rows(self):
        m = cargar()
        row = lambda k, s: f"| O3-{k} | 1 | X | {s} | — |\n"
        base = "# Registro\n" + row("A01", "pendiente") + row("A02", "pendiente")
        ours = "# Registro\n" + row("A01", "verificada") + row("A02", "pendiente")
        theirs = "# Registro\n" + row("A01", "pendiente") + row("A02", "medida")
        # Filas vecinas cambiadas en ramas distintas: git choca, el controlador no.
        self.assertEqual(m["merge_rows"](base, ours, theirs),
                         "# Registro\n" + row("A01", "verificada") + row("A02", "medida"))
        self.assertIsNone(m["merge_rows"](base, ours, "# Registro\n" + row("A01", "medida") + row("A02", "pendiente")))
        self.assertIsNone(m["merge_rows"](base, ours, "# Otro\n" + row("A01", "pendiente") + row("A02", "medida")))

    def test_named_blocker_waits(self):
        m = cargar()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m["classify"].__globals__["HISTORY"] = root/"historial.jsonl"
            (root/m["P"].registro).parent.mkdir(parents=True)
            (root/m["P"].registro).write_text(
                "| O3-D04 | 1 | X | medida (x), pendiente de enrutar en el agente (o3-d08) | — |\n"
                "| O3-D08 | 1 | X | pendiente | — |\n"
                "| O3-E03 | 1 | X | medida (x), llamadas pendientes de D11 | — |\n"
                "| O3-D11 | 1 | X | pendiente | — |\n")
            (root/m["P"].guia).write_text("| O3-D04 · X | — |\n| O3-D08 · X | D04 |\n")
            groups = m["classify"](root)
            self.assertEqual((groups["O3-D04"], groups["O3-D08"]), ("espera", "lista"))
            self.assertEqual(groups["O3-E03"], "espera")

    def test_both_lanes_work_and_lock_guards_measurements(self):
        import argparse, fcntl, threading
        m = cargar()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            m["heavy_work"].__globals__["STATE"] = folder
            sup = m["Supervisor"](folder, argparse.Namespace(hours=1, tokens=0, tasks=30, carriles=2, solo_claude=False))
            sup.poll = 0.02
            queue = ["O3-A06", "O3-F01"]  # mide, código: ya no se esperan entre sí
            sup.acquire.__globals__.update(candidates=lambda root, skip: iter([k for k in queue if k not in skip]))
            class Dummy:
                def __init__(self, name):
                    self.name, self.pending, self.state = name, folder/f"{name}.pendiente", {}
                def note(self, _): pass
                def phase(self, **fields): self.state.update(fields)
            a, b = Dummy("codex"), Dummy("claude")
            sup.lanes = [a, b]
            self.assertEqual((sup.acquire(a), sup.acquire(b)), ("O3-A06", "O3-F01"))
            # Una medición con el candado exclusivo detiene lo pesado (pytest) hasta que termina.
            lock = m["equipment_lock"]()
            lock.parent.mkdir(parents=True, exist_ok=True)
            measuring = open(lock, "a")
            fcntl.flock(measuring, fcntl.LOCK_EX)
            done, notes = [], []
            def heavy():
                with m["heavy_work"](notes.append):
                    done.append(1)
            worker = threading.Thread(target=heavy)
            worker.start()
            time.sleep(.2)
            self.assertEqual((done, notes), ([], ["Espera a que termine una medición del otro agente"]))
            fcntl.flock(measuring, fcntl.LOCK_UN)
            worker.join(2)
            self.assertEqual(done, [1])
            # Lo pesado es compartido: dos a la vez no se bloquean.
            with m["heavy_work"](), m["heavy_work"]():
                pass
            measuring.close()

    def test_timeouts(self):
        runner = cargar()
        for key, hours in (("O3-A05", 2), ("O3-I04", 10), ("O3-D04", 1)):
            self.assertEqual(runner["timeout_seconds"](key), hours * 3600)
        self.assertIn("1 h de reloj real", runner["prompt"]("O3-A05", ""))

    def test_real_quota_events_only(self):
        m = cargar()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp)/"events"
            for item in [
                '{"type":"item.completed","item":{"text":"usage limit"}}',
                '{"type":"turn.failed","error":{"message":"Connection reset"}}',
                '{"type":"result","is_error":false,"result":"usage limit"}',
                '{"type":"error","message":"429 Too Many Requests"}',
            ]:
                log.write_text(item)
                self.assertEqual(m["quota"](log), 0)
            log.write_text('{"type":"turn.failed","error":{"code":"usage_limit_reached","resets_in_seconds":120}}')
            self.assertEqual(m["quota"](log), 125)
            log.write_text('{"type":"result","is_error":true,"result":"You’ve hit your session limit"}')
            self.assertGreater(m["quota"](log), 0)

    def test_fallback_and_recovery(self):
        m = cargar()
        dispatch = m["dispatch"]
        calls = []
        def simulate(cmd, cwd, log, deadline):
            model = cmd[cmd.index("--model" if "claude" in cmd else "-m")+1]
            calls.append(model)
            if len(calls) == 1:
                (cwd/"partial").write_text("avance")
                log.write_text('{"type":"error","message":"You hit your usage limit"}')
                return 1
            self.assertEqual((cwd/"partial").read_text(), "avance")
            if "claude" not in cmd:
                log.write_text('{"type":"turn.completed","usage":{"output_tokens":3}}')
            else:
                log.write_text('{"type":"result","subtype":"success","is_error":false,"usage":{"input_tokens":1,"cache_read_input_tokens":1,"output_tokens":1}}')
            return 0
        dispatch.__globals__.update(run=simulate, check_subscription=lambda: None)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cooldown = {"codex":0,"claude":0}
            for i,key in enumerate(["O3-C08","O3-A05","O3-D08","O3-F01"]):
                if i == 3:
                    cooldown["codex"] = 0
                result = dispatch(root,root,root,key,1,"task",time.monotonic()+10,cooldown,lambda _:None)
                self.assertEqual(result,("ok",[2,2,2,3][i]))  # Claude pesa la caché a 0,1; Codex no la usa
            self.assertEqual(calls, ["gpt-6.2-sol",m["HAIKU"],m["OPUS"],m["OPUS"],"gpt-6.2-sol"])
            self.assertEqual(m["claude_model"]("O3-C08",3), m["OPUS"])

    def test_persistent_pytest_error_does_not_request_new_measurement(self):
        m = cargar()
        def fail(cmd, root, log, deadline):
            log.write_text("FAILED tests/test_remoto.py::test_https")
            return 1
        suite = m["run_suite"]
        suite.__globals__["run"] = fail
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            error = suite(root, root/"attempt", time.monotonic()+10, lambda _: None)
            self.assertIn("test_https", error)
            self.assertEqual(len(list(root.glob("*.recursos"))),3)
            repair = m["prompt"]("O3-A05", error, validation_only=True)
            self.assertNotIn("Ejecuta la prueba de resistencia",repair)
            self.assertIn("No repitas el ensayo",repair)

    def test_systemd(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"project"
            path = src/"scripts/codexnight/codexnight"
            path.parent.mkdir(parents=True)
            shutil.copy2(CLI, path)
            escribir_toml(src)
            fake = Path(tmp)/"fake"
            fake.write_text(FAKE.replace("RETRYFLAG", f"{tmp}/retry"))
            fake.chmod(0o700)
            text = path.read_text().replace("run(test_command(root, order, apart),", 'run([CODEX, "sandbox"],')
            text = text.replace('LANZADOR = [sys.executable, "-I", "-m", "codexnight"]', f'LANZADOR = [sys.executable, "{path}"]')
            text = text.replace('EXEC = [CODEX,', f'BASE_ESTADO = Path("{tmp}")/"state"\nCODEX = "{fake}"\nGRAPH = None\nEXEC = [CODEX,')
            # Claude simulado: mismo agente falso, sin bubblewrap ni suscripción.
            text = text.replace('if __name__ == "__main__":', f"""def claude_command(root, cache, model, task, effort="medium"):
    return ["{fake}", "claude-fake", "--model", model, task]


def check_subscription():
    pass


if __name__ == "__main__":""")
            path.write_text(text)
            def invoke(*cmd):
                return sp.check_output(cmd, cwd=src, text=True)
            invoke("git","init","-q")
            invoke("git","-c","user.name=test","-c","user.email=test@localhost","commit","--allow-empty","-qm","init")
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
            (docs/"TAREAS.md").write_text("".join(
                f"| O3-A0{i} | 1 | X | pendiente | — |\n" for i in range(1,4)))
            def start(*args):
                invoke(sys.executable, path,*args)
                for _ in range(300):
                    status = invoke(sys.executable, path,"status")
                    if "detenido" in status.splitlines()[0]:
                        return invoke(sys.executable, path,"log")
                    time.sleep(.1)
                self.fail(status)
            log = start("--tokens","20","--una-vez")
            self.assertIn("Límite de tiempo o tokens", log)
            log = start("resume")
            self.assertIn("Reintentando solo pytest", log)
            self.assertIn("Sin más filas", log)
            self.assertNotIn("O3-A03 intento", log)
            # Los dos carriles trabajaron a la vez y sus filas vecinas se combinaron.
            self.assertIn("[codex] O3-A01 intento 1", log)
            self.assertIn("[claude] O3-A02 intento 1", log)
            folder = next((Path(tmp)/"state").glob("*/ultima"))
            repo = folder/"repo"
            plan = (repo/"docs/orion/TAREAS.md").read_text()
            self.assertIn("O3-A01 | 1 | X | bloqueada (presencia: voz nueva)", plan)
            self.assertIn("O3-A02 | 1 | X | verificada", plan)
            self.assertEqual(sorted((repo/"docs/orion/PROGRESO.md").read_text().split()), ["O3-A01","O3-A02","previo"])
            self.assertFalse((repo/"private.db").exists())
            self.assertFalse((src/"new.py").exists())
            changes = invoke("git","-C",repo,"diff","--name-only","base","HEAD")
            self.assertEqual(set(changes.splitlines()), {"new.py","binding.lua","docs/orion/TAREAS.md","docs/orion/PROGRESO.md"})
            # Simular un carril interrumpido durante la validación de un turno ya completo.
            lane = folder/"carriles/codex"
            lrepo = lane/"repo"
            invoke("git","-C",lrepo,"reset","-q","--hard",invoke("git","-C",repo,"rev-parse","HEAD").strip())
            task = "O3-A03"
            previous = (lrepo/"docs/orion/TAREAS.md").read_text()
            (lrepo/"docs/orion/TAREAS.md").write_text(previous.replace(
                "O3-A03 | 1 | X | pendiente | —", "O3-A03 | 1 | X | medida | [x](PROGRESO.md#x)"))
            with (lrepo/"docs/orion/PROGRESO.md").open("a") as file:
                print(task, file=file)
            (lane/"pendiente").write_text(task)
            (folder/"O3-A03-1.jsonl").write_text('{"type":"turn.completed","usage":{}}')
            head = invoke("git","-C",lrepo,"rev-parse","HEAD").strip()
            (lane/"validacion.json").write_text(json.dumps({"task":task,"base":head}))
            log = start("resume")
            self.assertIn("O3-A03 validando los cambios pendientes", log)
            self.assertNotIn("O3-A03 intento", log)
            self.assertFalse((lane/"validacion.json").exists())
            self.assertIn("O3-A03 | 1 | X | medida", (repo/"docs/orion/TAREAS.md").read_text())
            invoke("git","apply","--check",folder/"cambios.patch")
            invoke(sys.executable, path,"apply")
            self.assertEqual((src/"new.py").read_text(),"passed=True")
            self.assertIn("Avance del plan", invoke(sys.executable, path,"status"))
            self.assertIn("O3-A01", invoke(sys.executable, path,"yo"))
            # Una ejecución nueva arrastra lo validado de la anterior y no repite filas.
            invoke("git","apply","-R",folder/"cambios.patch")
            self.assertFalse((src/"new.py").exists())
            log = start("start","--una-vez")
            self.assertIn("Arrastradas 3 tareas validadas", log)
            self.assertIn("Sin más filas", log)
            self.assertNotIn("intento", log.split("Arrastradas")[1])
            self.assertEqual((folder/"repo/new.py").read_text(),"passed=True")

if __name__ == "__main__":
    unittest.main()
