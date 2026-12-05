"""Uniformes: pedidos por jugador con talla, cobro (en Cobrar), entrega y la lista por talla para el proveedor."""
from __future__ import annotations

import sqlite3

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

from nido_aguila.servicios import uniformes as uni
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import fecha_corta
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.cargos import SelectorJugador
from nido_aguila.ui.comun import (CampoDinero, Formulario, Navegador, ajustar_columnas, aviso, barra, boton,
                                  caja_pestana, celda, confirmar, dato_seleccionado, encabezado, error, etiqueta,
                                  tabla)
from nido_aguila.ui.estilos import DORADO_OSCURO, ROJO, SUAVE, VERDE


def _repulir(b: QPushButton, nombre: str) -> None:
    b.setObjectName(nombre)
    b.style().unpolish(b)
    b.style().polish(b)


class DialogoPedido(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 jugador_id: int | None = None) -> None:
        super().__init__(padre, "Pedido de uniforme")
        self.con, self.sesion = con, sesion
        self.pedido_id: int | None = None
        self.jugador = SelectorJugador(con)
        if jugador_id is not None:
            self.jugador.setCurrentIndex(self.jugador.findData(jugador_id))
        self.prenda = QComboBox()
        for concepto_id, nombre, precio in uni.prendas(con):
            self.prenda.addItem(f"{nombre} · {formato(precio)}" if precio else nombre, (concepto_id, precio))
        self.talla = QComboBox()
        self.talla.setEditable(True)
        self.talla.addItems(uni.TALLAS)
        self.talla.setCurrentIndex(-1)
        self.talla.setEditText("")
        linea = self.talla.lineEdit()
        if linea is not None:
            linea.setPlaceholderText("10, CH…")
        self.talla.setFixedWidth(120)
        self.cantidad = QSpinBox()
        self.cantidad.setRange(1, uni.MAX_PIEZAS)
        self.cantidad.setFixedWidth(90)
        self.numero = QLineEdit()
        self.numero.setPlaceholderText("Opcional")
        self.numero.setMaxLength(10)
        self.numero.setFixedWidth(120)
        self.precio = CampoDinero()
        self.precio.setFixedWidth(160)
        self.total = etiqueta("", "titulo2")
        self.notas = QLineEdit()
        self.notas.setPlaceholderText("Opcional: nombre en la playera, manga larga…")
        self.formulario.addRow("Jugador", self.jugador)
        self.formulario.addRow("Prenda", self.prenda)
        self.formulario.addRow("Talla", self.talla)
        self.formulario.addRow("Piezas", self.cantidad)
        self.formulario.addRow("Número en la playera", self.numero)
        self.formulario.addRow("Precio por pieza", self.precio)
        self.formulario.addRow("Total", self.total)
        self.formulario.addRow("Notas", self.notas)
        self.formulario.addRow(etiqueta("El pedido queda como cargo del jugador: se cobra en «Cobrar», completo o "
                                        "en abonos. Las prendas y sus precios se cambian en Ajustes → Conceptos.",
                                        "ayuda"))
        self.prenda.currentIndexChanged.connect(self._prenda)
        self.cantidad.valueChanged.connect(self._total)
        self.precio.textChanged.connect(self._total)
        self._prenda()
        if not self.prenda.count():
            self.mensaje.setText("No hay prendas de uniforme: agrégalas en Ajustes → Conceptos (tipo Uniforme).")
            self.mensaje.show()
            self.boton_guardar.setEnabled(False)

    def _prenda(self) -> None:
        dato = self.prenda.currentData()
        if dato:
            self.precio.setText(formato(dato[1]) if dato[1] else "")
        self._total()

    def _total(self) -> None:
        try:
            self.total.setText(formato(self.precio.centavos() * self.cantidad.value()))
        except ValueError:
            self.total.setText("—")

    def guardar(self) -> bool | None:
        jugador, dato = self.jugador.jugador_id(), self.prenda.currentData()
        if jugador is None:
            raise ErrorUsuario("Elige al jugador de la lista.")
        if not dato:
            raise ErrorUsuario("Elige la prenda.")
        self.pedido_id = uni.pedir(self.con, self.sesion, jugador, dato[0], self.talla.currentText(),
                                   self.cantidad.value(), self.precio.centavos(), self.numero.text(),
                                   self.notas.text())
        return None


class DialogoCancelarPedido(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, p: uni.Pedido) -> None:
        super().__init__(padre, "Cancelar pedido de uniforme")
        self.con, self.sesion, self.pedido = con, sesion, p
        self.motivo = QLineEdit()
        self.formulario.addRow("Pedido", etiqueta(f"{p.jugador}: {p.prenda} talla {p.talla}"))
        self.formulario.addRow("Importe", etiqueta(formato(p.importe)))
        self.formulario.addRow("Motivo", self.motivo)
        self.formulario.addRow(etiqueta("Se cancela también su cargo: deja de deberse. Si ya tiene pagos, primero "
                                        "cancela esos recibos.", "ayuda"))
        self.boton_guardar.setText("Cancelar pedido")
        _repulir(self.boton_guardar, "peligro")

    def guardar(self) -> bool | None:
        uni.cancelar_pedido(self.con, self.sesion, self.pedido.id, self.motivo.text())
        return None


ESTADOS_FILTRO = [("Por entregar", "pendiente"), ("Entregados", "entregado"), ("Cancelados", "cancelado"),
                  ("Todos", None)]


class PestanaPedidos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador) -> None:
        super().__init__()
        self.con, self.sesion, self.nav = con, sesion, nav
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        self.buscar = QLineEdit()
        self.buscar.setPlaceholderText("Buscar jugador, tutor, prenda o talla")
        self.buscar.setClearButtonEnabled(True)
        self.buscar.textChanged.connect(self.cargar)
        self.estado = QComboBox()
        for texto, clave in ESTADOS_FILTRO:
            self.estado.addItem(texto, clave)
        self.estado.currentIndexChanged.connect(self.cargar)
        fila.addWidget(self.buscar, 1)
        fila.addWidget(self.estado)
        fila.addStretch()
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        nuevo, entregar, cobrar = boton("Nuevo pedido", "primario"), boton("Entregar"), boton("Cobrar")
        nuevo.clicked.connect(self._nuevo)
        entregar.clicked.connect(self._entregar)
        cobrar.clicked.connect(self._cobrar)
        botones: list[QWidget] = [nuevo, entregar, cobrar]
        if sesion.es_admin:
            cancelar = boton("Cancelar pedido", "peligro")
            cancelar.clicked.connect(self._cancelar)
            botones.append(cancelar)
        caja.addLayout(barra(*botones))
        self.tabla = tabla(["Jugador", "Prenda", "Talla", "Piezas", "Núm.", "Importe", "Debe", "Pedido", "Estado"])
        self.tabla.doubleClicked.connect(lambda _i: self._entregar())
        caja.addWidget(self.tabla, 1)
        self.cargar()

    def cargar(self, *_args) -> None:
        lista = uni.pedidos(self.con, self.estado.currentData(), self.buscar.text())
        self.tabla.setRowCount(len(lista))
        for i, p in enumerate(lista):
            self.tabla.setItem(i, 0, celda(p.jugador, dato=p, ayuda=f"#{p.numero} · Tutor: {p.tutor}"))
            self.tabla.setItem(i, 1, celda(p.prenda, ayuda=p.notas))
            self.tabla.setItem(i, 2, celda(p.talla))
            self.tabla.setItem(i, 3, celda(str(p.cantidad), derecha=True))
            self.tabla.setItem(i, 4, celda(p.numero_playera))
            self.tabla.setItem(i, 5, celda(formato(p.importe), derecha=True))
            debe = "" if p.estado == "cancelado" else ("Pagado" if p.pagado else formato(p.saldo))
            self.tabla.setItem(i, 6, celda(debe, derecha=True, color=VERDE if p.pagado else ROJO))
            self.tabla.setItem(i, 7, celda(fecha_corta(p.creado)))
            if p.estado == "entregado":
                estado, color = f"Entregado el {fecha_corta(p.entregado)}", VERDE
            elif p.estado == "cancelado":
                estado, color = "Cancelado", SUAVE
            else:
                estado, color = "Por entregar", DORADO_OSCURO
            self.tabla.setItem(i, 8, celda(estado, color=color, ayuda=p.cargo.motivo_cancelacion or ""))
        ajustar_columnas(self.tabla, maximos={0: 240, 1: 200})
        n = len(lista)
        piezas = sum(p.cantidad for p in lista)
        self.resumen.setText(f"{n} pedido{'s' if n != 1 else ''} · {piezas} pieza{'s' if piezas != 1 else ''}")

    def _elegido(self) -> uni.Pedido | None:
        p = dato_seleccionado(self.tabla)
        if not isinstance(p, uni.Pedido):
            aviso(self, "Primero elige un pedido de la lista.")
            return None
        return p

    def _nuevo(self) -> None:
        d = DialogoPedido(self, self.con, self.sesion)
        if d.exec() and d.pedido_id is not None:
            p = uni.obtener_pedido(self.con, d.pedido_id)
            self.estado.setCurrentIndex(0)
            self.cargar()
            if confirmar(self, f"Pedido registrado: {p.prenda} talla {p.talla} para {p.jugador}, "
                               f"{formato(p.importe)}.\n\n¿Cobrarlo ahora? (también se puede abonar después)"):
                self.nav.cobrar_a(p.tutor_id)

    def _entregar(self) -> None:
        p = self._elegido()
        if p is None:
            return
        if p.estado != "pendiente":
            aviso(self, "Ese pedido ya se entregó." if p.estado == "entregado" else "Ese pedido está cancelado.")
            return
        pregunta = f"¿Entregar {p.prenda} talla {p.talla} a {p.jugador}?"
        if p.saldo:
            pregunta += f"\n\nTodavía debe {formato(p.saldo)} del uniforme."
        if not confirmar(self, pregunta):
            return
        try:
            uni.entregar(self.con, self.sesion, p.id)
        except ErrorUsuario as e:
            error(self, str(e))
        self.cargar()

    def _cobrar(self) -> None:
        p = self._elegido()
        if p:
            self.nav.cobrar_a(p.tutor_id)

    def _cancelar(self) -> None:
        p = self._elegido()
        if p is None:
            return
        if p.estado != "pendiente":
            aviso(self, "Solo se cancelan pedidos que no se han entregado.")
            return
        if DialogoCancelarPedido(self, self.con, self.sesion, p).exec():
            self.cargar()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar()
        super().showEvent(evento)


class PestanaPorTalla(QWidget):
    """Lo que falta entregar, junto por prenda y talla: la lista para pedirle al proveedor."""

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con = con
        caja = caja_pestana(self)
        caja.addWidget(etiqueta("Piezas de los pedidos que no se han entregado. «Pagadas» son las de pedidos que ya "
                                "se cubrieron completos.", "ayuda"))
        copiar = boton("Copiar lista para el proveedor")
        copiar.clicked.connect(self._copiar)
        fila = barra(copiar)
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        self.tabla = tabla(["Prenda", "Talla", "Piezas", "Pagadas"])
        self.tabla.horizontalHeader().setStretchLastSection(False)    # las cifras, junto a su prenda
        caja.addWidget(self.tabla, 1)
        self.cargar()

    def cargar(self) -> None:
        self.filas = uni.por_talla(self.con)
        self.tabla.setRowCount(len(self.filas))
        for i, f in enumerate(self.filas):
            self.tabla.setItem(i, 0, celda(f.prenda))
            self.tabla.setItem(i, 1, celda(f.talla))
            self.tabla.setItem(i, 2, celda(str(f.piezas), derecha=True))
            self.tabla.setItem(i, 3, celda(str(f.pagadas), derecha=True,
                                           color=VERDE if f.pagadas == f.piezas else SUAVE))
        ajustar_columnas(self.tabla, extra=48)
        self.tabla.setColumnWidth(3, self.tabla.columnWidth(3) + 48)
        total = sum(f.piezas for f in self.filas)
        self.resumen.setText(f"{total} pieza{'s' if total != 1 else ''} por entregar")

    def texto(self) -> str:
        return uni.lista_proveedor(leer_general(self.con).club_nombre, self.filas)

    def _copiar(self) -> None:
        if not self.filas:
            aviso(self, "No hay uniformes por entregar.")
            return
        portapapeles = QGuiApplication.clipboard()
        if portapapeles is not None:
            portapapeles.setText(self.texto())
        aviso(self, "Lista copiada. Pégala en WhatsApp o en un correo para el proveedor.")

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar()
        super().showEvent(evento)


class PaginaUniformes(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Uniformes", "Pedidos con talla, cobro en abonos y entrega.")
        self.pestanas = QTabWidget()
        self.pedidos = PestanaPedidos(con, sesion, nav)
        self.por_talla = PestanaPorTalla(con, sesion)
        self.pestanas.addTab(self.pedidos, "Pedidos")
        self.pestanas.addTab(self.por_talla, "Por talla")
        caja.addWidget(self.pestanas, 1)
