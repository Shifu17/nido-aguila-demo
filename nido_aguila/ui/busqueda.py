"""Resultados del buscador general (la caja de la barra lateral)."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from nido_aguila.servicios import buscador
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.cobro import DialogoRecibo
from nido_aguila.ui.comun import (Navegador, ajustar_columnas, aviso, barra, boton, celda, dato_seleccionado,
                                  encabezado, etiqueta, tabla)
from nido_aguila.ui.estilos import SUAVE


class PaginaBusqueda(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador) -> None:
        super().__init__()
        self.con, self.sesion, self.nav = con, sesion, nav
        self.texto = ""
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Buscar", "Jugadores, tutores y recibos: por nombre, número de jugador, teléfono o folio.")
        self.resumen = etiqueta("", "contador")
        caja.addWidget(self.resumen)
        cobrar, cuenta = boton("Cobrar", "primario"), boton("Estado de cuenta")
        jugador, recibo = boton("Ver en Jugadores"), boton("Ver recibo")
        cobrar.clicked.connect(self._cobrar)
        cuenta.clicked.connect(self._cuenta)
        jugador.clicked.connect(self._jugador)
        recibo.clicked.connect(self._recibo)
        caja.addLayout(barra(cobrar, cuenta, jugador, recibo))
        self.tabla = tabla(["Tipo", "Nombre", "Detalle", "Tutor", "Teléfono"])
        self.tabla.doubleClicked.connect(lambda _i: self._abrir())
        caja.addWidget(self.tabla, 1)

    def buscar(self, texto: str) -> None:
        self.texto = texto
        resultados = buscador.buscar(self.con, texto)
        self.tabla.setRowCount(len(resultados))
        for i, r in enumerate(resultados):
            self.tabla.setItem(i, 0, celda(buscador.TIPOS[r.tipo], dato=r, color=SUAVE))
            self.tabla.setItem(i, 1, celda(r.titulo))
            self.tabla.setItem(i, 2, celda(r.detalle, ayuda=r.detalle))
            self.tabla.setItem(i, 3, celda(r.tutor))
            self.tabla.setItem(i, 4, celda(r.telefono))
        ajustar_columnas(self.tabla, maximos={1: 240, 2: 360, 3: 220})
        if not texto.strip():
            self.resumen.setText("Escribe en la caja «Buscar» de la izquierda.")
        elif not resultados:
            self.resumen.setText(f"No se encontró nada con «{texto.strip()}».")
        else:
            n = len(resultados)
            mas = " (se muestran los primeros)" if n >= buscador.LIMITE else ""
            self.resumen.setText(f"{n} resultado{'s' if n != 1 else ''} para «{texto.strip()}»{mas}. "
                                 "Doble clic: cobrar a la familia o ver el recibo.")

    def recargar(self) -> None:
        self.buscar(self.texto)

    def _elegido(self) -> buscador.Resultado | None:
        r = dato_seleccionado(self.tabla)
        if r is None and self.tabla.rowCount() == 1:       # un solo resultado: no hace falta elegirlo
            item = self.tabla.item(0, 0)
            r = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(r, buscador.Resultado):
            aviso(self, "Primero elige un resultado de la lista.")
            return None
        return r

    def _abrir(self) -> None:
        r = self._elegido()
        if r is None:
            return
        if r.tipo == "recibo":
            self._recibo()
        else:
            self.nav.cobrar_a(r.tutor_id)

    def _cobrar(self) -> None:
        r = self._elegido()
        if r:
            self.nav.cobrar_a(r.tutor_id)

    def _cuenta(self) -> None:
        r = self._elegido()
        if r:
            self.nav.estado_de_cuenta(r.tutor_id)

    def _jugador(self) -> None:
        r = self._elegido()
        if r:
            # Un jugador se busca por su nombre; un tutor o recibo, por el tutor (muestra a todos sus hijos).
            self.nav.ver_jugador(r.titulo if r.tipo == "jugador" else r.tutor)

    def _recibo(self) -> None:
        r = self._elegido()
        if r is None:
            return
        if r.tipo != "recibo":
            aviso(self, "Elige un recibo (busca por folio, por ejemplo 0012 o 12/26).")
            return
        DialogoRecibo(self, self.con, self.sesion, r.id).exec()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.recargar()
        super().showEvent(evento)
