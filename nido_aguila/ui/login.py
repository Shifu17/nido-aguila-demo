"""Inicio de sesión y creación del primer administrador."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from nido_aguila import __version__
from nido_aguila.recursos import ruta
from nido_aguila.servicios import ajustes, respaldo, usuarios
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
        self.olvide = boton("¿Olvidaste tu contraseña?", "enlace")
        self.olvide.clicked.connect(self._recuperar)
        self.caja.addWidget(self.olvide, 0, Qt.AlignmentFlag.AlignCenter)
        self.exito = etiqueta("", "exito")
        self.exito.hide()
        self.caja.addWidget(self.exito)
        self._pie()
        self.usuario.setFocus()

    def _recuperar(self) -> None:
        d = DialogoRecuperar(self, self.con, self.usuario.text())
        if d.exec() and d.codigo:
            mostrar_codigo(self, d.codigo, "Tu código de recuperación nuevo")
            self.usuario.setText(d.usuario.text().strip())
            self.mensaje.hide()
            self.exito.setText("Listo: entra con tu contraseña nueva.")
            self.exito.show()
            self.clave.clear()
            self.clave.setFocus()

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
        self.restaurado = False
        restaurar = boton("¿Ya tenías datos? Restaurar un respaldo", "enlace")
        restaurar.clicked.connect(self._restaurar)
        self.caja.addWidget(restaurar, 0, Qt.AlignmentFlag.AlignCenter)
        self._pie()

    def _restaurar(self) -> None:
        ruta = pedir_respaldo(self)
        if ruta is None:
            return
        try:
            respaldo.restaurar(self.con, None, ruta)
        except ErrorUsuario as e:
            self._mostrar_error(str(e))
            return
        self.restaurado = True
        self.reject()

    def _crear(self) -> None:
        if self.clave.text() != self.confirmacion.text():
            self._mostrar_error("Las contraseñas no coinciden.")
            return
        try:
            usuarios.crear_usuario(self.con, None, self.usuario.text(), self.nombre.text(),
                                   "admin", self.clave.text())
            self.sesion = usuarios.iniciar_sesion(self.con, self.usuario.text(), self.clave.text())
            codigo = usuarios.generar_codigo_recuperacion(self.con, self.sesion)
        except ErrorUsuario as e:
            self._mostrar_error(str(e))
            return
        mostrar_codigo(self, codigo, "Tu código de recuperación")
        self.accept()


class DialogoRecuperar(_Base):
    """Contraseña nueva con el código de recuperación (no hace falta la contraseña anterior)."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, usuario: str = "") -> None:
        super().__init__(con, "Recuperar contraseña", "Escribe tu usuario, tu código de recuperación y la "
                                                       "contraseña nueva.")
        if padre is not None:
            self.setParent(padre, self.windowFlags())
        self.codigo: str | None = None
        self.usuario = QLineEdit(usuario.strip())
        self.usuario.setPlaceholderText("usuario")
        self.clave_codigo = QLineEdit()
        self.clave_codigo.setPlaceholderText("XXXX-XXXX-XXXX-XXXX")
        self.nueva, self.confirmacion = self._clave(), self._clave()
        self.formulario.addRow("Usuario", self.usuario)
        self.formulario.addRow("Código", self.clave_codigo)
        self.formulario.addRow("Contraseña nueva", self.nueva)
        self.formulario.addRow("Repítela", self.confirmacion)
        self.caja.addWidget(etiqueta("El código te lo dio el programa al crear tu cuenta o al entrar por primera "
                                     "vez. Si eres cajero o no tienes código, pide a un administrador que te ponga "
                                     "una contraseña nueva en Ajustes → Usuarios.", "ayuda"))
        cambiar = boton("Cambiar contraseña", "primario")
        cambiar.setDefault(True)
        cambiar.clicked.connect(self._cambiar)
        cancelar = boton("Cancelar")
        cancelar.clicked.connect(self.reject)
        fila = QHBoxLayout()
        fila.addWidget(cancelar)
        fila.addWidget(cambiar, 1)
        self.caja.addLayout(fila)
        (self.clave_codigo if self.usuario.text() else self.usuario).setFocus()

    def _cambiar(self) -> None:
        if self.nueva.text() != self.confirmacion.text():
            self._mostrar_error("Las contraseñas nuevas no coinciden.")
            return
        try:
            self.codigo = usuarios.recuperar_clave(self.con, self.usuario.text(), self.clave_codigo.text(),
                                                   self.nueva.text())
        except ErrorUsuario as e:
            self._mostrar_error(str(e))
            return
        self.accept()


class DialogoCodigo(QDialog):
    """Muestra un código de recuperación una sola vez, para anotarlo."""

    def __init__(self, padre: QWidget | None, codigo: str, titulo: str) -> None:
        super().__init__(padre)
        self.setWindowTitle("Código de recuperación")
        self.setFixedWidth(460)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(30, 26, 30, 22)
        caja.setSpacing(12)
        caja.addWidget(etiqueta(titulo, "titulo2"))
        caja.addWidget(etiqueta("Si olvidas tu contraseña, con este código pones una nueva desde «¿Olvidaste tu "
                                "contraseña?». Anótalo en papel y guárdalo fuera de esta computadora: solo se "
                                "muestra ahora y sirve una vez (al usarlo te da otro).", "subtitulo"))
        self.codigo = QLabel(codigo)
        self.codigo.setObjectName("codigoRecuperacion")
        self.codigo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.codigo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        caja.addWidget(self.codigo)
        copiar, listo = boton("Copiar"), boton("Ya lo anoté", "primario")
        copiar.clicked.connect(lambda: self._copiar(codigo))
        listo.clicked.connect(self.accept)
        listo.setDefault(True)
        fila = QHBoxLayout()
        fila.addWidget(copiar)
        fila.addStretch()
        fila.addWidget(listo)
        caja.addLayout(fila)

    def _copiar(self, codigo: str) -> None:
        portapapeles = QGuiApplication.clipboard()
        if portapapeles is not None:
            portapapeles.setText(codigo)


def mostrar_codigo(padre: QWidget | None, codigo: str, titulo: str) -> None:
    DialogoCodigo(padre, codigo, titulo).exec()


def ofrecer_codigo(con: sqlite3.Connection, sesion: usuarios.Sesion, padre: QWidget | None = None) -> None:
    """Un administrador sin código de recuperación recibe uno al entrar (bases de antes de esta función)."""
    if sesion.es_admin and not usuarios.tiene_codigo(con, sesion.id):
        mostrar_codigo(padre, usuarios.generar_codigo_recuperacion(con, sesion),
                       "Ahora tienes código de recuperación")


def pedir_respaldo(padre: QWidget | None) -> Path | None:
    archivo, _ = QFileDialog.getOpenFileName(padre, "Elige el respaldo (en la USB: carpeta «NidoAguila respaldos»)",
                                             "", "Respaldo de Nido Águila (*.db)")
    return Path(archivo) if archivo else None


def pedir_sesion(con: sqlite3.Connection, padre: QWidget | None = None) -> usuarios.Sesion | None:
    """Muestra el diálogo que toca (primer administrador o login). None si se cerró."""
    dialogo = DialogoLogin(con) if usuarios.hay_usuarios(con) else DialogoPrimerAdmin(con)
    if padre is not None:
        dialogo.setParent(padre, dialogo.windowFlags())
    if dialogo.exec() != QDialog.DialogCode.Accepted or dialogo.sesion is None:
        if isinstance(dialogo, DialogoPrimerAdmin) and dialogo.restaurado:
            return pedir_sesion(con, padre)          # ya hay usuarios: ahora toca el login
        return None
    ofrecer_codigo(con, dialogo.sesion, padre)
    return dialogo.sesion
