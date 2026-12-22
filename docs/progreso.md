# Progreso

## CN-A01
Repositorio nuevo con el script de Orión copiado sin cambios como paquete. Línea base: 11 de 12 pruebas, igual que en Orión.

## CN-A02
`codexnight.toml` con registro, guía, prefijo, niveles, mediciones, pruebas, entorno y enlaces. Pruebas en `tests/test_proyecto.py`: prefijo configurable, prefijos parecidos, fases hasta la Z, búsqueda de la raíz y obligatorios.

## CN-A03
Estado por raíz con la fórmula de 3.0 (la raíz de Orión da `0b2132a9b0f7`). systemd lanza `python -m codexnight`. El venv de las copias es opcional.

## CN-A04
Prompt desde `src/codexnight/plantilla.md` con `string.Template`, más el párrafo propio del proyecto. Sin variables sueltas y con las llaves intactas.

## CN-A05
`codexnight init` crea un toml válido y no sobrescribe uno existente.

## CN-A06
README en inglés con la estructura de Best-README-Template, licencia MIT y `scripts/revisar_privacidad.sh` con sus pruebas.

## CN-A07
Repositorio público https://github.com/EnchulaT/codexnight con la etiqueta `v0.1.0`. `uv tool run --from git+https://github.com/EnchulaT/codexnight@v0.1.0 codexnight --help` muestra la ayuda.

## CN-A08
Orión usa la herramienta con su `codexnight.toml`: `plan` y `status` salieron idénticas antes y después del cambio. Se retiraron `scripts/codexnight/` y `docs/codexnight/` y el toml pasó a Orión 3.1. Al cambiar de prefijo apareció un fallo: `plan` leía la copia de la última noche, que era de 3.0. Ahora codexnight usa esa copia solo si sirve para el plan actual (`registro_vigente`).

## CN-B01
`cli.py` (1.621 líneas) partido con `ast` en `proyecto` (152), `cola` (142), `aislamiento` (161), `proveedores` (300), `integracion` (486), `informe` (320) y `cli` (218). El estado que `configurar()` reasigna (`P`, `STATE`, `HISTORY`, `UNIT`, `BASE_ESTADO`, `LANZADOR`) vive en `proyecto` y los demás lo leen como `pr.X`. Las pruebas importan los módulos y cambian lo que necesitan con `monkeypatch`, y un fixture restaura el estado global en cada prueba. La prueba de systemd usa un lanzador que pone los agentes simulados y llama a `cli.main()`. Sin cambios de comportamiento: `plan`, `yo` y `status` dan la misma salida que la versión de un archivo en un proyecto de ejemplo. 32 pruebas pasan, en cualquier orden.

## CN-B02
Flujos en `flujos/*.toml` (carpeta configurable con `[flujos] carpeta`). `flujos.py` lee y valida el esquema, crea flujos, los lista e instala los temporizadores. `pasos.py` ejecuta los siete tipos de paso, `correr` y la orden `codexnight flujo nuevo|lista|correr|programar|hecho`.
- Disparadores: `cuando` instala un temporizador diario de systemd de usuario con `programar`; `despues_de` encadena el flujo al terminar el anterior.
- Presupuesto de horas y tokens por flujo. El tiempo que el flujo pasa esperando a la usuaria no cuenta.
- Si un paso falla, el flujo se detiene, y la siguiente pasada sigue desde ese paso.
- El paso `yo` espera a `codexnight flujo hecho`; la versión interactiva queda para CN-B08.
- El supervisor toma un candado por proyecto, así que un paso `filas` y `codexnight start` no trabajan a la vez.

Pruebas en `tests/test_flujos.py`: diez errores de esquema, alta y lista, unidades de systemd, un comando que falla, la espera con presupuesto, y un flujo con los siete tipos de paso más uno encadenado en el proyecto simulado. 47 pruebas pasan.

## CN-B03
Tablero de terminal con Textual (`tablero.py`): cuatro paneles (cola, carriles, gasto por proveedor y lo tuyo) que se refrescan cada 2 s leyendo el estado en disco (`informe.datos_tablero`).
- Teclas: `p` pausa, `d` detener y `a` aplicar (las dos últimas piden pulsar dos veces), `y` lo tuyo, `f` flujos, `r` refrescar, `q` salir.
- La pausa es la marca `STATE/pausa`: los carriles terminan lo que tienen y no toman filas nuevas. `status` la muestra.
- Cada carril escribe sus tokens en `estado.json`; el gasto suma los registros de la ejecución, con la caché a 0,1 y la cuota agotada si sigue vigente. Los registros terminados no se releen.
- `codexnight` sin argumentos: el tablero en una terminal, `status` si la salida no es una terminal, `start` si se pasan opciones de ejecución. Si falta Textual, cae a `status`.
- `detener` y `aplicar` salen de `main` a `integracion`; `lane_patch`, `apply_patch`, `carry_over` y `set_aside` pasan a `aislamiento`, para que `integracion` siga bajo 500 líneas.

Pruebas en `tests/test_tablero.py`: datos del tablero, pausa del supervisor, los cuatro paneles y las teclas sin pantalla (`run_test`), y el arranque sin argumentos sin terminal. 51 pruebas pasan.
