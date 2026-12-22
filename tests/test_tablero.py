"""Tablero de terminal: datos, pausa, los cuatro paneles sin pantalla y el arranque sin argumentos."""
import argparse
import asyncio
import json
import sys
import threading
import time

import pytest

from ayuda import escribir_toml, usar
from codexnight import cli, control, informe, integracion
from codexnight import proyecto as pr
from codexnight.proyecto import cargar_proyecto


@pytest.fixture
def estado(tmp_path, monkeypatch):
    """Un proyecto con una ejecución en marcha a medias, escrita a mano."""
    escribir_toml(tmp_path)
    p = usar(cargar_proyecto(tmp_path))
    # El estado vive donde lo pondría configurar(), para que main() lo encuentre.
    pr.BASE_ESTADO = tmp_path/"base"
    pr.STATE = pr.dir_estado(p.raiz)
    (tmp_path/"docs/orion").mkdir(parents=True)
    (tmp_path/p.registro).write_text(
        "| O3-A01 | 1 | Captura | en curso | — |\n"
        "| O3-A02 | 1 | Voz | integrada, pendiente de presencia: escuchar la voz nueva | — |\n"
        "| O3-B04 | 1 | Teclas | pendiente | — |\n"
        "| O3-C01 | 1 | Mezcla | pendiente | — |\n")
    (tmp_path/p.guia).write_text("| O3-C01 · Mezcla | A01 | Hace X. | `pytest` pasa. |\n")
    folder = pr.STATE/"20261221-230000-000000"
    lane = folder/"carriles/codex"
    lane.mkdir(parents=True)
    (lane/"estado.json").write_text(json.dumps({
        "tarea": "O3-A01", "fase": "sesión", "modelo": "gpt-6.2-sol high", "intento": 2,
        "inicio": time.time() - 600, "desde": time.time(), "tokens": 1234}))
    (folder/"O3-A01-1-codex.jsonl").write_text(
        '{"type":"turn.completed","usage":{"input_tokens":1000,"cached_input_tokens":400,"output_tokens":50}}\n')
    (folder/"O3-A01-2-claude.jsonl").write_text(
        '{"type":"result","subtype":"success","is_error":false,'
        '"usage":{"input_tokens":30,"cache_read_input_tokens":1000,"output_tokens":20}}\n')
    hace = time.strftime("%Y-%m-%d %H:%M:%S")
    (folder/"informe.txt").write_text(f"{hace} [codex] Cuota agotada de codex. Nuevo intento disponible en 3600 s\n"
                                      f"{hace} [codex] O3-A01 intento 2 · media · gpt-6.2-sol high · máximo 1 h · x\n")
    pr.marcar_ultima(folder)
    (tmp_path/"flujos").mkdir()
    (tmp_path/"flujos/noche.toml").write_text('[[paso]]\ntipo = "yo"\ntitulo = "Revisar el informe"\n')
    espera = pr.STATE/"flujos/noche"
    espera.mkdir(parents=True)
    (espera/"estado.json").write_text(json.dumps({"estado": "esperando", "inicio": time.time(), "paso": 0}))
    (espera/"yo.json").write_text(json.dumps({"paso": 0, "hecho": False, "titulo": "Revisar el informe"}))
    return p


def test_datos_tablero(estado):
    datos = informe.datos_tablero(pr.STATE/"ultima", activo=True)
    assert [c["fila"] for c in datos["cola"]] == ["O3-B04"]  # fácil; C01 espera a A01
    assert datos["espera"] == 1
    carril = datos["carriles"][0]
    assert (carril["carril"], carril["fila"], carril["modelo"], carril["tokens"], carril["intento"]) == (
        "codex", "O3-A01", "Codex gpt-6.2-sol", 1234, 2)
    assert carril["fase"] == "trabajando" and 590 < carril["segundos"] < 700
    gasto = datos["gasto"]
    assert (gasto["codex"]["sesiones"], gasto["codex"]["tokens"]) == (1, 690)  # 600 nuevos + 50 de salida + 400 de caché × 0,1
    assert gasto["codex"]["cuota_hasta"] and not gasto["claude"]["cuota_hasta"]
    assert gasto["claude"]["tokens"] == 30 + 20 + 100
    assert [t["fila"] for t in datos["tuyo"]] == ["O3-A02"]
    assert datos["tuyo"][0]["accion"] == "escuchar la voz nueva"
    assert datos["flujos_tuyos"] == [{"flujo": "noche", "titulo": "Revisar el informe"}]
    assert any("O3-A01" in e for e in datos["eventos"])


def test_pausa_detiene_la_cola(estado, tmp_path, monkeypatch):
    sup = integracion.Supervisor(tmp_path, argparse.Namespace(hours=1, tokens=0, tasks=30, carriles=1,
                                                              solo_claude=False))
    sup.poll = 0.02
    monkeypatch.setattr(integracion, "candidates", lambda root, skip: iter(["O3-B04"]))
    monkeypatch.setattr(integracion, "comprobar", lambda root, key: "")

    class Dummy:
        name, pending, state = "codex", tmp_path/"no-existe", {}

        def note(self, _):
            pass

        def phase(self, **campos):
            self.state.update(campos)
    lane = Dummy()
    control.pausar(True)
    elegida = []
    hilo = threading.Thread(target=lambda: elegida.append(sup.acquire(lane)))
    hilo.start()
    time.sleep(.2)
    assert elegida == [] and lane.state["fase"] == "en pausa"
    control.pausar(False)
    hilo.join(2)
    assert elegida == ["O3-B04"]


def test_tablero_cuatro_paneles(estado, monkeypatch):
    from codexnight import tablero
    detenido, aplicado, activo = [], [], [True]
    monkeypatch.setattr(tablero, "esta_activo", lambda: activo[0])
    monkeypatch.setattr(tablero, "detener", lambda: activo.clear() or activo.append(False) or detenido.append(1)
                        or "Detenido")
    monkeypatch.setattr(tablero, "aplicar", lambda: aplicado.append(1) or "Aplicado")

    async def probar():
        app = tablero.Tablero()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause()
            texto = {nombre: app.query_one(f"#{nombre}").texto for nombre in ("cola", "carriles", "gasto", "tuyo")}
            assert "O3-B04" in texto["cola"] and "1 esperan" in texto["cola"]
            assert "O3-A01" in texto["carriles"] and "1.234 tokens" in texto["carriles"]
            assert "Codex" in texto["gasto"] and "690" in texto["gasto"] and "sin cuota hasta" in texto["gasto"]
            assert "O3-A02" in texto["tuyo"] and "Revisar el informe" in texto["tuyo"]
            await pilot.press("p")
            assert (pr.STATE/"pausa").exists()
            await pilot.press("p")
            assert not (pr.STATE/"pausa").exists()
            await pilot.press("d")
            assert detenido == [] and "otra vez" in app.aviso
            await pilot.press("d")
            assert detenido == [1]
            await pilot.press("a", "a")
            assert aplicado == [1] and app.aviso == "Aplicado"
            await pilot.press("f")
            assert "noche" in app.screen.query_one("#detalle").texto
            await pilot.press("escape", "y")
            assert "escuchar la voz nueva" in app.screen.query_one("#detalle").texto
    asyncio.run(probar())


def test_sin_argumentos_sin_terminal_es_status(estado, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["codexnight"])
    monkeypatch.setattr(cli, "buscar_raiz", lambda _: estado.raiz)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(cli, "nueva_ejecucion", lambda *_: pytest.fail("no debe arrancar una ejecución"))
    cli.main()
    plano = capsys.readouterr().out
    assert "Avance del plan" in plano
    monkeypatch.setattr(sys, "argv", ["codexnight", "status", "--texto"])
    cli.main()
    assert capsys.readouterr().out == plano
