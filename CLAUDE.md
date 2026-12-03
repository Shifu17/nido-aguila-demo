# Nido Águila — sistema de gestión del club

Programa de escritorio para Windows (Python 3.12 + PySide6 + SQLite) que se entrega al Club Nido Águila según la cotización del 24/11/2026. El plan, las decisiones con el club y el avance por día están en `PLAN.md`: léelo antes de empezar una parte nueva.

## Comandos

```bash
.venv/Scripts/python -m pytest          # pruebas (sin abrir ventanas)
pyright                                  # tipos (lee [tool.pyright] de pyproject.toml)
.venv/Scripts/python -m nido_aguila      # abrir el programa
```

## Estructura

- `nido_aguila/datos/`: `conexion.py` (ruta de datos, `abrir()`, `transaccion()`) y `migraciones.py`.
- `nido_aguila/servicios/`: toda la lógica, **sin importar Qt**. Aquí van las reglas de dinero.
- `nido_aguila/ui/`: pantallas PySide6; solo muestran datos y llaman a servicios.
- `tests/`: pytest. `conftest.py` aísla los datos con `NIDO_CARPETA` y da las fixtures `con` y `datos`.

## Reglas que no se rompen

- **Dinero en centavos (int)** y **porcentajes en centésimas (int, 1500 = 15%)**. Nunca `float`. Usa `servicios/dinero.py`.
- **El dinero no se borra ni se edita.** Pagos, cargos y aplicaciones se cancelan con motivo; hay triggers que lo impiden en la base. No los quites para "arreglar" algo.
- **Folio** `0001/26`: consecutivo por año, se asigna dentro de `transaccion()` (BEGIN IMMEDIATE).
- **Esquema**: nunca edites una migración ya publicada; agrega una nueva al final de `MIGRACIONES`. Una base de una versión más nueva no se abre.
- **Datos del club** en `%LOCALAPPDATA%\NidoAguila\club.db`. No borres ni escribas ahí durante el desarrollo: usa `NIDO_CARPETA`.
- **Ficha médica**: dato sensible de menores (LFPDPPP). Solo la ven administradores y cada consulta va a `bitacora`.
- Las reglas de descuento (hermanos: del 2.º hijo en adelante, paga completo el de cuota más alta; beca + hermanos: se aplica solo el mayor) se guardan en el cargo al generarlo.
- Textos de la interfaz y mensajes de error en español, pensados para el personal del club.
- Toda regla de dinero nueva lleva su prueba en `tests/`.
