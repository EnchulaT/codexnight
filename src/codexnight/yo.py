"""codexnight yo guiado: lo que solo puedes hacer tú, con sus instrucciones, su comando, tu resultado y la marca de
hecho, que actualiza la fila del registro (y desbloquea las que esperaban) o deja seguir al flujo."""
from datetime import datetime
import json
import re
import shlex
import subprocess as sp
import time

from codexnight import flujos
from codexnight import proyecto as pr
from codexnight.cola import classify, linea, rows

PRESENCIA = re.compile(r"\s*[,;]?\s*\(?\s*pendiente de presencia:[^|)]*\)?", re.I)
HECHAS = ("verificada", "integrada", "medida", "aceptada")


class NadaQueMarcar(Exception):
    """La fila no espera nada de ti, o no se puede marcar ahora."""


def esta_activo():
    return sp.run(["systemctl", "--user", "is-active", "--quiet", pr.UNIT]).returncode == 0


def estado_hecho(estado):
    """El estado de la fila una vez hecha la acción humana."""
    limpio = PRESENCIA.sub("", estado).strip(" ,;")
    if limpio and limpio != estado and limpio.startswith(HECHAS):
        return limpio
    if estado.startswith(HECHAS):
        return re.split(r"\s*[,;(]", estado, maxsplit=1)[0]
    return "pendiente"  # bloqueada (presencia: …): el agente puede seguir


def accion_de(estado):
    return estado.split("presencia:", 1)[1].strip().removesuffix(")").strip() if "presencia:" in estado else estado


def comando_de(texto):
    m = re.search(r"`([^`]+)`", texto or "")
    return shlex.split(m.group(1)) if m else None


def raiz():
    """Dónde vive el registro que ves: la copia de la última ejecución o el proyecto."""
    from codexnight.informe import registro_vigente
    return registro_vigente(pr.STATE/"ultima")


def pendientes():
    """Lo que te toca: filas de presencia del registro y pasos «yo» de los flujos."""
    root = raiz()
    tabla, grupos = rows(root), classify(root)
    cosas = [{"tipo": "fila", "clave": k, "titulo": tabla[k][1], "accion": accion_de(tabla[k][2]),
              "comando": comando_de(accion_de(tabla[k][2])), "instrucciones": None}
             for k, g in grupos.items() if g == "tuya"]
    for pendiente in sorted((pr.STATE/"flujos").glob("*/yo.json")):
        try:
            datos = json.loads(pendiente.read_text())
        except ValueError:
            continue
        if not datos.get("hecho"):
            texto = None
            if datos.get("instrucciones") and (pr.P.raiz/datos["instrucciones"]).is_file():
                texto = (pr.P.raiz/datos["instrucciones"]).read_text()
            cosas.append({"tipo": "flujo", "clave": pendiente.parent.name, "titulo": datos.get("titulo", ""),
                          "accion": datos.get("titulo", ""), "comando": datos.get("comando"), "instrucciones": texto})
    return cosas


def git(root, *args):
    return sp.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def marcar_fila(key, nota, comando=None, registro=None):
    """Marca hecha la acción humana de la fila: nuevo estado, evidencia y, en la copia, commit y parche al día."""
    root = raiz()
    en_copia = root != pr.P.raiz
    if en_copia and esta_activo():
        raise NadaQueMarcar("La fila está en la copia de una ejecución en marcha: detén el servicio "
                            "(codexnight stop) y vuelve a marcarla")
    tabla = rows(root)
    if key not in tabla or classify(root).get(key) != "tuya":
        raise NadaQueMarcar(f"{key} no espera ninguna acción tuya")
    _, titulo, estado, enlace = tabla[key]
    nuevo = estado_hecho(estado)
    archivo = root/pr.P.registro
    texto = archivo.read_text()
    vieja = linea(texto, key)
    celdas = vieja.strip().strip("|").split("|")
    celdas[3] = f" {nuevo} "
    if pr.P.progreso:
        ancla = f"{key.lower()}-presencia-{datetime.now():%Y%m%d%H%M}"
        if enlace.strip() in ("", "—", "-"):
            celdas[4] = f" [x]({pr.P.progreso.name}#{ancla}) "
        evidencia = root/pr.P.progreso
        with evidencia.open("a") as f:
            f.write(f"\n## {key} · presencia\n<a id=\"{ancla}\"></a>\n"
                    f"{datetime.now():%Y-%m-%d %H:%M}. Acción humana: {accion_de(estado)}.\n"
                    + (f"Comando: `{shlex.join(comando)}`" + (f" (salida en {registro})" if registro else "") + ".\n"
                       if comando else "") + f"Resultado: {nota or 'hecho, sin nota'}.\n")
    archivo.write_text(texto.replace(vieja, "|" + "|".join(celdas) + "|", 1))
    if en_copia:
        folder = root.parent
        antes = git(root, "rev-parse", "HEAD")
        git(root, "add", "--", str(pr.P.registro), *([str(pr.P.progreso)] if pr.P.progreso else []))
        git(root, "-c", "user.name=codexnight", "-c", "user.email=codexnight@localhost", "-c",
            "core.hooksPath=/dev/null", "commit", "-qm", f"{key} {titulo} · presencia hecha")
        patch = folder/"cambios.tmp"
        patch.write_bytes(sp.run(["git", "diff", "--binary", "base", "HEAD"], cwd=root, capture_output=True,
                                 check=True).stdout)
        patch.replace(folder/"cambios.patch")
        suite = folder/"suite.json"
        if suite.exists():  # solo cambiaron el registro y la evidencia: la suite sigue valiendo
            datos = json.loads(suite.read_text())
            if datos.get("ok") and datos.get("head") == antes:
                datos["head"] = git(root, "rev-parse", "HEAD")
                suite.write_text(json.dumps(datos, ensure_ascii=False))
    return nuevo


def correr(cosa):
    """Corre el comando de la cosa en la raíz del proyecto, sin shell; muestra y guarda la salida."""
    carpeta = pr.STATE/"yo"
    carpeta.mkdir(parents=True, exist_ok=True)
    registro = carpeta/f"{cosa['clave']}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    print(f"$ {shlex.join(cosa['comando'])}")
    try:
        hecho = sp.run(cosa["comando"], cwd=pr.P.raiz, capture_output=True, text=True)
        salida = hecho.stdout + hecho.stderr + f"\n(salió con {hecho.returncode})\n"
    except FileNotFoundError:
        salida = f"No existe la orden {cosa['comando'][0]}\n"
    registro.write_text(salida)
    print(salida.rstrip())
    return registro


def resultado(respuesta):
    respuesta = respuesta.strip()
    return {"s": "salió bien", "n": "no salió"}.get(respuesta.lower(), respuesta)


def guiado():
    """Recorre lo tuyo en la terminal: elegir, ver instrucciones, correr el comando, anotar y marcar hecho."""
    while True:
        cosas = pendientes()
        if not cosas:
            print("Nada te espera por ahora.")
            return
        print("\nTe toca:")
        for n, c in enumerate(cosas, 1):
            print(f"  {n}. {'flujo ' if c['tipo'] == 'flujo' else ''}{c['clave']} {c['titulo']}: {c['accion']}")
        eleccion = input("Número (q para salir): ").strip().lower()
        if eleccion in ("q", ""):
            return
        if not eleccion.isdigit() or not 1 <= int(eleccion) <= len(cosas):
            print("Elige un número de la lista.")
            continue
        atender(cosas[int(eleccion)-1])


def atender(cosa):
    print(f"\n{cosa['clave']} · {cosa['titulo']}\nQué hacer: {cosa['accion']}")
    if cosa["instrucciones"]:
        print(cosa["instrucciones"].rstrip())
    if cosa["comando"]:
        print(f"Comando: {shlex.join(cosa['comando'])}")
    nota, registro = "", None
    while True:
        opciones = ("c correr el comando · " if cosa["comando"] else "") + "h marcar hecho · v volver"
        orden = input(f"[{opciones}]: ").strip().lower()
        if orden == "c" and cosa["comando"]:
            registro = correr(cosa)
            nota = resultado(input("¿Resultado? (s salió bien · n no salió · o escribe una nota): "))
        elif orden == "h":
            pregunta = ("¿Marcar hecho? [s/N]: " if nota else
                        "¿Marcar hecho? Escribe s (salió bien) o una nota; Enter cancela: ")
            confirma = input(pregunta).strip()
            if not confirma or (nota and confirma.lower() != "s"):
                print("Sin cambios.")
                continue
            nota = nota or resultado(confirma)
            try:
                if cosa["tipo"] == "flujo":
                    flujos.hecho(cosa["clave"])
                else:
                    nuevo = marcar_fila(cosa["clave"], nota, cosa["comando"] if registro else None, registro)
                    print(f"{cosa['clave']}: {nuevo}. Evidencia anotada.")
            except NadaQueMarcar as exc:
                print(exc)
            return
        elif orden in ("v", "q", ""):
            return
