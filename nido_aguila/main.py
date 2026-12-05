"""Arranque del programa: abre la base, pide la sesión y muestra la ventana principal."""
from __future__ import annotations

import os
import sqlite3
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from nido_aguila.datos.conexion import ErrorBase, abrir
from nido_aguila.recursos import ruta
from nido_aguila.ui.estilos import QSS
from nido_aguila.servicios import actualizador, respaldo
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.ui.login import pedir_sesion
from nido_aguila.ui.respaldos import BuscadorActualizaciones, ofrecer_actualizacion
from nido_aguila.ui.ventana_principal import VentanaPrincipal


# El instalador espera a que no exista esta marca (programa abierto) antes de reemplazar los archivos.
MARCA_EN_USO = "NidoAguilaEnUso"


def _marcar_en_uso() -> object | None:
    if sys.platform != "win32":
        return None
    import ctypes
    return ctypes.windll.kernel32.CreateMutexW(None, False, MARCA_EN_USO)


def main() -> int:
    marca = _marcar_en_uso()  # noqa: F841 (vive mientras el programa esté abierto)
    app = QApplication(sys.argv)
    app.setApplicationName("Nido Águila")
    app.setWindowIcon(QIcon(ruta("icono.png")))
    app.setStyleSheet(QSS)
    try:
        con = abrir()
    except ErrorBase as e:
        QMessageBox.critical(None, "Nido Águila", str(e))
        return 1
    _respaldo(con)
    buscador = BuscadorActualizaciones()
    try:
        # Al cerrar sesión se vuelve al login; al cerrar la ventana se sale del programa.
        while True:
            sesion = pedir_sesion(con)
            if sesion is None:
                return 0
            ventana = VentanaPrincipal(con, sesion)
            ventana.showMaximized()
            if actualizador.es_programa_instalado() and not os.environ.get("NIDO_SIN_ACTUALIZAR"):
                buscador.encontrada.connect(lambda n, v=ventana: ofrecer_actualizacion(v, con, n))
                buscador.iniciar()
            app.exec()
            if not ventana.cerrar_sesion_pedido:
                return 0
    finally:
        _respaldo(con, al_cerrar=True)
        con.close()


def _respaldo(con: sqlite3.Connection, al_cerrar: bool = False) -> None:
    """El respaldo automático nunca impide abrir ni cerrar el programa: si falla, solo avisa."""
    try:
        respaldo.automatico(con, al_cerrar)
    except ErrorUsuario as e:
        QMessageBox.warning(None, "Nido Águila", f"{e}\n\nRevisa el espacio en disco. Tus datos no se tocaron.")


if __name__ == "__main__":
    sys.exit(main())
