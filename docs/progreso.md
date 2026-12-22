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

## CN-B04
Comprobación previa sin modelo y paquete de contexto mínimo (`previo.py`).
- `comprobar`: rechaza la fila que no está en la guía o cuyo criterio está vacío, es demasiado corto (menos de 4 palabras) o es subjetivo y corto (menos de 8 palabras). Cuenta como verificable cualquier orden, cifra, comparación, referencia a otra fila o resultado observable. `[contexto] criterio` sustituye la regla.
- El supervisor comprueba la fila en `acquire`, antes de preparar la copia. Si la rechaza, la registra en el historial con su motivo y su firma (huella de sus líneas en el registro y en la guía), y la aparta. Queda en «revisar» hasta que la fila cambie. Un rechazo no cuenta como pasada sin avance. `yo` y el tablero muestran el motivo.
- `paquete`: la línea del registro, la sección de la guía (recortada a la introducción, la fila y sus dependencias si pasa de 8000 caracteres), las secciones de `[contexto] secciones` (por defecto Interfaces y Contratos), el estado de las dependencias y los archivos citados que no existen.
- Prompt reordenado: lo común a todas las filas va primero; medir, la fila, el diagnóstico y el paquete van al final.
- Decidido: los archivos citados que no existen se avisan en el paquete, no se rechazan, porque muchas filas crean archivos. El disco y las dependencias ya se comprobaban (`work` y `candidates`). El grafo no se consulta desde Python: el prompt pide a los agentes `get_minimal_context_tool` primero.

Medición sobre el plan real de Orión 3.1 (82 filas abiertas, solo lectura): el texto que lee el agente para empezar una fila (prompt, AGENTS.md, guía entera y su línea del registro, frente al prompt con el paquete y AGENTS.md) baja entre el 75 y el 82 %, con mediana del 78 %, en 40 filas. Ninguna de las 82 se rechaza. La primera versión del criterio, que exigía palabras clave, rechazaba 38: por eso pasó a detectar lo vago.

Pruebas en `tests/test_previo.py`. Las guías de las pruebas anteriores pasan al formato de cuatro columnas con criterio. 58 pruebas pasan.

## CN-B05
Enrutado por historial, revisor local y reintentos con diagnóstico.
- **Enrutado** (`cola.tasas`, `cola.nivel_inicial`): cada entrada del historial guarda los niveles de modelo que probó (`niveles`). Una fila empieza en el nivel más barato que acertó en al menos el 80 % de 5 o más intentos en filas de su mismo nivel configurado. Nunca empieza por encima de lo configurado, y escala un nivel por fallo, como antes. Los pasos de los flujos conservan su nivel fijo.
- **Revisor** (`revisor.py`, `[revisor] url`, `modelo`, `clave_entorno`, `remoto`): una API compatible con OpenAI, consultada con urllib a temperatura 0. Corre tras la validación del registro y antes de la suite. «NO CUMPLE: motivo» manda la fila a un reintento con ese motivo, como mucho una vez por fila. Sin configurar, caído o ambiguo, se salta. Un host fuera de la red local exige `remoto = true`, porque recibe los diffs. El paso `revisar` de los flujos lo usa en lugar de un agente.
- **Reintentos**: si hay diagnóstico, el prompt lleva la línea de la fila en la guía, el diagnóstico (hasta 4000 caracteres) y el diff de la copia con los archivos nuevos (hasta 20 000 caracteres), en vez del paquete de contexto.
- Decidido: el revisor no se consulta más en una fila después de rechazarla una vez. Un modelo local débil podría rechazar trabajo bueno, y cada rechazo cuesta un intento caro. Los resúmenes de registros y la clasificación de fallos con el revisor (punto 7 del plan de ahorro) no entran en esta fila.

Pruebas en `tests/test_enrutado.py`: enrutado con historial simulado (elige el barato, escala, exige muestra y tasa, ignora otros tipos y rechazos), revisor contra un servidor HTTP falso (cumple, no cumple, ambiguo, caído, remoto sin permiso), prompt de reintento, paso `revisar` local, y una prueba de punta a punta con el servicio simulado en la que el revisor rechaza, el intento 2 recibe el prompt de reintento y el historial guarda `niveles = [2, 3]`. 66 pruebas pasan.

## CN-B06
Pruebas selectivas (`selectivas.py`, `[pruebas] selectivas` con `$pruebas`).
- `elegir`: a partir de los archivos cambiados en la copia (diff con HEAD y archivos nuevos), elige las pruebas cambiadas, `test_<módulo>.py`, `<módulo>_test.py` y las pruebas que importan el módulo (`import`, `from x import`, `from paquete import módulo`). Ignora la documentación y las filas del registro y la evidencia. Pide la suite entera (None) con configuración común, archivos que no son Python o un módulo sin pruebas reconocibles.
- La sesión corre la lista elegida, sin las órdenes «aparte»; si la lista está vacía no corre nada. Al integrar sobre una copia principal que cambió, corre las pruebas de los archivos del commit de la fila.
- Cierre del lote: al terminar la ejecución, si hay parche y no consta una suite completa sobre ese HEAD, la suite entera corre sobre lo integrado y deja `suite.json` (head, ok, error). `apply` exige esa constancia para el HEAD actual; si falta, corre la suite antes y se niega si falla. El tablero no la corre (podría tardar media hora): remite a `codexnight apply`.
- `pausar`, `detener` y `aplicar` pasan de `integracion.py` a `control.py`.
- Decidido: no se consulta `tests_for` del grafo desde Python; la selección es estática por nombres e importaciones. Ante la duda, la suite entera.

Pruebas en `tests/test_selectivas.py`: selección (módulo, importación de paquete, `__init__`, pruebas cambiadas, solo documentación, cinco casos de suite entera), orden con y sin `$pruebas`, archivos cambiados, `run_suite` selectiva, suite final y `apply` (no repite con el mismo HEAD, repite con uno nuevo, se niega si falla), y una prueba de punta a punta con el servicio simulado: la sesión corre solo `tests/test_new.py`, el cierre la suite entera y `apply` no la repite. 73 pruebas pasan.

## CN-B07
Contabilidad en `gasto.db` (`gasto.py`, SQLite con WAL en el directorio de estado).
- `sesiones`: una por sesión de agente, anotada en `dispatch`: ejecución, fila, intento, tipo de fila, nivel de modelo, proveedor, modelo, esfuerzo, inicio, segundos, tokens nuevos, de salida, de caché y equivalentes, resultado (ok, fallo o cuota) y registro. Incluye los relevos por cuota y los pasos de los flujos.
- `filas`: la misma entrada que `historial.jsonl` al terminar una fila (`finish`).
- `codexnight gasto [--dias N]`: filas, avances y tokens; costo por éxito por tipo de fila y por nivel de modelo; descuadres entre el total de una fila y la suma de sus sesiones (reanudaciones). Propuestas para `[niveles]` sobre 30 días: bajar un tipo cuando un modelo más barato acierta en el 80 % de al menos 5 intentos; subirlo cuando su modelo falla en más de la mitad de al menos 5 y el siguiente acierta; nuevos `minutos` cuando la mediana real se aleja más del 30 %. Cada propuesta lista las filas abiertas afectadas. Nunca edita la configuración.
- Decidido: el informe semanal es una orden, no una tarea programada; un flujo con un paso `comando` puede lanzarlo cada semana.

Pruebas en `tests/test_gasto.py`: tablas y resumen, ventana de días, propuestas de bajar, de subir y de minutos, sin datos, y una ejecución simulada completa en la que `gasto.db` y el informe cuadran fila a fila con `historial.jsonl`, y las sesiones de cada fila suman su total. 79 pruebas pasan.

## CN-B08
`codexnight yo` guiado (`yo.py`).
- `pendientes`: filas del grupo «tuya» del registro vigente, con la acción (el texto tras «presencia:») y su comando (el primer tramo entre comillas invertidas), y los pasos `yo` de los flujos que esperan, con sus instrucciones y su comando.
- En una terminal, `guiado`: elegir, ver qué hacer, `c` correr el comando (sin shell, en la raíz del proyecto; la salida se muestra y se guarda en `STATE/yo/`), anotar el resultado y `h` marcar hecho, con confirmación. Si la salida no es una terminal, la lista de siempre. `codexnight yo hecho <fila> --nota "…"` marca sin preguntar.
- `marcar_fila`: «X, pendiente de presencia: …» pasa a X; «bloqueada (presencia: …)» pasa a «pendiente» (vuelve a la cola del agente). Añade a la evidencia la acción, el comando, dónde quedó su salida y el resultado, y enlaza la fila si no tenía enlace. Las filas cuyo estado nombra a la marcada («pendiente de a01») dejan de esperar.
- Si la fila vive en la copia de la última ejecución, se marca allí: commit, `cambios.patch` al día y `suite.json` movida al nuevo HEAD (solo cambian el registro y la evidencia). Con el servicio en marcha se niega y pide detenerlo. El proyecto no se toca hasta `apply`.
- Decidido: el guiado es texto en la terminal, no una pantalla del tablero; el panel «lo tuyo» remite a `codexnight yo`. Un paso `yo` de un flujo se marca con `flujos.hecho`, igual que `codexnight flujo hecho`.

Pruebas en `tests/test_yo.py`: estados tras la acción humana, lista con comandos, marca que desbloquea la fila que esperaba, marca en la copia de la ejecución (parche y suite al día, se niega con el servicio activo), guiado de una fila y de un flujo con respuestas simuladas, y `codexnight yo hecho`. 86 pruebas pasan.

## Cierre de 0.2 (2026-12-21)

B01–B08 verificadas. B09 (medir el ahorro con tokens reales) queda pendiente por decisión del usuario; la línea base es `codexnight gasto` y `historial.jsonl`. La versión pasa a 0.2.0.

## 0.3.0 (2026-12-22)

- `--claude-extra N` (0–3): carriles `claude-2`… con Claude que solo toman filas fáciles o medias que no miden (`integracion.fila_ligera`); las difíciles y las que miden quedan para codex y claude. Sin subagentes. `informe.etiqueta_carril` los muestra como Agente 3, 4…
- `codexnight observatorio` (`observatorio.py`, curses, sin Textual): carriles en vivo con las acciones de herramienta de cada sesión (sin prompts ni razonamiento, con redacción básica de secretos), plan con detalle, cronología, consumo y flujos.
