"""Arranque del programa: abre la base de datos y muestra la ventana principal."""
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from nido_aguila.datos.conexion import ErrorBase, abrir
from nido_aguila.ui.ventana_principal import VentanaPrincipal


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Nido Águila")
    try:
        con = abrir()
    except ErrorBase as e:
        QMessageBox.critical(None, "Nido Águila", str(e))
        return 1
    ventana = VentanaPrincipal()
    ventana.show()
    codigo = app.exec()
    con.close()
    return codigo


if __name__ == "__main__":
    sys.exit(main())
