#!/usr/bin/env bash
# Revisa los archivos versionados en busca de datos personales antes de publicar.
# Uso: scripts/revisar_privacidad.sh [carpeta]. Sale con 0 si está limpio y con 1 si hay hallazgos.
# Busca rutas de usuario, correos que no sean noreply de GitHub, IPs privadas, nombres de
# Tailscale, asignaciones con aspecto de clave y cada línea de ~/.config/codexnight/privado.txt
# (o de $CODEXNIGHT_PRIVADO). Las líneas con la marca «privacidad:ok» se ignoran.
set -euo pipefail
carpeta="${1:-.}"
privado="${CODEXNIGHT_PRIVADO:-$HOME/.config/codexnight/privado.txt}"
cd "$carpeta"
git ls-files -z | python3 -I -c '
import re, sys
from pathlib import Path

privado = Path(sys.argv[1])
patrones = [
    ("ruta de usuario", re.compile(r"/home/[a-z]")),
    ("IP privada", re.compile(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")),
    ("Tailscale", re.compile(r"\bts\.net\b")),
    ("posible clave", re.compile(r"(?i)\b(?:token|secret|password|api_key)\s*[:=]\s*\S{8,}")),
]
nombres = []
if privado.is_file():
    nombres = [l.strip().lower() for l in privado.read_text().splitlines()
               if l.strip() and not l.lstrip().startswith("#")]
correo = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")
hallazgos = 0
for nombre in filter(None, sys.stdin.read().split("\0")):
    ruta = Path(nombre)
    if ruta.is_symlink() or not ruta.is_file():
        continue
    try:
        lineas = ruta.read_text().splitlines()
    except UnicodeDecodeError:
        continue
    for numero, linea in enumerate(lineas, 1):
        if "privacidad:ok" in linea:
            continue
        motivos = [motivo for motivo, patron in patrones if patron.search(linea)]
        if any(not c.endswith("users.noreply.github.com") for c in correo.findall(linea)):
            motivos.append("correo")
        if any(n in linea.lower() for n in nombres):
            motivos.append("nombre de privado.txt")
        if motivos:
            hallazgos += 1
            motivo = ", ".join(motivos)
            print(f"{nombre}:{numero}: {motivo}")
if hallazgos:
    print(f"{hallazgos} líneas con posibles datos personales.", file=sys.stderr)
sys.exit(1 if hallazgos else 0)
' "$privado"
