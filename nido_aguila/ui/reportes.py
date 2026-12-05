"""Reportes: elegir el reporte y sus fechas, verlo en pantalla y guardarlo en Excel o PDF."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QHeaderView, QTabWidget, QVBoxLayout, QWidget

from nido_aguila.recursos import ruta as recurso
from nido_aguila.servicios import ajustes, reportes, usuarios
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (CampoFecha, ajustar_columnas, boton, caja_pestana, celda, encabezado, error,
                                  etiqueta, tabla)
from nido_aguila.ui.documentos import abrir_archivo, guardar_pdf

DERECHA = {"dinero", "entero", "porcentaje"}
DESCRIPCIONES = {
    "ingresos": "Lo cobrado con recibo en esas fechas: por concepto, forma de pago, día y cada recibo.",
    "morosos": "Familias con pagos vencidos a esa fecha y el detalle de cada cargo.",
    "becados": "Becas vigentes en el mes y los descuentos (becas y hermanos) de sus mensualidades.",
    "altas_bajas": "Jugadores inscritos, dados de baja y reinscritos en esas fechas.",
    "corte": "Lo cobrado en el día por forma de pago y por quién cobró, con cada folio.",
}


class _Cifra(QFrame):
    def __init__(self, titulo: str, valor: str) -> None:
        super().__init__()
        self.setObjectName("tarjeta")
        caja = QVBoxLayout(self)
        caja.setContentsMargins(16, 10, 16, 10)
        caja.setSpacing(0)
        caja.addWidget(etiqueta(titulo, "contador"))
        v = etiqueta(valor, "cifra")
        v.setWordWrap(False)
        caja.addWidget(v)


class _Pestana(QWidget):
    """Una tabla del reporte."""

    def __init__(self, t: reportes.Tabla) -> None:
        super().__init__()
        caja = caja_pestana(self)
        self.tabla = tabla([c.nombre for c in t.columnas])
        filas = list(t.filas) + ([t.total] if t.total is not None else [])
        self.tabla.setRowCount(len(filas))
        for i, fila in enumerate(filas):
            es_total = t.total is not None and i == len(filas) - 1
            for j, (c, valor) in enumerate(zip(t.columnas, fila)):
                texto = reportes.celda_texto(valor, c.tipo)
                item = celda(texto, c.tipo in DERECHA, ayuda=texto if len(texto) > 30 else "")
                if es_total:
                    letra = item.font()
                    letra.setBold(True)
                    item.setFont(letra)
                self.tabla.setItem(i, j, item)
        for j, c in enumerate(t.columnas):
            encabezado_col = self.tabla.horizontalHeaderItem(j)
            if encabezado_col is not None and c.tipo in DERECHA:
                encabezado_col.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        ajustar_columnas(self.tabla)
        # La columna de texto más larga (jugadores, conceptos…) toma el espacio que sobra y se corta con «…»;
        # así las cifras de la derecha siempre se ven.
        cabecera = self.tabla.horizontalHeader()
        cabecera.setStretchLastSection(False)
        textos = [j for j, c in enumerate(t.columnas) if c.tipo == "texto"]
        if textos:
            larga = max(textos, key=lambda j: (self.tabla.columnWidth(j), -j))
            cabecera.setSectionResizeMode(larga, QHeaderView.ResizeMode.Stretch)
        else:
            cabecera.setStretchLastSection(True)
        if not t.filas:
            caja.addWidget(etiqueta("Sin datos en este periodo.", "ayuda"))
        caja.addWidget(self.tabla, 1)
        if t.nota:
            caja.addWidget(etiqueta(t.nota, "ayuda"))


class PaginaReportes(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.setObjectName("pagina")
        self.con, self.sesion = con, sesion
        self.reporte: reportes.Reporte | None = None
        caja = QVBoxLayout(self)
        encabezado(caja, "Reportes", "Elige el reporte y las fechas; se puede guardar en Excel o en PDF para "
                   "imprimirlo." if sesion.es_admin else "Tu corte de caja del día, para entregar el efectivo.")

        self.tipo = QComboBox()
        for clave, nombre in reportes.REPORTES.items():
            if sesion.es_admin or clave == "corte":
                self.tipo.addItem(nombre, clave)
        hoy_ = hoy()
        self.desde, self.hasta = CampoFecha(hoy_.replace(day=1)), CampoFecha(hoy_)
        self.al, self.dia = CampoFecha(hoy_), CampoFecha(hoy_)
        self.mes = QComboBox()
        actual = cg.periodo_de(hoy_)
        for p in reversed(cg.meses(f"{hoy_.year - 1}-01", cg.sumar_meses(actual, 1))):
            self.mes.addItem(cg.periodo_texto(p).capitalize(), p)
        self.mes.setCurrentIndex(max(0, self.mes.findData(actual)))
        self.usuario = QComboBox()
        self.usuario.addItem("Todos", None)
        for u in usuarios.listar_usuarios(con):
            self.usuario.addItem(u.nombre, u.id)

        fila = QHBoxLayout()
        fila.setSpacing(8)
        self.campos: dict[str, list[QWidget]] = {}
        def campo(texto: str, w: QWidget, *claves: str) -> None:
            e = etiqueta(texto)
            fila.addWidget(e)
            fila.addWidget(w)
            for clave in claves:
                self.campos.setdefault(clave, []).extend([e, w])
        campo("Reporte", self.tipo)
        campo("Del", self.desde, "ingresos", "altas_bajas")
        campo("al", self.hasta, "ingresos", "altas_bajas")
        campo("Al día", self.al, "morosos")
        campo("Mes", self.mes, "becados")
        campo("Día", self.dia, "corte")
        if sesion.es_admin:
            campo("Cobró", self.usuario, "corte")
        self.otros = [w for ws in self.campos.values() for w in ws]
        ver = boton("Ver reporte", "primario")
        ver.clicked.connect(self.cargar)
        for f in (self.desde, self.hasta, self.al, self.dia):
            f.returnPressed.connect(self.cargar)
        fila.addWidget(ver)
        fila.addStretch()
        caja.addLayout(fila)
        acciones = QHBoxLayout()
        self.descripcion = etiqueta("", "ayuda")
        acciones.addWidget(self.descripcion, 1)
        self.excel, self.pdf, carpeta = boton("Guardar en Excel"), boton("Guardar PDF"), boton("Abrir carpeta")
        self.excel.clicked.connect(self._excel)
        self.pdf.clicked.connect(self._pdf)
        carpeta.clicked.connect(lambda: abrir_archivo(self._carpeta(crear=True)))
        carpeta.setToolTip("Donde se guardan los reportes")
        for b in (self.excel, self.pdf, carpeta):
            acciones.addWidget(b)
        caja.addLayout(acciones)

        self.cifras = QHBoxLayout()
        self.cifras.setSpacing(12)
        caja.addLayout(self.cifras)
        self.tablas = QTabWidget()
        caja.addWidget(self.tablas, 1)
        self.estado = etiqueta("", "ayuda")
        caja.addWidget(self.estado)

        self.tipo.currentIndexChanged.connect(self._cambio_tipo)
        self.mes.currentIndexChanged.connect(self.cargar)
        self.usuario.currentIndexChanged.connect(self.cargar)
        self._cambio_tipo()

    def clave(self) -> str:
        return str(self.tipo.currentData())

    def _cambio_tipo(self) -> None:
        clave = self.clave()
        visibles = self.campos.get(clave, [])
        for w in self.otros:                  # primero se ocultan: si no, por un momento la fila no cabe
            if w not in visibles:
                w.hide()
        for w in visibles:
            w.show()
        self.descripcion.setText(DESCRIPCIONES[clave])
        self.cargar()

    def _generar(self) -> reportes.Reporte:
        clave = self.clave()
        if clave == "ingresos":
            return reportes.ingresos(self.con, self.sesion, self.desde.fecha("la fecha inicial"),
                                     self.hasta.fecha("la fecha final"))
        if clave == "altas_bajas":
            return reportes.altas_bajas(self.con, self.sesion, self.desde.fecha("la fecha inicial"),
                                        self.hasta.fecha("la fecha final"))
        if clave == "morosos":
            return reportes.morosos(self.con, self.sesion, self.al.fecha())
        if clave == "becados":
            return reportes.becados(self.con, self.sesion, str(self.mes.currentData()))
        usuario = self.usuario.currentData() if self.sesion.es_admin else None
        return reportes.corte_de_caja(self.con, self.sesion, self.dia.fecha("el día"), usuario)

    def cargar(self) -> None:
        try:
            self.reporte = self._generar()
        except (ErrorUsuario, ValueError) as e:
            self.reporte = None
            self.estado.setText("")
            self._mostrar()
            error(self, str(e))
            return
        self.estado.setText("")
        self._mostrar()

    def _mostrar(self) -> None:
        while self.cifras.count():
            item = self.cifras.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                w.deleteLater()
        actual = self.tablas.currentIndex()
        while self.tablas.count():
            w = self.tablas.widget(0)
            self.tablas.removeTab(0)
            if w is not None:
                w.deleteLater()
        r = self.reporte
        self.excel.setEnabled(r is not None)
        self.pdf.setEnabled(r is not None)
        if r is None:
            return
        for titulo, valor in r.cifras:
            self.cifras.addWidget(_Cifra(titulo, valor))
        self.cifras.addStretch()
        for t in r.tablas:
            self.tablas.addTab(_Pestana(t), f"{t.titulo} ({len(t.filas)})")
        if 0 <= actual < self.tablas.count():
            self.tablas.setCurrentIndex(actual)

    # --- Guardar ---------------------------------------------------------------------

    def _carpeta(self, crear: bool = False) -> Path:
        carpeta = ajustes.carpeta_de(self.con) / "reportes"
        if crear:
            carpeta.mkdir(parents=True, exist_ok=True)
        return carpeta

    def ruta(self, extension: str) -> Path:
        assert self.reporte is not None
        return self._carpeta() / f"{self.reporte.nombre_archivo()}.{extension}"

    def _guardado(self, ruta: Path) -> None:
        self.estado.setText(f"Guardado en {ruta}")
        abrir_archivo(ruta)

    def _excel(self) -> None:
        if self.reporte is None:
            return
        try:
            ruta = reportes.exportar_excel(self.reporte, ajustes.leer_general(self.con).club_nombre, self.ruta("xlsx"))
        except OSError as e:
            error(self, f"No se pudo guardar el Excel (¿está abierto en otro programa?).\n\n{e}")
            return
        self._guardado(ruta)

    def _pdf(self) -> None:
        if self.reporte is None:
            return
        html = reportes.html_reporte(self.reporte, ajustes.leer_general(self.con),
                                     ajustes.ruta_logo(self.con) or Path(recurso("icono.png")))
        ancho = max(len(t.columnas) for t in self.reporte.tablas)
        try:
            ruta = guardar_pdf(html, self.ruta("pdf"), margen_mm=12, horizontal=ancho > 6)
        except OSError as e:
            error(self, f"No se pudo guardar el PDF (¿está abierto en otro programa?).\n\n{e}")
            return
        self._guardado(ruta)

