"""Piezas de interfaz que se repiten: mensajes, encabezados y campos de dinero."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from nido_aguila.servicios.dinero import a_centavos, formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import leer_fecha


class Navegador(Protocol):
    """Lo que la ventana principal ofrece para saltar de una pantalla a otra (inicio y buscador)."""

    def ir(self, clave: str) -> None: ...

    def cobrar_a(self, tutor_id: int) -> None: ...

    def estado_de_cuenta(self, tutor_id: int) -> None: ...

    def ver_jugador(self, texto: str) -> None: ...


def error(padre: QWidget | None, mensaje: str) -> None:
    QMessageBox.warning(padre, "Nido Águila", mensaje)


def aviso(padre: QWidget | None, mensaje: str) -> None:
    QMessageBox.information(padre, "Nido Águila", mensaje)


def confirmar(padre: QWidget | None, mensaje: str) -> bool:
    return QMessageBox.question(padre, "Nido Águila", mensaje) == QMessageBox.StandardButton.Yes


def etiqueta(texto: str, nombre: str = "") -> QLabel:
    e = QLabel(texto)
    if nombre:
        e.setObjectName(nombre)
    e.setWordWrap(True)
    return e


def boton(texto: str, nombre: str = "") -> QPushButton:
    b = QPushButton(texto)
    if nombre:
        b.setObjectName(nombre)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def imagen(ruta: str, lado: int) -> QLabel:
    e = QLabel()
    pix = QPixmap(ruta)
    if not pix.isNull():
        e.setPixmap(pix.scaled(lado, lado, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation))
    e.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return e


def fila_logos(rutas: Sequence[Path], lado: int, separacion: int = 14) -> QWidget:
    """Los logos del club y del club hermano, uno junto al otro y centrados."""
    fila = QWidget()
    fila.setObjectName("filaLogos")
    caja = QHBoxLayout(fila)
    caja.setContentsMargins(0, 0, 0, 0)
    caja.setSpacing(separacion)
    caja.addStretch()
    for ruta in rutas:
        caja.addWidget(imagen(str(ruta), lado))
    caja.addStretch()
    return fila


class CampoDinero(QLineEdit):
    """Campo de pesos: muestra '$600.00' y entrega centavos."""

    def __init__(self, centavos: int = 0) -> None:
        super().__init__(formato(centavos))
        self.setPlaceholderText("$0.00")
        self.setAlignment(Qt.AlignmentFlag.AlignRight)

    def centavos(self) -> int:
        """Lanza ValueError con un mensaje para el usuario si el importe no es válido."""
        return a_centavos(self.text())


class CampoFecha(QLineEdit):
    """Fecha que se escribe como dd/mm/aaaa (más rápido que un calendario para fechas de nacimiento)."""

    def __init__(self, valor: date | None = None) -> None:
        super().__init__()
        self.setInputMask("00/00/0000;_")
        self.setFixedWidth(130)
        if valor:
            self.poner(valor)

    def poner(self, valor: date | None) -> None:
        self.setText(valor.strftime("%d/%m/%Y") if valor else "")

    def vacia(self) -> bool:
        return not any(c.isdigit() for c in self.text())

    def fecha(self, que: str = "la fecha") -> date:
        """Lanza ValueError con un mensaje para el usuario si la fecha no es válida."""
        return leer_fecha(self.text(), que)


class Formulario(QDialog):
    """Diálogo con campos en columna y botones Guardar/Cancelar.

    La subclase implementa guardar(): si lanza un error con mensaje, se muestra y el diálogo sigue abierto;
    si devuelve False (por ejemplo, la persona no confirmó), el diálogo también sigue abierto.
    """

    def __init__(self, padre: QWidget | None, titulo: str) -> None:
        super().__init__(padre)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(420)
        self.formulario = QFormLayout()
        self.formulario.setSpacing(10)
        self.mensaje = etiqueta("", "error")
        self.mensaje.hide()
        self.botones = botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                                                  | QDialogButtonBox.StandardButton.Cancel)
        self.boton_guardar = botones.button(QDialogButtonBox.StandardButton.Save)
        self.boton_guardar.setText("Guardar")
        self.boton_guardar.setObjectName("primario")
        botones.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botones.accepted.connect(self._intentar)
        botones.rejected.connect(self.reject)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 20, 20, 16)
        caja.addLayout(self.formulario)
        caja.addWidget(self.mensaje)
        caja.addWidget(botones)

    def guardar(self) -> bool | None:
        raise NotImplementedError

    def _intentar(self) -> None:
        try:
            listo = self.guardar()
        except (ErrorUsuario, ValueError) as e:
            self.mensaje.setText(str(e))
            self.mensaje.show()
            return
        if listo is not False:
            self.accept()

    def seccion(self, titulo: str) -> None:
        """Subtítulo dentro del formulario (separa grupos de campos)."""
        e = etiqueta(titulo, "titulo2")
        e.setContentsMargins(0, 8, 0, 0)
        self.formulario.addRow(e)


def celda(texto: str, derecha: bool = False, dato: object = None, color: str = "",
          ayuda: str = "") -> QTableWidgetItem:
    c = QTableWidgetItem(texto)
    if ayuda:
        c.setToolTip(ayuda)
    c.setFlags(c.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if derecha:
        c.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if dato is not None:
        c.setData(Qt.ItemDataRole.UserRole, dato)
    if color:
        c.setForeground(QColor(color))
    return c


def tabla(columnas: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(columnas))
    t.setHorizontalHeaderLabels(columnas)
    t.verticalHeader().hide()
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    t.setAlternatingRowColors(False)
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    t.horizontalHeader().setMinimumSectionSize(50)
    t.setShowGrid(False)
    return t


def dato_seleccionado(t: QTableWidget) -> object | None:
    fila = t.currentRow()
    if fila < 0:
        return None
    item = t.item(fila, 0)
    return item.data(Qt.ItemDataRole.UserRole) if item else None


def ajustar_columnas(t: QTableWidget, extra: int = 28, maximos: dict[int, int] | None = None) -> None:
    """Ancho según el contenido, más el margen interno que agrega el estilo.

    maximos limita columnas de texto largo ({columna: ancho}); lo que no cabe termina en '…'.
    """
    t.resizeColumnsToContents()
    for col in range(t.columnCount() - 1):
        ancho = t.columnWidth(col) + extra
        if maximos and col in maximos:
            ancho = min(ancho, maximos[col])
        t.setColumnWidth(col, ancho)


def barra(*widgets: QWidget) -> QHBoxLayout:
    """Fila de botones alineada a la izquierda."""
    fila = QHBoxLayout()
    for w in widgets:
        fila.addWidget(w)
    fila.addStretch()
    return fila


def caja_pestana(w: QWidget) -> QVBoxLayout:
    """Márgenes de una pestaña dentro de una página."""
    caja = QVBoxLayout(w)
    caja.setContentsMargins(20, 18, 20, 18)
    caja.setSpacing(12)
    return caja


def encabezado(caja: QVBoxLayout, titulo: str, subtitulo: str) -> None:
    caja.setContentsMargins(32, 28, 32, 28)
    caja.addWidget(etiqueta(titulo, "titulo"))
    caja.addWidget(etiqueta(subtitulo, "subtitulo"))
