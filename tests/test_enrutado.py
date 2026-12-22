"""Enrutado por historial, revisor local opcional y reintentos con diagnóstico."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import dataclasses
import json
import threading

import pytest

from codexnight import cola, proveedores, revisor
from codexnight import proyecto as pr
from codexnight.proveedores import armar_prompt


def entrada(tipo, niveles, avance=True, tarea="O3-X01"):
    return {"tarea": tarea, "nivel": tipo, "niveles": niveles, "avance": avance,
            "resultado": "hecha" if avance else "apartada"}


def historial(*entradas):
    pr.HISTORY.write_text("".join(json.dumps(e) + "\n" for e in entradas))


def test_enrutado_elige_el_barato_y_escala(p30):
    key = "O3-D04"  # media (nivel 2) en la configuración de Orión 3.0
    assert pr.level(key) == 2
    assert proveedores.codex_choice(key, 1) == proveedores.CODEX_LEVELS[2]  # sin historial: lo configurado
    historial(*[entrada(2, [1]) for _ in range(5)])
    assert cola.nivel_inicial(key) == 1
    assert [proveedores.codex_choice(key, a) for a in (1, 2, 3)] == [proveedores.CODEX_LEVELS[n] for n in (1, 2, 3)]
    assert proveedores.claude_model(key, 1) == proveedores.HAIKU
    # 5 de 7 (71 %) no llega al 80 %: vuelve a lo configurado.
    historial(*[entrada(2, [1]) for _ in range(5)], *[entrada(2, [1, 2]) for _ in range(2)])
    assert cola.nivel_inicial(key) == 2
    # Con menos de 5 intentos no hay prueba suficiente.
    historial(*[entrada(2, [1]) for _ in range(4)])
    assert cola.nivel_inicial(key) == 2
    # Nunca empieza por encima de lo configurado, aunque falle: solo se escala al fallar.
    historial(*[entrada(2, [2, 3]) for _ in range(6)])
    assert cola.nivel_inicial(key) == 2
    # El historial de otro tipo no cuenta; los rechazos previos tampoco.
    historial(*[entrada(3, [1]) for _ in range(6)], *[{"tarea": "O3-X02", "rechazada": "x"} for _ in range(6)])
    assert cola.nivel_inicial(key) == 2
    assert proveedores.codex_choice("O3-D04", 1, nivel=3) == proveedores.CODEX_LEVELS[3]  # flujos: nivel fijo


def test_tasas_por_nivel(p30):
    historial(entrada(2, [1]), entrada(2, [1, 2]), entrada(2, [1, 2, 3], avance=False))
    assert cola.tasas(2) == {1: (1, 3), 2: (1, 2), 3: (0, 1)}


class Falso(BaseHTTPRequestHandler):
    respuesta = "CUMPLE"
    pedidos = []

    def do_POST(self):
        cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Falso.pedidos.append((self.path, cuerpo))
        datos = json.dumps({"choices": [{"message": {"content": Falso.respuesta}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(datos)

    def log_message(self, *_):
        pass


@pytest.fixture
def servidor():
    srv = HTTPServer(("127.0.0.1", 0), Falso)
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    Falso.pedidos.clear()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


def test_sin_revisor_se_salta(p30):
    assert pr.P.revisor is None
    assert revisor.revisar("diff", "criterio") is None


def test_revisor_local(p30, servidor, monkeypatch):
    monkeypatch.setattr(pr, "P", dataclasses.replace(pr.P, revisor={"url": servidor, "modelo": "local"}))
    Falso.respuesta = "CUMPLE"
    assert revisor.revisar("+def f(): pass", "`pytest` pasa.") == (True, "")
    ruta, cuerpo = Falso.pedidos[-1]
    assert ruta == "/v1/chat/completions" and cuerpo["model"] == "local" and cuerpo["temperature"] == 0
    assert "+def f(): pass" in cuerpo["messages"][-1]["content"]
    Falso.respuesta = "NO CUMPLE: falta la prueba del corte"
    assert revisor.revisar("+x", "c") == (False, "falta la prueba del corte")
    Falso.respuesta = "No sé qué decir"
    assert revisor.revisar("+x", "c") is None  # respuesta ambigua: no decide
    monkeypatch.setattr(pr, "P", dataclasses.replace(pr.P, revisor={"url": "http://127.0.0.1:9/v1"}))
    assert revisor.revisar("+x", "c") is None  # caído: se salta, nunca bloquea


def test_revisor_remoto_exige_permiso(p30):
    with pytest.raises(revisor.RevisorInvalido, match="remoto"):
        revisor.validar({"url": "https://api.example.com/v1"})
    revisor.validar({"url": "https://api.example.com/v1", "remoto": True})
    revisor.validar({"url": "http://localhost:8080/v1"})
    revisor.validar({"url": "http://192.168.1.20:8080/v1"})  # privacidad:ok (dirección de ejemplo)


def test_reintento_lleva_fallo_y_diff(p30):
    (p30.raiz/p30.guia).write_text("## Fase\n\n" + "Contexto largo. " * 400 + "\n\n"
                                   "| O3-D04 · X | — | Hace X. | `pytest` pasa. |\n")
    (p30.raiz/p30.registro).write_text("| O3-D04 | 1 | X | pendiente | — |\n")
    primero = armar_prompt(p30, "O3-D04", "")
    diff = "diff --git a/x.py b/x.py\n+print('hola')\n"
    otra = armar_prompt(p30, "O3-D04", "pytest salió con 1. FAILED tests/test_x.py::test_y",
                        reintento=diff)
    assert otra.startswith("Trabaja exclusivamente") and "Fila asignada: O3-D04." in otra
    assert "test_x.py::test_y" in otra and "print('hola')" in otra and "| O3-D04 · X |" in otra
    assert "Contexto largo" not in otra and len(otra) < len(primero)
    assert "reintento" in otra.lower()
    enorme = armar_prompt(p30, "O3-D04", "fallo", reintento="+x\n" * 20000)
    assert len(enorme) < 30000 and "recortado" in enorme


def test_revisor_rechaza_una_vez_y_el_reintento_lleva_el_diff(tmp_path, servidor):
    """De punta a punta con el servicio simulado: el revisor dice NO CUMPLE la primera vez."""
    import time
    from ayuda import simulado
    src, codexnight, invoke = simulado(tmp_path)
    toml = src/"codexnight.toml"
    toml.write_text(toml.read_text() + f'\n[revisor]\nurl = "{servidor}"\n')
    registro = src/"docs/orion/TAREAS.md"  # O3-A01 acaba bloqueada en el simulado: empezar por O3-A02
    registro.write_text(registro.read_text().replace("O3-A01 | 1 | X | pendiente | —",
                                                     "O3-A01 | 1 | X | verificada | [x](PROGRESO.md#x)"))
    respuestas = iter(["NO CUMPLE: falta la prueba del corte"])
    original = Falso.do_POST

    def do_post(self):
        Falso.respuesta = next(respuestas, "CUMPLE")
        original(self)
    Falso.do_POST = do_post
    try:
        codexnight("start", "--una-vez", "--carriles", "1", "--tasks", "1")
        for _ in range(300):
            if "detenido" in codexnight("status").splitlines()[0]:
                break
            time.sleep(.1)
        log = codexnight("log")
    finally:
        Falso.do_POST = original
    assert "revisor local: no cumple · falta la prueba del corte" in log, log
    sesiones = (tmp_path/"prompts.log").read_text().split("\n")
    fila = sesiones[0].split()[0]
    assert sesiones[:2] == [f"{fila} nuevo", f"{fila} reintento"], sesiones
    assert f"{fila} intento 2" in log
    entradas = [json.loads(line) for line in next((tmp_path/"state").glob("*/historial.jsonl")).read_text().splitlines()]
    hecha = next(e for e in entradas if e["tarea"] == fila)
    assert hecha["niveles"] == [2, 3] and hecha["avance"]
    assert len(Falso.pedidos) == 1  # el revisor rechaza una vez por fila; después decide la suite


def test_paso_revisar_usa_el_revisor_local(p30, servidor, monkeypatch):
    from codexnight import flujos, pasos
    monkeypatch.setattr(pr, "P", dataclasses.replace(pr.P, revisor={"url": servidor}))
    monkeypatch.setattr(pasos, "sesion", lambda *a, **k: pytest.fail("no debe llamar a un agente"))
    (pr.STATE/"ultima").mkdir(parents=True)
    (pr.STATE/"ultima/cambios.patch").write_text("+print('hola')\n")
    flujo = flujos.Flujo(nombre="noche", ruta=p30.raiz/"flujos/noche.toml", pasos=[{"tipo": "revisar"}])
    turno = pasos.Turno(flujo, print, {"inicio": 0, "tokens": 0, "segundos": 0})
    turno.dir.mkdir(parents=True)
    Falso.respuesta = "Sin problemas."
    resultado, detalle, tokens = pasos.paso_revisar(turno, 0, {"tipo": "revisar"})
    assert (resultado, tokens) == ("ok", 0) and "revisión local" in detalle
    assert (turno.dir/"1-revisar.md").read_text() == "Sin problemas.\n"
    assert "print('hola')" in Falso.pedidos[-1][1]["messages"][-1]["content"]
