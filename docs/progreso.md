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
