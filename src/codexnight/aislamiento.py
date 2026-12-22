"""Copias del proyecto, recursos enlazados, pruebas en bubblewrap y candado del equipo."""
import contextlib
import fcntl
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import time

from codexnight import proyecto as pr
from codexnight.proyecto import ENV


def git(root, *args):
    return sp.check_output(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=root)


def common_dir(root):
    # En un worktree .git es un archivo: info/ vive en el directorio común.
    return (root/git(root, "rev-parse", "--git-common-dir").decode().strip()).resolve()


def allowed(name):
    path = Path(name)
    return (path.suffix.lower() in {".py", ".lua", ".js", ".mjs", ".css", ".html", ".md", ".json",
                                    ".sh", ".toml", ".yaml", ".yml", ".txt", ".sql", ".ts", ".jsonl", ".csv"}
            and not re.search(r"(?i)(credential|secret|password|\.env|private_key|token\.json)", name)
            and not any(x.startswith(".") for x in path.parts))


def extras(root):
    return [p for p in git(root, "ls-files", "-o", "--exclude-standard", "-z").decode().split("\0")
            if p and allowed(p) and not (root/p).is_symlink()]


def snapshot(src, dest):
    # Nunca ejecutar git add/commit en el árbol original.
    dest.mkdir(mode=0o700)
    git(dest, "init", "-q", "-b", "codexnight")
    git(dest, "config", "user.name", "Codex Night")
    git(dest, "config", "user.email", "night@localhost")
    tracked = git(src, "ls-files", "-z").decode().split("\0")
    for name in filter(None, tracked + extras(src) + ["AGENTS.md"]):
        p = src/name
        if p.is_file() or p.is_symlink():
            (dest/name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest/name, follow_symlinks=False)
    git(dest, "add", "-f", "--", ".")
    git(dest, "commit", "-qm", "Base local " + git(src, "rev-parse", "HEAD").decode().strip())
    if pr.P.venv:
        with (dest/".git/info/exclude").open("a") as exclude:
            exclude.write(f"\n/{pr.P.venv}\n")
        (dest/pr.P.venv).symlink_to(src/pr.P.venv, target_is_directory=True)
    git(dest, "tag", "base")


def prepare_resources(src, root, cache):
    """Expone los insumos locales sin incluirlos en commits ni duplicar los pesos."""
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    links = {}
    for pattern in pr.P.enlaces:
        if any(c in pattern for c in "*?["):
            for item in sorted(src.glob(pattern)):
                links[str(item.relative_to(src))] = item
        else:
            links[pattern] = src/pattern
    links[".artefactos"] = cache
    exclude = common_dir(root)/"info/exclude"
    ignored = set(exclude.read_text().splitlines())
    with exclude.open("a") as out:
        for name, source in links.items():
            target = root/name
            if not source.exists() or target.is_symlink() or target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if "/"+name not in ignored:
                print("/"+name, file=out)
            target.symlink_to(source)


def claude_environment():
    # No heredar claves de API ni proveedores cloud de la terminal.
    return {k: v for k, v in ENV.items() if not k.startswith(
        ("ANTHROPIC_", "CLAUDE_CODE_USE_", "CLAUDE_CODE_OAUTH_TOKEN"))}


def test_command(root, order, apart=False):
    """Una orden de pruebas en bwrap sin red. Las órdenes «aparte» ven además /proc/1."""
    cmd = ["bwrap", "--unshare-net", "--unshare-pid", "--unshare-ipc", "--die-with-parent",
           "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
           "--tmpfs", "/tmp",
           "--tmpfs", "/run", "--bind", str(root), str(root), "--ro-bind", str(root/".git"),
           str(root/".git"), "--chdir", str(root)]
    for name, value in pr.P.entorno.items():
        cmd.extend(["--setenv", name, value])
    # Montar /proc/1 impide que las pruebas de aislamiento aniden otro bwrap.
    if apart:
        cmd += ["--ro-bind", "/proc/1", "/proc/1"]
    return cmd + ["--", *order]


def run(cmd, cwd, log, deadline):
    with log.open("wb") as out:
        env = claude_environment() if "claude" in cmd else ENV
        proc = sp.Popen(cmd, cwd=cwd, env=env, stdin=sp.DEVNULL, stdout=out,
                        stderr=sp.STDOUT, start_new_session=True)
        try:
            return proc.wait(timeout=max(0, deadline-time.monotonic()))
        except sp.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            return 124


def equipment_lock():
    """Candado del equipo, compartido por los dos agentes: exclusivo al medir, compartido en lo pesado."""
    return pr.STATE/"artefactos"/".equipo.lock"


@contextlib.contextmanager
def heavy_work(note=None):
    """Toma el candado compartido: espera a que termine cualquier medición y la bloquea mientras dura."""
    path = equipment_lock()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            if note:
                note("Espera a que termine una medición del otro agente")
            fcntl.flock(handle, fcntl.LOCK_SH)
        yield


def run_suite(root, prefix, deadline, note, pruebas=None):
    """pruebas None: la suite entera (más «aparte»). Una lista: solo esas, con [pruebas] selectivas."""
    if pruebas is not None and not pruebas:
        note("Sin ninguna prueba afectada por el cambio: la suite entera correrá al cerrar el lote")
        return ""
    with heavy_work(note):
        return run_suite_unlocked(root, prefix, deadline, note, pruebas)


def run_suite_unlocked(root, prefix, deadline, note, pruebas=None):
    limit = min(deadline, time.monotonic()+1800)
    if pruebas:
        from codexnight.selectivas import orden
        orders = [(orden(pruebas), False, ".selectivas")]
    else:
        orders = [(order, True, ".recursos" if not i else f".recursos{i}") for i, order in enumerate(pr.P.aparte)]
        orders.append((pr.P.suite, False, ".tests"))
    for order, apart, suffix in orders:
        for retry in range(3):
            tests = prefix.with_suffix(suffix if not retry else f".retry{retry}{suffix}")
            rc = run(test_command(root, order, apart), root, tests, limit)
            result = tests.read_text(errors="replace")
            if not rc:
                summary = result.strip().splitlines()
                if not summary or "passed" not in summary[-1]:
                    return "No se pudo verificar el resumen de pytest"
                note(summary[-1])
                break
            failure = next((line for line in result.splitlines() if line.startswith("FAILED ")), "")
            note(f"pytest salió con {rc} · {failure} · {tests.name}")
            if rc != 1 or retry == 2 or time.monotonic() >= limit:
                return f"pytest salió con {rc}. " + result[-2000:]
            note("Reintentando solo pytest. Se conserva el trabajo y la medición")
    return ""


def lane_patch(repo):
    """Diferencia sin confirmar de una copia, con los archivos nuevos admitidos."""
    new = extras(repo)
    if new:
        git(repo, "add", "-N", "--", *new)
    try:
        return git(repo, "diff", "--binary", "HEAD")
    finally:
        if new:
            git(repo, "reset", "-q", "--", *new)


def apply_patch(repo, patch):
    """Aplica con tres vías sin dejar nada preparado. Devuelve True si aplicó limpio."""
    applied = sp.run(["git", "-c", "core.hooksPath=/dev/null", "apply", "--3way"], cwd=repo,
                     input=patch, capture_output=True)
    sp.run(["git", "reset", "-q"], cwd=repo, capture_output=True)
    return applied.returncode == 0


def carry_over(previous, root, note):
    """Trae los commits validados de la ejecución anterior. Devuelve el avance pendiente por fila."""
    old = previous/"repo"
    if not (old/".git").exists():
        return {}
    try:
        git(root, "fetch", "-q", "--no-tags", str(old),
            "+refs/heads/codexnight:refs/anterior/head", "+refs/tags/base:refs/anterior/base")
    except sp.CalledProcessError:
        note(f"No se pudo leer la ejecución anterior {previous.name}")
        return {}
    commits = git(root, "rev-list", "--reverse", "refs/anterior/base..refs/anterior/head").decode().split()
    for commit in commits:
        picked = sp.run(["git", "-c", "core.hooksPath=/dev/null", "cherry-pick", "--allow-empty",
                         "--keep-redundant-commits", commit], cwd=root, capture_output=True)
        if picked.returncode:
            sp.run(["git", "cherry-pick", "--abort"], cwd=root, capture_output=True)
            note(f"Arrastre detenido en {commit[:7]} por conflicto con el proyecto. Revisa {previous}")
            return {}
    if commits:
        note(f"Arrastradas {len(commits)} tareas validadas de {previous.name}")
    carried = {}
    # Diseño anterior con una sola copia y diseño por carriles.
    places = [(previous/"pendiente", old)] + [
        (lane/"pendiente", lane/"repo") for lane in sorted((previous/"carriles").glob("*"))]
    for pending, repo in places:
        if not pending.exists() or not (repo/".git").exists():
            continue
        key = pending.read_text().strip()
        patch = lane_patch(repo)
        if patch:
            logs = sorted(previous.glob(f"{key}-*.jsonl"), key=lambda p: p.stat().st_mtime)
            carried[key] = (patch, logs[-1] if logs else None)
    return carried


def set_aside(root, folder, key, note):
    """Guarda el intento fallido aparte y deja la copia limpia para seguir con otra fila."""
    patch = lane_patch(root)
    if patch:
        (folder/"fallidas").mkdir(exist_ok=True)
        (folder/"fallidas"/f"{key}.patch").write_bytes(patch)
    git(root, "checkout", "-q", "--", ".")
    git(root, "clean", "-qfd")
    note(f"{key} apartada tras tres intentos. Intento guardado en fallidas/{key}.patch")
