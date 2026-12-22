import pytest

from codexnight import proyecto as pr


@pytest.fixture(autouse=True)
def estado_limpio(monkeypatch):
    """Cada prueba deja el estado global de codexnight como lo encontró."""
    for nombre in ("P", "STATE", "HISTORY", "UNIT", "BASE_ESTADO", "LANZADOR"):
        monkeypatch.setattr(pr, nombre, getattr(pr, nombre))
    entorno = dict(pr.ENV)
    yield
    pr.ENV.clear()
    pr.ENV.update(entorno)
