"""Ventana principal. Provisional del día 1: el día 2 llegan el login y el menú."""
from __future__ import annotations

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QLabel, QMainWindow

from nido_aguila import __version__
from nido_aguila.recursos import ruta


class VentanaPrincipal(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Nido Águila {__version__}")
        self.setWindowIcon(QIcon(ruta("icono.png")))
        etiqueta = QLabel("Club Nido Águila — sistema en construcción")
        etiqueta.setMargin(40)
        self.setCentralWidget(etiqueta)
        self.resize(900, 600)
