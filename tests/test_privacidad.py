"""El revisor de privacidad. Este archivo contiene a propósito los patrones que busca."""
import os
from pathlib import Path
import subprocess as sp

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT = RAIZ / "scripts/revisar_privacidad.sh"


def revisar(carpeta, privado="/nonexistent"):
    return sp.run(["bash", str(SCRIPT), str(carpeta)], capture_output=True, text=True,
                  env=dict(os.environ, CODEXNIGHT_PRIVADO=str(privado)))


def repo(tmp_path, texto):
    sp.check_call(["git", "init", "-q"], cwd=tmp_path)
    (tmp_path / "a.md").write_text(texto)
    sp.check_call(["git", "add", "a.md"], cwd=tmp_path)
    return tmp_path


def test_privacidad_detecta(tmp_path):
    salida = revisar(repo(tmp_path, "uno\nruta /home/alguien/x\n"))  # privacidad:ok
    assert salida.returncode == 1
    assert "a.md:2" in salida.stdout


def test_privacidad_patrones(tmp_path):
    for texto in ("ip 192.168.1.20", "ip 10.0.0.7", "ip 172.20.1.1", "host x.ts.net",  # privacidad:ok
                  "correo ana@ejemplo.com", "api_key = abcdefgh1234"):  # privacidad:ok
        assert revisar(repo(tmp_path, texto + "\n")).returncode == 1, texto
    assert revisar(repo(tmp_path, "correo 1+x@users.noreply.github.com\nv10.0.1\n")).returncode == 0


def test_privacidad_marca_y_privado(tmp_path):
    assert revisar(repo(tmp_path, "/home/alguien <!-- privacidad:ok -->\n")).returncode == 0  # privacidad:ok
    privado = tmp_path / "privado.txt"
    privado.write_text("# nombres\nMengana\n")
    assert revisar(repo(tmp_path, "hola mengana\n"), privado).returncode == 1


def test_privacidad_limpio():
    salida = revisar(RAIZ)
    assert salida.returncode == 0, salida.stdout
