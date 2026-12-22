"""Ayudantes compartidos por las pruebas."""
from pathlib import Path
import re

ORION30 = (Path(__file__).with_name("datos") / "orion30.toml").read_text()


def escribir_toml(raiz, texto=ORION30, **cambios):
    """Escribe codexnight.toml en raiz. Cada cambio reemplaza la línea `clave = ...` de esa clave."""
    for clave, valor in cambios.items():
        texto, n = re.subn(rf"(?m)^{clave} = .*$", f"{clave} = {valor}", texto)
        assert n == 1, clave
    ruta = Path(raiz) / "codexnight.toml"
    ruta.write_text(texto)
    return ruta


def usar(m, p):
    """Fija el proyecto en el módulo cargado con runpy (run_path devuelve una copia de sus globales)."""
    g = m["main"].__globals__
    g["P"] = p
    return g
