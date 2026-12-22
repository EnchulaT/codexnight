from pathlib import Path
import runpy

import pytest

from ayuda import escribir_toml, usar
from codexnight.proyecto import SinProyecto, buscar_raiz, cargar_proyecto

CLI = Path(__file__).resolve().parents[1] / "src/codexnight/cli.py"


def proyecto(tmp_path, registro, guia, **cambios):
    escribir_toml(tmp_path, **cambios)
    (tmp_path / "docs/orion").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs/orion/TAREAS.md").write_text(registro)
    (tmp_path / "ORION-3.0-GUIA-DE-IMPLEMENTACION.md").write_text(guia)
    m = runpy.run_path(str(CLI))
    g = usar(m, cargar_proyecto(tmp_path))
    g["HISTORY"] = tmp_path / "historial.jsonl"
    return m


def test_prefijo_configurable(tmp_path):
    m = proyecto(tmp_path,
                 "| O31-A01 | 3.1.1 | X | pendiente | — |\n| O31-A02 | 3.1.1 | Y | pendiente | — |\n",
                 "| O31-A02 · Y | A01 | … | … |\n", prefijo='"O31"')
    assert m["dependencies"](tmp_path)["O31-A02"] == ["O31-A01"]
    assert next(m["candidates"](tmp_path, set())) == "O31-A01"


def test_prefijos_parecidos(tmp_path):
    m = proyecto(tmp_path,
                 "| O3-A01 | 1 | X | pendiente | — |\n| O31-A01 | 3.1.1 | X | pendiente | — |\n",
                 "| O3-A01 · X | — |\n| O31-A01 · X | — |\n")
    assert list(m["rows"](tmp_path)) == ["O3-A01"]
    assert list(m["dependencies"](tmp_path)) == ["O3-A01"]


def test_fases_altas(tmp_path):
    m = proyecto(tmp_path,
                 "| O31-A02 | 3.1.1 | X | medida (x), pendiente de l02 | — |\n"
                 "| O31-L02 | 3.1.1 | Y | pendiente | — |\n",
                 "| O31-A02 · X | — |\n| O31-L02 · Y | — |\n", prefijo='"O31"')
    assert m["classify"](tmp_path)["O31-A02"] == "espera"


def test_sin_toml(tmp_path):
    with pytest.raises(SinProyecto, match="codexnight init"):
        buscar_raiz(tmp_path)


def test_raiz_desde_subcarpeta(tmp_path):
    escribir_toml(tmp_path)
    (tmp_path / "a/b").mkdir(parents=True)
    assert buscar_raiz(tmp_path / "a/b") == tmp_path


def test_falta_obligatorio(tmp_path):
    escribir_toml(tmp_path, texto="[plan]\nregistro = \"r.md\"\nguia = \"g.md\"\nprefijo = \"T\"\n")
    with pytest.raises(SinProyecto, match="suite"):
        cargar_proyecto(tmp_path)


def test_valores_por_defecto(tmp_path):
    escribir_toml(tmp_path, texto='[plan]\nregistro = "r.md"\nguia = "g.md"\nprefijo = "T"\n'
                                  '[pruebas]\nsuite = ["pytest"]\n')
    p = cargar_proyecto(tmp_path)
    assert (p.nombre, p.progreso, p.venv, p.enlaces) == (tmp_path.name, None, None, [])
    assert p.minutos == {1: 25, 2: 50, 3: 100} and p.humano.search("pendiente de presencia: x")


def test_estado_igual_al_de_3_0():
    import hashlib
    from codexnight.cli import dir_estado
    assert dir_estado(Path("/x/y")).name == hashlib.sha256(b"/x/y").hexdigest()[:12]


def test_copia_sin_venv(tmp_path):
    import subprocess as sp
    escribir_toml(tmp_path, venv='""')
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("x\n")
    sp.check_call(["git", "init", "-q"], cwd=src)
    sp.check_call(["git", "add", "a.py"], cwd=src)
    sp.check_call(["git", "-c", "user.name=t", "-c", "user.email=t@l", "commit", "-qm", "i"], cwd=src)
    m = runpy.run_path(str(CLI))
    usar(m, cargar_proyecto(tmp_path))
    m["snapshot"](src, tmp_path / "copia")
    assert not (tmp_path / "copia/venv").is_symlink()


def _proyecto_prompt(tmp_path, propio=None):
    escribir_toml(tmp_path)
    if propio is not None:
        (tmp_path / "propio.md").write_text(propio)
        texto = (tmp_path / "codexnight.toml").read_text().replace(
            'prefijo = "O3"', 'prefijo = "O3"\nprompt = "propio.md"')
        (tmp_path / "codexnight.toml").write_text(texto)
    return cargar_proyecto(tmp_path)


def test_prompt_sin_variables_sueltas(tmp_path):
    import re
    from codexnight.cli import armar_prompt
    for medir, validar, carriles in ((False, False, 1), (True, False, 2), (True, True, 2)):
        texto = armar_prompt(_proyecto_prompt(tmp_path), "O3-A05" if medir else "O3-A01", "",
                             solo_validar=validar, carriles=carriles)
        assert ("O3-A05" if medir else "O3-A01") in texto
        assert not re.search(r"\$[A-Za-z{]", texto), texto


def test_prompt_con_llaves(tmp_path):
    from codexnight.cli import armar_prompt
    texto = armar_prompt(_proyecto_prompt(tmp_path, 'Ejemplo: {"a": 1} y ${nada}'), "O3-A01", "")
    assert '{"a": 1}' in texto and "${nada}" in texto


def test_prompt_validar(tmp_path):
    from codexnight.cli import armar_prompt
    texto = armar_prompt(_proyecto_prompt(tmp_path), "O3-A05", "", solo_validar=True)
    assert "Solo diagnostica" in texto and "reloj real" not in texto


def _init(tmp_path, monkeypatch):
    import sys
    from codexnight import cli
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["codexnight", "init"])
    cli.main()


def test_init_crea_valido(tmp_path, monkeypatch, capsys):
    _init(tmp_path, monkeypatch)
    p = cargar_proyecto(tmp_path)
    assert (p.nombre, p.prefijo, str(p.registro)) == (tmp_path.name, "T", "docs/tareas.md")
    assert "docs/plan.md" in capsys.readouterr().out


def test_init_no_sobrescribe(tmp_path, monkeypatch):
    (tmp_path / "codexnight.toml").write_text("mío\n")
    with pytest.raises(SystemExit) as salida:
        _init(tmp_path, monkeypatch)
    assert salida.value.code == 1
    assert (tmp_path / "codexnight.toml").read_text() == "mío\n"


def test_lanzador_aislado():
    # Con -I el directorio de trabajo (la raíz del proyecto) no entra en sys.path:
    # una carpeta «codexnight» del proyecto no puede suplantar a la herramienta.
    from codexnight.cli import LANZADOR
    assert LANZADOR[1:] == ["-I", "-m", "codexnight"]


def test_copia_de_otro_plan_se_ignora(tmp_path):
    # Tras pasar de O3 a O31, la última copia nocturna solo tiene filas O3: plan, yo y
    # status deben leer la raíz del proyecto, sin traza de Python.
    import subprocess as sp
    m = proyecto(tmp_path, "| O31-A01 | 3.1.1 | X | pendiente | — |\n", "| O31-A01 · X | — |\n",
                 prefijo='"O31"')
    copia = tmp_path / "estado/ultima/repo"
    (copia / "docs/orion").mkdir(parents=True)
    (copia / "docs/orion/TAREAS.md").write_text("| O3-A01 | 1 | X | pendiente | — |\n")
    (copia / "ORION-3.0-GUIA-DE-IMPLEMENTACION.md").write_text("| O3-A01 · X | — |\n")
    sp.check_call(["git", "init", "-q"], cwd=copia)
    sp.check_call(["git", "-c", "user.name=t", "-c", "user.email=t@l", "commit", "-q", "--allow-empty", "-m", "b"], cwd=copia)
    sp.check_call(["git", "tag", "base"], cwd=copia)
    assert m["copy_ready"](copia)
    assert m["registro_vigente"](tmp_path / "estado/ultima") == tmp_path
    m["P"] = m["main"].__globals__["P"]
    (copia / "docs/orion/TAREAS.md").write_text("| O31-A01 | 3.1.1 | X | verificada | — |\n")
    assert m["registro_vigente"](tmp_path / "estado/ultima") == copia
