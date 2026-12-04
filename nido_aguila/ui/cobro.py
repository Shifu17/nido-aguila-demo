"""Pantalla de Cobro: cobrar a un tutor lo de todos sus hijos (completo o en abonos) y consultar los recibos."""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QScrollArea,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from nido_aguila.recursos import ruta
from nido_aguila.servicios import ajustes, cobros, recibos
from nido_aguila.servicios.cargos import Cargo
from nido_aguila.servicios.dinero import a_centavos, formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import fecha_corta, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (CampoDinero, CampoFecha, Formulario, ajustar_columnas, aviso, barra, boton,
                                  caja_pestana, celda, confirmar, dato_seleccionado, encabezado, error, etiqueta,
                                  tabla)
from nido_aguila.ui.documentos import abrir_archivo, guardar_recibo_pdf, imprimir_recibo, vista_recibo
from nido_aguila.ui.estilos import ROJO, SUAVE, VERDE
from nido_aguila.ui.jugadores import SelectorTutor


def _leer_monto(texto: str) -> int:
    """Importe escrito por el usuario; vacío vale 0. Lanza ValueError si no es válido."""
    return a_centavos(texto) if texto.strip() else 0


# --- Recibo en pantalla ------------------------------------------------------------------

class DialogoRecibo(QDialog):
    """Vista previa de la hoja carta con las dos copias, para imprimirla o guardarla en PDF."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, pago_id: int,
                 nuevo: bool = False) -> None:
        super().__init__(padre)
        self.con, self.sesion, self.nuevo = con, sesion, nuevo
        self.recibo = cobros.obtener_recibo(con, pago_id)
        logo = ajustes.ruta_logo(con) or Path(ruta("icono.png"))
        self.htmls = recibos.htmls_recibo(ajustes.leer_general(con), self.recibo, logo)
        self.setWindowTitle(f"Recibo {self.recibo.folio}")
        self.resize(860, 760)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 16)
        if nuevo:
            caja.addWidget(etiqueta(f"Cobro registrado con el folio {self.recibo.folio}. Imprime la hoja: la parte "
                                    "de arriba es para el tutor y la de abajo para el archivo del club.", "exito"))
        elif self.recibo.cancelado:
            caja.addWidget(etiqueta(f"Este recibo está cancelado: {self.recibo.motivo_cancelacion}", "error"))
        hoja = QLabel()
        hoja.setPixmap(QPixmap.fromImage(vista_recibo(self.htmls, 780)))
        hoja.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        hoja.setStyleSheet("background: #e3e8ef; padding: 12px;")
        desplazable = QScrollArea()
        desplazable.setStyleSheet("QScrollArea { border: 1px solid #dde2ea; }")
        desplazable.setWidget(hoja)
        desplazable.setWidgetResizable(True)
        caja.addWidget(desplazable, 1)
        imprimir, pdf, cerrar = boton("Imprimir…", "primario"), boton("Guardar PDF"), boton("Cerrar")
        imprimir.clicked.connect(self._imprimir)
        pdf.clicked.connect(self._pdf)
        cerrar.clicked.connect(self.accept)
        fila = barra(imprimir, pdf)
        fila.addWidget(cerrar)
        caja.addLayout(fila)

    def _reimpresion(self) -> None:
        if not self.nuevo:
            cobros.registrar_reimpresion(self.con, self.sesion, self.recibo.id)

    def _imprimir(self) -> None:
        if imprimir_recibo(self, self.htmls):
            self._reimpresion()

    def ruta_pdf(self) -> Path:
        return ajustes.carpeta_de(self.con) / "recibos" / f"recibo_{self.recibo.folio.replace('/', '-')}.pdf"

    def _pdf(self) -> None:
        try:
            ruta_pdf = guardar_recibo_pdf(self.htmls, self.ruta_pdf())
        except OSError as e:
            error(self, f"No se pudo guardar el PDF (¿está abierto en otro programa?).\n\n{e}")
            return
        self._reimpresion()
        abrir_archivo(ruta_pdf)


# --- Cobrar ------------------------------------------------------------------------------

class PestanaCobrar(QWidget):
    COL_PAGAR = 4

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.adeudos: list[Cargo] = []
        self._ocupado = False
        caja = caja_pestana(self)

        self.tutor = SelectorTutor(con)
        self.adeudo = etiqueta("", "titulo2")
        self.adeudo.setWordWrap(False)
        fila = QHBoxLayout()
        fila.addWidget(etiqueta("Tutor"))
        fila.addWidget(self.tutor)
        fila.addStretch()
        fila.addWidget(self.adeudo)
        caja.addLayout(fila)
        caja.addWidget(etiqueta("Marca lo que se va a pagar. Para un abono, cambia el importe de «A pagar», o "
                                "escribe cuánto entrega el tutor y usa «Repartir»: se aplica primero a lo más "
                                "antiguo.", "ayuda"))

        todo, nada = boton("Marcar todo"), boton("Quitar todo")
        todo.clicked.connect(lambda: self._marcar_todo(True))
        nada.clicked.connect(lambda: self._marcar_todo(False))
        self.monto_repartir = CampoDinero()
        self.monto_repartir.setText("")
        self.monto_repartir.setFixedWidth(120)
        repartir = boton("Repartir")
        repartir.clicked.connect(self._repartir)
        fila = barra(todo, nada)
        fila.addSpacing(24)
        fila.insertWidget(fila.count() - 1, etiqueta("Entrega"))
        fila.insertWidget(fila.count() - 1, self.monto_repartir)
        fila.insertWidget(fila.count() - 1, repartir)
        caja.addLayout(fila)

        self.tabla = tabla(["Jugador", "Concepto", "Vence", "Saldo", "A pagar"])
        self.tabla.horizontalHeader().setStretchLastSection(False)
        self.tabla.verticalHeader().setDefaultSectionSize(40)
        self.tabla.itemChanged.connect(self._marcado)
        caja.addWidget(self.tabla, 1)

        panel = QWidget()
        panel.setObjectName("tarjeta")
        fila = QHBoxLayout(panel)
        fila.setContentsMargins(16, 12, 16, 12)
        fila.setSpacing(10)
        self.metodo = QComboBox()
        for clave, texto in cobros.METODOS.items():
            self.metodo.addItem(texto, clave)
        self.referencia = QLineEdit()
        self.referencia.setPlaceholderText("Referencia o banco")
        self.referencia.setFixedWidth(180)
        self.recibido = CampoDinero()
        self.recibido.setText("")
        self.recibido.setFixedWidth(120)
        self.cambio = etiqueta("", "contador")
        self.cambio.setWordWrap(False)
        self.total = etiqueta("", "titulo2")
        self.total.setWordWrap(False)
        self.cobrar = boton("Cobrar", "primario")
        self.cobrar.clicked.connect(self._cobrar)
        for w in (etiqueta("Forma de pago"), self.metodo, self.referencia, etiqueta("Recibí"), self.recibido,
                  self.cambio):
            fila.addWidget(w)
        fila.addStretch()
        fila.addWidget(self.total)
        fila.addWidget(self.cobrar)
        caja.addWidget(panel)

        self.metodo.currentIndexChanged.connect(self._metodo)
        self.recibido.textChanged.connect(self._totales)
        # Elegir de la lista también cambia el texto: una sola señal evita cargar dos veces.
        self.tutor.editTextChanged.connect(lambda _t: self.cargar())
        self._metodo()
        self.cargar()

    # --- Tabla ---

    def cargar(self) -> None:
        tutor_id = self.tutor.tutor_id()
        self.adeudos = cobros.adeudos_de_tutor(self.con, tutor_id) if tutor_id else []
        self._ocupado = True
        self.tabla.setRowCount(0)          # quita los campos de la carga anterior
        self.tabla.setRowCount(len(self.adeudos))
        for i, c in enumerate(self.adeudos):
            vencido = c.estado() == "vencido"
            marca = celda(f"{c.jugador}", dato=c)
            marca.setFlags(marca.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            marca.setCheckState(Qt.CheckState.Unchecked)
            self.tabla.setItem(i, 0, marca)
            detalle = c.descripcion + (f" (abonado {formato(c.abonado)})" if c.abonado else "")
            self.tabla.setItem(i, 1, celda(detalle, ayuda=c.motivo_descuento or ""))
            self.tabla.setItem(i, 2, celda(fecha_corta(c.vence), color=ROJO if vencido else ""))
            self.tabla.setItem(i, 3, celda(formato(c.saldo), derecha=True, color=ROJO if vencido else ""))
            campo = CampoDinero()
            campo.setText("")
            campo.textEdited.connect(lambda _t, fila=i: self._editado(fila))
            self.tabla.setCellWidget(i, self.COL_PAGAR, campo)
        self._ocupado = False
        ajustar_columnas(self.tabla, maximos={0: 260, 1: 360})
        self.tabla.setColumnWidth(self.COL_PAGAR, 150)
        if tutor_id:
            total = sum(c.saldo for c in self.adeudos)
            self.adeudo.setText(f"Debe {formato(total)}" if total else "Sin adeudos")
        else:
            self.adeudo.setText("")
        self.monto_repartir.setText("")
        self._totales()

    def campo(self, fila: int) -> QLineEdit:
        w = self.tabla.cellWidget(fila, self.COL_PAGAR)
        assert isinstance(w, QLineEdit)
        return w

    def _marca(self, fila: int) -> QTableWidgetItem:
        item = self.tabla.item(fila, 0)
        assert item is not None
        return item

    def _poner(self, fila: int, monto: int) -> None:
        self._ocupado = True
        self._marca(fila).setCheckState(Qt.CheckState.Checked if monto else Qt.CheckState.Unchecked)
        self.campo(fila).setText(formato(monto) if monto else "")
        self._ocupado = False

    def _marcado(self, item: QTableWidgetItem) -> None:
        if self._ocupado or item.column() != 0:
            return
        fila = item.row()
        marcado = item.checkState() == Qt.CheckState.Checked
        self._poner(fila, self.adeudos[fila].saldo if marcado else 0)
        self._totales()

    def _editado(self, fila: int) -> None:
        try:
            monto = _leer_monto(self.campo(fila).text())
        except ValueError:
            monto = 1          # se escribió algo: queda marcado y el error se avisa al cobrar
        self._ocupado = True
        self._marca(fila).setCheckState(Qt.CheckState.Checked if monto else Qt.CheckState.Unchecked)
        self._ocupado = False
        self._totales()

    def _marcar_todo(self, marcar: bool) -> None:
        for i, c in enumerate(self.adeudos):
            self._poner(i, c.saldo if marcar else 0)
        self._totales()

    def _repartir(self) -> None:
        try:
            monto = _leer_monto(self.monto_repartir.text())
        except ValueError as e:
            error(self, str(e))
            return
        if not monto:
            aviso(self, "Escribe cuánto entrega el tutor.")
            return
        reparto = cobros.repartir(self.adeudos, monto)
        for i, c in enumerate(self.adeudos):
            self._poner(i, reparto.get(c.id, 0))
        sobra = monto - sum(reparto.values())
        if self.metodo.currentData() == "efectivo":
            self.recibido.setText(formato(monto))
        self._totales()
        if sobra > 0:
            aviso(self, f"Lo que entrega es más de lo que debe: se marcó todo y sobran {formato(sobra)}.")

    # --- Pago ---

    def leer(self) -> dict[int, int]:
        """{cargo_id: centavos} de lo marcado. Lanza ErrorUsuario/ValueError con el problema."""
        abonos: dict[int, int] = {}
        for i, c in enumerate(self.adeudos):
            if self._marca(i).checkState() != Qt.CheckState.Checked:
                continue
            try:
                monto = _leer_monto(self.campo(i).text())
            except ValueError as e:
                raise ErrorUsuario(f"{c.jugador} — {c.descripcion}: {e}") from None
            if not 0 < monto <= c.saldo:
                raise ErrorUsuario(f"{c.jugador} — {c.descripcion}: escribe de $0.01 a {formato(c.saldo)}.")
            abonos[c.id] = monto
        return abonos

    def _suma(self) -> int | None:
        try:
            return sum(_leer_monto(self.campo(i).text()) for i in range(len(self.adeudos))
                       if self._marca(i).checkState() == Qt.CheckState.Checked)
        except ValueError:
            return None

    def _metodo(self) -> None:
        efectivo = self.metodo.currentData() == "efectivo"
        self.referencia.setEnabled(not efectivo)
        self.recibido.setEnabled(efectivo)
        if efectivo:
            self.referencia.clear()
        else:
            self.recibido.setText("")
        self._totales()

    def _totales(self) -> None:
        total = self._suma()
        self.total.setText("Total: revisa los importes" if total is None else f"Total: {formato(total)}")
        self.cobrar.setText(f"Cobrar {formato(total)}" if total else "Cobrar")
        self.cobrar.setEnabled(bool(total))
        self.cambio.setText("")
        if total and self.recibido.isEnabled():
            try:
                recibido = _leer_monto(self.recibido.text())
            except ValueError:
                return
            if recibido >= total:
                self.cambio.setText(f"Cambio: {formato(recibido - total)}")
            elif recibido:
                self.cambio.setText(f"Faltan {formato(total - recibido)}")

    def _cobrar(self) -> None:
        tutor_id = self.tutor.tutor_id()
        if tutor_id is None:
            aviso(self, "Primero elige al tutor.")
            return
        try:
            abonos = self.leer()
            if not abonos:
                raise ErrorUsuario("Marca qué se va a pagar.")
            total = sum(abonos.values())
            cambio = 0
            if self.metodo.currentData() == "efectivo" and self.recibido.text().strip():
                recibido = _leer_monto(self.recibido.text())
                if recibido < total:
                    raise ErrorUsuario(f"Lo recibido ({formato(recibido)}) es menos que el total ({formato(total)}).")
                cambio = recibido - total
        except (ErrorUsuario, ValueError) as e:
            error(self, str(e))
            return
        tutor = self.tutor.currentText().split(" · ")[0]
        mensaje = (f"¿Registrar el cobro de {formato(total)} a {tutor}?\n\n"
                   f"{len(abonos)} concepto{'s' if len(abonos) != 1 else ''} · {self.metodo.currentText()}")
        if cambio:
            mensaje += f"\nCambio: {formato(cambio)}"
        if not confirmar(self, mensaje):
            return
        try:
            pago_id = cobros.cobrar(self.con, self.sesion, tutor_id, abonos, self.metodo.currentData(),
                                    self.referencia.text())
        except ErrorUsuario as e:
            error(self, str(e))
            self.cargar()
            return
        self.referencia.clear()
        self.recibido.setText("")
        self.cargar()
        self.mostrar_recibo(pago_id)

    def mostrar_recibo(self, pago_id: int) -> None:
        DialogoRecibo(self, self.con, self.sesion, pago_id, nuevo=True).exec()


# --- Recibos -----------------------------------------------------------------------------

class DialogoCancelarRecibo(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 recibo: cobros.Recibo) -> None:
        super().__init__(padre, f"Cancelar el recibo {recibo.folio}")
        self.con, self.sesion, self.recibo = con, sesion, recibo
        self.formulario.addRow("Recibo", etiqueta(f"{recibo.folio} · {fecha_corta(recibo.fecha)} · "
                                                  f"{formato(recibo.total)}"))
        self.formulario.addRow("Tutor", etiqueta(recibo.tutor))
        self.motivo = QLineEdit()
        self.motivo.setPlaceholderText("Por ejemplo: se cobró dos veces, error en el importe")
        self.formulario.addRow("Motivo", self.motivo)
        self.formulario.addRow(etiqueta("Lo que se pagó con este recibo vuelve a quedar pendiente. El folio no se "
                                        "borra ni se vuelve a usar: queda marcado como cancelado.", "ayuda"))
        self.boton_guardar.setText("Cancelar recibo")
        self.boton_guardar.setObjectName("peligro")
        estilo = self.boton_guardar.style()
        estilo.unpolish(self.boton_guardar)      # el estilo ya se había aplicado con el nombre anterior
        estilo.polish(self.boton_guardar)
        cancelar = self.botones.button(QDialogButtonBox.StandardButton.Cancel)
        assert cancelar is not None
        cancelar.setText("Volver")

    def guardar(self) -> bool | None:
        cobros.cancelar_recibo(self.con, self.sesion, self.recibo.id, self.motivo.text())
        return None


class PestanaRecibos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        self.buscar = QLineEdit()
        self.buscar.setPlaceholderText("Folio, tutor o jugador")
        self.buscar.setClearButtonEnabled(True)
        self.buscar.setMinimumWidth(260)
        inicio = hoy().replace(day=1)
        self.desde, self.hasta = CampoFecha(inicio), CampoFecha(hoy())
        self.cancelados = QCheckBox("Mostrar cancelados")
        self.cancelados.setChecked(True)
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila = QHBoxLayout()
        for w in (self.buscar, etiqueta("Del"), self.desde, etiqueta("al"), self.hasta, self.cancelados):
            fila.addWidget(w)
        fila.addStretch()
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        ver = boton("Ver / reimprimir", "primario")
        ver.clicked.connect(self._ver)
        botones: list[QWidget] = [ver]
        if sesion.es_admin:
            cancelar = boton("Cancelar recibo", "peligro")
            cancelar.clicked.connect(self._cancelar)
            botones.append(cancelar)
        caja.addLayout(barra(*botones))
        self.tabla = tabla(["Folio", "Fecha", "Tutor", "Jugadores", "Forma de pago", "Total", "Cobró", "Estado"])
        self.tabla.doubleClicked.connect(lambda _i: self._ver())
        caja.addWidget(self.tabla, 1)
        self.buscar.textChanged.connect(self.cargar)
        self.desde.textChanged.connect(self.cargar)
        self.hasta.textChanged.connect(self.cargar)
        self.cancelados.toggled.connect(self.cargar)
        self.cargar()

    def _fecha(self, campo: CampoFecha) -> date | None:
        """None si está vacía; lanza ValueError mientras se escribe una fecha incompleta."""
        return None if campo.vacia() else campo.fecha()

    def cargar(self) -> None:
        try:
            desde, hasta = self._fecha(self.desde), self._fecha(self.hasta)
        except ValueError:
            self.resumen.setText("Escribe las fechas completas (dd/mm/aaaa)")
            return
        lista = cobros.buscar_recibos(self.con, self.buscar.text(), desde, hasta,
                                      incluir_cancelados=self.cancelados.isChecked())
        self.tabla.setRowCount(len(lista))
        for i, r in enumerate(lista):
            gris = SUAVE if r.cancelado else ""
            self.tabla.setItem(i, 0, celda(r.folio, dato=r, color=gris))
            self.tabla.setItem(i, 1, celda(f"{fecha_corta(r.fecha)} {r.fecha[11:16]}", color=gris))
            self.tabla.setItem(i, 2, celda(r.tutor, color=gris))
            self.tabla.setItem(i, 3, celda(", ".join(n.split()[0] for n in r.jugadores), color=gris,
                                           ayuda="\n".join(r.jugadores)))
            metodo = r.metodo_texto + (f" · {r.referencia}" if r.referencia else "")
            self.tabla.setItem(i, 4, celda(metodo, color=gris))
            self.tabla.setItem(i, 5, celda(formato(r.total), derecha=True, color=gris))
            self.tabla.setItem(i, 6, celda(r.cobro, color=gris))
            if r.cancelado:
                self.tabla.setItem(i, 7, celda(f"Cancelado: {r.motivo_cancelacion}", color=ROJO,
                                               ayuda=f"{r.motivo_cancelacion}\nCanceló {r.cancelado_por} el "
                                                     f"{fecha_corta(r.fecha_cancelacion)}"))
            else:
                self.tabla.setItem(i, 7, celda("Vigente", color=VERDE))
        ajustar_columnas(self.tabla, maximos={2: 220, 3: 200, 4: 220})
        vigentes = [r for r in lista if not r.cancelado]
        texto = f"{len(vigentes)} recibo{'s' if len(vigentes) != 1 else ''} · {formato(cobros.total_cobrado(lista))}"
        if len(lista) > len(vigentes):
            texto += f" · {len(lista) - len(vigentes)} cancelado{'s' if len(lista) - len(vigentes) != 1 else ''}"
        self.resumen.setText(texto)

    def _elegido(self) -> cobros.Recibo | None:
        r = dato_seleccionado(self.tabla)
        if not isinstance(r, cobros.Recibo):
            aviso(self, "Primero elige un recibo de la lista.")
            return None
        return r

    def _ver(self) -> None:
        r = self._elegido()
        if r:
            DialogoRecibo(self, self.con, self.sesion, r.id).exec()

    def _cancelar(self) -> None:
        r = self._elegido()
        if r is None:
            return
        if r.cancelado:
            aviso(self, f"El recibo {r.folio} ya está cancelado.")
            return
        if DialogoCancelarRecibo(self, self.con, self.sesion, r).exec():
            self.cargar()
            aviso(self, f"Se canceló el recibo {r.folio}. Sus cargos vuelven a quedar pendientes.")


class PaginaCobro(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Cobrar", "Cobro por familia con abonos, recibo con folio y reimpresión.")
        self.pestanas = QTabWidget()
        self.cobrar = PestanaCobrar(con, sesion)
        self.recibos = PestanaRecibos(con, sesion)
        self.pestanas.addTab(self.cobrar, "Cobrar")
        self.pestanas.addTab(self.recibos, "Recibos")
        self.pestanas.currentChanged.connect(self._cambio_pestana)
        caja.addWidget(self.pestanas, 1)

    def _cambio_pestana(self, indice: int) -> None:
        if self.pestanas.widget(indice) is self.recibos:
            self.recibos.cargar()
        else:
            self.cobrar.cargar()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        # Pudieron cambiar tutores o cargos en otras pantallas.
        self.cobrar.tutor.cargar(self.cobrar.tutor.tutor_id())
        self.cobrar.cargar()
        self.recibos.cargar()
        super().showEvent(evento)
