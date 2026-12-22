"""Contabilidad por sesión y por fila en gasto.db, informe de costo por éxito y propuesta de niveles."""
import json
import time

from codexnight import cola, gasto
from codexnight import proyecto as pr


def sesion(fila, intento, nivel_modelo, tokens, resultado="ok", proveedor="codex", ejecucion="e1"):
    gasto.anotar_sesion(ejecucion=ejecucion, fila=fila, intento=intento, nivel=pr.level(fila),
                        nivel_modelo=nivel_modelo, proveedor=proveedor, modelo=f"m{nivel_modelo}", esfuerzo="medium",
                        inicio=time.time(), segundos=60, uso={"nuevos": tokens, "salida": 0, "caché": 0},
                        tokens=tokens, resultado=resultado, registro=f"{fila}-{intento}.jsonl")


def fila(key, niveles, avance=True, tokens=0, minutos=30, ejecucion="e1"):
    entrada = dict(tarea=key, nivel=pr.level(key), carril="codex", inicio=time.time(), minutos=minutos,
                   tokens=tokens, antes="pendiente", despues="verificada" if avance else "",
                   resultado="hecha" if avance else "apartada", avance=avance, ejecucion=ejecucion, niveles=niveles)
    cola.record(**entrada)
    gasto.anotar_fila(entrada)


def test_tablas_y_resumen(p30):
    sesion("O3-D04", 1, 2, 1000, "fallo")
    sesion("O3-D04", 2, 3, 3000)
    fila("O3-D04", [2, 3], tokens=4000)
    sesion("O3-I01", 1, 1, 500)  # fácil en Orión 3.0
    fila("O3-I01", [1], tokens=500)
    resumen = gasto.resumen(dias=7)
    assert resumen["filas"] == 2 and resumen["exitos"] == 2 and resumen["tokens"] == 4500
    por = {(r["nivel"], r["nivel_modelo"]): r for r in resumen["por_modelo"]}
    assert (por[(2, 2)]["sesiones"], por[(2, 2)]["exitos"], por[(2, 2)]["tokens"]) == (1, 0, 1000)
    assert (por[(2, 3)]["sesiones"], por[(2, 3)]["exitos"], por[(2, 3)]["tokens"]) == (1, 1, 3000)
    assert por[(2, 3)]["por_exito"] == 3000 and por[(2, 2)]["por_exito"] is None
    assert resumen["por_tipo"][2] == {"filas": 1, "exitos": 1, "tokens": 4000, "por_exito": 4000}
    assert gasto.descuadres() == []  # la suma de sesiones de cada fila es su total


def test_ventana_de_dias(p30):
    sesion("O3-D04", 1, 2, 100)
    with gasto.conectar() as db:
        db.execute("update sesiones set inicio = inicio - 10*86400")
    assert gasto.resumen(dias=7)["por_modelo"] == []
    assert gasto.resumen(dias=30)["por_modelo"]


def test_propuestas(p30):
    # Medias que aciertan con el modelo fácil: propone bajarlas (el enrutado ya lo hace solo).
    for n in range(6):
        sesion(f"O3-M{n:02d}", 1, 1, 200)
        fila(f"O3-M{n:02d}", [1], tokens=200, minutos=10)
    # Difíciles que fallan con su modelo: el enrutado no empieza más arriba; propone subirlas.
    (p30.raiz/p30.registro).write_text("| O3-D04 | 1 | X | pendiente | — |\n")
    propuestas = gasto.propuestas(dias=30)
    texto = "\n".join(propuestas)
    assert "media" in texto and "fácil" in texto and "6 de 6" in texto
    assert "minutos" in texto and "media = 10" in texto  # mediana real frente a 50 configurados


def test_propuesta_subir(p30):
    pr.P.niveles.update({"O3-X01": 1, "O3-X02": 1})
    (p30.raiz/p30.registro).write_text("| O3-X01 | 1 | X | pendiente | — |\n| O3-X02 | 1 | X | pendiente | — |\n")
    for n in range(5):
        key = f"O3-Y{n:02d}"
        pr.P.niveles[key] = 1
        fila(key, [1, 2], tokens=100)
    texto = "\n".join(gasto.propuestas(dias=30))
    assert "fácil" in texto and "0 de 5" in texto and "O3-X01" in texto and "media" in texto


def test_sin_datos(p30):
    assert gasto.resumen(dias=7)["filas"] == 0
    assert gasto.propuestas(dias=7) == []
    assert "Sin sesiones" in gasto.informe(dias=7)


def test_cuadra_con_historial_en_ejecucion_simulada(tmp_path):
    """Servicio simulado completo: el informe y gasto.db cuadran con historial.jsonl."""
    from ayuda import simulado
    src, codexnight, invoke = simulado(tmp_path)
    codexnight("start", "--una-vez")
    for _ in range(300):
        if "detenido" in codexnight("status").splitlines()[0]:
            break
        time.sleep(.1)
    estado = next((tmp_path/"state").glob("*/historial.jsonl")).parent
    historial = [json.loads(line) for line in (estado/"historial.jsonl").read_text().splitlines()]
    import sqlite3
    db = sqlite3.connect(estado/"gasto.db")
    filas = db.execute("select fila, tokens, avance from filas order by id").fetchall()
    assert [(e["tarea"], e["tokens"], int(e["avance"])) for e in historial] == filas and filas
    sesiones = dict(db.execute("select fila, sum(tokens) from sesiones group by fila").fetchall())
    assert all(sesiones[f] == t for f, t, _ in filas)
    texto = codexnight("gasto")
    assert f"{len(filas)} filas" in texto and f"{sum(e['tokens'] for e in historial)} tokens" in texto
    assert "descuadre" not in texto.lower()
