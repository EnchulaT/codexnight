"""Pruebas selectivas: en la sesión, solo las pruebas que toca el diff; la suite entera al cerrar el lote y antes
de apply. Se activan con [pruebas] selectivas; sin ellas, cada fila corre la suite completa como siempre."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import time

from codexnight import proyecto as pr
from codexnight.aislamiento import run_suite

DOCS = {".md", ".rst", ".txt", ".adoc"}
# Archivos que afectan a todas las pruebas: con uno de ellos en el diff, la suite entera.
TODO = {"conftest.py", "pyproject.toml", "setup.py", "setup.cfg", "tox.ini", "pytest.ini", "noxfile.py",
        "uv.lock", "poetry.lock", "Pipfile", "Pipfile.lock", "Makefile"}
SALTAR = {".git", ".artefactos", "node_modules", "__pycache__", ".venv", "venv", ".tox", ".mypy_cache"}


def es_prueba(nombre):
    return nombre.endswith(".py") and (nombre.startswith("test_") or nombre.endswith("_test.py"))


def pruebas_del_proyecto(root):
    encontradas = []
    for carpeta, subcarpetas, archivos in os.walk(root):
        subcarpetas[:] = [d for d in subcarpetas if d not in SALTAR and not d.startswith(".")
                          and not Path(carpeta, d).is_symlink()]
        encontradas += [str(Path(carpeta, a).relative_to(root)) for a in archivos if es_prueba(a)]
    return sorted(encontradas)


def importa(texto, modulo):
    m = re.escape(modulo)
    return bool(re.search(rf"^\s*(?:from\s+[\w.]*\b{m}\b[\w.]*\s+import\b|import\s+[\w.]*\b{m}\b|"
                          rf"from\s+[\w.]+\s+import\s+\(?[\w\s,]*\b{m}\b)", texto, re.M))


def elegir(root, archivos):
    """Archivos de prueba afectados por los archivos cambiados: lista (vacía si no hay nada que probar) o None
    si hace falta la suite entera (configuración común, otro lenguaje o un módulo sin pruebas reconocibles)."""
    propios = {str(pr.P.registro), str(pr.P.progreso or "")}
    pruebas, textos, elegidas = None, {}, set()
    for ruta in archivos:
        if ruta in propios:
            continue
        p = Path(ruta)
        if p.name in TODO or p.name.startswith("requirements"):
            return None
        if p.suffix in DOCS:
            continue
        if es_prueba(p.name):
            if (root/ruta).exists():
                elegidas.add(ruta)
            continue
        if p.suffix != ".py":
            return None
        modulo = p.parent.name if p.name == "__init__.py" else p.stem
        if pruebas is None:
            pruebas = pruebas_del_proyecto(root)
        afectadas = []
        for prueba in pruebas:
            if prueba not in textos:
                textos[prueba] = (root/prueba).read_text(errors="replace")
            if Path(prueba).name in (f"test_{modulo}.py", f"{modulo}_test.py") or importa(textos[prueba], modulo):
                afectadas.append(prueba)
        if not afectadas:
            return None
        elegidas.update(afectadas)
    return sorted(elegidas)


def cambiados(root, desde="HEAD"):
    """Archivos con cambios sin confirmar en la copia, nuevos incluidos."""
    salida = sp.run(["git", "diff", "--name-only", desde], cwd=root, capture_output=True, text=True).stdout
    nuevos = sp.run(["git", "ls-files", "-o", "--exclude-standard"], cwd=root, capture_output=True, text=True).stdout
    return sorted(set(salida.split()) | set(nuevos.split()))


def orden(pruebas):
    """La orden de [pruebas] selectivas con $pruebas sustituido por los archivos (o añadidos al final)."""
    plantilla = pr.P.selectivas
    if "$pruebas" in plantilla:
        i = plantilla.index("$pruebas")
        return [*plantilla[:i], *pruebas, *plantilla[i+1:]]
    return [*plantilla, *pruebas]


def para(root, archivos):
    """Lo que debe correr una sesión: None (suite entera, también sin selectivas) o la lista elegida."""
    return elegir(root, archivos) if pr.P.selectivas else None


def cabeza(folder):
    return sp.run(["git", "rev-parse", "HEAD"], cwd=folder/"repo", capture_output=True, text=True).stdout.strip()


def suite_final(folder, deadline, note):
    """Suite entera sobre lo integrado. Deja constancia en suite.json para apply. Devuelve si pasó."""
    head = cabeza(folder)
    note("Suite completa sobre lo integrado antes de dar el lote por bueno")
    error = run_suite(folder/"repo", folder/f"suite-{time.time_ns()}", deadline, note)
    (folder/"suite.json").write_text(json.dumps({"head": head, "ok": not error, "error": error[:2000],
                                                  "fin": time.time()}, ensure_ascii=False))
    note("Suite completa: bien" if not error else f"Suite completa: falla · {error[:300]}")
    return not error


def comprobada(folder):
    """La suite entera pasó sobre el estado actual de lo integrado (o no hace falta: sin selectivas)."""
    if not pr.P.selectivas:
        return True
    try:
        datos = json.loads((folder/"suite.json").read_text())
    except (FileNotFoundError, ValueError):
        return False
    return datos.get("ok") and datos.get("head") == cabeza(folder)
