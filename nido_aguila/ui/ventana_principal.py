"""Ventana principal: barra lateral con las secciones y el área de trabajo."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLineEdit, QMainWindow, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from nido_aguila import __version__
from nido_aguila.recursos import ruta
from nido_aguila.servicios import ajustes, respaldo, usuarios
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.ajustes import DialogoClave, PaginaAjustes
from nido_aguila.ui.avisos import PaginaAvisos
from nido_aguila.ui.busqueda import PaginaBusqueda
from nido_aguila.ui.cargos import PaginaCargos
from nido_aguila.ui.cobro import PaginaCobro
from nido_aguila.ui.comun import boton, confirmar, etiqueta, fila_logos
from nido_aguila.ui.inicio import PaginaInicio
from nido_aguila.ui.jugadores import PaginaJugadores
from nido_aguila.ui.login import mostrar_codigo
from nido_aguila.ui.reportes import PaginaReportes
from nido_aguila.ui.uniformes import PaginaUniformes
from nido_aguila.ui.utileria import PaginaUtileria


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
        menu.addWidget(fila_logos(ajustes.logos(con), 66, 12))
        nombre = etiqueta(club, "nombreClub")
        nombre.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nombre.setWordWrap(True)
        menu.addWidget(nombre)
        franja = QWidget()
        franja.setObjectName("franjaEscudo")
        franja.setFixedHeight(6)
        menu.addWidget(franja)
        menu.addSpacing(6)
        self.buscador = QLineEdit()
        self.buscador.setObjectName("buscadorGlobal")
        self.buscador.setPlaceholderText("Buscar…  (Ctrl+B)")
        self.buscador.setClearButtonEnabled(True)
        self.buscador.setToolTip("Nombre, número de jugador, teléfono o folio")
        self.buscador.textChanged.connect(self._buscar)
        self.buscador.returnPressed.connect(lambda: self._buscar(self.buscador.text()))
        menu.addWidget(self.buscador)
        menu.addSpacing(10)
        for tecla in ("Ctrl+B", "Ctrl+F"):
            atajo = QShortcut(QKeySequence(tecla), self)
            atajo.activated.connect(self._enfocar_buscador)

        self.inicio = PaginaInicio(con, sesion, self)
        self.cobro = PaginaCobro(con, sesion)
        self.jugadores = PaginaJugadores(con, sesion)
        self.cargos = PaginaCargos(con, sesion)
        self.uniformes = PaginaUniformes(con, sesion, self)
        self.utileria = PaginaUtileria(con, sesion)
        self.avisos = PaginaAvisos(con, sesion)
        self.reportes = PaginaReportes(con, sesion)
        self.busqueda = PaginaBusqueda(con, sesion, self)
        self._seccion(menu, "inicio", "Inicio", self.inicio)
        self._seccion(menu, "cobro", "Cobrar", self.cobro)
        self._seccion(menu, "jugadores", "Jugadores", self.jugadores)
        self._seccion(menu, "cargos", "Cargos", self.cargos)
        self._seccion(menu, "uniformes", "Uniformes", self.uniformes)
        self._seccion(menu, "utileria", "Utilería", self.utileria)
        self._seccion(menu, "avisos", "Avisos", self.avisos)
        self._seccion(menu, "reportes", "Reportes", self.reportes)
        self.paginas.addWidget(self.busqueda)
        if sesion.es_admin:
            self.ajustes = PaginaAjustes(con, sesion, self._despues_de_restaurar)
            self._seccion(menu, "ajustes", "Ajustes", self.ajustes)
        menu.addStretch()

        quien = etiqueta(f"{sesion.nombre}\n{usuarios.ROLES[sesion.rol]}", "usuarioActual")
        menu.addWidget(quien)
        mi_clave, codigo, salir = boton("Cambiar mi contraseña"), boton("Código de recuperación"), boton("Cerrar sesión")
        mi_clave.clicked.connect(self._mi_clave)
        codigo.clicked.connect(self._codigo)
        codigo.setToolTip("Crea un código nuevo para recuperar tu contraseña si la olvidas (el anterior deja de servir)")
        salir.clicked.connect(self._cerrar_sesion)
        menu.addWidget(mi_clave)
        menu.addWidget(codigo)
        menu.addWidget(salir)

        centro = QWidget()
        fila = QHBoxLayout(centro)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(0)
        fila.addWidget(lateral)
        fila.addWidget(self.paginas, 1)
        self.setCentralWidget(centro)
        self.ir("inicio")
        # Si conectan la USB del club con el programa abierto, se le copian los respaldos que falten.
        self.reloj_usb = QTimer(self)
        self.reloj_usb.timeout.connect(self._copiar_a_usb)
        self.reloj_usb.start(2 * 60 * 1000)

    def _seccion(self, menu: QVBoxLayout, clave: str, texto: str, pagina: QWidget) -> None:
        b = boton(texto)
        b.setCheckable(True)
        indice = self.paginas.addWidget(pagina)
        b.clicked.connect(lambda: self.paginas.setCurrentIndex(indice))
        self.grupo.addButton(b)
        self.botones[clave] = b
        menu.addWidget(b)

    def ir(self, clave: str) -> None:
        if clave == "respaldos":
            self.botones["ajustes"].click()
            self.ajustes.pestanas.setCurrentWidget(self.ajustes.respaldos)
            return
        self.botones[clave].click()

    # --- Buscador y saltos entre pantallas (los usan el inicio y el buscador) ---

    def _enfocar_buscador(self) -> None:
        self.buscador.setFocus()
        self.buscador.selectAll()

    def _buscar(self, texto: str) -> None:
        if not texto.strip():
            return
        self.busqueda.buscar(texto)
        if self.paginas.currentWidget() is not self.busqueda:
            self.grupo.setExclusive(False)        # ningún botón del menú queda marcado
            for b in self.grupo.buttons():
                b.setChecked(False)
            self.grupo.setExclusive(True)
            self.paginas.setCurrentWidget(self.busqueda)

    def cobrar_a(self, tutor_id: int) -> None:
        self.ir("cobro")
        self.cobro.pestanas.setCurrentWidget(self.cobro.cobrar)
        selector = self.cobro.cobrar.tutor
        selector.setCurrentIndex(selector.findData(tutor_id))

    def estado_de_cuenta(self, tutor_id: int) -> None:
        self.ir("cargos")
        self.cargos.pestanas.setCurrentWidget(self.cargos.cuenta)
        selector = self.cargos.cuenta.tutor
        selector.setCurrentIndex(selector.findData(tutor_id))

    def ver_jugador(self, texto: str) -> None:
        self.ir("jugadores")
        pestana = self.jugadores.jugadores
        self.jugadores.pestanas.setCurrentWidget(pestana)
        pestana.estado.setCurrentIndex(pestana.estado.findData(None))
        pestana.buscar.setText(texto)

    def _mi_clave(self) -> None:
        DialogoClave(self, self.con, self.sesion, self.sesion.id, self.sesion.nombre).exec()

    def _codigo(self) -> None:
        if confirmar(self, "¿Crear un código de recuperación nuevo? El que tenías deja de servir."):
            mostrar_codigo(self, usuarios.generar_codigo_recuperacion(self.con, self.sesion),
                           "Tu código de recuperación nuevo")

    def _despues_de_restaurar(self) -> None:
        """Los datos cambiaron por completo (otros usuarios, otros cobros): se vuelve al login."""
        self.cerrar_sesion_pedido = True
        self.close()

    def _copiar_a_usb(self) -> None:
        respaldo.copiar_a_usb(self.con)

    def _cerrar_sesion(self) -> None:
        self.cerrar_sesion_pedido = True
        self.close()
