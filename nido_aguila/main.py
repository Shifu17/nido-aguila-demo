"""Arranque del programa: abre la base, pide la sesión y muestra la ventana principal."""
from __future__ import annotations

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from nido_aguila.datos.conexion import ErrorBase, abrir
from nido_aguila.recursos import ruta
from nido_aguila.ui.estilos import QSS
from nido_aguila.ui.login import pedir_sesion
from nido_aguila.ui.ventana_principal import VentanaPrincipal


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Nido Águila")
    app.setWindowIcon(QIcon(ruta("icono.png")))
    app.setStyleSheet(QSS)
    try:
        con = abrir()
    except ErrorBase as e:
        QMessageBox.critical(None, "Nido Águila", str(e))
        return 1
    try:
        # Al cerrar sesión se vuelve al login; al cerrar la ventana se sale del programa.
        while True:
            sesion = pedir_sesion(con)
            if sesion is None:
                return 0
            ventana = VentanaPrincipal(con, sesion)
            ventana.showMaximized()
            app.exec()
            if not ventana.cerrar_sesion_pedido:
                return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
