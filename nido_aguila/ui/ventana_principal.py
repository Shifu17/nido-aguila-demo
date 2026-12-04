"""Ventana principal: barra lateral con las secciones y el área de trabajo."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QMainWindow, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from nido_aguila import __version__
from nido_aguila.recursos import ruta
from nido_aguila.servicios import ajustes, usuarios
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.ajustes import DialogoClave, PaginaAjustes
from nido_aguila.ui.cargos import PaginaCargos
from nido_aguila.ui.cobro import PaginaCobro
from nido_aguila.ui.comun import boton, etiqueta, imagen
from nido_aguila.ui.jugadores import PaginaJugadores


class PaginaInicio(QWidget):
    """Provisional: el dashboard (cobrado, pendiente, vencimientos) llega en la semana 2."""

    def __init__(self, sesion: Sesion) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        caja.setContentsMargins(32, 28, 32, 28)
        caja.addWidget(etiqueta(f"Hola, {sesion.nombre.split()[0]}", "titulo"))
        caja.addWidget(etiqueta(f"Entraste como {usuarios.ROLES[sesion.rol].lower()}.", "subtitulo"))
        tarjeta = QWidget()
        tarjeta.setObjectName("tarjeta")
        interior = QVBoxLayout(tarjeta)
        interior.setContentsMargins(20, 18, 20, 18)
        interior.addWidget(etiqueta("Aquí aparecerá el resumen del mes", "titulo2"))
        interior.addWidget(etiqueta("Cobrado y pendiente, avance por categoría, próximos vencimientos y adeudos.",
                                    "ayuda"))
        caja.addSpacing(12)
        caja.addWidget(tarjeta)
        caja.addStretch()


class VentanaPrincipal(QMainWindow):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.cerrar_sesion_pedido = False
        club = ajustes.leer_general(con).club_nombre
        self.setWindowTitle(f"{club} — Nido Águila {__version__}")
        self.setWindowIcon(QIcon(ruta("icono.png")))
        self.resize(1180, 760)

        self.paginas = QStackedWidget()
        self.grupo = QButtonGroup(self)
        self.grupo.setExclusive(True)
        self.botones: dict[str, QPushButton] = {}

        lateral = QWidget()
        lateral.setObjectName("barraLateral")
        lateral.setFixedWidth(230)
        menu = QVBoxLayout(lateral)
        menu.setContentsMargins(14, 22, 14, 16)
        menu.setSpacing(4)
        logo = ajustes.ruta_logo(con)
        menu.addWidget(imagen(str(logo) if logo else ruta("icono.png"), 72))
        nombre = etiqueta(club, "nombreClub")
        nombre.setAlignment(Qt.AlignmentFlag.AlignCenter)
        menu.addWidget(nombre)
        menu.addSpacing(18)

        self._seccion(menu, "inicio", "Inicio", PaginaInicio(sesion))
        self._seccion(menu, "cobro", "Cobrar", PaginaCobro(con, sesion))
        self._seccion(menu, "jugadores", "Jugadores", PaginaJugadores(con, sesion))
        self._seccion(menu, "cargos", "Cargos", PaginaCargos(con, sesion))
        if sesion.es_admin:
            self._seccion(menu, "ajustes", "Ajustes", PaginaAjustes(con, sesion))
        menu.addStretch()

        quien = etiqueta(f"{sesion.nombre}\n{usuarios.ROLES[sesion.rol]}", "usuarioActual")
        menu.addWidget(quien)
        mi_clave, salir = boton("Cambiar mi contraseña"), boton("Cerrar sesión")
        mi_clave.clicked.connect(self._mi_clave)
        salir.clicked.connect(self._cerrar_sesion)
        menu.addWidget(mi_clave)
        menu.addWidget(salir)

        centro = QWidget()
        fila = QHBoxLayout(centro)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(0)
        fila.addWidget(lateral)
        fila.addWidget(self.paginas, 1)
        self.setCentralWidget(centro)
        self.ir("inicio")

    def _seccion(self, menu: QVBoxLayout, clave: str, texto: str, pagina: QWidget) -> None:
        b = boton(texto)
        b.setCheckable(True)
        indice = self.paginas.addWidget(pagina)
        b.clicked.connect(lambda: self.paginas.setCurrentIndex(indice))
        self.grupo.addButton(b)
        self.botones[clave] = b
        menu.addWidget(b)

    def ir(self, clave: str) -> None:
        self.botones[clave].click()

    def _mi_clave(self) -> None:
        DialogoClave(self, self.con, self.sesion, self.sesion.id, self.sesion.nombre).exec()

    def _cerrar_sesion(self) -> None:
        self.cerrar_sesion_pedido = True
        self.close()
