"""Agentes: Codex y Claude, modelos por nivel, cuotas, consumo de tokens y prompt."""
from datetime import datetime
from importlib import resources
import json
from pathlib import Path
import re
import shutil
from string import Template
import subprocess as sp
import time

from codexnight import previo
from codexnight import proyecto as pr
from codexnight.aislamiento import claude_environment, equipment_lock, run
from codexnight.cola import linea, nivel_inicial
from codexnight.gasto import anotar_sesion
from codexnight.proyecto import ENV, LEVEL_NAMES, effective_level, level, timeout_seconds


# Modelo y esfuerzo de Codex por nivel efectivo: fácil, media, difícil.
CODEX_LEVELS = {1: ("gpt-6.2-sol", "medium"), 2: ("gpt-6.2-sol", "high"), 3: ("gpt-6.3-astra", "medium")}
MODEL = CODEX_LEVELS[3][0]
CODEX = str(next(iter(sorted(Path.home().glob(".npm/_npx/*/node_modules/@openai/codex-linux-x64/vendor/*/bin/codex"),
                             key=lambda p: p.stat().st_mtime, reverse=True)), "codex"))
GRAPH = shutil.which("code-review-graph") or next(
    (str(p) for p in [Path.home()/".local/bin/code-review-graph"] if p.exists()), None)
EXEC = [CODEX, "exec", "-c", 'approval_policy="never"',
        "-c", "sandbox_workspace_write.network_access=true",
        "--sandbox", "workspace-write", "--no-subagents", "--ephemeral", "--json"]


def nivel_de_partida(key, nivel=None):
    """nivel fijo (pasos de un flujo) o el que aconseja el historial para la fila."""
    return nivel or nivel_inicial(key)


def codex_choice(key, attempt, nivel=None):
    return CODEX_LEVELS[effective_level(key, attempt, nivel_de_partida(key, nivel))]


def graph_server(root):
    return {"command": GRAPH, "args": ["serve", "--repo", str(root)], "cwd": str(root)}


def agent_command(root, cache, task, model, effort):
    cmd = EXEC + ["-m", model, "-c", f'model_reasoning_effort="{effort}"']
    if GRAPH:
        # El servidor global apunta al proyecto original: redirigirlo al índice de la copia.
        for name, value in graph_server(root).items():
            cmd += ["-c", f"mcp_servers.code-review-graph.{name}={json.dumps(value)}"]
    return cmd + ["--add-dir", str(cache), task]


HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
OPUS = "claude-opus-5-5"


def claude_model(key, attempt, nivel=None):
    return (HAIKU, SONNET, OPUS)[effective_level(key, attempt, nivel_de_partida(key, nivel))-1]


def claude_effort(key, attempt, nivel=None):
    return "high" if effective_level(key, attempt, nivel_de_partida(key, nivel)) == 3 else "medium"


def claude_command(root, cache, model, task, effort="medium"):
    tools = "Bash,Read,Write,Edit,Glob,Grep"
    allowed = tools + (",mcp__code-review-graph" if GRAPH else "")
    servers = {"mcpServers": {"code-review-graph": graph_server(root)}} if GRAPH else {"mcpServers": {}}
    return ["bwrap", "--die-with-parent", "--unshare-pid", "--ro-bind", "/", "/",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--bind", str(root), str(root), "--bind", str(cache), str(cache),
            "--ro-bind", str(root/".git"), str(root/".git"), "--chdir", str(root),
            "--", "claude", "-p", "--model", model, "--effort", effort,
            "--restricted", "--strict-mcp-config", "--no-session-persistence",
            "--permission-mode", "dontAsk", "--tools", tools, "--allowedTools", allowed,
            "--mcp-config", json.dumps(servers),
            "--add-dir", str(cache), "--output-format", "stream-json", "--verbose", "--", task]


def refresh_claude_token(margin=1800):
    """El sandbox monta / en solo lectura y `claude` no puede renovar el token OAuth allí dentro (caduca
    a las ~8 h). Fuera del sandbox, una llamada mínima lo renueva antes de que falle el agente."""
    try:
        creds = json.loads((Path.home()/".claude/.credentials.json").read_text())["claudeAiOauth"]
        if creds["expiresAt"]/1000 - time.time() > margin:
            return
    except (OSError, ValueError, KeyError):
        return
    sp.run(["claude", "-p", "ok", "--model", HAIKU], input="", capture_output=True, text=True,
           env=claude_environment(), timeout=120)


def check_subscription():
    refresh_claude_token()
    result = sp.run(["claude", "auth", "status"], capture_output=True, text=True,
                    env=claude_environment(), timeout=30)
    auth = json.loads(result.stdout)
    if result.returncode or not (auth.get("loggedIn") and auth.get("authMethod") == "claude.ai"
                                 and auth.get("apiProvider") == "firstParty" and auth.get("subscriptionType")):
        raise RuntimeError("Claude requiere una sesión de suscripción claude.ai")


AUTH_RETRY_SECONDS = 4*3600


def quota(log):
    """Solo errores del proveedor. Ignorar salidas de herramientas y respuestas normales."""
    errors = []
    for line in log.read_bytes().splitlines():
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            if line.startswith((b"ERROR:", b"Error:")):
                errors.append(line.decode(errors="replace"))
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind in ("error", "turn.failed"):
            errors.append(json.dumps(event, ensure_ascii=False))
        elif kind == "result" and event.get("is_error"):
            errors.append(str(event.get("result", "")))
            errors.append(str(event.get("errors", "")))
    message = " ".join(errors).lower()
    # Sesión caducada o revocada: no es un fallo de la fila. Se trata como cuota agotada (el relevo pasa
    # al otro proveedor) y se vuelve a probar en 4 h por si el usuario inició sesión de nuevo.
    if re.search(r"token_revoked|refresh token was revoked|log out and sign in again|authentication_error|"
                 r"failed to authenticate|oauth access token has expired", message):
        return AUTH_RETRY_SECONDS
    if not re.search(r"usage_limit_reached|usage limit|hit your (?:session |weekly |5.hour )?limit|"
                     r"session limit (?:reached|exceeded)|(?:5.hour|weekly) limit reached|"
                     r"l[ií]mite de uso|quota_exceeded", message):
        return 0
    reset = re.search(r'"resets?_at"\s*:\s*(\d{10})\b', message)
    if reset:
        return max(60, int(reset[1]) - time.time() + 5)
    retry = re.search(r'"(?:resets_in_seconds|retry_after_seconds)"\s*:\s*(\d+)', message)
    if retry:
        return max(60, int(retry[1])+5)
    clock = re.search(r"(?:try again at|resets? at|resets?)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", message)
    if clock:
        now = datetime.now()
        hour = int(clock[1]) % 12 + 12*(clock[3] == "pm")
        minute = int(clock[2] or 0)
        if minute < 60:
            when = now.replace(hour=hour, minute=minute, second=5, microsecond=0)
            return int((when-now).total_seconds()) % 86400 or 60
    return 1800


def dispatch(root, cache, folder, key, attempt, task, deadline, cooldown, note, budget=0,
             prefer="codex", phase=lambda **_: None, nivel=None):
    """Devuelve (resultado, tokens). Resultado: "ok", "fallo" (de esta tarea) o "plazo" (de la ejecución).
    nivel fija el nivel de partida cuando key no es una fila del registro (pasos de un flujo)."""
    other = "claude" if prefer == "codex" else "codex"
    used = 0
    remaining = timeout_seconds(key)
    while time.monotonic() < deadline and remaining > 0 and (not budget or used < budget):
        now = time.monotonic()
        if min(cooldown.values()) > now:
            delay = min(deadline, min(cooldown.values())) - now
            note(f"Ambas cuotas agotadas. Espera de {delay:.0f} s")
            phase(fase="esperando cuota", modelo="")
            time.sleep(delay)
            continue
        provider = prefer if cooldown[prefer] <= now else other
        if provider == "codex":
            model, effort = codex_choice(key, attempt, nivel)
        else:
            model, effort = claude_model(key, attempt, nivel), claude_effort(key, attempt, nivel)
        log = folder/f"{key}-{time.time_ns()}-{provider}.jsonl"
        note(f"{key} intento {attempt} · {LEVEL_NAMES[nivel or level(key)]} · {model} {effort} · "
             f"máximo {timeout_seconds(key)//3600} h · {log.name}")
        phase(fase="sesión", modelo=f"{model} {effort}", intento=attempt)
        if provider == "claude":
            check_subscription()
            cmd = claude_command(root, cache, model, task, effort)
        else:
            cmd = agent_command(root, cache, task, model, effort)
        started, wall = time.monotonic(), time.time()
        rc = run(cmd, root, log, min(deadline, started+remaining))
        remaining -= time.monotonic()-started
        complete, use = parse_usage(log)
        count = weighted(use)
        used += count
        resultado = "ok" if not rc and complete else "cuota" if quota(log) else "fallo"
        anotar_sesion(ejecucion=folder.name, fila=key, intento=attempt, nivel=nivel or level(key),
                      nivel_modelo=effective_level(key, attempt, nivel_de_partida(key, nivel)), proveedor=provider,
                      modelo=model, esfuerzo=effort, inicio=wall, segundos=time.monotonic()-started, uso=use,
                      tokens=count, resultado=resultado, registro=log.name)
        note(f"{key} grafo: {graph_calls(log)} consultas · {count} tokens equivalentes "
             f"({use['nuevos']} nuevos, {use['salida']} de salida, {use['caché']} releídos de caché)")
        if not rc and complete:
            return "ok", used
        delay = quota(log)
        if not delay:
            note(f"{model} interrumpido (salida {rc}). Revisa {log}")
            return ("plazo" if time.monotonic() >= deadline else "fallo"), used
        cooldown[provider] = time.monotonic()+delay
        note(f"Cuota agotada de {provider}. Nuevo intento disponible en {delay:.0f} s")
    if remaining <= 0 and time.monotonic() < deadline and (not budget or used < budget):
        note(f"{key} agotó su tiempo máximo por intento")
        return "fallo", used
    note("Presupuesto o plazo de la ejecución agotado. Se conserva el avance")
    return "plazo", used


def last_message(log):
    """Último mensaje de texto del agente en un registro de Codex o de Claude."""
    text = ""
    for line in log.read_bytes().splitlines():
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(event, dict):
            continue
        item = event.get("item") or {}
        if event.get("type") == "item.completed" and item.get("type") == "agent_message":
            text = item.get("text", "")
        elif event.get("type") == "result" and isinstance(event.get("result"), str):
            text = event["result"]
    return text


def graph_calls(log):
    """Consultas a code-review-graph en un registro de Codex o de Claude."""
    calls = 0
    for line in log.read_bytes().splitlines():
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(event, dict):
            continue
        item = event.get("item") or {}
        if (event.get("type") == "item.completed" and item.get("type") == "mcp_tool_call"
                and item.get("server") == "code-review-graph"):
            calls += 1
        if event.get("type") == "assistant":
            content = (event.get("message") or {}).get("content") or []
            calls += sum(1 for part in content if isinstance(part, dict) and part.get("type") == "tool_use"
                         and str(part.get("name", "")).startswith("mcp__code-review-graph"))
    return calls


def build_graph(root, note):
    if not GRAPH:
        note("code-review-graph no está instalado. Los agentes leerán las fuentes")
        return
    try:
        built = sp.run([GRAPH, "build"], cwd=root, env=ENV, capture_output=True, text=True, timeout=900)
    except sp.TimeoutExpired:
        note("El índice del grafo tardó más de 15 min. Los agentes leerán las fuentes")
        return
    lines = (built.stdout + built.stderr).strip().splitlines()
    summary = next((l for l in reversed(lines) if "build" in l.lower()), lines[-1] if lines else "")
    note(f"Grafo de la copia: {summary}" if not built.returncode else f"No se pudo construir el grafo: {summary}")


CACHE_WEIGHT = 0.1  # releer contexto en caché cuesta ~1/10 de un token nuevo


def parse_usage(log):
    """(completa, {"nuevos", "caché", "salida"}). Nuevos = entrada sin caché más escritura en caché."""
    use = {"nuevos": 0, "caché": 0, "salida": 0}
    complete = False
    for line in log.read_bytes().splitlines():
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(event, dict):
            continue
        usage = event.get("usage") or {}
        if event.get("type") == "turn.completed":
            complete = True
            cached = usage.get("cached_input_tokens", 0) or 0
            use["nuevos"] += max(0, (usage.get("input_tokens", 0) or 0) - cached)
            use["caché"] += cached
            use["salida"] += usage.get("output_tokens", 0) or 0
        elif event.get("type") == "result":
            complete = event.get("subtype") == "success" and not event.get("is_error")
            use["nuevos"] += sum(usage.get(f, 0) or 0 for f in ("input_tokens", "cache_creation_input_tokens"))
            use["caché"] += usage.get("cache_read_input_tokens", 0) or 0
            use["salida"] += usage.get("output_tokens", 0) or 0
        elif event.get("type") == "turn.failed":
            complete = False
    return complete, use


def weighted(use):
    """Tokens equivalentes a nuevos: la caché leída pesa CACHE_WEIGHT."""
    return int(use["nuevos"] + use["salida"] + use["caché"]*CACHE_WEIGHT)


def parse_log(log):
    complete, use = parse_usage(log)
    return complete, weighted(use)


def plantilla():
    """Secciones de la plantilla del prompt: {nombre: texto}."""
    text = resources.files("codexnight").joinpath("plantilla.md").read_text()
    parts = re.split(r"<!-- sección: (\w+) -->\n", text)
    return dict(zip(parts[1::2], parts[2::2]))


LIMITE_REINTENTO = 20000  # caracteres del diff en un reintento


def contexto_reintento(p, fila, diff):
    """La línea de la fila en la guía y el diff del intento anterior, recortado."""
    if len(diff) > LIMITE_REINTENTO:
        diff = diff[:LIMITE_REINTENTO] + (f"\n… (diff recortado: {len(diff) - LIMITE_REINTENTO} caracteres más; "
                                          "míralo con git diff)")
    guia = (p.raiz/p.guia).read_text() if (p.raiz/p.guia).exists() else ""
    return f"{linea(guia, fila) or '(fila no encontrada en la guía)'}\n\n{diff}"


def armar_prompt(p, fila, error, solo_validar=False, carriles=1, contexto=True, reintento=""):
    """Prompt de una fila: plantilla genérica, párrafo propio del proyecto y, al final, la fila con su contexto."""
    secciones = plantilla()
    elegidas = ["inicio"]
    if carriles > 1:
        elegidas.append("candado")
    if solo_validar:
        elegidas.append("validar")
    propio = (p.raiz/p.prompt).read_text().strip() if p.prompt else ""
    if reintento:  # El reintento recibe el fallo y el diff, no todo el contexto otra vez.
        paquete, lectura, final = contexto_reintento(p, fila, reintento), "leer_reintento", "reintento"
    else:
        paquete = previo.paquete(p, p.raiz, fila) if contexto else ""
        lectura, final = ("leer_paquete" if paquete else "leer"), "contexto"
    elegidas += ["trabajo", lectura, "herramientas"]
    elegidas += (["propio"] if propio else []) + ["cierre"] + (["evidencia"] if p.progreso else []) + ["final"]
    elegidas += (["medir"] if fila in p.horas and not solo_validar else []) + ["fila"]
    elegidas += [final] if paquete else []
    texto = "".join(secciones[nombre] for nombre in elegidas)
    return Template(texto).safe_substitute(
        fila=fila, nombre=p.nombre, registro=p.registro, guia=p.guia, progreso=p.progreso or "",
        candado=equipment_lock(), horas=p.horas.get(fila, 0), limite=p.horas.get(fila, 0) + p.margen.get(fila, 1),
        error=error[:4000], propio=propio, contexto=paquete).rstrip()


def prompt(key, error, validation_only=False, lanes=1, retry=""):
    return armar_prompt(pr.P, key, error, validation_only, lanes, reintento=retry)
