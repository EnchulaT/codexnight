<a id="readme-top"></a>

<!-- PROJECT SHIELDS -->
[![License: MIT][license-shield]][license-url]
[![Python 3.11+][python-shield]][python-url]
[![Linux][linux-shield]][linux-url]

<!-- PROJECT HEADER -->
<br />
<div align="center">
  <h1 align="center">🌙 codexnight</h1>

  <p align="center">
    An overnight supervisor for coding agents (Codex CLI and Claude Code) that works through a plan written as Markdown tables.
    <br />
    <a href="#usage"><strong>See how it works »</strong></a>
    <br />
    <br />
    <a href="https://github.com/EnchulaT/codexnight/issues/new?labels=bug">Report Bug</a>
    &middot;
    <a href="https://github.com/EnchulaT/codexnight/issues/new?labels=enhancement">Request Feature</a>
  </p>
</div>

<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About The Project</a>
      <ul>
        <li><a href="#built-with">Built With</a></li>
      </ul>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
      </ul>
    </li>
    <li>
      <a href="#usage">Usage</a>
      <ul>
        <li><a href="#the-plan-format">The plan format</a></li>
        <li><a href="#codexnighttoml-reference">codexnight.toml reference</a></li>
        <li><a href="#commands">Commands</a></li>
        <li><a href="#workflows">Workflows</a></li>
        <li><a href="#levels-and-provider-relay">Levels and provider relay</a></li>
        <li><a href="#safety">Safety</a></li>
        <li><a href="#limitations">Limitations</a></li>
      </ul>
    </li>
    <li><a href="#roadmap">Roadmap</a></li>
    <li><a href="#contributing">Contributing</a></li>
    <li><a href="#license">License</a></li>
    <li><a href="#contact">Contact</a></li>
    <li><a href="#acknowledgments">Acknowledgments</a></li>
  </ol>
</details>

<!-- ABOUT THE PROJECT -->
## About The Project

You write the plan, and codexnight works through it while you sleep.

A project describes its work in two Markdown tables. The **registry** holds the state and evidence of each row. The **guide** holds each row's dependencies and acceptance criteria. codexnight runs as a systemd user service and loops through these steps:

1. It picks the rows that are ready (dependencies done, nothing waiting on a human), easiest first.
2. It runs up to two agents at once, Codex CLI and Claude Code. Each agent works in its own throwaway copy of the project.
3. It checks that the agent updated only its own row and added evidence, then runs the test suite in a sandbox with no network.
4. It commits each validated row into a private integration copy and keeps a single patch ready for you.
5. In the morning, you review that patch and apply it with `codexnight apply`. Your working tree is never touched before that.

Along the way it:

* Moves a row up one model tier each time an attempt fails.
* Hands a row to the other provider when one runs out of quota.
* Picks up where it left off after an interruption.
* Sets aside rows that keep failing.
* Moves anything only a human can do (listening, physical hardware, a new voice) to a separate list: `codexnight yo`.

> The command-line output and the generated prompts are in Spanish. The configuration keys are Spanish words too. This README explains each one.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

### Built With

* [![Python][python-shield]][python-url] (standard library, plus [Textual](https://textual.textualize.io/) for the dashboard)
* [systemd](https://systemd.io/) user services
* [bubblewrap](https://github.com/containers/bubblewrap) sandboxes
* [Git](https://git-scm.com/) worktrees and a custom row-by-row merge driver
* [Codex CLI](https://github.com/openai/codex) and [Claude Code](https://docs.claude.com/en/docs/claude-code)
* Optional: [code-review-graph](https://pypi.org/project/code-review-graph/), so agents read less source

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- GETTING STARTED -->
## Getting Started

### Prerequisites

* Linux with a systemd user session (`systemctl --user` works)
* `bwrap` (bubblewrap), `git` and `systemd-run`
* Python 3.11 or newer, and [uv](https://docs.astral.sh/uv/)
* At least one agent, signed in:
  * Codex CLI (`codex`), and/or
  * Claude Code (`claude`) with a claude.ai subscription session. codexnight strips API keys from the agent environment.

### Installation

1. Install the tool:
   ```sh
   uv tool install git+https://github.com/EnchulaT/codexnight
   ```
2. In the root of your project, create a starting configuration:
   ```sh
   codexnight init
   ```
3. Create the two files that `init` lists, `docs/tareas.md` and `docs/plan.md` (see [The plan format](#the-plan-format)), and adjust `codexnight.toml`.
4. Check the queue:
   ```sh
   codexnight plan
   ```

Every command looks for `codexnight.toml` in the current folder and then in each parent folder, so you can run it from any subfolder of the project.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- USAGE -->
## Usage

```sh
codexnight                  # run in 9 h cycles until only your own tasks are left (2 lanes)
codexnight --until 07:00    # one run until 07:00
codexnight status           # progress, current rows, quotas, estimate, latest events
codexnight apply            # apply the validated patch to your project (no commit)
```

### The plan format

**Registry** (`registro`). This is one row per task, and the agent updates its state and evidence:

```markdown
| ID | Versión | Unidad | Estado | Evidencia |
|---|---|---|---|---|
| T-A01 | 0.1 | Parser | pendiente | — |
| T-A02 | 0.1 | CLI | verificada | [x](progreso.md#t-a02) |
```

**Guide** (`guia`). This gives each row's dependencies (short IDs) and what counts as done:

```markdown
| Fila | Dependencias | Qué hacer | Pruebas y criterio |
|---|---|---|---|
| T-A01 · Parser | — | Parse the input file. | Round-trip test passes. |
| T-A02 · CLI | A01 | Add the command. | `--help` works. |
```

Each row is read for one of these states:

* **Done:** the state starts with `verificada`, `integrada`, `medida` or `aceptada`.
* **Open:** the state starts with `pendiente`, `en curso` or `bloqueada`, or it mentions something still `pendiente`.
* **Waiting on another row:** an open state that names another row, as in `pendiente de b03`. The row waits for B03 to finish.
* **Yours:** a state that matches the `humano` pattern, such as `pendiente de presencia: …`. It goes to `codexnight yo` and leaves the agents' queue.

**Before spending tokens.** Each row is checked without calling a model. A row that is missing from the guide, or whose criterion is empty, too short or only subjective ("make it nicer"), is rejected. It goes to `codexnight yo` and the dashboard with the reason, and it returns to the queue as soon as you edit the row. Any command, number, comparison, reference to another row or observable result ("fails before and passes after") counts as verifiable.

**Minimal context.** Agents no longer read the whole registry and guide. The prompt ends with a context package: the row's registry line, its section of the guide (cut down to the intro and the relevant rows if it is very long), the sections named in `[contexto] secciones`, the state of its dependencies, and any files the row cites that do not exist yet. Everything that is the same for every row comes first, so providers can cache that part of the prompt. On a real 82-row plan, the text an agent reads to start a row dropped by 75–82 %.

### codexnight.toml reference

```toml
[plan]
nombre = "My project 1.0"                # project name, shown in the agent prompt
registro = "docs/tareas.md"              # registry table (required)
guia = "docs/plan.md"                    # guide table (required)
progreso = "docs/progreso.md"            # optional: evidence file the rows link to
prefijo = "T"                            # row prefix: T-A01, T-B02… (required)
prompt = "docs/codexnight-prompt.md"     # optional: project-specific paragraph for the agents
humano = 'presencia:|escucha subjetiva'  # regex: states that need a human (default "presencia:")

[niveles]                                # optional; unlisted rows are "media" (medium)
minutos = { facil = 25, media = 50, dificil = 100 }   # initial estimate per level
facil = ["T-A01"]                        # easy rows
dificil = ["T-B03"]                      # hard rows
mide = ["T-B03"]                         # rows that take measurements: exclusive equipment lock

[medicion]                               # optional: wall-clock hours for long measurements
horas = { "T-B03" = 2 }
margen = { "T-B03" = 1 }                 # extra hours for setup and analysis (default 1)

[pruebas]
suite = [".venv/bin/python", "-m", "pytest", "-q"]   # required; runs in bwrap without network
aparte = [[".venv/bin/python", "-m", "pytest", "tests/test_system.py", "-q"]]  # also see /proc/1
entorno = { ALSA_CONFIG_PATH = "/dev/null" }          # environment for the tests only
selectivas = [".venv/bin/python", "-m", "pytest", "-q", "$pruebas"]  # optional: only the affected tests per row

[agentes]
entorno = { OMP_NUM_THREADS = "1" }      # environment for agents and tests

[copias]
venv = ".venv"                           # symlinked into each copy, never copied
enlaces = ["models", "data/*.wav"]       # large local resources, symlinked (globs allowed)

[contexto]                               # optional
secciones = ["Interfaces", "Contratos", "Método"]  # guide headings always sent with every row
criterio = '`|\d|pytest'                 # regex: replaces the built-in check of what is verifiable

[revisor]                                # optional: local reviewer (OpenAI-compatible API)
url = "http://127.0.0.1:8080/v1"         # must be on this machine or the LAN, unless remoto = true
modelo = "local"                         # model name sent in the request
# clave_entorno = "REVISOR_KEY"          # environment variable holding a bearer token, if needed
# remoto = true                          # allow a non-local host: it receives your diffs

[flujos]                                 # optional
carpeta = "flujos"                       # where workflows live
```

### Commands

| Command | What it does |
|---|---|
| `codexnight` | In a terminal, opens the dashboard. Piped or in a script, prints `status`. With run options (`--hours`, `--until`, `--una-vez`…), starts a run. |
| `codexnight gasto` | Spend over the last 7 days (`--dias N`): rows, successes and tokens per row type and model level, cost per success, and suggested changes to `[niveles]`. |
| `codexnight observatorio` | Also what plain `codexnight` opens in a terminal. Curses dashboard with no extra dependencies: live lanes with the tool actions each agent is taking (no prompts or reasoning), plan with details, supervisor timeline, spend and workflows. Keys `1`–`6` views, `/` plan filter, `p`/`d`/`a` as in `tablero`. `python -m codexnight.observatorio` shows a demo. |
| `codexnight tablero` | The terminal dashboard: queue, lanes, spend per provider and your tasks. Keys: `p` pause, `d` stop, `a` apply the patch (press twice to confirm), `y` your tasks, `f` workflows, `q` quit. |
| `codexnight start` | New run. Carries over validated and pending work from the last run. Without `--hours` or `--until`, it keeps going in 9 h cycles until only human tasks are left. |
| `codexnight status` | Progress bar, what each lane is doing, quotas, the remaining estimate and recent events. `--texto` is accepted for scripts; the output is plain either way. |
| `codexnight plan` | The agent queue, easiest first, with the model and estimate for each row. |
| `codexnight yo` | What only you can do. In a terminal it is guided: pick an item, read its instructions, run its command (the output is saved), give the result, and mark it done. The registry row moves on (`verificada, pendiente de presencia: …` becomes `verificada`, `bloqueada (presencia: …)` becomes `pendiente`), the evidence file gets an entry, and rows waiting on it are unblocked. Waiting workflow steps are listed too. `codexnight yo hecho <row> --nota "…"` marks one directly; piped, it prints the list. |
| `codexnight log` | The full technical report of the last run. |
| `codexnight stop` | Stop the service, even in the middle of a row. |
| `codexnight resume` | Continue the last copy with new limits. |
| `codexnight apply` | Apply the accumulated validated patch to your project, without staging or committing. |
| `codexnight init` | Write a starting `codexnight.toml`. Never overwrites an existing one. |
| `codexnight flujo …` | Workflows: `lista`, `nuevo <name>`, `correr <name>`, `programar <name>`, `hecho <name>` (see [Workflows](#workflows)). |

Options for `start` and `resume`:

* `--hours N`, `--until HH:MM`: how long to run.
* `--tasks N`: at most N rows per cycle (default 30).
* `--tokens N`: token budget for the run. It is checked between turns.
* `--carriles 1|2`: how many lanes (agents) run in parallel.
* `--solo-claude`: use Claude only, never Codex.
* `--claude-extra 0..3`: extra Claude lanes (`claude-2`, `claude-3`…, shown as Agente 3, 4…) that only take easy or medium rows that do not measure; hard and measuring rows stay on the main lanes. No subagents.
* `--una-vez`: run a single cycle.
* `--limpio`: do not carry over work from the last run.

Commands accept prefixes, so `codexnight st` runs `status`.

### Workflows

A workflow is a file in `flujos/` (change the folder with `[flujos] carpeta` in `codexnight.toml`) that chains steps for the agents and for you. Steps run in order. If one fails, the workflow stops, and the next run picks up from that step.

```toml
nombre = "noche"
cuando = "23:30"                               # every day at 23:30, or: despues_de = "other-workflow"
presupuesto = { tokens = 400000, horas = 7 }   # budget for the whole workflow; tokens = 0 means no cap
prioridad = "ahorro"                           # ahorro (1 lane) | equilibrio | rapidez (2 lanes)

[[paso]]
tipo = "filas"     # work through eligible registry rows with the supervisor
maximo = 8

[[paso]]
tipo = "yo"        # a step for you: the workflow waits until you run `codexnight flujo hecho noche`
titulo = "Review last night's report"
comando = ["codexnight", "status"]
```

| Step (`tipo`) | What it does | Keys |
|---|---|---|
| `filas` | Runs the supervisor on the eligible rows, as `codexnight start` does. | `maximo`, `solo_claude` |
| `agente` | One agent session in a fresh copy. It leaves a patch for you to apply and never touches your tree. | `prompt` or `plantilla` (a file), `nivel`, `criterio`, `intentos` |
| `comando` | Runs a command in the project root, without a shell. | `comando`, `minutos` |
| `medir` | Like `comando`, but with exclusive use of the machine, so no other heavy work runs meanwhile. | `comando`, `minutos` |
| `revisar` | A cheap review of the last validated patch (or of `parche`) by an easy-level agent. | `parche`, `nivel` |
| `yo` | Shows you what to do and waits for `codexnight flujo hecho <name>`. | `titulo`, `instrucciones`, `comando` |
| `esperar` | Waits until a time, for some seconds, for a file to appear, or for another workflow to finish. | `hasta`, `segundos`, `archivo`, `flujo`, `maximo_minutos` |

* **Create and run:** `codexnight flujo nuevo noche` writes a commented template. `codexnight flujo correr noche` runs it in the background, and `--aqui` runs it in the current terminal.
* **Schedule:** `codexnight flujo programar noche` installs a systemd user timer for the `cuando` time, and `--quitar` removes it. A workflow with `despues_de` runs automatically when the workflow it names finishes.
* **Check:** `codexnight flujo lista` shows each workflow's trigger and its last result. The logs, patches and reviews of each step are in `~/.local/state/codexnight/<project>/flujos/<name>/`.

### Levels and provider relay

| Level | Codex | Claude | Initial estimate |
|---|---|---|---|
| easy (`facil`) | gpt-6.2-sol medium | Haiku 5.5 medium | 25 min |
| medium (`media`) | gpt-6.2-sol high | Sonnet 5.5 medium | 50 min |
| hard (`dificil`) | gpt-6.3-astra medium | Opus 5.5 high | 100 min |

* **Routing by history.** A row starts at its configured level, or lower if history proves it safe: the cheapest level that succeeded in at least 80 % of 5 or more attempts on rows of the same configured level. A row never starts above its configured level.
* **Escalation.** Each failed attempt moves the row up one level. After three attempts the row is set aside: its work is saved in `fallidas/<ID>.patch` and the run continues. Three set-aside rows in a row stop the run, because that usually means the environment is broken.
* **Retries with a diagnosis.** A retry does not resend the whole context. It gets the failure output, the row's guide line and the diff the previous attempt left in the copy (cut at 20,000 characters), and it is told not to explore the project again.
* **Local reviewer.** With `[revisor]` configured, a local model with an OpenAI-compatible API (llama-server, Ollama, vLLM…) checks the diff against the row's criterion before the test suite runs. A "does not meet it" answer sends the row to a retry with the reviewer's reason, at most once per row. If the reviewer is not configured, does not respond or gives no clear answer, the step is skipped. Workflow `revisar` steps also use it instead of an agent. It costs no provider quota.
* **Selective tests.** With `[pruebas] selectivas`, each row runs only the test files its diff affects: changed test files, files named `test_<module>.py`, and tests that import a changed module. Documentation alone runs nothing. Shared configuration (`conftest.py`, `pyproject.toml`, requirements…), other languages and modules without recognizable tests run the whole suite. The whole suite then runs once on the integrated copy when the run ends, and `codexnight apply` refuses a patch whose integrated state has not passed it (it runs the suite first if needed). Without `selectivas`, every row runs the whole suite, as before.
* **Lanes.** The `codex` lane prefers Codex and the `claude` lane prefers Claude. When one provider reports a quota limit, that lane moves to the other provider and keeps the partial work. Test failures and network errors never trigger the switch.
* **Accounting.** Every agent session (including quota relays and workflow steps) and every finished row is recorded in `gasto.db`, an SQLite file in the state directory. `codexnight gasto` reports cost per success and suggests `[niveles]` changes: moving rows to a cheaper level when its model succeeds in ≥ 80 % of 5+ attempts, moving them up when their own model fails in more than half and the next one succeeds, and new `minutos` when the real median drifts more than 30 %. It never edits your configuration.
* **Estimates.** Once a level has three or more finished rows, its estimate becomes the median from `historial.jsonl`.
* **Merging.** Validated rows are cherry-picked into an integration copy. The registry is merged row by row with a custom driver, and the evidence file is merged by union.

### Safety

* **Agents work on copies.** Each agent runs in a throwaway copy of the project with network access, and writes only to that copy and a shared artifacts cache. Claude Code also runs inside bubblewrap, with a read-only root and the copy's `.git` read-only.
* **Tests have no network.** The supervisor runs the test suite in bubblewrap with no network and a private PID and IPC namespace.
* **Your tree changes only when you say so.** codexnight never runs `git add` or `git commit` in your tree. Only `codexnight apply` writes to it, and it leaves the changes unstaged.
* **Few extras in the copies.** A copy holds your tracked files plus new untracked source files. Untracked files that look like credentials or secrets, and untracked hidden files, are left out.
* **Prompts forbid outside actions.** They tell agents not to commit, push, pay, publish or accept terms on your behalf.

### Limitations

* Linux only (systemd, bubblewrap, `/proc`).
* Tests and agents run on the local machine. A run does not survive a reboot.
* The report files (`*.jsonl`) can contain code fragments, commands and output from your project. They are kept under `~/.local/state/codexnight/`.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ROADMAP -->
## Roadmap

- [x] 0.1: extract from its original project and read any project from `codexnight.toml`
- [x] 0.2: programmable workflows (`flujos/*.toml`) for agent and human steps
- [x] 0.2: Textual terminal dashboard
- [x] 0.2: lower token spend: pre-checks without a model, minimal context, history-based routing, a cheap local reviewer, selective tests, cost accounting
- [ ] Measure the real savings on a live project (target: −30 % tokens per row at the same success rate)

See [docs/plan.md](docs/plan.md) for the full plan (in Spanish) and the [open issues](https://github.com/EnchulaT/codexnight/issues) for proposed features and known issues.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTRIBUTING -->
## Contributing

Contributions are welcome. If you have an idea, open an issue with the `enhancement` label, or send a pull request:

1. Fork the project.
2. Create your feature branch (`git checkout -b feature/my-feature`).
3. Run the tests. They use fake agents and spend no tokens:
   ```sh
   uv venv && uv pip install -e '.[dev]' && .venv/bin/python -m pytest tests -q
   ```
4. Run `scripts/revisar_privacidad.sh`. It must exit with 0.
5. Commit your changes (`git commit -m 'Add my feature'`).
6. Push the branch (`git push origin feature/my-feature`).
7. Open a pull request.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- LICENSE -->
## License

Distributed under the MIT License. See [`LICENSE`](LICENSE) for more information.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTACT -->
## Contact

EnchulaT: [github.com/EnchulaT](https://github.com/EnchulaT)

Project link: [https://github.com/EnchulaT/codexnight](https://github.com/EnchulaT/codexnight)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ACKNOWLEDGMENTS -->
## Acknowledgments

* [Best-README-Template](https://github.com/othneildrew/Best-README-Template), the template this README follows
* [Shields.io](https://shields.io)
* [bubblewrap](https://github.com/containers/bubblewrap)
* [code-review-graph](https://pypi.org/project/code-review-graph/)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- MARKDOWN LINKS & IMAGES -->
[license-shield]: https://img.shields.io/badge/license-MIT-blue.svg?style=for-the-badge
[license-url]: https://github.com/EnchulaT/codexnight/blob/main/LICENSE
[python-shield]: https://img.shields.io/badge/python-3.11%2B-3776AB.svg?style=for-the-badge&logo=python&logoColor=white
[python-url]: https://www.python.org/
[linux-shield]: https://img.shields.io/badge/platform-linux-FCC624.svg?style=for-the-badge&logo=linux&logoColor=black
[linux-url]: https://kernel.org/
