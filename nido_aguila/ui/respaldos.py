"""Respaldos (Ajustes → Respaldos) y actualizaciones del programa."""
from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QPlainTextEdit,
                               QProgressDialog, QVBoxLayout, QWidget)

from nido_aguila import __version__
from nido_aguila.servicios import actualizador, respaldo
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import fecha_corta
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (ajustar_columnas, aviso, barra, boton, caja_pestana, celda, confirmar,
                                  dato_seleccionado, error, etiqueta, tabla)
from nido_aguila.ui.documentos import abrir_archivo


def _tamano(n: int) -> str:
    return f"{n / 1024:,.0f} KB" if n < 1024 * 1024 else f"{n / 1024 / 1024:,.1f} MB"


def _cuando(r: respaldo.Respaldo) -> str:
    return f"{fecha_corta(r.fecha.date())} {r.fecha:%H:%M}"


def pedir_archivo(padre: QWidget | None) -> Path | None:
    archivo, _ = QFileDialog.getOpenFileName(padre, "Elige el respaldo", "", "Respaldo de Nido Águila (*.db)")
    return Path(archivo) if archivo else None


class DialogoUsb(QDialog):
    """Elegir cuál de las USB conectadas será la de respaldos."""

    def __init__(self, padre: QWidget | None, unidades: list[Path]) -> None:
        super().__init__(padre)
        self.setWindowTitle("USB de respaldos")
        self.setMinimumWidth(460)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(24, 20, 24, 20)
        caja.setSpacing(12)
        caja.addWidget(etiqueta("Elige la USB del club para los respaldos", "titulo2"))
        caja.addWidget(etiqueta("Se crea en ella la carpeta «NidoAguila respaldos». Cada vez que esté conectada "
                                "se copian ahí los respaldos. Guárdala en un lugar seguro: lleva datos "
                                "personales de jugadores y tutores.", "subtitulo"))
        self.unidad = QComboBox()
        for u in unidades:
            self.unidad.addItem(str(u), u)
        caja.addWidget(self.unidad)
        cancelar, usar = boton("Cancelar"), boton("Usar esta USB", "primario")
        cancelar.clicked.connect(self.reject)
        usar.clicked.connect(self.accept)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cancelar)
        fila.addWidget(usar)
        caja.addLayout(fila)

    def elegida(self) -> Path:
        return Path(self.unidad.currentData())


class PestanaRespaldos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion,
                 al_restaurar: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.con, self.sesion, self.al_restaurar = con, sesion, al_restaurar
        caja = caja_pestana(self)
        caja.addWidget(etiqueta(
            "El programa se respalda solo al abrirlo (si no hay respaldo del día) y al cerrarlo; se guardan los "
            f"últimos {respaldo.CONSERVAR_DIARIOS} días. Si la USB del club está conectada, los respaldos también "
            "se copian ahí: así los datos no se pierden aunque falle esta computadora.", "ayuda"))
        self.estado_usb = etiqueta("")
        caja.addWidget(self.estado_usb)
        ahora, usb, restaurar = boton("Respaldar ahora", "primario"), boton("Elegir USB…"), boton("Restaurar…")
        desde_archivo, abrir = boton("Restaurar desde un archivo…"), boton("Abrir carpeta")
        ahora.clicked.connect(self._ahora)
        usb.clicked.connect(self._usb)
        restaurar.clicked.connect(self._restaurar)
        desde_archivo.clicked.connect(self._desde_archivo)
        abrir.clicked.connect(lambda: abrir_archivo(self._carpeta()))
        restaurar.setToolTip("Regresa los datos a como estaban en el respaldo elegido de la lista")
        caja.addLayout(barra(ahora, usb, restaurar, desde_archivo, abrir))
        self.tabla = tabla(["Fecha", "Tipo", "Tamaño", "Archivo"])
        self.tabla.doubleClicked.connect(self._restaurar)
        caja.addWidget(self.tabla, 1)

        caja.addWidget(etiqueta("Versión del programa", "titulo2"))
        self.version = etiqueta(f"Nido Águila {__version__}. Al abrir, el programa revisa si hay una versión "
                                "nueva en internet y pregunta antes de instalarla.", "ayuda")
        caja.addWidget(self.version)
        buscar = boton("Buscar actualizaciones")
        buscar.clicked.connect(self._buscar)
        caja.addLayout(barra(buscar))
        self.cargar()

    def _carpeta(self) -> Path:
        c = respaldo.carpeta(self.con)
        c.mkdir(parents=True, exist_ok=True)
        return c

    def cargar(self) -> None:
        lista = respaldo.listar(self.con)
        self.tabla.setRowCount(len(lista))
        for i, r in enumerate(lista):
            self.tabla.setItem(i, 0, celda(_cuando(r), dato=r))
            self.tabla.setItem(i, 1, celda(r.tipo_texto))
            self.tabla.setItem(i, 2, celda(_tamano(r.tamano), True))
            self.tabla.setItem(i, 3, celda(r.ruta.name))
        ajustar_columnas(self.tabla)
        conectada = respaldo.usb_conectada(self.con)
        ultima = respaldo.ultima_copia_usb(self.con)
        if not respaldo.usb_configurada(self.con):
            texto = "USB de respaldos: ninguna todavía. Conecta una USB y pulsa «Elegir USB…»."
        else:
            texto = ("USB de respaldos: conectada en " + str(conectada.parent) if conectada
                     else "USB de respaldos: no está conectada")
            texto += (f" · última copia el {fecha_corta(ultima.date())} a las {ultima:%H:%M}" if ultima
                      else " · todavía sin copias")
        self.estado_usb.setText(texto)

    def _ahora(self) -> None:
        try:
            r = respaldo.respaldar_manual(self.con, self.sesion)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()
        copiado = " y en la USB" if respaldo.usb_conectada(self.con) else ""
        aviso(self, f"Respaldo hecho ({r.ruta.name}). Quedó en la carpeta de respaldos{copiado}.")

    def _usb(self) -> None:
        unidades = respaldo.unidades_extraibles()
        if not unidades:
            aviso(self, "No veo ninguna USB conectada. Conéctala, espera unos segundos e inténtalo de nuevo.")
            return
        d = DialogoUsb(self, unidades)
        if not d.exec():
            return
        try:
            destino = respaldo.marcar_usb(self.con, self.sesion, d.elegida())
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()
        aviso(self, f"Listo: los respaldos se copiarán en {destino} cada vez que la USB esté conectada.")

    def _restaurar(self) -> None:
        r = dato_seleccionado(self.tabla)
        if not isinstance(r, respaldo.Respaldo):
            aviso(self, "Primero elige un respaldo de la lista.")
            return
        self._restaurar_archivo(r.ruta, f"del {_cuando(r)}")

    def _desde_archivo(self) -> None:
        ruta = pedir_archivo(self)
        if ruta:
            self._restaurar_archivo(ruta, f"«{ruta.name}»")

    def _restaurar_archivo(self, ruta: Path, cual: str) -> None:
        if not confirmar(self, f"¿Regresar todos los datos al respaldo {cual}?\n\nLo que se capturó después de "
                               "ese respaldo deja de verse. Antes se guarda un respaldo de cómo están ahora, por "
                               "si hay que deshacerlo. Después hay que volver a iniciar sesión."):
            return
        try:
            respaldo.restaurar(self.con, self.sesion, ruta)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        aviso(self, "Datos restaurados. Vuelve a iniciar sesión.")
        if self.al_restaurar:
            self.al_restaurar()

    def _buscar(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            novedad = actualizador.buscar()
        except actualizador.ErrorActualizacion as e:
            error(self, str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        if novedad is None:
            aviso(self, f"Ya tienes la versión más reciente ({__version__}).")
            return
        ofrecer_actualizacion(self, self.con, novedad)


# --- Actualizaciones -------------------------------------------------------------------------------

class DialogoActualizacion(QDialog):
    def __init__(self, padre: QWidget | None, novedad: actualizador.Novedad) -> None:
        super().__init__(padre)
        self.setWindowTitle("Actualización disponible")
        self.setMinimumWidth(520)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(26, 22, 26, 20)
        caja.setSpacing(12)
        caja.addWidget(etiqueta(f"Hay una versión nueva: {novedad.version}", "titulo2"))
        caja.addWidget(etiqueta(f"Tienes la {__version__}. Antes de instalar se hace un respaldo de los datos; el "
                                "programa se cierra, se actualiza y se vuelve a abrir solo (tarda un minuto).",
                                "subtitulo"))
        if novedad.notas.strip():
            notas = QPlainTextEdit(novedad.notas.strip())
            notas.setReadOnly(True)
            notas.setMaximumHeight(110)
            caja.addWidget(notas)
        despues, instalar = boton("Ahora no"), boton("Instalar ahora", "primario")
        despues.clicked.connect(self.reject)
        instalar.clicked.connect(self.accept)
        instalar.setDefault(True)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(despues)
        fila.addWidget(instalar)
        caja.addLayout(fila)


def instalar_actualizacion(padre: QWidget | None, con: sqlite3.Connection, novedad: actualizador.Novedad) -> bool:
    """Respaldo, descarga con barra de avance, y abre el instalador. True si hay que cerrar el programa."""
    try:
        respaldo.crear(con, "antes-de-actualizar")
    except ErrorUsuario as e:
        error(padre, f"{e}\n\nNo se instaló la actualización.")
        return False
    barra_avance = QProgressDialog("Descargando la actualización…", "Cancelar", 0, 100, padre)
    barra_avance.setWindowTitle("Actualización")
    barra_avance.setWindowModality(Qt.WindowModality.WindowModal)
    barra_avance.setMinimumDuration(0)
    barra_avance.setValue(0)

    class Cancelado(Exception):
        pass

    def avance(llevamos: int, total: int) -> None:
        if total:
            barra_avance.setValue(min(99, llevamos * 100 // total))
        QApplication.processEvents()
        if barra_avance.wasCanceled():
            raise Cancelado

    try:
        ruta = actualizador.descargar(novedad, actualizador.carpeta_descargas(), avance)
        actualizador.instalar(ruta)
    except Cancelado:
        return False
    except actualizador.ErrorActualizacion as e:
        error(padre, str(e))
        return False
    finally:
        barra_avance.close()
    return True


def ofrecer_actualizacion(padre: QWidget | None, con: sqlite3.Connection, novedad: actualizador.Novedad) -> None:
    if DialogoActualizacion(padre, novedad).exec() and instalar_actualizacion(padre, con, novedad):
        app = QApplication.instance()
        if app is not None:
            app.quit()


class BuscadorActualizaciones:
    """Busca y descarga la versión nueva en otro hilo, sin preguntar ni trabar el programa.

    No avisa nada: el instalador queda en `actualizador.carpeta_descargas()` y main.py lo instala al
    cerrar el programa (o al abrirlo, si no se alcanzó)."""

    def __init__(self, carpeta: Path | None = None) -> None:
        self.carpeta = carpeta or actualizador.carpeta_descargas()

    def iniciar(self) -> threading.Thread:
        hilo = threading.Thread(target=self.descargar, daemon=True)
        hilo.start()
        return hilo

    def descargar(self) -> Path | None:
        try:
            return actualizador.descargar_si_hay(self.carpeta)
        except (actualizador.ErrorActualizacion, OSError):
            return None                             # sin internet o sin espacio: se revisa la próxima vez
