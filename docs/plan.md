# codexnight como herramienta: plan de 0.1 y 0.2

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (sin subagentes) to implement this plan task-by-task. superpowers:subagent-driven-development queda como opción si la usuaria la elige en la interfaz. Steps use checkbox (`- [ ]`) syntax for tracking.

**Objetivo:** sacar codexnight de Orión y convertirlo en una herramienta propia, genérica y publicada en GitHub. Lee cualquier proyecto que tenga un registro y una guía en tablas Markdown. Después, en la 0.2, se le añaden flujos programables, un tablero de terminal y las optimizaciones de gasto.

**Arquitectura:** un paquete Python (`codexnight`) que se instala con `uv tool`. Todo lo propio de cada proyecto sale del script y pasa a un `codexnight.toml` en la raíz de ese proyecto: registro, guía, prefijo de filas, niveles, pruebas, enlaces de las copias y plantilla del prompt. Orión pasa a ser un proyecto más que la usa.

**Tecnología:** Python ≥ 3.11 (`tomllib`), solo biblioteca estándar en la 0.1; Textual en la 0.2. Linux con systemd de usuario, bubblewrap y Git. Codex CLI y/o Claude Code como agentes; code-review-graph opcional.

**Origen:** la fila O31-A01 y la fase C de `ORION-3.1-GUIA-DE-IMPLEMENTACION.md`, separadas el 21-dic-2026 a pedido de la usuaria: «quiero crearla como herramienta y subirla a GitHub antes de empezar con Orión 3.1». Código de partida: `scripts/codexnight/` de Orión (script de 1.589 líneas, `niveles.json`, `test_runner.py` con 13 pruebas y un Codex simulado).

**Puerta para Orión 3.1:** la 0.1 publicada y Orión usándola (CN-A08). La 0.2 puede hacerla codexnight sobre su propio repositorio (sección «0.2»).

## Decisiones

| Tema | Decisión |
|---|---|
| Nombre y repositorio local | `codexnight`, en `~/Proyectos/codexnight`. |
| Historia | Repositorio nuevo sin la historia de Orión: las ramas `noche/*` tienen datos personales. El primer commit dice de dónde sale. |
| Licencia | MIT, como Orión. Se puede cambiar antes de publicar. |
| Idioma | Español en código, comentarios y mensajes. `README.md` en inglés, con la estructura de [Best-README-Template](https://github.com/othneildrew/Best-README-Template). |
| Instalación | `uv tool install git+https://github.com/<cuenta>/codexnight`. En esta máquina, `uv tool install --editable ~/Proyectos/codexnight`. |
| Estado | `~/.local/state/codexnight/<sha256(bytes(raíz))[:12]>`, la misma fórmula de hoy. Como la raíz de Orión es la misma ruta que usaba el script, su estado (`0b2132a9b0f7`) se encuentra sin migrar nada. |
| Compatibilidad | Con el `codexnight.toml` de 3.0, `codexnight plan` y `codexnight status` dan en Orión la misma salida que el script viejo. |
| Publicación | Crear el repositorio en GitHub y empujar pide un sí explícito de la usuaria en ese momento, que incluye la visibilidad (pública o privada). |

## Global Constraints

- Nada de `rm -rf`, `git clean`, `git reset --hard` ni `git add -A`. Lo que sobre va a `gio trash`.
- Antes de cada `git push` del repositorio nuevo, `scripts/revisar_privacidad.sh` sale con 0.
- Los nombres propios a buscar van en `~/.config/codexnight/privado.txt`, sin versionar, para que el propio script no los publique.
- Commits con la misma dirección noreply de Orión: copiarla con `git -C ~/Proyectos/be-more-agent-personal config user.email` a la configuración local del repositorio nuevo.
- Las pruebas no gastan tokens: usan el Codex y el Claude simulados de `test_runner.py`.
- No se empuja ninguna rama de Orión. Los cambios en Orión van a `noche/orion-3-1`.
- `~/.local/bin/codexnight` solo se reemplaza después de comprobar que no hay ninguna ejecución activa. El enlace viejo se guarda como `codexnight.orion-respaldo-20261221`.
- Pasos pequeños y completos para Haiku. Sin subagentes. Si una optimización cuesta velocidad pero ahorra, se hace.

## Review Focus

1. **Proyecto sin `codexnight.toml`**, o la orden lanzada desde una subcarpeta. Se espera que busque el toml hacia arriba y, si no lo hay, un mensaje claro que mencione `codexnight init`, sin traza de Python. Prueba en CN-A02.
2. **Fases después de la I.** Hoy `blockers` busca los IDs cortos con `[a-i]\d{2}` y Orión 3.1 llega hasta la L. «pendiente de l02» tiene que bloquear. Prueba en CN-A02.
3. **Prefijos parecidos** (`O3` y `O31` en el mismo registro). Cada proyecto ve solo sus filas. Prueba en CN-A02.
4. **Plantilla del prompt con llaves** (ejemplos de JSON o código). La plantilla usa `string.Template` (`$fila`), así que las llaves pasan tal cual. Prueba en CN-A04.
5. **Cambio de herramienta con una ejecución en marcha.** CN-A08 comprueba antes `systemctl --user is-active codexnight-0b2132a9b0f7` y se detiene si está activa.

---

## 0.1 · Extraer y volver genérico

Tabla en el formato que codexnight lee, para que la 0.2 pueda correr sobre este mismo plan:

| Fila | Dependencias | Qué hacer | Pruebas y criterio |
|---|---|---|---|
| CN-A01 · Repositorio | — | Repositorio nuevo con el script copiado sin cambios como paquete. | Las mismas pruebas que pasan en Orión pasan aquí. |
| CN-A02 · Proyecto | A01 | `codexnight.toml`: registro, guía, prefijo, niveles, pruebas, enlaces. | Prefijo configurable, búsqueda de la raíz, fases hasta la Z. |
| CN-A03 · Estado y arranque | A02 | Estado por raíz del proyecto; systemd lanza `python -m codexnight`. | El directorio de estado de Orión no cambia. |
| CN-A04 · Prompt | A02 | Plantilla base en el paquete y párrafo propio de cada proyecto. | Sin `$` sin resolver; llaves intactas. |
| CN-A05 · init | A02 | `codexnight init` crea un toml válido y no sobrescribe. | El toml creado se carga sin errores. |
| CN-A06 · Publicable | A03, A04, A05 | README en inglés, licencia y revisión de privacidad. | `revisar_privacidad.sh` sale con 0 en el repositorio y con 1 ante datos de prueba. |
| CN-A07 · Publicar | A06 | Repositorio en GitHub y etiqueta `v0.1.0`, con el sí de la usuaria. | `uv tool install git+…` instala y `codexnight --help` responde. |
| CN-A08 · Orión la usa | A07 | `codexnight.toml` en Orión, se retira `scripts/codexnight/` y se pasa a 3.1. | Misma salida de `plan` antes y después; luego lista filas O31. |

### Tarea CN-A01: repositorio y paquete

**Archivos:**
- Crear en `~/Proyectos/codexnight/`: `pyproject.toml`, `src/codexnight/__init__.py`, `src/codexnight/__main__.py`, `src/codexnight/cli.py` (copia del script), `src/codexnight/niveles.json` (copia, temporal hasta CN-A02), `tests/test_runner.py` (copia), `.gitignore`, `LICENSE`, `docs/plan.md` (copia de este archivo), `docs/tareas.md`.

**Interfaces:**
- Produce: el módulo `codexnight.cli` con `main()`; la orden `codexnight` (entrada `codexnight = "codexnight.cli:main"`); `codexnight.__version__ = "0.1.0.dev0"`.

- [ ] **Paso 1: línea base en Orión.** `python3 scripts/codexnight/test_runner.py 2>&1 | tail -5`. Anotar cuántas pruebas pasan y cuáles fallan: es la referencia de este paso.
- [ ] **Paso 2: repositorio.** `mkdir ~/Proyectos/codexnight && cd ~/Proyectos/codexnight && git init -b main`. Configurar `user.name` y `user.email` locales con los valores de Orión (ver Global Constraints).
- [ ] **Paso 3: copiar.** `cli.py`, `niveles.json` y `test_runner.py` desde `scripts/codexnight/`. En `test_runner.py`, cada `Path(__file__).with_name("codexnight")` pasa a una constante `CLI = Path(__file__).resolve().parents[1] / "src/codexnight/cli.py"`. Sigue usando `runpy.run_path(str(CLI))`, porque las pruebas cambian globales del módulo y necesitan una copia nueva cada vez.
- [ ] **Paso 4: empaquetar.** En `pyproject.toml`: backend `hatchling`, `requires-python = ">=3.11"`, sin dependencias, extra `dev = ["pytest"]` y `[project.scripts] codexnight = "codexnight.cli:main"`. `__main__.py` llama a `main()`. `.gitignore`: `.venv/`, `__pycache__/`, `.pytest_cache/`, `dist/`. `LICENSE`: MIT 2026 con el `user.name` del paso 2.
- [ ] **Paso 5: registro propio.** Crear `docs/tareas.md` con una tabla `| ID | Versión | Unidad | Estado | Evidencia |`, filas CN-A01…CN-A08 y CN-B01…CN-B09, todas `pendiente`, y `docs/progreso.md` vacío con un título.
- [ ] **Paso 6: probar.** `uv venv && uv pip install -e '.[dev]' && .venv/bin/python -m pytest tests -q`. Se esperan los mismos resultados que en el paso 1.
- [ ] **Paso 7: commit.** `git add pyproject.toml src tests docs .gitignore LICENSE && git commit -m "codexnight 0.1.0.dev0: extraído de Orión 3.0 sin cambios de comportamiento"`.

### Tarea CN-A02: proyecto desde `codexnight.toml`

**Archivos:**
- Crear: `src/codexnight/proyecto.py`
- Modificar: `src/codexnight/cli.py`, `tests/test_runner.py`
- Prueba: `tests/test_proyecto.py`

**Interfaces:**
- Produce:
  - `buscar_raiz(desde: Path) -> Path`: sube por las carpetas hasta la que tiene `codexnight.toml`. Si no la encuentra, lanza `SinProyecto` con el mensaje «No hay codexnight.toml desde <carpeta> hacia arriba. Créalo con `codexnight init`.».
  - `cargar_proyecto(raiz: Path) -> Proyecto`: dataclass congelada con estos campos:
    - `raiz: Path`, `nombre: str`, `registro: Path`, `guia: Path`, `progreso: Path`, `prefijo: str`
    - `niveles: dict[str, int]`, `minutos: dict[int, int]`, `mide: set[str]`
    - `horas: dict[str, int]`, `margen: dict[str, int]`
    - `humano: re.Pattern`, `prompt: Path | None`
    - `suite: list[str]`, `aparte: list[list[str]]`, `entorno: dict[str, str]`
    - `venv: str | None`, `enlaces: list[str]`
  - `patron_fila(prefijo: str) -> re.Pattern`: el patrón `^\| {re.escape(prefijo)}-[A-Z]\d+ `.

Formato del toml (lo que acepta `cargar_proyecto`):

```toml
[plan]
nombre = "Orión 3.0"                      # aparece en el prompt
registro = "docs/orion/TAREAS.md"         # | ID | entrega | unidad | estado | evidencia |
guia = "ORION-3.0-GUIA-DE-IMPLEMENTACION.md"   # | ID · unidad | dependencias | qué | criterio |
progreso = "docs/orion/PROGRESO.md"       # la evidencia enlaza aquí
prefijo = "O3"
prompt = "docs/orion/codexnight-prompt.md"     # opcional: párrafo propio del proyecto
humano = 'presencia:|f[ií]sic|ac[uú]stic|escucha subjetiva|voz nueva|voluntari'

[niveles]                                  # opcional; lo que falte es «media»
minutos = { facil = 25, media = 50, dificil = 100 }
facil = ["O3-B04"]
dificil = ["O3-A05"]
mide = ["O3-A05"]

[medicion]                                 # horas de reloj de las filas largas y su margen
horas = { "O3-A05" = 1, "O3-I04" = 8 }
margen = { "O3-I04" = 2 }                  # las demás filas, 1

[pruebas]
suite = ["./venv/bin/python", "-m", "pytest", "tests", "-q", "--tb=short", "--ignore=tests/test_recursos.py"]
aparte = [["./venv/bin/python", "-m", "pytest", "tests/test_recursos.py", "-q", "--tb=short"]]   # con /proc/1
entorno = { ALSA_CONFIG_PATH = "/dev/null", OPENBLAS_NUM_THREADS = "1", OMP_NUM_THREADS = "1" }

[copias]
venv = "venv"
enlaces = ["models", "llama.cpp", "piper", "tests/datos/voz_muestra.wav",
           "benchmarks/corpus/*.wav", "benchmarks/corpus/corpus.csv", "benchmarks/corpus/espontaneo"]
```

Obligatorios: `registro`, `guia`, `prefijo` y `suite`. Si falta alguno, `SinProyecto` dice cuál. Valores por defecto:
- `nombre` = nombre de la carpeta; `progreso` = ninguno (no se exige enlace de evidencia).
- `humano` = `presencia:`; `minutos` = 25 / 50 / 100.
- `venv` = ninguno; `enlaces` = vacío.

- [ ] **Paso 1: pruebas que fallan.** En `tests/test_proyecto.py`:
  - `test_prefijo_configurable`: proyecto temporal con `prefijo = "O31"`, registro con `| O31-A01 | 3.1.1 | X | pendiente | — |` y `| O31-A02 | 3.1.1 | Y | pendiente | — |`, y guía con `| O31-A02 · Y | A01 | … | … |`. Afirmar que `dependencies(raiz)["O31-A02"] == ["O31-A01"]` y que `candidates` empieza por `O31-A01`.
  - `test_prefijos_parecidos`: un registro con filas `O3-` y `O31-`. Con `prefijo = "O3"` solo salen las `O3-`.
  - `test_fases_altas`: la fila `O31-A02`, con estado «pendiente de l02», queda bloqueada por `O31-L02` abierta.
  - `test_sin_toml`: `buscar_raiz(tmp)` lanza `SinProyecto` y el mensaje contiene `codexnight init`.
  - `test_raiz_desde_subcarpeta`: `buscar_raiz(tmp / "a/b")` devuelve `tmp`.
  - `test_falta_obligatorio`: un toml sin `suite` da `SinProyecto` con «suite».
- [ ] **Paso 2:** `.venv/bin/python -m pytest tests/test_proyecto.py -q` → falla (`proyecto` no existe).
- [ ] **Paso 3: implementar `proyecto.py`** con `tomllib`. `humano` se compila con `re.compile`. Los globs de `enlaces` se resuelven al preparar la copia, no al cargar.
- [ ] **Paso 4: quitar lo fijo de `cli.py`.**
  - Global nuevo `P: Proyecto | None = None`, que `main()` llena con `cargar_proyecto(buscar_raiz(Path.cwd()))`.
  - `P` reemplaza a `PLAN`, `GUIDE`, `PROGRESS`, `SOURCE`, `TEST`, `ENV`, `MEASURE_HOURS` y `HUMAN`, y a la lectura de `niveles.json`.
  - Cada `O3` fijo usa `P.prefijo`; la lista sale de `grep -n 'O3' src/codexnight/cli.py`. En `blockers`, el ID corto pasa de `[a-i]\d{2}` a `[a-z]\d{2}`.
  - `prepare_resources` enlaza `P.enlaces`, con los globs expandidos sobre la raíz de origen.
  - `test_command` arma la suite y cada orden `aparte` con los mismos montajes de bwrap de hoy, con `--setenv` por cada clave de `P.entorno`.
  - Borrar `src/codexnight/niveles.json`.
- [ ] **Paso 5: adaptar `test_runner.py`.** El proyecto temporal de cada prueba recibe un `codexnight.toml` con los valores de 3.0, con un ayudante `escribir_toml(raiz, **cambios)`. Las pruebas asignan `m["P"] = cargar_proyecto(raiz)` donde antes tocaban `PLAN` o `SOURCE`.
- [ ] **Paso 6:** `.venv/bin/python -m pytest tests -q`. Deben pasar las seis pruebas nuevas y, de las viejas, las mismas que en CN-A01.
- [ ] **Paso 7:** commit «proyecto: codexnight lee el plan desde codexnight.toml».

### Tarea CN-A03: estado y arranque por proyecto

**Archivos:** modificar `src/codexnight/cli.py`; prueba en `tests/test_proyecto.py`.

**Interfaces:**
- Produce: `dir_estado(raiz: Path) -> Path` = `Path.home() / ".local/state/codexnight" / sha256(bytes(raiz.resolve())).hexdigest()[:12]`. La unidad de systemd es `"codexnight-" + dir_estado(raiz).name`.

- [ ] **Paso 1: prueba.** `test_estado_igual_al_de_3_0`: `dir_estado(Path("/x/y")).name == hashlib.sha256(b"/x/y").hexdigest()[:12]`.
- [ ] **Paso 2:** `STATE`, `HISTORY` y `UNIT` se calculan desde `P.raiz` en `main()`. El enlace `venv` de las copias usa `P.venv` y se omite si es `None`.
- [ ] **Paso 3:** el arranque con `systemd-run` usa `--working-directory=P.raiz` y lanza `sys.executable, "-m", "codexnight", "--worker", …` en lugar de la ruta del script.
- [ ] **Paso 4:** pruebas en verde. Comprobación a mano: desde la raíz de Orión, `python -c` con `dir_estado` imprime `0b2132a9b0f7`.
- [ ] **Paso 5:** commit «estado: un directorio por raíz de proyecto, igual que en 3.0».

### Tarea CN-A04: prompt desde plantilla

**Archivos:**
- Crear: `src/codexnight/plantilla.md`
- Modificar: `src/codexnight/cli.py` (`prompt` pasa a llamar a `armar_prompt`)
- Prueba: `tests/test_proyecto.py`

**Interfaces:**
- Produce: `armar_prompt(p: Proyecto, fila: str, error: str, solo_validar: bool = False, carriles: int = 1) -> str`.
- Variables de la plantilla:
  - del proyecto: `$fila`, `$nombre`, `$registro`, `$guia`, `$progreso`
  - del turno: `$candado`, `$horas`, `$limite`, `$error`
  - `$propio`: el texto del archivo `p.prompt`, o vacío.

- [ ] **Paso 1: pruebas.**
  - `test_prompt_sin_variables_sueltas`: con un proyecto de ejemplo, el resultado contiene `O3-A01` y ningún `$` seguido de letra.
  - `test_prompt_con_llaves`: un `p.prompt` con `{"a": 1}` aparece tal cual.
  - `test_prompt_validar`: con `solo_validar=True` aparece «Solo diagnostica».
- [ ] **Paso 2:** mover a `plantilla.md` el texto genérico de la función `prompt` actual. Incluye:
  - candado del equipo, solo validar y medición larga;
  - relevo por cuota, uso del grafo, no hacer commits, cambio mínimo y pruebas aisladas;
  - cómo actualizar la fila y la evidencia.

  Se queda fuera, porque es de Orión: modelos de más de 300 MB, `models/`, `llama.cpp/`, `piper/`, el corpus, wtype/ydotool/PipeWire y voz nueva. Las partes condicionales se arman en Python antes de sustituir. Se usa `string.Template.safe_substitute`.
- [ ] **Paso 3:** pruebas en verde y commit «prompt: plantilla genérica y párrafo propio del proyecto».

### Tarea CN-A05: `codexnight init`

**Archivos:** modificar `src/codexnight/cli.py`; prueba en `tests/test_proyecto.py`.

**Interfaces:** subcomando `init`. Escribe `codexnight.toml` en la carpeta actual con `nombre` = nombre de la carpeta, `registro = "docs/tareas.md"`, `guia = "docs/plan.md"`, `prefijo = "T"` y `suite = ["python3", "-m", "pytest", "-q"]`, cada clave con un comentario de una línea. Imprime los dos archivos que faltan crear y su formato de tabla.

- [ ] **Paso 1: pruebas.** `test_init_crea_valido`: tras `init` en una carpeta temporal, `cargar_proyecto` no falla. `test_init_no_sobrescribe`: un segundo `init` sale con código 1 y deja el archivo igual.
- [ ] **Paso 2:** implementar. Pruebas en verde y commit «init: crea un codexnight.toml de partida».

### Tarea CN-A06: listo para publicar

**Archivos:** crear `README.md`, `scripts/revisar_privacidad.sh` y `tests/test_privacidad.py`.

- [ ] **Paso 1: prueba.** `test_privacidad_detecta`: el script sobre una carpeta temporal con un archivo versionado que contiene `/home/alguien/x` sale con 1. `test_privacidad_limpio`: sobre el repositorio sale con 0. <!-- privacidad:ok -->
- [ ] **Paso 2: script.** Revisa `git ls-files` en busca de:
  - rutas de usuario (`/home/[a-z]`), correos que no terminen en `users.noreply.github.com`; <!-- privacidad:ok -->
  - IPs privadas (`192.168.`, `10.x`, `172.16–31.`) y `ts.net`; <!-- privacidad:ok -->
  - asignaciones con aspecto de clave (`(token|secret|password|api_key)\s*[:=]\s*\S{8,}`);
  - cada línea de `~/.config/codexnight/privado.txt`, si existe.

  Imprime archivo y línea de cada hallazgo. Ignora las líneas que llevan la marca `privacidad:ok`: la usan los ejemplos de este plan y de `tests/test_privacidad.py`, que contienen a propósito los patrones que se buscan.
- [ ] **Paso 3: `README.md`**, en inglés y con la estructura de Best-README-Template (logo o título centrado, tabla de contenidos, About, Built With, Getting Started con Prerequisites e Installation, Usage, Roadmap, Contributing, License, Contact, Acknowledgments). Debe cubrir: qué hace, requisitos (Linux, systemd de usuario, bubblewrap, Git, Codex CLI o Claude Code), instalación, formato del registro y de la guía (con las dos tablas de ejemplo), referencia de `codexnight.toml` (el bloque de CN-A02), órdenes (`codexnight`, `status`, `plan`, `yo`, `log`, `stop`, `resume`, `apply`, `init`), niveles y relevo entre Codex y Claude, seguridad y limitaciones.
  - Seguridad: los agentes trabajan en copias con red y escritura solo en la copia; las pruebas corren en bwrap sin red; el árbol original solo cambia con `apply`.
  - Limitaciones: solo Linux; las pruebas corren en local.

  Se reutiliza el contenido del README viejo, traducido y sin lo propio de Orión.
- [ ] **Paso 4:** `scripts/revisar_privacidad.sh` → 0. Pruebas en verde. Commit «docs: README, licencia y revisión de privacidad». Etiqueta local `v0.1.0`; `__version__` pasa a `"0.1.0"`.

### Tarea CN-A07: publicar en GitHub

- [ ] **Paso 1:** `scripts/revisar_privacidad.sh` → 0 y `git log --format='%ae' | sort -u` muestra solo la dirección noreply.
- [ ] **Paso 2: pedir el sí.** Preguntar a la usuaria, en una frase aparte: «¿Creo el repositorio codexnight en tu cuenta de GitHub, público o privado, y empujo main con la etiqueta v0.1.0?». Sin un sí explícito, la tarea queda `pendiente de presencia: autorizar la publicación`.
- [ ] **Paso 3:** `gh repo create codexnight --<visibilidad> --source . --push --description "Supervisor nocturno de agentes de código (Codex CLI y Claude Code) sobre un plan en tablas Markdown"` y luego `git push origin v0.1.0`.
- [ ] **Paso 4:** en una carpeta temporal, `uv tool run --from git+https://github.com/<cuenta>/codexnight codexnight --help` → muestra la ayuda.

### Tarea CN-A08: Orión usa la herramienta (en el repositorio de Orión, rama `noche/orion-3-1`)

**Archivos de Orión:**
- Crear: `codexnight.toml`, `docs/orion/codexnight-prompt.md`
- Retirar: `scripts/codexnight/` y `docs/codexnight/` con `git rm -r` (el código vive en su repositorio; la historia lo conserva)
- Modificar: lo que encuentre `grep -rnE 'scripts/codexnight|docs/codexnight' --include='*.md' --include='*.sh' --include='*.py' .`. Incluye los enlaces de `CLAUDE.md` y `docs/orion/TAREAS.md`, que pasan a apuntar al `docs/plan.md` del repositorio de codexnight.

- [ ] **Paso 1: foto de antes.** Con el script viejo, `mkdir -p ~/.cache/codexnight-foto`, `codexnight plan > ~/.cache/codexnight-foto/plan-antes.txt` y `codexnight status > ~/.cache/codexnight-foto/status-antes.txt`.
- [ ] **Paso 2: sin ejecución activa.** `systemctl --user is-active codexnight-0b2132a9b0f7` no debe decir `active`. Si lo dice, parar y avisar.
- [ ] **Paso 3: toml de 3.0.** El bloque de CN-A02, con los niveles copiados de `scripts/codexnight/niveles.json` a la sección `[niveles]`.
- [ ] **Paso 4: prompt propio.** `docs/orion/codexnight-prompt.md` lleva el texto de Orión que CN-A04 dejó fuera de la plantilla: descargas de más de 300 MB, recursos locales, pruebas automáticas que sustituyen a las manuales y datos de voz.
- [ ] **Paso 5: instalar.** `mv ~/.local/bin/codexnight ~/.local/bin/codexnight.orion-respaldo-20261221 && uv tool install --editable ~/Proyectos/codexnight`.
- [ ] **Paso 6: foto de después.** Repetir el paso 1 con `-despues` y comparar con `diff`. `plan` debe salir igual. En `status` solo pueden cambiar las horas relativas.
- [ ] **Paso 7: retirar y commit.** Hacer `git rm -r` de las dos carpetas, mandar a `gio trash` los `__pycache__` y `.pytest_cache` que queden y corregir las referencias encontradas. Commit «chore(codexnight): Orión usa codexnight 0.1 como herramienta aparte».
- [ ] **Paso 8: pasar a 3.1.** En el toml de Orión:
  - `[plan]`: `nombre = "Orión 3.1"`, `guia = "ORION-3.1-GUIA-DE-IMPLEMENTACION.md"`, `prefijo = "O31"`.
  - `[medicion]`: `horas = { "O31-L03" = 8, "O31-F03" = 6, "O31-F01" = 3, "O31-E02" = 2 }`.
  - `[niveles]`, todas con prefijo `O31-`:
    - fácil: A05, A13, A16, A20, D01, I03, K01, K03, K04.
    - difícil: A04, A18, A19, B03, B05, B06, B09, B10, D04, E02, E03, E05, F01, F03, F05, F06, F07, F08, G02, G03, G04, G06, G07, G08, G09, G10, H04, H05, H06, H07, L01, L02, L03.
    - mide: B10, D04, E01, E02, E03, E05, F01, F03, F04, F05, F08, G02, G03, H03, H05, K02, L01, L02, L03.
- [ ] **Paso 9:** `codexnight plan` lista primero `O31-A02`. Commit «orden: codexnight pasa a las filas de Orión 3.1».

---

## 0.2 · codexnight 2

**Objetivo.** Programar flujos de trabajo, tanto los de la IA como los de la usuaria, con un tablero de terminal limpio, y completar las filas bien con el mínimo gasto. Si una optimización ahorra mucho sin perder velocidad, se hace. Si ahorra a costa de velocidad, también. Lo único que se rechaza es gastar más para ir más rápido.

**Meta medible.** −30 % de tokens por fila con la misma tasa de éxito, frente a la mediana de `historial.jsonl` de Orión 3.0.

**Quién la hace.** Con la 0.1 instalada, el repositorio de codexnight tiene su propio `codexnight.toml`:
- `prefijo = "CN"`, `registro = "docs/tareas.md"`, `guia = "docs/plan.md"`, `progreso = "docs/progreso.md"`;
- `suite = [".venv/bin/python", "-m", "pytest", "tests", "-q"]`, `venv = ".venv"`.

Así codexnight puede trabajar sobre sí mismo de noche: la copia que edita no es la que corre. Las pruebas que llaman a `systemd-run` no corren dentro de bwrap. Van en `aparte` o se saltan si no hay systemd (`CODEXNIGHT_SIN_SYSTEMD=1`).

**Flujos.** Archivos `flujos/*.toml` en la raíz del proyecto (carpeta configurable con `[flujos] carpeta`), escritos por la usuaria o por un agente:

```toml
nombre = "noche"
cuando = "23:30"              # o: despues_de = "otro-flujo"
presupuesto = { tokens = 400000, horas = 7 }
prioridad = "ahorro"          # ahorro | equilibrio | rapidez

[[paso]]
tipo = "filas"                # filas elegibles del registro
maximo = 8

[[paso]]
tipo = "yo"                   # paso humano guiado en el tablero
titulo = "Revisar el informe de la noche"
instrucciones = "docs/guion-revision.md"
comando = ["less", "informe.md"]
```

Tipos de paso:
- `filas`;
- `agente`: prompt de plantilla, nivel y criterio;
- `comando`: sin shell;
- `medir`: con candado exclusivo;
- `revisar`: revisión barata del diff;
- `yo`;
- `esperar`: una hora o un evento.

**Tablero.** `codexnight` sin argumentos abre un tablero Textual con cuatro paneles:
- cola;
- carriles: fila, modelo, fase, tiempo y tokens;
- gasto por proveedor;
- «lo tuyo».

Teclas: `p` pausa, `d` detener, `a` aplicar, `y` lo tuyo, `f` flujos. `codexnight status --texto` conserva la salida plana para notificaciones y scripts.

**Ahorro, de más a menos impacto:**

1. **Comprobación previa sin modelo:** dependencias, disco, fila bien formada con criterio verificable y archivos existentes. Si la fila es vaga, se rechaza antes de gastar.
2. **Paquete de contexto mínimo:** la fila, su sección, las Interfaces y los archivos que sugiere el grafo (`get_minimal_context_tool`, si está), no la guía entera. Un prefijo estable aprovecha la caché de prompts de cada proveedor.
3. **Enrutado por historial:** el modelo más barato con tasa de éxito ≥ 80 % en filas de ese tipo. Solo se escala al fallar.
4. **Revisión barata antes de la validación cara:** un modelo local con API compatible con OpenAI (`[revisor] url`, opcional; en Orión, su llama-server) comprueba el diff contra el criterio.
5. **Pruebas selectivas:** `[pruebas] selectivas` con `$pruebas` (las tocadas por el diff, más `tests_for` del grafo si está). La suite completa corre al integrar el lote y antes de `apply`.
6. **Reintentos con diagnóstico:** el reintento recibe la salida del fallo y el diff, no todo el contexto otra vez.
7. **Resúmenes de registros y clasificación de fallos** con el revisor local, que no cuesta cuota.
8. **Contabilidad por paso** en `gasto.db` (SQLite en el directorio de estado), con un informe semanal de costo por éxito por nivel y modelo que propone cambios a `[niveles]`.

| Fila | Dependencias | Qué hacer | Pruebas y criterio |
|---|---|---|---|
| CN-B01 · Módulos | A08 | Partir `cli.py` en `proyecto`, `cola`, `proveedores`, `aislamiento`, `integracion`, `informe` y `cli`, con las mismas órdenes. | Las pruebas pasan sin cambios de comportamiento. Ningún módulo pasa de 500 líneas. |
| CN-B02 · Flujos | B01 | Esquema de `flujos/*.toml`, disparadores y órdenes `flujo nuevo|lista|correr|programar`. | Un flujo de ejemplo con los siete tipos de paso corre en el proyecto temporal de las pruebas. |
| CN-B03 · Tablero | B01 | Tablero Textual y `status --texto`. | Prueba con Textual sin pantalla: los cuatro paneles muestran el estado simulado. |
| CN-B04 · Previo y contexto mínimo | B01 | Comprobación previa y paquete de contexto. | Una fila sin criterio verificable se rechaza sin llamar al modelo. El prompt baja ≥ 40 % en 5 filas de muestra. |
| CN-B05 · Enrutado y revisión barata | B04 | Modelo por historial, revisor local y reintentos con diagnóstico. | Con historial simulado elige el modelo barato y escala al fallar. Sin revisor configurado, se salta el paso. |
| CN-B06 · Pruebas selectivas | B01 | `$pruebas` y suite completa al integrar. | Un cambio en un módulo corre solo sus pruebas en la sesión y la suite entera antes de `apply`. |
| CN-B07 · Contabilidad | B01 | `gasto.db`, informe y propuesta de niveles. | El informe cuadra con `historial.jsonl` en una ejecución simulada. |
| CN-B08 · Lo tuyo guiado | B02, B03 | `codexnight yo` interactivo: instrucciones, comando, resultado y marca de hecho. | Un paso `yo` marcado como hecho desbloquea la fila que esperaba. |
| CN-B09 · Medir el ahorro | B05, B06, B07 | Comparar tokens por fila y éxito en las 10 filas siguientes de Orión contra la mediana de 3.0. | −30 % de tokens con la misma tasa de éxito. Si no, se revisa qué optimización no rindió. |

Al cerrar la 0.2: etiqueta `v0.2.0`, revisión de privacidad y push, con el mismo sí de CN-A07.
