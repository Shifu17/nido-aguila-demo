"""Colores del programa, tomados de los escudos (sin Qt: los usan pantallas, recibos, PDF y Excel).

Nido Águila: marino, amarillo y rojo. Deportivo Nazario, el club hermano: azul y naranja, como acentos.
"""

# Escudo de Nido Águila
MARINO = "#0d1d3f"
MARINO_2 = "#1b3163"        # botones de la barra lateral al pasar el mouse
MARINO_BORDE = "#2c4475"
AMARILLO = "#fae800"
AMARILLO_2 = "#fff04d"      # botón principal al pasar el mouse
AMARILLO_CLARO = "#fff8c4"  # fila elegida, fondos de aviso
AMARILLO_BORDE = "#efd94a"
TEXTO_AVISO = "#5c4d00"     # texto sobre amarillo claro
ROJO = "#d0212e"            # vencido, error, cancelado (el rojo del escudo, oscurecido para leerse en blanco)
ROJO_ESCUDO = "#f2323d"     # franja decorativa

# Escudo de Deportivo Nazario
AZUL = "#0098e0"
AZUL_OSCURO = "#00699c"     # enlaces al pasar el mouse (se lee sobre blanco)
NARANJA = "#c43d12"         # por vencer, abonado, prestado (el naranja del balón, oscurecido para leerse)

# Neutros
FONDO = "#f4f6f9"
TARJETA = "#ffffff"
TEXTO = "#1b2533"
SUAVE = "#6b7686"
BORDE = "#dde2ea"
VERDE = "#1e8e5a"


def sin_gato(color: str) -> str:
    """'#0d1d3f' → '0D1D3F', como lo pide openpyxl."""
    return color.lstrip("#").upper()
