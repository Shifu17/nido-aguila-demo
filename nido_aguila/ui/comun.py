"""Piezas de interfaz que se repiten: mensajes, encabezados y campos de dinero."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from nido_aguila.servicios.dinero import a_centavos, formato
from nido_aguila.servicios.errores import ErrorUsuario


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


class CampoDinero(QLineEdit):
    """Campo de pesos: muestra '$600.00' y entrega centavos."""

    def __init__(self, centavos: int = 0) -> None:
        super().__init__(formato(centavos))
        self.setPlaceholderText("$0.00")
        self.setAlignment(Qt.AlignmentFlag.AlignRight)

    def centavos(self) -> int:
        """Lanza ValueError con un mensaje para el usuario si el importe no es válido."""
        return a_centavos(self.text())


class Formulario(QDialog):
    """Diálogo con campos en columna y botones Guardar/Cancelar.

    La subclase implementa guardar(): si lanza un error con mensaje, se muestra y el diálogo sigue abierto.
    """

    def __init__(self, padre: QWidget | None, titulo: str) -> None:
        super().__init__(padre)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(420)
        self.formulario = QFormLayout()
        self.formulario.setSpacing(10)
        self.mensaje = etiqueta("", "error")
        self.mensaje.hide()
        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        botones.button(QDialogButtonBox.StandardButton.Save).setText("Guardar")
        botones.button(QDialogButtonBox.StandardButton.Save).setObjectName("primario")
        botones.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botones.accepted.connect(self._intentar)
        botones.rejected.connect(self.reject)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 20, 20, 16)
        caja.addLayout(self.formulario)
        caja.addWidget(self.mensaje)
        caja.addWidget(botones)

    def guardar(self) -> None:
        raise NotImplementedError

    def _intentar(self) -> None:
        try:
            self.guardar()
        except (ErrorUsuario, ValueError) as e:
            self.mensaje.setText(str(e))
            self.mensaje.show()
            return
        self.accept()


def celda(texto: str, derecha: bool = False, dato: object = None) -> QTableWidgetItem:
    c = QTableWidgetItem(texto)
    c.setFlags(c.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if derecha:
        c.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if dato is not None:
        c.setData(Qt.ItemDataRole.UserRole, dato)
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
    t.horizontalHeader().setMinimumSectionSize(90)
    t.setShowGrid(False)
    return t


def dato_seleccionado(t: QTableWidget) -> object | None:
    fila = t.currentRow()
    if fila < 0:
        return None
    item = t.item(fila, 0)
    return item.data(Qt.ItemDataRole.UserRole) if item else None


def ajustar_columnas(t: QTableWidget, extra: int = 28) -> None:
    """Ancho según el contenido, más el margen interno que agrega el estilo."""
    t.resizeColumnsToContents()
    for col in range(t.columnCount() - 1):
        t.setColumnWidth(col, t.columnWidth(col) + extra)
