import pytest

from ayuda import escribir_toml, usar
from codexnight import proyecto as pr
from codexnight.proyecto import cargar_proyecto


@pytest.fixture(autouse=True)
def estado_limpio(monkeypatch):
    """Cada prueba deja el estado global de codexnight como lo encontró."""
    for nombre in ("P", "STATE", "HISTORY", "UNIT", "BASE_ESTADO", "LANZADOR"):
        monkeypatch.setattr(pr, nombre, getattr(pr, nombre))
    entorno = dict(pr.ENV)
    yield
    pr.ENV.clear()
    pr.ENV.update(entorno)


@pytest.fixture
def p30(tmp_path):
    """Proyecto con el codexnight.toml de Orión 3.0 en tmp_path."""
    escribir_toml(tmp_path)
    p = usar(cargar_proyecto(tmp_path))
    (tmp_path/p.registro).parent.mkdir(parents=True, exist_ok=True)
    return p
