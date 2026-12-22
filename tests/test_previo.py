"""Comprobación previa sin modelo y paquete de contexto mínimo."""
import argparse
import re

import pytest

from ayuda import usar
from codexnight import cola, integracion, previo
from codexnight import proyecto as pr
from codexnight.proveedores import armar_prompt
from codexnight.proyecto import cargar_proyecto

RELLENO = ("Texto de diseño que explica decisiones, alternativas descartadas y detalles de cada pieza. " * 30 + "\n\n")


def fase(letra, titulo, filas):
    tabla = "\n".join(f"| T-{letra}{n:02d} · {t} | {d} | {q} | {c} |" for n, t, d, q, c in filas)
    return (f"### {letra} · {titulo}\n\n**Por qué.** Introducción de la fase {letra}.\n\n" + RELLENO +
            "| Fila | Dependencias | Qué hacer | Criterio |\n|---|---|---|---|\n" + tabla + "\n\n")


GUIA = ("# Plan de prueba\n\n## 1. Qué es\n\n" + RELLENO + "## 2. Contratos\n\n1. Nada se borra sin preguntar.\n\n"
        "## 3. Método\n\n" + RELLENO + "## 4. Fases\n\n" +
        fase("A", "Captura", [
            (1, "Grabar", "—", "Graba el micrófono en `src/captura.py`.", "`pytest tests/test_captura.py` pasa."),
            (2, "Cortar", "A01", "Corta silencios.", "Un audio de 10 s con 3 s de silencio queda en ≤ 7,5 s."),
            (3, "Guardar", "A02", "Guarda en `datos/`.", "La prueba de guardado falla antes y pasa después.")]) +
        fase("B", "Teclas", [
            (1, "Atajo", "A01", "Atajo global.", "Pulsar la tecla devuelve el evento en < 50 ms."),
            (2, "Pulir", "B01", "Mejorar la interfaz.", "Que quede mejor y más bonita.")]) +
        "".join(fase(letra, f"Fase {letra}", [(1, "Algo", "—", "Hace algo.", "`make prueba` sale con 0.")])
                for letra in "CDEFG") +
        "## 5. Interfaces\n\n`captura.grabar(segundos) -> bytes`\n\n## 6. Fuentes\n\n" + RELLENO)

FILAS = ["T-A01", "T-A02", "T-A03", "T-B01", "T-B02"] + [f"T-{x}01" for x in "CDEFG"]
OTRAS = "".join(f"| T-Z{n:02d} | 0 | Fila antigua {n} | aceptada | [x](progreso.md#z{n}) |\n" for n in range(1, 120))
REGISTRO = ("# Registro\n\n| ID | Versión | Unidad | Estado | Evidencia |\n|---|---|---|---|---|\n" + OTRAS +
            "".join(f"| {k} | 1 | {k[2:]} | {'verificada' if k in ('T-A01', 'T-B01') else 'pendiente'} | — |\n" for k in FILAS))


@pytest.fixture
def proyecto(tmp_path):
    (tmp_path/"docs").mkdir()
    (tmp_path/"docs/plan.md").write_text(GUIA)
    (tmp_path/"docs/tareas.md").write_text(REGISTRO)
    (tmp_path/"AGENTS.md").write_text("Reglas del repositorio.\n" * 20)
    (tmp_path/"src").mkdir()
    (tmp_path/"src/captura.py").write_text("")
    (tmp_path/"codexnight.toml").write_text('[plan]\nnombre = "Prueba"\nregistro = "docs/tareas.md"\n'
                                            'guia = "docs/plan.md"\nprefijo = "T"\n[pruebas]\nsuite = ["true"]\n')
    return usar(cargar_proyecto(tmp_path))


def test_paquete_fila_seccion_contratos_interfaces(proyecto):
    texto = previo.paquete(proyecto, proyecto.raiz, "T-A02")
    assert "| T-A02 | 1 | A02 | pendiente | — |" in texto  # su línea del registro
    assert "| T-A02 · Cortar | A01 |" in texto and "Introducción de la fase A" in texto
    assert "## 2. Contratos" in texto and "Nada se borra" in texto
    assert "## 5. Interfaces" in texto and "captura.grabar" in texto
    assert "T-A01 (A01): verificada" in texto  # estado de sus dependencias
    assert "### B · Teclas" not in texto and "## 3. Método" not in texto and "Fila antigua" not in texto


def test_paquete_avisa_archivos_que_no_existen(proyecto):
    assert "datos/" in previo.paquete(proyecto, proyecto.raiz, "T-A03").split("no existen todavía:")[1]
    assert "no existen todavía" not in previo.paquete(proyecto, proyecto.raiz, "T-A01")


def test_seccion_enorme_se_recorta(proyecto):
    guia = proyecto.raiz/"docs/plan.md"
    guia.write_text(guia.read_text().replace("### A · Captura\n", "### A · Captura\n" + RELLENO*6))
    texto = previo.paquete(proyecto, proyecto.raiz, "T-A02")
    assert len(texto) < previo.LIMITE_SECCION + 6000
    assert "| T-A02 · Cortar |" in texto and "| T-A01 · Grabar |" in texto and "T-A03 · Guardar" not in texto


def test_criterio_verificable(proyecto):
    for key in ("T-A01", "T-A02", "T-A03", "T-B01", "T-C01"):
        assert previo.comprobar(proyecto.raiz, key) == "", key
    assert "criterio" in previo.comprobar(proyecto.raiz, "T-B02")
    for criterio, motivo in (("—", "sin criterio"), ("Funciona.", "corto"), ("Que quede más clara.", "subjetivo")):
        assert motivo in previo.vago(criterio), criterio
    for criterio in ("Igual que A18.", "Foto igual. La voz de Piper carga.", "Una cinta da trazas dentro del 5 %.",
                     "Con carga simulada la corrida sale contaminada.",
                     "Cumple la restricción de su papel o queda descartado con su mejor frente de Pareto."):
        assert previo.vago(criterio) == "", criterio
    guia = proyecto.raiz/"docs/plan.md"
    guia.write_text(guia.read_text().replace("| T-C01 · Algo |", "| T-C99 · Algo |"))
    assert "guía" in previo.comprobar(proyecto.raiz, "T-C01")


def test_fila_vaga_se_rechaza_sin_modelo(proyecto, monkeypatch):
    raiz = proyecto.raiz
    sup = integracion.Supervisor(raiz, argparse.Namespace(hours=1, tokens=0, tasks=30, carriles=1, solo_claude=False))
    sup.root = raiz
    monkeypatch.setattr(integracion, "candidates", lambda root, skip: iter([k for k in ["T-B02", "T-A02"]
                                                                            if k not in skip]))
    monkeypatch.setattr(integracion, "dispatch", lambda *a, **k: pytest.fail("no debe llamar al modelo"))

    class Carril:
        name, pending, state = "codex", raiz/"no-existe", {}

        def note(self, _):
            pass

        def phase(self, **campos):
            self.state.update(campos)
    assert sup.acquire(Carril()) == "T-A02"
    rechazo = [e for e in cola.history() if e.get("rechazada")]
    assert [e["tarea"] for e in rechazo] == ["T-B02"] and "criterio" in rechazo[0]["rechazada"]
    pr.P.horas.clear()
    assert cola.classify(raiz)["T-B02"] == "revisar"
    assert not cola.stalled()  # un rechazo no cuenta como pasada sin avance
    from codexnight import informe
    tuyo = informe.datos_tablero(pr.STATE/"ultima", activo=False)["tuyo"]
    assert any(t["fila"] == "T-B02" and "precisa la fila" in t["accion"] for t in tuyo)
    guia = raiz/"docs/plan.md"
    guia.write_text(guia.read_text().replace("Que quede mejor y más bonita.", "`pytest tests/test_ui.py` pasa."))
    assert cola.classify(raiz)["T-B02"] == "lista"  # corregida la fila, vuelve a la cola


def test_prompt_baja_40_por_ciento(proyecto):
    """Contexto que lee el agente: antes, el prompt más la guía entera y su fila; ahora, el prompt con el paquete."""
    for key in ("T-A02", "T-A03", "T-B01", "T-C01", "T-E01"):
        antes, ahora = previo.medida(proyecto, key)
        assert ahora <= 0.6*antes, (key, antes, ahora)


def test_prefijo_estable(proyecto):
    a, b = (armar_prompt(proyecto, k, "") for k in ("T-A02", "T-B01"))
    comun = len(next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b))) * "x")
    assert comun > 0.8*a.index("Fila asignada")
    assert re.search(r"Fila asignada: T-A02", a) and a.startswith("Trabaja exclusivamente")
