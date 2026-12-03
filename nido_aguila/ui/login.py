"""Inicio de sesión y creación del primer administrador."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFormLayout, QLineEdit, QVBoxLayout, QWidget

from nido_aguila import __version__
from nido_aguila.recursos import ruta
from nido_aguila.servicios import ajustes, usuarios
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.ui.comun import boton, etiqueta, imagen


def _logo(con: sqlite3.Connection) -> str:
    propio = ajustes.ruta_logo(con)
    return str(propio) if propio else ruta("icono.png")


class _Base(QDialog):
    def __init__(self, con: sqlite3.Connection, titulo: str, subtitulo: str) -> None:
        super().__init__()
        self.con = con
        self.sesion: usuarios.Sesion | None = None
        self.setWindowTitle("Nido Águila")
        self.setFixedWidth(400)
        self.caja = QVBoxLayout(self)
        self.caja.setContentsMargins(36, 32, 36, 24)
        self.caja.setSpacing(10)
        self.caja.addWidget(imagen(_logo(con), 96))
        t = etiqueta(titulo, "titulo")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s = etiqueta(subtitulo, "subtitulo")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caja.addWidget(t)
        self.caja.addWidget(s)
        self.caja.addSpacing(8)
        self.formulario = QFormLayout()
        self.formulario.setSpacing(10)
        self.caja.addLayout(self.formulario)
        self.mensaje = etiqueta("", "error")
        self.mensaje.hide()
        self.caja.addWidget(self.mensaje)

    def _mostrar_error(self, texto: str) -> None:
        self.mensaje.setText(texto)
        self.mensaje.show()

    @staticmethod
    def _clave() -> QLineEdit:
        c = QLineEdit()
        c.setEchoMode(QLineEdit.EchoMode.Password)
        return c

    def _pie(self) -> None:
        version = etiqueta(f"Versión {__version__}", "ayuda")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caja.addSpacing(6)
        self.caja.addWidget(version)


class DialogoLogin(_Base):
    def __init__(self, con: sqlite3.Connection) -> None:
        super().__init__(con, ajustes.leer_general(con).club_nombre, "Inicia sesión para continuar")
        self.usuario = QLineEdit()
        self.usuario.setPlaceholderText("usuario")
        self.clave = self._clave()
        self.formulario.addRow("Usuario", self.usuario)
        self.formulario.addRow("Contraseña", self.clave)
        self.entrar = boton("Entrar", "primario")
        self.entrar.setDefault(True)
        self.entrar.clicked.connect(self._entrar)
        self.caja.addWidget(self.entrar)
        self._pie()
        self.usuario.setFocus()

    def _entrar(self) -> None:
        try:
            self.sesion = usuarios.iniciar_sesion(self.con, self.usuario.text(), self.clave.text())
        except ErrorUsuario as e:
            self._mostrar_error(str(e))
            self.clave.clear()
            self.clave.setFocus()
            return
        self.accept()


class DialogoPrimerAdmin(_Base):
    """Solo aparece la primera vez: crea la cuenta del administrador."""

    def __init__(self, con: sqlite3.Connection) -> None:
        super().__init__(con, "Bienvenido", "Es la primera vez que se abre el programa. "
                                            "Crea la cuenta del administrador del club.")
        self.nombre = QLineEdit()
        self.nombre.setPlaceholderText("Ej. Oscar Elías")
        self.usuario = QLineEdit()
        self.usuario.setPlaceholderText("Ej. oscar")
        self.clave = self._clave()
        self.confirmacion = self._clave()
        self.formulario.addRow("Nombre", self.nombre)
        self.formulario.addRow("Usuario", self.usuario)
        self.formulario.addRow("Contraseña", self.clave)
        self.formulario.addRow("Repite la contraseña", self.confirmacion)
        self.caja.addWidget(etiqueta(f"La contraseña debe tener al menos {usuarios.MIN_CLAVE} caracteres. "
                                     "Guárdala en un lugar seguro.", "ayuda"))
        crear = boton("Crear administrador", "primario")
        crear.setDefault(True)
        crear.clicked.connect(self._crear)
        self.caja.addWidget(crear)
        self._pie()

    def _crear(self) -> None:
        if self.clave.text() != self.confirmacion.text():
            self._mostrar_error("Las contraseñas no coinciden.")
            return
        try:
            usuarios.crear_usuario(self.con, None, self.usuario.text(), self.nombre.text(),
                                   "admin", self.clave.text())
            self.sesion = usuarios.iniciar_sesion(self.con, self.usuario.text(), self.clave.text())
        except ErrorUsuario as e:
            self._mostrar_error(str(e))
            return
        self.accept()


def pedir_sesion(con: sqlite3.Connection, padre: QWidget | None = None) -> usuarios.Sesion | None:
    """Muestra el diálogo que toca (primer administrador o login). None si se cerró."""
    dialogo = DialogoLogin(con) if usuarios.hay_usuarios(con) else DialogoPrimerAdmin(con)
    if padre is not None:
        dialogo.setParent(padre, dialogo.windowFlags())
    return dialogo.sesion if dialogo.exec() == QDialog.DialogCode.Accepted else None
