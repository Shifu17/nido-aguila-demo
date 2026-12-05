"""Inicio: cobrado y pendiente del mes, avance por categoría, adeudos, vencimientos y certificados."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QHeaderView, QProgressBar, QScrollArea,
                               QTableWidget, QVBoxLayout, QWidget)

from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import avisos, ficha_medica, inventario, respaldo, resumen
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.jugadores import buscar_jugadores, telefono_texto
from nido_aguila.servicios.tiempo import MESES, fecha_corta, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.avisos import DialogoAviso
from nido_aguila.ui.comun import Navegador, aviso, boton, celda, dato_seleccionado, etiqueta, tabla
from nido_aguila.ui.estilos import DORADO_OSCURO, ROJO

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _tarjeta() -> tuple[QFrame, QVBoxLayout]:
    t = QFrame()
    t.setObjectName("tarjeta")
    caja = QVBoxLayout(t)
    caja.setContentsMargins(18, 14, 18, 14)
    caja.setSpacing(6)
    return t, caja


class Cifra(QFrame):
    """Tarjeta con un número grande: «Cobrado hoy  $1,530.00  2 recibos»."""

    def __init__(self, titulo: str) -> None:
        super().__init__()
        self.setObjectName("tarjeta")
        caja = QVBoxLayout(self)
        caja.setContentsMargins(18, 14, 18, 14)
        caja.setSpacing(2)
        self.titulo = etiqueta(titulo, "contador")
        self.valor = etiqueta("", "cifra")
        self.valor.setWordWrap(False)
        self.detalle = etiqueta("", "ayuda")
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.hide()
        for w in (self.titulo, self.valor, self.detalle, self.barra):
            caja.addWidget(w)
        caja.addStretch()

    def poner(self, valor: str, detalle: str = "", rojo: bool = False, avance: int | None = None) -> None:
        self.valor.setText(valor)
        self.valor.setObjectName("cifraRoja" if rojo else "cifra")
        self.valor.style().unpolish(self.valor)
        self.valor.style().polish(self.valor)
        self.detalle.setText(detalle)
        self.barra.setVisible(avance is not None)
        self.barra.setValue(avance or 0)


def _barra_avance(porcentaje: int) -> QWidget:
    w = QWidget()
    fila = QHBoxLayout(w)
    fila.setContentsMargins(8, 0, 8, 0)
    barra = QProgressBar()
    barra.setTextVisible(False)
    barra.setValue(porcentaje)
    fila.addWidget(barra, 1)
    texto = etiqueta(f"{porcentaje}%", "contador")
    texto.setWordWrap(False)
    texto.setFixedWidth(40)
    fila.addWidget(texto)
    return w


FILA = 34


def _tabla_panel(columnas: list[str], estirar: tuple[int, ...] = (0,)) -> QTableWidget:
    """Tabla que cabe en su panel: las columnas `estirar` toman el espacio libre y las demás, su contenido."""
    t = tabla(columnas)
    t.setMinimumHeight(190)
    t.verticalHeader().setDefaultSectionSize(FILA)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    encabezado = t.horizontalHeader()
    encabezado.setStretchLastSection(False)
    for col in estirar:
        encabezado.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
    t.setProperty("estirar", list(estirar))
    return t


def _ajustar(t: QTableWidget) -> None:
    """Las columnas fijas, a su contenido más el margen interno que agrega el estilo de las celdas."""
    estirar = t.property("estirar") or []
    for col in range(t.columnCount()):
        if col not in estirar:
            t.resizeColumnToContents(col)
            t.setColumnWidth(col, t.columnWidth(col) + 12)


class PaginaInicio(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador) -> None:
        super().__init__()
        self.con, self.sesion, self.nav = con, sesion, nav
        self.setObjectName("pagina")
        externa = QVBoxLayout(self)
        externa.setContentsMargins(0, 0, 0, 0)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setFrameShape(QFrame.Shape.NoFrame)
        contenido = QWidget()
        contenido.setObjectName("pagina")
        desplazable.setWidget(contenido)
        externa.addWidget(desplazable)
        caja = QVBoxLayout(contenido)
        caja.setContentsMargins(32, 28, 32, 28)
        caja.setSpacing(14)

        fila = QHBoxLayout()
        fila.addWidget(etiqueta(f"Hola, {sesion.nombre.split()[0]}", "titulo"))
        fila.addStretch()
        self.fecha = etiqueta("", "subtitulo")
        self.fecha.setWordWrap(False)
        fila.addWidget(self.fecha)
        caja.addLayout(fila)

        # Aviso: faltan mensualidades del mes por generar
        self.aviso = QFrame()
        self.aviso.setObjectName("avisoInicio")
        fila = QHBoxLayout(self.aviso)
        fila.setContentsMargins(16, 10, 12, 10)
        self.aviso_texto = etiqueta("")
        generar = boton("Generar mensualidades", "primario")
        generar.clicked.connect(lambda: self.nav.ir("cargos"))
        fila.addWidget(self.aviso_texto, 1)
        fila.addWidget(generar)
        caja.addWidget(self.aviso)
        # Aviso: utilería por debajo del mínimo
        self.aviso_utileria = QFrame()
        self.aviso_utileria.setObjectName("avisoInicio")
        fila = QHBoxLayout(self.aviso_utileria)
        fila.setContentsMargins(16, 10, 12, 10)
        self.aviso_utileria_texto = etiqueta("")
        ver = boton("Ver utilería")
        ver.clicked.connect(lambda: self.nav.ir("utileria"))
        fila.addWidget(self.aviso_utileria_texto, 1)
        fila.addWidget(ver)
        caja.addWidget(self.aviso_utileria)
        # Aviso (administradores): respaldo sin copiar a la USB del club
        self.aviso_respaldo = QFrame()
        self.aviso_respaldo.setObjectName("avisoInicio")
        fila = QHBoxLayout(self.aviso_respaldo)
        fila.setContentsMargins(16, 10, 12, 10)
        self.aviso_respaldo_texto = etiqueta("")
        ir_respaldos = boton("Ver respaldos")
        ir_respaldos.clicked.connect(lambda: self.nav.ir("respaldos"))
        fila.addWidget(self.aviso_respaldo_texto, 1)
        fila.addWidget(ir_respaldos)
        caja.addWidget(self.aviso_respaldo)

        cifras = QHBoxLayout()
        cifras.setSpacing(12)
        self.hoy, self.mes, self.pendiente = Cifra("Cobrado hoy"), Cifra("Cobrado en el mes"), Cifra("Por cobrar")
        self.vencido, self.activos = Cifra("Vencido"), Cifra("Jugadores activos")
        for c in (self.hoy, self.mes, self.pendiente, self.vencido, self.activos):
            cifras.addWidget(c, 1)
        caja.addLayout(cifras)

        rejilla = QGridLayout()
        rejilla.setSpacing(12)
        # Avance por categoría
        t, panel = _tarjeta()
        self.titulo_avance = etiqueta("", "titulo2")
        panel.addWidget(self.titulo_avance)
        self.avance = _tabla_panel(["Categoría", "Pagados", "Cobrado", "Avance"], estirar=(3,))
        panel.addWidget(self.avance)
        rejilla.addWidget(t, 0, 0)
        # Adeudos vencidos
        t, panel = _tarjeta()
        self.titulo_adeudos = etiqueta("Adeudos vencidos", "titulo2")
        encabezado = QHBoxLayout()
        encabezado.addWidget(self.titulo_adeudos, 1)
        whatsapp, cobrar = boton("WhatsApp"), boton("Cobrar")
        whatsapp.setToolTip("Aviso de adeudo con el mensaje listo")
        whatsapp.clicked.connect(lambda: self._whatsapp(self.adeudos, "adeudo"))
        cobrar.clicked.connect(lambda: self._cobrar(self.adeudos))
        encabezado.addWidget(whatsapp)
        encabezado.addWidget(cobrar)
        panel.addLayout(encabezado)
        self.adeudos = _tabla_panel(["Tutor", "Hijos", "Teléfono", "Debe", "Desde"], estirar=(0, 1))
        self.adeudos.doubleClicked.connect(lambda _i: self._cobrar(self.adeudos))
        panel.addWidget(self.adeudos)
        rejilla.addWidget(t, 0, 1)
        # Próximos vencimientos
        t, panel = _tarjeta()
        self.titulo_proximos = etiqueta("", "titulo2")
        encabezado = QHBoxLayout()
        encabezado.addWidget(self.titulo_proximos, 1)
        whatsapp, cobrar = boton("WhatsApp"), boton("Cobrar")
        whatsapp.setToolTip("Recordatorio de pago con el mensaje listo")
        whatsapp.clicked.connect(lambda: self._whatsapp(self.proximos, "recordatorio"))
        cobrar.clicked.connect(lambda: self._cobrar(self.proximos))
        encabezado.addWidget(whatsapp)
        encabezado.addWidget(cobrar)
        panel.addLayout(encabezado)
        self.proximos = _tabla_panel(["Tutor", "Hijos", "Teléfono", "Por pagar", "Vence"], estirar=(0, 1))
        self.proximos.doubleClicked.connect(lambda _i: self._cobrar(self.proximos))
        panel.addWidget(self.proximos)
        # Certificados médicos: solo administradores (es información de la ficha médica)
        self.certificados: QTableWidget | None = None
        self.titulo_certificados = etiqueta("Certificados médicos", "titulo2")
        if sesion.es_admin:
            rejilla.addWidget(t, 1, 0)
            t, panel = _tarjeta()
            panel.addWidget(self.titulo_certificados)
            self.certificados = _tabla_panel(["Jugador", "Categoría", "Certificado"])
            panel.addWidget(self.certificados)
            rejilla.addWidget(t, 1, 1)
        else:
            rejilla.addWidget(t, 1, 0, 1, 2)
        rejilla.setColumnStretch(0, 1)
        rejilla.setColumnStretch(1, 1)
        caja.addLayout(rejilla)
        caja.addStretch()
        self.cargar()

    def cargar(self) -> None:
        al = hoy()
        mes = MESES[al.month - 1]
        self.fecha.setText(f"{DIAS[al.weekday()].capitalize()} {al.day} de {mes} de {al.year}")
        t = resumen.tarjetas(self.con, al)
        self.aviso.setVisible(t.faltan_generar > 0)
        self.aviso_texto.setText(
            f"Faltan {t.faltan_generar} mensualidad{'es' if t.faltan_generar != 1 else ''} de {mes} por generar: "
            "hasta generarlas no aparecen en los adeudos ni se pueden cobrar.")
        texto_respaldo = respaldo.aviso_usb(self.con, al) if self.sesion.es_admin else ""
        self.aviso_respaldo.setVisible(bool(texto_respaldo))
        self.aviso_respaldo_texto.setText(texto_respaldo)
        bajos = inventario.bajo_minimo(self.con)
        self.aviso_utileria.setVisible(bool(bajos))
        self.aviso_utileria_texto.setText("Utilería por debajo del mínimo: " + ", ".join(
            f"{a.nombre} (hay {a.existencia} de {a.minimo})" for a in bajos[:4]) + (" y más" if len(bajos) > 4 else ""))
        recibos = lambda n: f"{n} recibo{'s' if n != 1 else ''}"  # noqa: E731
        self.hoy.poner(formato(t.cobrado_hoy), recibos(t.recibos_hoy))
        self.mes.titulo.setText(f"Cobrado en {mes}")
        self.mes.poner(formato(t.cobrado_mes), recibos(t.recibos_mes))
        self.pendiente.titulo.setText(f"Por cobrar de {mes}")
        self.pendiente.poner(formato(t.pendiente_mes),
                             f"de {formato(t.esperado_mes)} · {t.avance_mes}% cobrado" if t.esperado_mes
                             else "No hay cargos que venzan este mes", avance=t.avance_mes)
        familias = f"{t.familias_vencidas} familia{'s' if t.familias_vencidas != 1 else ''}"
        self.vencido.poner(formato(t.vencido), familias if t.vencido else "Nadie tiene pagos vencidos",
                           rojo=t.vencido > 0)
        self.activos.poner(str(t.jugadores_activos), "inscritos")

        self.titulo_avance.setText(f"Mensualidades de {mes} por categoría")
        avance = resumen.avance_por_categoria(self.con, cg.periodo_de(al))
        self.avance.setRowCount(len(avance))
        for i, a in enumerate(avance):
            self.avance.setItem(i, 0, celda(a.categoria))
            self.avance.setItem(i, 1, celda(f"{a.pagados} de {a.jugadores}",
                                            ayuda="Jugadores que ya pagaron completa la mensualidad"))
            self.avance.setItem(i, 2, celda(f"{formato(a.abonado)} de {formato(a.neto)}"))
            self.avance.setCellWidget(i, 3, _barra_avance(a.avance))
        _ajustar(self.avance)
        # Todas las categorías a la vista, sin barra de desplazamiento
        alto = self.avance.horizontalHeader().sizeHint().height() + FILA * len(avance) + 4
        self.avance.setMinimumHeight(max(190, alto))

        self._familias(self.adeudos, resumen.adeudos_vencidos(self.con, al), ROJO)
        n = self.adeudos.rowCount()
        self.titulo_adeudos.setText(f"Adeudos vencidos ({n} familia{'s' if n != 1 else ''})" if n
                                    else "Adeudos vencidos: ninguno")
        self._familias(self.proximos, resumen.proximos_vencimientos(self.con, al), DORADO_OSCURO)
        dias = leer_general(self.con).dias_aviso
        self.titulo_proximos.setText(f"Vencen en los próximos {dias} días" if dias != 1 else "Vencen hoy o mañana")
        if self.certificados is not None:
            self._certificados(self.certificados)

    def _familias(self, t: QTableWidget, lista: list[resumen.AdeudoFamilia], color: str) -> None:
        t.setRowCount(len(lista))
        for i, a in enumerate(lista):
            t.setItem(i, 0, celda(" ".join(a.tutor.split()[:2]), dato=a, ayuda=a.tutor))   # nombre y apellido
            t.setItem(i, 1, celda(", ".join(h.split()[0] for h in a.hijos), ayuda="\n".join(a.hijos)))
            t.setItem(i, 2, celda(telefono_texto(a.telefono)))
            t.setItem(i, 3, celda(formato(a.saldo), derecha=True, color=color,
                                  ayuda=f"{a.cargos} cargo{'s' if a.cargos != 1 else ''}"))
            t.setItem(i, 4, celda(fecha_corta(a.desde)))
        _ajustar(t)

    def _certificados(self, t: QTableWidget) -> None:
        vence = ficha_medica.vencimientos_certificado(self.con, self.sesion)
        filas, sin = [], 0
        for f in buscar_jugadores(self.con):
            estado = ficha_medica.estado_certificado(vence.get(f.jugador.id))
            if estado.clave == "sin":
                sin += 1
            elif estado.clave in ("vencido", "por_vencer"):
                filas.append((estado.clave != "vencido", vence.get(f.jugador.id) or "", f, estado))
        filas.sort(key=lambda x: (x[0], x[1]))
        t.setRowCount(len(filas))
        for i, (_orden, _fecha, f, estado) in enumerate(filas):
            t.setItem(i, 0, celda(f.jugador.nombre))
            t.setItem(i, 1, celda(f.categoria))
            t.setItem(i, 2, celda(estado.texto, color=ROJO if estado.clave == "vencido" else DORADO_OSCURO))
        _ajustar(t)
        partes = ["Certificados médicos"]
        if filas:
            partes.append(f"{len(filas)} vencido{'s' if len(filas) != 1 else ''} o por vencer")
        if sin:
            partes.append(f"{sin} sin certificado")
        self.titulo_certificados.setText(" · ".join(partes))

    def _familia(self, t: QTableWidget) -> resumen.AdeudoFamilia | None:
        a = dato_seleccionado(t)
        if not isinstance(a, resumen.AdeudoFamilia):
            aviso(self, "Primero elige una familia de la lista.")
            return None
        return a

    def _cobrar(self, t: QTableWidget) -> None:
        a = self._familia(t)
        if a:
            self.nav.cobrar_a(a.tutor_id)

    def _whatsapp(self, t: QTableWidget, tipo: str) -> None:
        a = self._familia(t)
        if a is None:
            return
        pendiente = avisos.aviso_de(self.con, tipo, a.tutor_id, hoy())
        if pendiente is not None:
            self.mostrar_aviso(pendiente)

    def mostrar_aviso(self, a: avisos.Aviso) -> None:
        DialogoAviso(self, self.con, self.sesion, a).exec()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar()
        super().showEvent(evento)
