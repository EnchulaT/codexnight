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
