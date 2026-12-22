"""Ayudantes compartidos por las pruebas."""
from pathlib import Path
import re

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
