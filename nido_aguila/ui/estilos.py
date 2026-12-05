"""Colores y hoja de estilos (QSS) del programa: azul marino y dorado del escudo."""
from nido_aguila.recursos import CARPETA

_IMG = CARPETA.as_posix()  # QSS necesita rutas con diagonales normales

MARINO = "#13294b"
MARINO_2 = "#1d3a66"
DORADO = "#e8a823"
DORADO_2 = "#f3bb3f"
DORADO_OSCURO = "#a86b0c"   # texto de alerta sobre fondo blanco
FONDO = "#f4f6f9"
TARJETA = "#ffffff"
TEXTO = "#1b2533"
SUAVE = "#6b7686"
BORDE = "#dde2ea"
ROJO = "#c0392b"
VERDE = "#1e8e5a"

QSS = f"""
QWidget {{
    font-family: "Segoe UI";
    font-size: 10pt;
    color: {TEXTO};
}}
QMainWindow, QDialog, #pagina {{ background: {FONDO}; }}

/* Barra lateral */
#barraLateral {{ background: {MARINO}; }}
#barraLateral QLabel {{ color: white; }}
#nombreClub {{ font-size: 12pt; font-weight: 700; }}
#barraLateral QPushButton {{
    background: transparent; color: #c9d3e3; border: none; border-radius: 8px;
    padding: 10px 14px; text-align: left; font-size: 10.5pt;
}}
#barraLateral QPushButton:hover {{ background: {MARINO_2}; color: white; }}
#barraLateral QPushButton:checked {{ background: {DORADO}; color: {MARINO}; font-weight: 700; }}
#usuarioActual {{ color: #c9d3e3; font-size: 9pt; }}
#barraLateral QLineEdit#buscadorGlobal {{
    background: {MARINO_2}; color: white; border: 1px solid #2f4a78; border-radius: 8px; padding: 7px 10px;
    selection-background-color: {DORADO}; selection-color: {MARINO};
}}
#barraLateral QLineEdit#buscadorGlobal:focus {{ border-color: {DORADO}; }}

/* Encabezados */
#titulo {{ font-size: 18pt; font-weight: 700; color: {MARINO}; }}
#subtitulo {{ color: {SUAVE}; }}
#ayuda {{ color: {SUAVE}; font-size: 9pt; }}
#titulo2 {{ font-size: 11pt; font-weight: 700; color: {MARINO}; }}
#error {{ color: {ROJO}; }}
#exito {{ color: {VERDE}; font-weight: 600; }}
#advertencia {{
    background: #fdecea; color: {ROJO}; border: 1px solid #f5c6c1; border-radius: 8px; padding: 8px 10px;
}}
#contador {{ color: {SUAVE}; }}

/* Tarjetas */
#tarjeta {{ background: {TARJETA}; border: 1px solid {BORDE}; border-radius: 12px; }}
#cifra {{ font-size: 18pt; font-weight: 700; color: {MARINO}; }}
#cifraRoja {{ font-size: 18pt; font-weight: 700; color: {ROJO}; }}
#avisoInicio {{ background: #fff6e0; border: 1px solid #f3d58a; border-radius: 10px; }}
#avisoInicio QLabel {{ color: #7a4f07; font-weight: 600; }}
QProgressBar {{ background: #e9edf2; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {DORADO}; border-radius: 4px; }}

/* Botones */
QPushButton {{
    background: {TARJETA}; border: 1px solid {BORDE}; border-radius: 8px; padding: 7px 16px;
}}
QPushButton:hover {{ border-color: {MARINO}; }}
QPushButton:disabled {{ color: #a9b1bd; }}
QPushButton#primario {{
    background: {DORADO}; border: 1px solid {DORADO}; color: {MARINO}; font-weight: 700;
}}
QPushButton#primario:hover {{ background: {DORADO_2}; }}
QPushButton#peligro {{ color: {ROJO}; }}
QPushButton#enlace {{ background: transparent; border: none; color: {MARINO}; text-decoration: underline; padding: 2px; }}
QPushButton#enlace:hover {{ color: {DORADO_OSCURO}; }}
#codigoRecuperacion {{
    font-family: Consolas, "Courier New", monospace; font-size: 18pt; font-weight: 700; color: {MARINO};
    background: #fff6e0; border: 1px dashed {DORADO}; border-radius: 10px; padding: 14px;
}}

/* Campos */
QLineEdit, QSpinBox, QComboBox, QDateEdit {{
    background: white; border: 1px solid {BORDE}; border-radius: 8px; padding: 6px 8px;
    selection-background-color: {DORADO};
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QDateEdit:focus {{ border: 1px solid {MARINO}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ background: {FONDO}; color: #a9b1bd; }}
QPlainTextEdit, QListWidget {{
    background: white; border: 1px solid {BORDE}; border-radius: 8px; padding: 6px;
    selection-background-color: {DORADO}; selection-color: {MARINO};
}}
QPlainTextEdit:focus {{ border: 1px solid {MARINO}; }}
QPlainTextEdit[readOnly="true"] {{ background: {FONDO}; }}
QListWidget::item {{ padding: 0 6px; border-radius: 6px; }}
QListWidget::item:hover {{ background: #fdf0d3; }}
#mensajeWhatsApp {{ font-size: 10.5pt; }}

/* Pestañas */
QTabWidget::pane {{ border: 1px solid {BORDE}; border-radius: 12px; background: {TARJETA}; top: -1px; }}
QTabBar::tab {{
    background: transparent; padding: 8px 18px; margin-right: 4px; color: {SUAVE};
    border-bottom: 3px solid transparent;
}}
QTabBar::tab:selected {{ color: {MARINO}; font-weight: 700; border-bottom: 3px solid {DORADO}; }}

/* Tablas */
QTableWidget {{
    background: white; border: 1px solid {BORDE}; border-radius: 8px; gridline-color: #eef1f5;
    selection-background-color: #fdf0d3; selection-color: {TEXTO};
}}
/* La fila elegida, dorada clara aunque la tabla no tenga el foco (el estilo de Windows 11 pinta una raya azul) */
QTableView {{ outline: 0; }}
QTableView::item {{ padding: 0 4px; border: none; }}
QTableView::item:selected {{ background: #fdf0d3; color: {TEXTO}; }}
QHeaderView::section {{
    background: {FONDO}; color: {SUAVE}; border: none; border-bottom: 1px solid {BORDE};
    padding: 6px 8px; font-weight: 600;
}}

/* Campos numéricos y listas: flechas propias (el estilo quita las de Windows) */
QSpinBox, QDateEdit {{ padding-right: 22px; }}
QSpinBox::up-button, QSpinBox::down-button, QDateEdit::up-button, QDateEdit::down-button {{
    subcontrol-origin: border; width: 20px; border: none; background: transparent;
}}
QSpinBox::up-button, QDateEdit::up-button {{ subcontrol-position: top right; margin-top: 3px; }}
QSpinBox::down-button, QDateEdit::down-button {{ subcontrol-position: bottom right; margin-bottom: 3px; }}
QSpinBox::up-arrow, QDateEdit::up-arrow {{ image: url({_IMG}/flecha_arriba.svg); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDateEdit::down-arrow {{ image: url({_IMG}/flecha_abajo.svg); width: 10px; height: 6px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({_IMG}/flecha_abajo.svg); width: 10px; height: 6px; }}

/* Casillas */
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QTableView::indicator {{
    width: 16px; height: 16px; border: 1px solid #b8c1ce; border-radius: 4px; background: white;
}}
QCheckBox::indicator:hover, QTableView::indicator:hover {{ border-color: {MARINO}; }}
QCheckBox::indicator:checked, QTableView::indicator:checked {{
    background: {MARINO}; border-color: {MARINO}; image: url({_IMG}/palomita.svg);
}}
QCheckBox::indicator:disabled {{ background: {FONDO}; }}
"""
