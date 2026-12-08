"""Arranque del programa: abre la base, pide la sesión y muestra la ventana principal."""
from __future__ import annotations

import os
import sqlite3
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from nido_aguila import __version__
from nido_aguila.datos.conexion import ErrorBase, abrir, transaccion
from nido_aguila.recursos import ruta
from nido_aguila.ui.estilos import QSS
from nido_aguila.servicios import actualizador, respaldo
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.ui.login import pedir_sesion
from nido_aguila.ui.respaldos import BuscadorActualizaciones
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
    actualizar = actualizador.es_programa_instalado() and not os.environ.get("NIDO_SIN_ACTUALIZAR")
    if actualizar and instalar_pendiente(con, abrir_despues=True):
        con.close()                 # se quedó una actualización descargada: se instala y se reabre sola
        return 0
    _respaldo(con)
    if actualizar:
        BuscadorActualizaciones().iniciar()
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
        _respaldo(con, al_cerrar=True)
        if actualizar:
            instalar_pendiente(con, abrir_despues=False)
        con.close()


def instalar_pendiente(con: sqlite3.Connection, abrir_despues: bool) -> bool:
    """Si hay un instalador nuevo ya descargado y revisado, respalda y lo abre. True si se abrió.

    Sin respaldo no se actualiza (se intenta la próxima vez). Nunca impide abrir ni cerrar el programa.
    Al abrir se intenta una sola vez por instalador: si esa instalación falló, el programa se reabriría
    y volvería a intentarlo sin fin; entonces se espera al cierre, que no reabre el programa."""
    if actualizador.instalador_abierto is not None:
        return False                # ya se abrió uno en esta sesión (por ejemplo, desde Ajustes)
    hay = actualizador.pendiente(actualizador.carpeta_descargas())
    if hay is None:
        return False
    version, instalador = hay
    intento = actualizador.marca_intento(instalador)
    if abrir_despues and intento.exists():
        return False
    try:
        respaldo.crear(con, "antes-de-actualizar")
        if abrir_despues:
            intento.touch()
        actualizador.instalar(instalador, abrir_despues)
    except (ErrorUsuario, actualizador.ErrorActualizacion, OSError):
        return False
    try:
        with transaccion(con):
            registrar(con, None, "actualización automática", f"{__version__} → {version}")
    except sqlite3.Error:
        pass                        # la bitácora no detiene la actualización ya iniciada
    return True


def _respaldo(con: sqlite3.Connection, al_cerrar: bool = False) -> None:
    """El respaldo automático nunca impide abrir ni cerrar el programa: si falla, solo avisa."""
    try:
        respaldo.automatico(con, al_cerrar)
    except ErrorUsuario as e:
        QMessageBox.warning(None, "Nido Águila", f"{e}\n\nRevisa el espacio en disco. Tus datos no se tocaron.")


if __name__ == "__main__":
    sys.exit(main())
