"""Carriles, supervisor e integración de las filas validadas en la copia principal."""
from datetime import datetime
import fcntl
import json
import re
import shutil
import subprocess as sp
import threading
import time

from codexnight import proyecto as pr
from codexnight.aislamiento import common_dir, extras, git, prepare_resources, run_suite, snapshot
from codexnight.cola import candidates, parse_rows, record, rows, validate
from codexnight.proveedores import CODEX_LEVELS, GRAPH, HAIKU, OPUS, SONNET, build_graph, dispatch, parse_log, prompt, quota
from codexnight.proyecto import ENV, LEVEL_NAMES, level


def merge_rows(base, ours, theirs, prefix=None):
    """Controlador de merge del registro: combina fila por fila. Devuelve el texto o None si choca."""
    pattern = re.compile(rf"^\| ({re.escape(prefix or pr.P.prefijo)}-[A-Z]\d+) ")

    def split(text):
        lines = text.splitlines(keepends=True)
        keyed = {}
        for i, line in enumerate(lines):
            found = pattern.match(line)
            if found:
                keyed[found[1]] = i
        return lines, keyed
    (b, bk), (o, ok), (t, tk) = split(base), split(ours), split(theirs)
    if set(bk) != set(ok) or set(bk) != set(tk):
        return None
    strip = lambda lines, keyed: [l for i, l in enumerate(lines) if i not in keyed.values()]
    if strip(t, tk) != strip(b, bk):
        return None  # Fuera de las filas solo cambia el proyecto, nunca una tarea.
    for key, index in tk.items():
        theirs_row, base_row, ours_row = t[index], b[bk[key]], o[ok[key]]
        if theirs_row == base_row:
            continue
        if ours_row not in (base_row, theirs_row):
            return None  # Las dos ramas cambiaron la misma fila.
        o[ok[key]] = theirs_row
    return "".join(o)


def setup_integration(root):
    """Atributos de merge de la copia: evidencia por unión y registro por filas."""
    info = common_dir(root)/"info"
    info.mkdir(exist_ok=True)
    rules = {f"/{pr.P.registro} merge=tareas"} | ({f"/{pr.P.progreso} merge=union"} if pr.P.progreso else set())
    attributes = info/"attributes"
    present = set(attributes.read_text().splitlines()) if attributes.exists() else set()
    with attributes.open("a") as out:
        for rule in sorted(rules - present):
            print(rule, file=out)
    git(root, "config", "merge.tareas.name", f"Registro {pr.P.prefijo} fila por fila")
    git(root, "config", "merge.tareas.driver",
        " ".join(pr.LANZADOR) + f" --merge-rows %O %A %B {pr.P.prefijo}")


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


class Lane:
    """Un agente en su propio worktree de la copia, con su proveedor preferido."""

    def __init__(self, sup, name):
        self.sup, self.name = sup, name
        self.dir = sup.folder/"carriles"/name
        self.root = self.dir/"repo"
        self.pending = self.dir/"pendiente"
        self.checkpoint = self.dir/"validacion.json"
        self.status_file = self.dir/"estado.json"
        self.state = {}

    def note(self, message):
        self.sup.note(message, self.name)

    def phase(self, **fields):
        self.state.update(fields, desde=time.time())
        tmp = self.status_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False))
        tmp.replace(self.status_file)

    def prepare(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.root.exists():
            git(self.sup.root, "worktree", "add", "-q", "-B", f"carril-{self.name}", str(self.root), "HEAD")
        if pr.P.venv and not (self.root/pr.P.venv).is_symlink():
            (self.root/pr.P.venv).symlink_to(pr.P.raiz/pr.P.venv, target_is_directory=True)
        prepare_resources(pr.P.raiz, self.root, self.sup.cache)
        build_graph(self.root, self.note)
        self.phase(fase="libre", tarea="", modelo="")

    def sync(self):
        """Parte de lo último integrado en la copia principal."""
        head = git(self.sup.root, "rev-parse", "HEAD").decode().strip()
        git(self.root, "reset", "-q", "--hard", head)
        git(self.root, "clean", "-qfd")
        if GRAPH:
            sp.run([GRAPH, "update"], cwd=self.root, env=ENV, capture_output=True, timeout=600)
        return head

    def run(self):
        try:
            while True:
                key = self.sup.acquire(self)
                if not key:
                    break
                try:
                    self.work(key)
                finally:
                    self.sup.release(self)
        except Exception as exc:
            self.note(f"Error: {exc}")
            self.sup.stop(f"Error en el carril {self.name}: {exc}")
        self.phase(fase="detenido", tarea="", modelo="")

    def work(self, key):
        sup = self.sup
        resume_changes = self.pending.exists()
        if not resume_changes:
            self.sync()
            carried = sup.carried.pop(key, None)
            if carried:
                patch, last = carried
                if apply_patch(self.root, patch):
                    if last:
                        shutil.copy2(last, sup.folder/last.name)
                    self.pending.write_text(key)
                    resume_changes = True
                    self.note(f"Arrastrado el avance sin validar de {key}")
                else:
                    git(self.root, "checkout", "-q", "--", ".")
                    git(self.root, "clean", "-qfd")
                    self.note(f"No se pudo arrastrar el avance sin validar de {key}")
        if resume_changes:
            self.note(f"Reanudando {key} desde los cambios sin confirmar")
        started = time.time()
        self.phase(tarea=key, nivel=LEVEL_NAMES[level(key)], inicio=started, intento=1,
                   fase="preparando", modelo="")
        # La referencia siempre es el último commit validado, incluso tras una interrupción.
        before = parse_rows(git(self.root, "show", f"HEAD:{pr.P.registro}").decode())
        previous = git(self.root, "show", f"HEAD:{pr.P.progreso}").decode() if pr.P.progreso else ""
        head = git(self.root, "rev-parse", "HEAD")
        task_tokens = 0
        error = sup.errors.pop(key, "")
        revalidate = False
        identity = {"task": key, "base": head.decode().strip()}
        validated_work = self.checkpoint.exists() and json.loads(self.checkpoint.read_text()) == identity
        if resume_changes and not error:
            log = max(sup.folder.glob(f"{key}-*.jsonl"), key=lambda p: p.stat().st_mtime, default=None)
            if validated_work or (log and parse_log(log)[0]):
                try:
                    revalidate = not validate(self.root, before, previous, key)
                except (KeyError, ValueError, FileNotFoundError):
                    pass  # Un intento interrumpido puede dejar el registro incompleto.
        status = ""
        for attempt in range(1, 4):
            if sup.out_of_budget():
                return
            if shutil.disk_usage(sup.cache).free < 2 * 1024**3:
                sup.stop("Quedan menos de 2 GiB libres. Pausa antes de la siguiente sesión.")
                return
            self.pending.write_text(key)
            prefix = sup.folder/f"{key}-{time.time_ns()}"
            self.phase(intento=attempt)
            if revalidate and attempt == 1:
                self.note(f"{key} validando los cambios pendientes antes de repetir la sesión")
            else:
                task = prompt(key, error, validated_work, len(sup.lanes))
                outcome, count = dispatch(self.root, sup.cache, sup.folder, key, attempt, task, sup.deadline,
                                          sup.cooldown, self.note, sup.budget_left(), self.name, self.phase)
                task_tokens += count
                total = sup.add_tokens(count)
                self.note(f"Tokens reportados {count}, acumulados {total}")
                if outcome == "plazo":
                    return
                if outcome == "fallo":
                    error = "La sesión anterior terminó sin completar el turno. Revisa el avance y continúa."
                    continue
            if git(self.root, "rev-parse", "HEAD") != head or git(self.root, "diff", "--cached", "--name-only"):
                raise RuntimeError("El agente alteró HEAD o el índice")
            try:
                error = validate(self.root, before, previous, key)
                status = rows(self.root)[key][2]
            except (KeyError, ValueError, FileNotFoundError) as exc:
                error = f"Restaura el formato del registro y la evidencia de {key}. {exc}"
            unknown = set(git(self.root, "ls-files", "-o", "--exclude-standard", "-z").decode().split("\0"))
            unknown -= set(extras(self.root)) | {""}
            if unknown:
                error = (f"Archivos nuevos con extensión no admitida o enlace: {sorted(unknown)[:5]}. "
                         "Bórralos o guárdalos en .artefactos/ y cita la ruta en la evidencia")
            if not error and not status.startswith("bloqueada"):
                tmp = self.checkpoint.with_suffix(".tmp")
                tmp.write_text(json.dumps(identity))
                tmp.replace(self.checkpoint)
                validated_work = True
                self.note(f"{key} comprobando pytest")
                self.phase(fase="pytest", modelo="")
                error = run_suite(self.root, prefix, sup.deadline, self.note)
            if not error:
                break
            self.note(f"{key} sin validar · {error[:160]}")
        else:
            sup.finish(self, key, started, task_tokens, before[key][2], "", "apartada")
            set_aside(self.root, sup.folder, key, self.note)
            self.checkpoint.unlink(missing_ok=True)
            self.pending.unlink()
            return
        new = extras(self.root)
        if new:
            git(self.root, "add", "--", *new)
        git(self.root, "add", "-u")
        git(self.root, "commit", "-qm", f"{key} {before[key][1]} · {status}")
        self.phase(fase="integrando", modelo="")
        problem = sup.integrate(self, key, head.decode().strip())
        if problem:
            self.note(f"{key} no se pudo integrar · {problem[:160]}")
            sup.finish(self, key, started, task_tokens, before[key][2], status, "conflicto")
            return
        self.checkpoint.unlink(missing_ok=True)
        self.pending.unlink()
        sup.finish(self, key, started, task_tokens, before[key][2], status, "hecha")


class Supervisor:
    """Coordina los carriles: cola común, candado de medición, cuotas e integración."""

    def __init__(self, folder, args):
        self.folder, self.args = folder, args
        self.root = folder/"repo"
        self.cache = pr.STATE/"artefactos"
        self.report = folder/"informe.txt"
        self.cv = threading.Condition()
        self.write_lock = threading.Lock()
        self.git_lock = threading.Lock()
        self.deadline = time.monotonic() + args.hours*3600
        self.tokens = 0
        # --solo-claude: Codex queda en espera permanente y nunca se usa, ni como relevo.
        self.cooldown = {"codex": float("inf") if args.solo_claude else 0, "claude": 0}
        self.running = {}
        self.skip = set()
        self.conflicts = {}
        self.errors = {}
        self.carried = {}
        self.aside_in_row = 0
        self.finished = 0
        self.poll = 30
        self.reason = None
        self.lanes = []

    def note(self, message, lane=None):
        with self.write_lock, self.report.open("a") as out:
            print(datetime.now().strftime("%F %T"), f"[{lane}] {message}" if lane else message, file=out)

    def stop(self, reason):
        with self.cv:
            if not self.reason:
                self.reason = reason
                self.note("Plazo del ciclo cumplido. Se conserva el avance" if reason == "plazo" else reason)
            self.cv.notify_all()

    def add_tokens(self, count):
        with self.cv:
            self.tokens += count
            return self.tokens

    def budget_left(self):
        return max(1, self.args.tokens - self.tokens) if self.args.tokens else 0

    def out_of_budget(self):
        if time.monotonic() >= self.deadline:
            self.stop("plazo")
        elif self.args.tokens and self.tokens >= self.args.tokens:
            self.stop("Límite de tiempo o tokens alcanzado")
        return bool(self.reason)

    def acquire(self, lane):
        """Siguiente fila del carril. Las mediciones se protegen con el candado del equipo, no aquí."""
        with self.cv:
            while True:
                if self.reason or self.out_of_budget():
                    return None
                if lane.pending.exists():
                    options = [lane.pending.read_text().strip()]
                else:
                    busy = self.skip | set(self.running.values())
                    with self.git_lock:  # Nunca leer el registro a mitad de una integración.
                        ready = list(candidates(self.root, busy))
                    options = [k for k in ready if k in self.carried] + [k for k in ready if k not in self.carried]
                if not options:
                    if self.running:
                        if lane.state.get("fase") != "sin tarea":
                            lane.phase(fase="sin tarea", tarea="", modelo="",
                                       motivo="las filas que quedan esperan a la que hace el otro agente")
                        self.cv.wait(self.poll)
                        continue
                    self.stop("Sin más filas elegibles en esta ejecución. Revisa bloqueos y pendientes.")
                    return None
                key = options[0]
                if key in pr.P.horas and not lane.pending.exists() and \
                        self.deadline-time.monotonic() < pr.P.horas[key]*3600+900:
                    lane.note(f"{key} diferida por tiempo insuficiente para el ensayo completo")
                    self.skip.add(key)
                    continue
                self.running[lane.name] = key
                return key

    def release(self, lane):
        with self.cv:
            self.running.pop(lane.name, None)
            lane.phase(fase="libre", tarea="", modelo="")
            self.cv.notify_all()

    def integrate(self, lane, key, base):
        """Lleva la fila validada a la copia principal. Si choca, vuelve al carril como pendiente."""
        commit = git(lane.root, "rev-parse", "HEAD").decode().strip()
        with self.git_lock:
            head = git(self.root, "rev-parse", "HEAD").decode().strip()
            problem = ""
            picked = sp.run(["git", "-c", "core.hooksPath=/dev/null", "cherry-pick", "--allow-empty",
                             "--keep-redundant-commits", commit], cwd=self.root, capture_output=True, text=True)
            if picked.returncode:
                sp.run(["git", "cherry-pick", "--abort"], cwd=self.root, capture_output=True)
                conflicted = re.findall(r"CONFLICT \([^)]*\): .*? in (\S+)", picked.stdout + picked.stderr)
                problem = f"Choque con cambios integrados mientras tanto en {', '.join(conflicted) or 'la copia'}"
            elif head != base:
                # La copia principal cambió: comprobar la combinación completa.
                self.note(f"{key} comprobando pytest sobre lo integrado", lane.name)
                problem = run_suite(self.root, self.folder/f"{key}-{time.time_ns()}-integracion",
                                    self.deadline, lambda m: self.note(m, lane.name))
                if problem:
                    git(self.root, "reset", "-q", "--hard", head)
            if not problem:
                patch = self.folder/"cambios.tmp"
                patch.write_bytes(git(self.root, "diff", "--binary", "base", "HEAD"))
                patch.replace(self.folder/"cambios.patch")
                self.note(f"{key} {rows(self.root)[key][2]} · "
                          f"{git(self.root, 'rev-parse', '--short', 'HEAD').decode().strip()}", lane.name)
                return ""
            current = git(self.root, "rev-parse", "HEAD").decode().strip()
        # Rehacer sobre la base nueva sin perder el trabajo: queda pendiente en el carril.
        diff = git(lane.root, "diff", "--binary", f"{commit}^", commit)
        git(lane.root, "reset", "-q", "--hard", current)
        git(lane.root, "clean", "-qfd")
        clean = apply_patch(lane.root, diff)
        lane.checkpoint.unlink(missing_ok=True)
        self.errors[key] = (problem + ("" if clean else ". Hay marcas de conflicto en los archivos; resuélvelas")
                            + ". Integra tu fila con lo que ya entró y vuelve a validar.")
        self.conflicts[key] = self.conflicts.get(key, 0) + 1
        if self.conflicts[key] >= 3:
            set_aside(lane.root, self.folder, key, lane.note)
            lane.pending.unlink(missing_ok=True)
            self.skip.add(key)
        return problem

    def finish(self, lane, key, started, tokens, before, after, result):
        advanced = result == "hecha" and after != before and not after.startswith("bloqueada")
        record(tarea=key, nivel=level(key), carril=lane.name, inicio=started,
               minutos=round((time.time()-started)/60), tokens=tokens, antes=before, despues=after,
               resultado=after.split(" (")[0] if result == "hecha" and after.startswith("bloqueada") else result,
               avance=advanced, ejecucion=self.folder.name)
        with self.cv:
            if result != "conflicto":
                self.skip.add(key)
            self.finished += result != "conflicto"
            if self.finished >= self.args.tasks:
                self.reason = self.reason or "Límite de tareas alcanzado"
            self.aside_in_row = self.aside_in_row + 1 if result == "apartada" else 0
            if self.aside_in_row >= 3:
                self.reason = self.reason or "Tres tareas seguidas apartadas. Se detiene para revisar el entorno"
                self.note(self.reason)
            self.cv.notify_all()

    def run(self):
        """Una sola ejecución a la vez por proyecto (servicio, flujo o reanudación)."""
        with open(pr.STATE/".supervisor.lock", "a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Ya hay otra ejecución de codexnight en marcha en este proyecto") from None
            return self.run_locked()

    def run_locked(self):
        args = self.args
        self.note("Codex " + " / ".join(f"{m} {e}" for m, e in CODEX_LEVELS.values()) +
                  f" · respaldo {HAIKU} / {SONNET} / {OPUS} · {args.carriles} carriles · "
                  f"máximo {args.hours:g} h · {self.root}")
        (self.folder/"modo.json").write_text(json.dumps(
            {"continuo": bool(getattr(args, "continuo", False)), "horas": args.hours,
             "carriles": args.carriles, "inicio": time.time()}))
        if not self.root.exists():
            snapshot(pr.P.raiz, self.root)
            setup_integration(self.root)
            if args.previous:
                self.carried = carry_over(args.previous, self.root, self.note)
        setup_integration(self.root)
        prepare_resources(pr.P.raiz, self.root, self.cache)
        ENV.update(HF_HOME=str(self.cache/"hf"), UV_CACHE_DIR=str(self.cache/"uv"),
                   PIP_CACHE_DIR=str(self.cache/"pip"), TORCH_HOME=str(self.cache/"torch"))
        git(self.root, "rev-parse", "base")
        if (self.folder/"pendiente").exists():
            # Ejecución del diseño anterior: su avance pasa a un carril.
            key = (self.folder/"pendiente").read_text().strip()
            patch = lane_patch(self.root)
            if patch:
                logs = sorted(self.folder.glob(f"{key}-*.jsonl"), key=lambda p: p.stat().st_mtime)
                self.carried[key] = (patch, logs[-1] if logs else None)
            git(self.root, "checkout", "-q", "--", ".")
            git(self.root, "clean", "-qfd")
            (self.folder/"pendiente").unlink()
        if git(self.root, "status", "--porcelain", "--untracked-files=no"):
            raise RuntimeError("Hay cambios sin identificar en la copia principal. Revísalos antes de reanudar.")
        names = ["claude"] if args.solo_claude else ["codex", "claude"][:args.carriles]
        self.lanes = [Lane(self, name) for name in names]
        for lane in self.lanes:
            lane.prepare()
            if lane.pending.exists():
                last = max(self.folder.glob(f"{lane.pending.read_text().strip()}-*.jsonl"),
                           key=lambda p: p.stat().st_mtime, default=None)
                if last and (seconds := quota(last)):
                    provider = "claude" if last.name.endswith("-claude.jsonl") else "codex"
                    if not (args.solo_claude and provider == "codex"):
                        self.cooldown[provider] = time.monotonic()+max(0, seconds-(time.time()-last.stat().st_mtime))
        threads = [threading.Thread(target=lane.run, name=lane.name) for lane in self.lanes]
        for thread in threads:
            thread.start()
            time.sleep(1)
        for thread in threads:
            thread.join()
        return self.reason or "Sin más filas elegibles en esta ejecución. Revisa bloqueos y pendientes."
