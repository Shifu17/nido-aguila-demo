"""Pantalla de Cargos: generar mensualidades e inscripciones, estado de cuenta, becas y saldos iniciales."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as svc_jug
from nido_aguila.servicios.ajustes import listar_conceptos
from nido_aguila.servicios.dinero import a_centavos, a_centesimas, formato, porcentaje_texto
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import de_iso, fecha_corta, fecha_larga, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (CampoDinero, CampoFecha, Formulario, ajustar_columnas, aviso, barra, boton,
                                  caja_pestana, celda, confirmar, dato_seleccionado, encabezado, error, etiqueta,
                                  tabla)
from nido_aguila.ui.estilos import DORADO_OSCURO, ROJO, SUAVE, VERDE
from nido_aguila.ui.jugadores import SelectorTutor

COLOR_ESTADO = {"pagado": VERDE, "pendiente": "", "abonado": DORADO_OSCURO, "vencido": ROJO, "cancelado": SUAVE}
SITUACIONES = [("Pagado completo", "pagado"), ("Abonó una parte", "abono"), ("Lo debe", "debe"),
               ("No se cobra", "nada")]


def combo_meses(desde: str, hasta: str, elegido: str | None = None) -> QComboBox:
    c = QComboBox()
    for p in cg.meses(desde, hasta):
        c.addItem(cg.periodo_texto(p).capitalize(), p)
    c.setCurrentIndex(max(0, c.findData(elegido or cg.periodo_de(hoy()))))
    return c


class SelectorJugador(QComboBox):
    """Jugadores activos; se puede escribir para buscar."""

    def __init__(self, con: sqlite3.Connection) -> None:
        super().__init__()
        self.con = con
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completador, linea = self.completer(), self.lineEdit()
        assert completador is not None and linea is not None
        completador.setFilterMode(Qt.MatchFlag.MatchContains)
        completador.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        linea.setPlaceholderText("Escribe el nombre o número del jugador")
        self.setMinimumWidth(340)
        self.cargar()

    def cargar(self) -> None:
        self.clear()
        for f in sorted(svc_jug.buscar_jugadores(self.con), key=lambda f: f.jugador.nombre.casefold()):
            self.addItem(f"{f.jugador.nombre} · #{f.jugador.numero} · {f.categoria}", f.jugador.id)
        self.setCurrentIndex(-1)
        self.setEditText("")

    def jugador_id(self) -> int | None:
        i = self.currentIndex()
        if i < 0 or self.itemText(i) != self.currentText():
            i = self.findText(self.currentText())
        dato = self.itemData(i) if i >= 0 else None
        return dato if isinstance(dato, int) else None


# --- Generar cargos ------------------------------------------------------------------

class PestanaGenerar(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        caja.addWidget(etiqueta("Revisa lo que se va a cobrar y después genera los cargos. Se puede repetir: solo "
                                "se crean los que faltan (por ejemplo, de jugadores inscritos después). El descuento "
                                "queda guardado en cada cargo.", "ayuda"))
        self.tipo = QComboBox()
        self.tipo.addItem("Mensualidad", "mensualidad")
        self.tipo.addItem("Inscripción", "inscripcion")
        self.periodo = QComboBox()
        self.info = etiqueta("", "contador")
        self.generar = boton("Generar", "primario")
        self.generar.clicked.connect(self._generar)
        fila = QHBoxLayout()
        fila.addWidget(self.tipo)
        fila.addWidget(self.periodo)
        fila.addWidget(self.generar)
        fila.addWidget(self.info, 1)
        caja.addLayout(fila)
        self.tabla = tabla(["Jugador", "Categoría", "Tutor", "Importe", "Descuento", "Motivo del descuento",
                            "A pagar", "Estado"])
        caja.addWidget(self.tabla)
        self.tipo.currentIndexChanged.connect(self._periodos)
        self.periodo.currentIndexChanged.connect(self.cargar)
        self._periodos()

    def _periodos(self) -> None:
        self.periodo.blockSignals(True)
        self.periodo.clear()
        actual = cg.periodo_de(hoy())
        if self.tipo.currentData() == "mensualidad":
            for p in reversed(cg.meses(f"{int(actual[:4]) - 1}-01", cg.sumar_meses(actual, 1))):
                self.periodo.addItem(cg.periodo_texto(p).capitalize(), p)
            self.periodo.setCurrentIndex(self.periodo.findData(actual))
        else:
            for anio in (hoy().year + 1, hoy().year, hoy().year - 1):
                self.periodo.addItem(str(anio), str(anio))
            self.periodo.setCurrentIndex(1)
        self.periodo.blockSignals(False)
        self.cargar()

    def cargar(self) -> None:
        periodo = self.periodo.currentData()
        try:
            props = cg.proponer(self.con, self.tipo.currentData(), periodo) if periodo else []
        except ErrorUsuario as e:
            props = []
            self.info.setText(str(e))
        else:
            nuevas = [p for p in props if not p.existente]
            texto = f"{len(nuevas)} por generar · {formato(sum(p.neto for p in nuevas))}"
            if len(props) > len(nuevas):
                texto += f" · {len(props) - len(nuevas)} ya generados"
            if self.tipo.currentData() == "mensualidad" and periodo:
                texto += f" · vence el {fecha_larga(cg.vencimiento_de(self.con, periodo))}"
            self.info.setText(texto)
        nuevas_n = sum(1 for p in props if not p.existente)
        self.generar.setText(f"Generar {nuevas_n} cargo" + ("" if nuevas_n == 1 else "s"))
        self.generar.setEnabled(nuevas_n > 0)
        self.tabla.setRowCount(len(props))
        for i, p in enumerate(props):
            gris = SUAVE if p.existente else ""
            self.tabla.setItem(i, 0, celda(p.jugador, dato=p, color=gris, ayuda=f"Jugador #{p.numero}"))
            self.tabla.setItem(i, 1, celda(p.categoria, color=gris))
            self.tabla.setItem(i, 2, celda(p.tutor, color=gris))
            self.tabla.setItem(i, 3, celda(formato(p.importe), derecha=True, color=gris))
            self.tabla.setItem(i, 4, celda(formato(p.descuento) if p.descuento else "", derecha=True, color=gris))
            self.tabla.setItem(i, 5, celda(p.motivo or "", color=gris, ayuda=p.motivo or ""))
            self.tabla.setItem(i, 6, celda(formato(p.neto), derecha=True, color=gris))
            self.tabla.setItem(i, 7, celda("Ya generado" if p.existente else "Por generar",
                                           color=SUAVE if p.existente else VERDE))
        ajustar_columnas(self.tabla, extra=20, maximos={0: 210, 2: 180, 5: 240})

    def _generar(self) -> None:
        texto = self.periodo.currentText()
        if not confirmar(self, f"¿Generar los cargos de {self.tipo.currentText().lower()} de {texto}?\n\n"
                               f"{self.info.text()}"):
            return
        try:
            n = cg.generar(self.con, self.sesion, self.tipo.currentData(), self.periodo.currentData())
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()
        aviso(self, f"Se generaron {n} cargos de {texto}.")


# --- Estado de cuenta ----------------------------------------------------------------

class DialogoCargo(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, tutor_id: int) -> None:
        super().__init__(padre, "Agregar cargo")
        self.con, self.sesion = con, sesion
        self.jugador = QComboBox()
        for h in svc_jug.hijos_de(con, tutor_id, solo_activos=True):
            self.jugador.addItem(f"{h.nombre} · #{h.numero}", h.id)
        self.concepto = QComboBox()
        for c in listar_conceptos(con, solo_activos=True):
            if c.tipo not in ("mensualidad", "uniforme"):      # los uniformes se piden en su sección
                self.concepto.addItem(c.nombre, c)
        self.detalle = QLineEdit()
        self.detalle.setPlaceholderText("Opcional: destino del viaje, torneo…")
        self.importe = CampoDinero()
        self.importe.setFixedWidth(160)
        self.anio = QSpinBox()
        self.anio.setRange(hoy().year - 1, hoy().year + 1)
        self.anio.setValue(hoy().year)
        self.anio.setFixedWidth(110)
        self.vence = CampoFecha(hoy())
        self.formulario.addRow("Jugador", self.jugador)
        self.formulario.addRow("Concepto", self.concepto)
        self.formulario.addRow("Detalle", self.detalle)
        self.formulario.addRow("Importe", self.importe)
        self.formulario.addRow("Año de la inscripción", self.anio)
        self.formulario.addRow("Vence", self.vence)
        self.formulario.addRow(etiqueta("Si el concepto tiene becas y descuento por hermanos, el descuento se "
                                        "calcula solo. Los uniformes se piden en la sección Uniformes.", "ayuda"))
        self.concepto.currentIndexChanged.connect(self._concepto)
        self._concepto()

    def _concepto(self) -> None:
        c = self.concepto.currentData()
        if c is None:
            return
        self.importe.setText(formato(c.precio))
        es_inscripcion = c.tipo == "inscripcion"
        self.anio.setEnabled(es_inscripcion)
        etiqueta_anio = self.formulario.labelForField(self.anio)
        self.anio.setVisible(es_inscripcion)
        if etiqueta_anio:
            etiqueta_anio.setVisible(es_inscripcion)

    def guardar(self) -> bool | None:
        jugador, concepto = self.jugador.currentData(), self.concepto.currentData()
        if jugador is None or concepto is None:
            raise ErrorUsuario("Elige el jugador y el concepto.")
        cg.agregar_cargo(self.con, self.sesion, jugador, concepto.id, self.importe.centavos(), self.detalle.text(),
                         self.vence.fecha("la fecha de vencimiento"),
                         self.anio.value() if concepto.tipo == "inscripcion" else None)
        return None


class DialogoCancelarCargo(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, cargo: cg.Cargo) -> None:
        super().__init__(padre, "Cancelar cargo")
        self.con, self.sesion, self.cargo = con, sesion, cargo
        self.motivo = QLineEdit()
        self.formulario.addRow("Cargo", etiqueta(f"{cargo.jugador}: {cargo.descripcion}"))
        self.formulario.addRow("Importe", etiqueta(formato(cargo.neto)))
        self.formulario.addRow("Motivo", self.motivo)
        self.formulario.addRow(etiqueta("El cargo no se borra: queda cancelado con el motivo, tu usuario y la "
                                        "fecha.", "ayuda"))
        self.boton_guardar.setText("Cancelar cargo")
        self.boton_guardar.setObjectName("peligro")

    def guardar(self) -> bool | None:
        cg.cancelar_cargo(self.con, self.sesion, self.cargo.id, self.motivo.text())
        return None


class PestanaCuenta(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        self.tutor = SelectorTutor(con)
        self.cancelados = QCheckBox("Mostrar cancelados")
        self.saldo = etiqueta("", "titulo2")
        self.saldo.setWordWrap(False)
        fila = QHBoxLayout()
        fila.addWidget(etiqueta("Tutor"))
        fila.addWidget(self.tutor)
        fila.addWidget(self.cancelados)
        fila.addStretch()
        fila.addWidget(self.saldo)
        caja.addLayout(fila)
        agregar = boton("Agregar cargo", "primario")
        agregar.clicked.connect(self._agregar)
        botones: list[QWidget] = [agregar]
        if sesion.es_admin:
            cancelar = boton("Cancelar cargo", "peligro")
            cancelar.clicked.connect(self._cancelar)
            botones.append(cancelar)
        caja.addLayout(barra(*botones))
        self.tabla = tabla(["Jugador", "Cargo", "Vence", "Importe", "Descuento", "Pagado", "Saldo", "Estado"])
        caja.addWidget(self.tabla)
        # Elegir de la lista también cambia el texto: una sola señal evita cargar dos veces.
        self.tutor.editTextChanged.connect(lambda _t: self.cargar())
        self.cancelados.toggled.connect(self.cargar)
        self.cargar()

    def cargar(self) -> None:
        tutor_id = self.tutor.tutor_id()
        lista = cg.cargos_de_tutor(self.con, tutor_id, self.cancelados.isChecked()) if tutor_id else []
        self.tabla.setRowCount(len(lista))
        for i, c in enumerate(lista):
            estado = c.estado()
            motivo = c.motivo_cancelacion if c.cancelado else ""
            self.tabla.setItem(i, 0, celda(c.jugador, dato=c))
            self.tabla.setItem(i, 1, celda(c.descripcion, ayuda=motivo or ""))
            self.tabla.setItem(i, 2, celda(fecha_corta(c.vence)))
            self.tabla.setItem(i, 3, celda(formato(c.importe), derecha=True))
            self.tabla.setItem(i, 4, celda(formato(c.descuento) if c.descuento else "", derecha=True,
                                           ayuda=c.motivo_descuento or ""))
            pagado = celda(formato(c.abonado) if c.abonado else "", derecha=True,
                           ayuda="Pagado antes de usar el programa" if c.pagado_previo else "")
            self.tabla.setItem(i, 5, pagado)
            self.tabla.setItem(i, 6, celda(formato(c.saldo), derecha=True))
            texto = cg.ESTADOS[estado] + (f": {motivo}" if motivo else "")
            self.tabla.setItem(i, 7, celda(texto, color=COLOR_ESTADO[estado]))
        ajustar_columnas(self.tabla, maximos={0: 220, 1: 300})
        if tutor_id:
            total = cg.total_saldo(lista)
            self.saldo.setText(f"Saldo pendiente: {formato(total)}" if total else "Sin adeudos")
        else:
            self.saldo.setText("")

    def _agregar(self) -> None:
        tutor_id = self.tutor.tutor_id()
        if tutor_id is None:
            aviso(self, "Primero elige al tutor.")
            return
        if not svc_jug.hijos_de(self.con, tutor_id, solo_activos=True):
            aviso(self, "Ese tutor no tiene hijos activos.")
            return
        if DialogoCargo(self, self.con, self.sesion, tutor_id).exec():
            self.cargar()

    def _cancelar(self) -> None:
        c = dato_seleccionado(self.tabla)
        if not isinstance(c, cg.Cargo):
            aviso(self, "Primero elige un cargo de la lista.")
            return
        if c.cancelado:
            aviso(self, "Ese cargo ya está cancelado.")
            return
        if DialogoCancelarCargo(self, self.con, self.sesion, c).exec():
            self.cargar()


# --- Becas ---------------------------------------------------------------------------

class DialogoBeca(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__(padre, "Nueva beca")
        self.con, self.sesion = con, sesion
        actual = cg.periodo_de(hoy())
        self.jugador = SelectorJugador(con)
        self.porcentaje = QLineEdit()
        self.porcentaje.setPlaceholderText("50")
        self.porcentaje.setFixedWidth(100)
        self.motivo = QLineEdit()
        self.motivo.setPlaceholderText("Buen promedio, apoyo económico, talento…")
        rango = (f"{actual[:4]}-01", f"{int(actual[:4]) + 1}-12")
        self.desde = combo_meses(*rango)
        self.sin_fin = QCheckBox("Sin fecha de fin")
        self.sin_fin.setChecked(True)
        self.hasta = combo_meses(*rango, elegido=f"{actual[:4]}-12")
        self.hasta.setEnabled(False)
        self.sin_fin.toggled.connect(lambda v: self.hasta.setEnabled(not v))
        hasta = QHBoxLayout()
        hasta.addWidget(self.sin_fin)
        hasta.addWidget(self.hasta)
        hasta.addStretch()
        self.formulario.addRow("Jugador", self.jugador)
        self.formulario.addRow("Porcentaje (%)", self.porcentaje)
        self.formulario.addRow("Motivo", self.motivo)
        self.formulario.addRow("Desde", self.desde)
        self.formulario.addRow("Último mes", hasta)
        self.formulario.addRow(etiqueta("Se aplica a las mensualidades que se generen en esos meses. Si el jugador "
                                        "también tiene descuento por hermanos, se aplica solo el mayor.", "ayuda"))

    def guardar(self) -> bool | None:
        jugador = self.jugador.jugador_id()
        if jugador is None:
            raise ErrorUsuario("Elige al jugador de la lista.")
        cg.asignar_beca(self.con, self.sesion, jugador, a_centesimas(self.porcentaje.text() or "0"),
                        self.motivo.text(), self.desde.currentData(),
                        None if self.sin_fin.isChecked() else self.hasta.currentData())
        return None


class DialogoTerminarBeca(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, beca: cg.Beca) -> None:
        super().__init__(padre, "Terminar beca")
        self.con, self.sesion, self.beca = con, sesion, beca
        actual = cg.periodo_de(hoy())
        self.ultimo = combo_meses(beca.desde, max(beca.desde, cg.sumar_meses(actual, 12)), elegido=actual)
        self.formulario.addRow("Beca", etiqueta(f"{beca.jugador}: {porcentaje_texto(beca.porcentaje)} "
                                                f"({beca.motivo})"))
        self.formulario.addRow("Último mes con beca", self.ultimo)
        self.boton_guardar.setText("Terminar beca")

    def guardar(self) -> bool | None:
        cg.terminar_beca(self.con, self.sesion, self.beca.id, self.ultimo.currentData())
        return None


class PestanaBecas(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        caja.addWidget(etiqueta("Las becas no se borran: se terminan en un mes. Cambiar una beca no altera las "
                                "mensualidades ya generadas.", "ayuda"))
        nueva, terminar = boton("Nueva beca", "primario"), boton("Terminar beca")
        nueva.clicked.connect(self._nueva)
        terminar.clicked.connect(self._terminar)
        caja.addLayout(barra(nueva, terminar))
        self.tabla = tabla(["Jugador", "Beca", "Motivo", "Desde", "Último mes", "Estado"])
        caja.addWidget(self.tabla)
        self.cargar()

    def cargar(self) -> None:
        becas = cg.listar_becas(self.con)
        self.tabla.setRowCount(len(becas))
        for i, b in enumerate(becas):
            estado = b.estado()
            self.tabla.setItem(i, 0, celda(f"{b.jugador} · #{b.numero}", dato=b))
            self.tabla.setItem(i, 1, celda(porcentaje_texto(b.porcentaje)))
            self.tabla.setItem(i, 2, celda(b.motivo))
            self.tabla.setItem(i, 3, celda(cg.periodo_texto(b.desde).capitalize()))
            self.tabla.setItem(i, 4, celda(cg.periodo_texto(b.hasta).capitalize() if b.hasta else "Sin fecha de fin"))
            self.tabla.setItem(i, 5, celda(estado, color=VERDE if estado == "Vigente" else SUAVE))
        ajustar_columnas(self.tabla, maximos={2: 300})

    def _nueva(self) -> None:
        if DialogoBeca(self, self.con, self.sesion).exec():
            self.cargar()

    def _terminar(self) -> None:
        b = dato_seleccionado(self.tabla)
        if not isinstance(b, cg.Beca):
            aviso(self, "Primero elige una beca de la lista.")
            return
        if DialogoTerminarBeca(self, self.con, self.sesion, b).exec():
            self.cargar()


# --- Saldos iniciales ----------------------------------------------------------------

class PestanaSaldos(QWidget):
    """Parte 11: lo que cada jugador ya había pagado en el año antes de usar el programa."""

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.propuestas: list[cg.Propuesta] = []
        caja = caja_pestana(self)
        caja.addWidget(etiqueta(
            f"Se usa una sola vez por jugador, al empezar a usar el programa: marca qué meses de {hoy().year} ya "
            "pagó, cuáles abonó y cuáles debe. Lo pagado aquí no lleva folio ni entra en el corte de caja.", "ayuda"))
        self.jugador = SelectorJugador(con)
        self.info = etiqueta("", "contador")
        fila = QHBoxLayout()
        fila.addWidget(etiqueta("Jugador"))
        fila.addWidget(self.jugador)
        fila.addWidget(self.info, 1)
        caja.addLayout(fila)
        todo, guardar = boton("Marcar todo como pagado"), boton("Guardar saldos", "primario")
        todo.clicked.connect(lambda: self._marcar_todo("pagado"))
        guardar.clicked.connect(self._guardar)
        caja.addLayout(barra(guardar, todo))
        self.tabla = tabla(["Cargo", "Importe", "Descuento", "A pagar", "Situación", "Abonado"])
        self.tabla.horizontalHeader().setStretchLastSection(False)
        self.tabla.verticalHeader().setDefaultSectionSize(40)
        caja.addWidget(self.tabla)
        self.jugador.editTextChanged.connect(lambda _t: self.cargar())
        self.cargar()

    def cargar(self) -> None:
        jugador_id = self.jugador.jugador_id()
        try:
            self.propuestas = cg.propuestas_saldos(self.con, jugador_id) if jugador_id else []
        except ErrorUsuario as e:
            self.propuestas = []
            self.info.setText(str(e))
        self.tabla.setRowCount(0)          # quita los campos de la carga anterior
        self.tabla.setRowCount(len(self.propuestas))
        for i, p in enumerate(self.propuestas):
            self.tabla.setItem(i, 0, celda(p.descripcion, dato=p, color=SUAVE if p.existente else ""))
            self.tabla.setItem(i, 1, celda(formato(p.importe), derecha=True))
            self.tabla.setItem(i, 2, celda(formato(p.descuento) if p.descuento else "", derecha=True,
                                           ayuda=p.motivo or ""))
            self.tabla.setItem(i, 3, celda(formato(p.neto), derecha=True))
            if p.existente:
                self.tabla.setItem(i, 4, celda("Ya registrado", color=SUAVE))
                self.tabla.setItem(i, 5, celda(""))
                continue
            situacion = QComboBox()
            for texto, valor in SITUACIONES:
                situacion.addItem(texto, valor)
            abonado = CampoDinero()
            abonado.setEnabled(False)
            situacion.currentIndexChanged.connect(
                lambda _i, s=situacion, a=abonado: a.setEnabled(s.currentData() == "abono"))
            self.tabla.setCellWidget(i, 4, situacion)
            self.tabla.setCellWidget(i, 5, abonado)
        ajustar_columnas(self.tabla)
        self.tabla.setColumnWidth(4, 200)
        self.tabla.setColumnWidth(5, 150)
        if jugador_id and self.propuestas:
            j = svc_jug.obtener_jugador(self.con, jugador_id)
            pendientes = sum(1 for p in self.propuestas if not p.existente)
            self.info.setText(f"Alta: {fecha_corta(de_iso(j.fecha_alta))} · {pendientes} por capturar")
        elif not jugador_id:
            self.info.setText("")

    def _marcar_todo(self, valor: str) -> None:
        for i in range(self.tabla.rowCount()):
            w = self.tabla.cellWidget(i, 4)
            if isinstance(w, QComboBox):
                w.setCurrentIndex(w.findData(valor))

    def leer(self) -> list[cg.SaldoInicial]:
        filas = []
        for i, p in enumerate(self.propuestas):
            situacion, abonado = self.tabla.cellWidget(i, 4), self.tabla.cellWidget(i, 5)
            if p.existente or not isinstance(situacion, QComboBox):
                continue
            valor = situacion.currentData()
            if valor == "nada":
                continue
            if valor == "pagado":
                pagado = p.neto
            elif valor == "debe":
                pagado = 0
            else:
                assert isinstance(abonado, QLineEdit)
                pagado = a_centavos(abonado.text())
                if not 0 < pagado < p.neto:
                    raise ErrorUsuario(f"{p.descripcion}: el abono debe ser mayor a $0.00 y menor a "
                                       f"{formato(p.neto)}.")
            filas.append(cg.SaldoInicial(p.tipo, p.periodo, pagado))
        return filas

    def _guardar(self) -> None:
        jugador_id = self.jugador.jugador_id()
        if jugador_id is None:
            aviso(self, "Primero elige al jugador.")
            return
        try:
            filas = self.leer()
            if not filas:
                raise ErrorUsuario("No hay meses por guardar.")
        except (ErrorUsuario, ValueError) as e:
            error(self, str(e))
            return
        netos = {(p.tipo, p.periodo): p.neto for p in self.propuestas}
        pagado = sum(f.pagado for f in filas)
        debe = sum(netos[(f.tipo, f.periodo)] - f.pagado for f in filas)
        if not confirmar(self, f"Se registrarán {len(filas)} cargos de {self.jugador.currentText()}:\n\n"
                               f"Ya pagado: {formato(pagado)}\nQueda a deber: {formato(debe)}\n\n"
                               "Después solo se pueden corregir cancelando el cargo. ¿Guardar?"):
            return
        try:
            cg.capturar_saldos(self.con, self.sesion, jugador_id, filas)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()
        aviso(self, "Se guardaron los saldos iniciales.")


class PaginaCargos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Cargos", "Mensualidades, inscripciones, cargos extra, becas y saldos iniciales.")
        self.pestanas = QTabWidget()
        self.generar = PestanaGenerar(con, sesion)
        self.cuenta = PestanaCuenta(con, sesion)
        self.pestanas.addTab(self.generar, "Generar cargos")
        self.pestanas.addTab(self.cuenta, "Estado de cuenta")
        self.becas: PestanaBecas | None = None
        self.saldos: PestanaSaldos | None = None
        if sesion.es_admin:
            self.becas = PestanaBecas(con, sesion)
            self.saldos = PestanaSaldos(con, sesion)
            self.pestanas.addTab(self.becas, "Becas")
            self.pestanas.addTab(self.saldos, "Saldos iniciales")
        caja.addWidget(self.pestanas, 1)

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        # Pudieron cambiar jugadores, tutores o ajustes en otras pantallas.
        self.generar.cargar()
        self.cuenta.tutor.cargar(self.cuenta.tutor.tutor_id())
        self.cuenta.cargar()
        if self.saldos:
            self.saldos.jugador.cargar()
            self.saldos.cargar()
        if self.becas:
            self.becas.cargar()
        super().showEvent(evento)
