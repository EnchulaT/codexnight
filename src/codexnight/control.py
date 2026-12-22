"""Acciones sobre una ejecución: pausar, detener y aplicar su parche al proyecto."""
import subprocess as sp
import time

from codexnight import proyecto as pr
from codexnight.aislamiento import git
from codexnight.selectivas import comprobada, suite_final


def pausar(activa):
    """Con la pausa puesta, los carriles terminan lo que tienen y no toman filas nuevas."""
    marca = pr.STATE/"pausa"
    if activa:
        pr.STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        marca.touch()
    else:
        marca.unlink(missing_ok=True)


def detener():
    sp.run(["systemctl", "--user", "stop", pr.UNIT+"-relevo"], stderr=sp.DEVNULL)
    sp.run(["systemctl", "--user", "stop", pr.UNIT], check=True)
    return "Servicio detenido. El avance se conserva: codexnight resume"


def aplicar():
    """Aplica al proyecto el parche validado de la última ejecución, sin preparar ni confirmar."""
    current = pr.STATE/"ultima"
    if not current.exists():
        raise RuntimeError("Todavía no hay ninguna ejecución")
    patch = current.resolve(strict=True)/"cambios.patch"
    if not patch.is_file():
        raise RuntimeError("Sin parche validado")
    checked = sp.run(["git", "apply", "--check", str(patch)], cwd=pr.P.raiz, capture_output=True, text=True)
    if checked.returncode:
        raise RuntimeError("El parche no aplica limpio: " + checked.stderr.strip()[:300])
    if not comprobada(current.resolve()):
        # Con pruebas selectivas, la suite entera tiene que haber pasado sobre esto mismo.
        if not suite_final(current.resolve(), time.monotonic()+1800, print):
            raise RuntimeError("La suite completa falla sobre lo integrado: no se aplica. Detalle en suite.json")
    git(pr.P.raiz, "apply", str(patch))
    return "Parche aplicado sin preparar ni confirmar cambios en el proyecto"
