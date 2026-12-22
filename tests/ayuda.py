"""Ayudantes compartidos por las pruebas."""
from pathlib import Path
import re
import subprocess as sp
import sys

from codexnight import aislamiento, cli, cola, informe, integracion, proveedores
from codexnight import proyecto as pr

ORION30 = (Path(__file__).with_name("datos") / "orion30.toml").read_text()


def escribir_toml(raiz, texto=ORION30, **cambios):
    """Escribe codexnight.toml en raiz. Cada cambio reemplaza la línea `clave = ...` de esa clave."""
    for clave, valor in cambios.items():
        texto, n = re.subn(rf"(?m)^{clave} = .*$", f"{clave} = {valor}", texto)
        assert n == 1, clave
    ruta = Path(raiz) / "codexnight.toml"
    ruta.write_text(texto)
    return ruta


def usar(p):
    """Fija el proyecto actual; el estado y el historial quedan dentro de su raíz."""
    pr.P = p
    pr.STATE = p.raiz / "estado"
    pr.HISTORY = p.raiz / "historial.jsonl"
    return p


def modulos():
    """Todos los nombres de codexnight en un dict, como los daba runpy con el script de un archivo."""
    m = {}
    for mod in (pr, cola, aislamiento, proveedores, integracion, informe, cli):
        m.update({k: v for k, v in vars(mod).items() if not k.startswith("__")})
    return m


FAKE = '''#!/usr/bin/env python3
import sys
from pathlib import Path
if "--version" in sys.argv:
    sys.exit()
if "sandbox" in sys.argv:
    with open("SUITELOG", "a") as f:  # qué orden de pruebas recibió
        f.write(" ".join(sys.argv[sys.argv.index("sandbox")+1:]) + "\\n")
    flag = Path("RETRYFLAG")
    if not flag.exists():
        flag.touch()
        sys.exit(1)
    print("1 passed")
    sys.exit()
claude = "claude-fake" in sys.argv
if not sys.argv[-1].startswith("Trabaja exclusivamente"):
    # Paso «agente» o «revisar» de un flujo: deja una huella y responde.
    Path("flujo-agente.txt").write_text(sys.argv[-1][:60])
    if claude:
        print('{"type":"result","subtype":"success","is_error":false,"result":"Sin problemas.","usage":{"input_tokens":4,"output_tokens":2}}')
    else:
        print('{"type":"item.completed","item":{"type":"agent_message","text":"Sin problemas."}}')
        print('{"type":"turn.completed","usage":{"input_tokens":4,"output_tokens":2}}')
    sys.exit()
if not claude:
    assert "sandbox_workspace_write.network_access=true" in sys.argv
    assert any(m in sys.argv for m in ("gpt-6.2-sol", "gpt-6.3-astra"))  # el nivel lo comprueban las pruebas
    assert Path(".artefactos").resolve() == Path(sys.argv[sys.argv.index("--add-dir")+1])
assert Path("models/existing").read_text() == "local"
assert Path("benchmarks/corpus/example.wav").is_symlink()
assert Path("venv").is_symlink()
import re
key = re.search(r"Fila asignada: (\\S+)\\.", sys.argv[-1]).group(1)
try:  # Qué prompt recibió cada sesión (Claude corre en bwrap y no puede escribir fuera).
    with open("PROMPTLOG", "a") as f:
        f.write(key + " " + ("reintento" if "Esto es un reintento" in sys.argv[-1] else "nuevo") + "\\n")
except OSError:
    pass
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
    if not Path("tests/test_new.py").exists():  # con pruebas selectivas, solo Python
        Path("binding.lua").write_text("return true")
if claude:
    print('{"type":"result","subtype":"success","is_error":false,"usage":{"input_tokens":20,"output_tokens":5}}')
else:
    print('{"type":"turn.completed","usage":{"input_tokens":22,"output_tokens":3}}')
'''

# El servicio real se lanza con este envoltorio: los agentes y la suite son el FAKE de arriba.
SHIM = """import sys
from pathlib import Path
from codexnight import aislamiento, cli, integracion, proveedores, proyecto
proyecto.BASE_ESTADO = Path({estado!r})
proyecto.LANZADOR = [sys.executable, {shim!r}]
proveedores.CODEX = proveedores.EXEC[0] = {fake!r}
proveedores.GRAPH = integracion.GRAPH = None
aislamiento.test_command = lambda root, order, apart=False: [{fake!r}, "sandbox", *order]
# Claude simulado: mismo agente falso, sin bubblewrap ni suscripción.
proveedores.claude_command = lambda root, cache, model, task, effort="medium": [{fake!r}, "claude-fake", "--model", model, task]
proveedores.check_subscription = lambda: None
cli.main()
"""



def simulado(tmp_path):
    """Proyecto de Orión 3.0 en tmp_path/project con agentes y suite simulados.
    Devuelve (src, codexnight, invoke): codexnight(*args) ejecuta la orden con el lanzador simulado."""
    src = tmp_path/"project"
    src.mkdir()
    escribir_toml(src)
    fake = tmp_path/"fake"
    fake.write_text(FAKE.replace("RETRYFLAG", f"{tmp_path}/retry").replace("PROMPTLOG", f"{tmp_path}/prompts.log")
                    .replace("SUITELOG", f"{tmp_path}/suites.log"))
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
        "| O3-A01 · X | — | Hace X. | `pytest` pasa. |\n| O3-A02 · X | — | Hace X. | `pytest` pasa. |\n| O3-A03 · X | A01 | Hace X. | `pytest` pasa. |\n")
    (docs/"TAREAS.md").write_text("".join(f"| O3-A0{i} | 1 | X | pendiente | — |\n" for i in range(1, 4)))

    return src, codexnight, invoke
