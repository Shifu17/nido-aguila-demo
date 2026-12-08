"""Pantalla de Jugadores: jugadores y tutores, inscripción de hermanos, bajas, reingresos y ficha médica."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLineEdit, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from nido_aguila.servicios import ajustes, ficha_medica
from nido_aguila.servicios import jugadores as svc
from nido_aguila.servicios.ajustes import categoria_para_anio
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.privacidad import html_aviso
from nido_aguila.servicios.tiempo import de_iso, edad, fecha_corta, hoy, iso, leer_fecha, sumar_anios
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (CampoFecha, Formulario, ajustar_columnas, aviso, barra, boton, caja_pestana,
                                  celda, confirmar, dato_seleccionado, encabezado, error, etiqueta, tabla)
from nido_aguila.ui.documentos import abrir_archivo, guardar_pdf
from nido_aguila.ui.estilos import NARANJA, ROJO, SUAVE, VERDE

COLOR_CERTIFICADO = {"sin": SUAVE, "vencido": ROJO, "por_vencer": NARANJA, "vigente": VERDE}


def combo_categorias(con: sqlite3.Connection, automatica: bool, actual: int | None = None) -> QComboBox:
    """Categorías activas (y la actual del jugador aunque esté inactiva). 'Automática' = según el año."""
    c = QComboBox()
    if automatica:
        c.addItem("Automática (según año de nacimiento)", None)
    for cat in ajustes.listar_categorias(con):
        if cat.activa or cat.id == actual:
            c.addItem(cat.nombre if cat.activa else f"{cat.nombre} (inactiva)", cat.id)
    if actual is not None:
        c.setCurrentIndex(max(0, c.findData(actual)))
    return c


class SelectorTutor(QComboBox):
    """Lista de tutores en la que se puede escribir para buscar."""

    def __init__(self, con: sqlite3.Connection, elegido: int | None = None) -> None:
        super().__init__()
        self.con = con
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completador, linea = self.completer(), self.lineEdit()
        assert completador is not None and linea is not None  # existen porque es editable
        completador.setFilterMode(Qt.MatchFlag.MatchContains)
        completador.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        linea.setPlaceholderText("Escribe el nombre o teléfono del tutor")
        self.setMinimumWidth(300)
        self.cargar(elegido)

    def cargar(self, elegido: int | None = None) -> None:
        self.clear()
        for r in svc.listar_tutores(self.con):
            self.addItem(f"{r.tutor.nombre} · {svc.telefono_texto(r.tutor.telefono)}", r.tutor.id)
        self.setCurrentIndex(self.findData(elegido) if elegido is not None else -1)
        if elegido is None:
            self.setEditText("")

    def tutor_id(self) -> int | None:
        i = self.currentIndex()
        if i < 0 or self.itemText(i) != self.currentText():
            i = self.findText(self.currentText())
        dato = self.itemData(i) if i >= 0 else None
        return dato if isinstance(dato, int) else None


# --- Diálogos ------------------------------------------------------------------------

class DialogoTutor(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 tutor: svc.Tutor | None = None) -> None:
        super().__init__(padre, "Nuevo tutor" if tutor is None else "Datos del tutor")
        self.setMinimumWidth(480)
        self.con, self.sesion, self.original = con, sesion, tutor
        self.tutor_id: int | None = tutor.id if tutor else None
        t = tutor or svc.Tutor(None, "", "")
        self.nombre = QLineEdit(t.nombre)
        self.telefono = QLineEdit(svc.telefono_texto(t.telefono))
        self.telefono.setPlaceholderText("10 dígitos")
        self.telefono2 = QLineEdit(svc.telefono_texto(t.telefono2))
        self.correo = QLineEdit(t.correo or "")
        self.em_nombre = QLineEdit(t.emergencia_nombre or "")
        self.em_parentesco = QLineEdit(t.emergencia_parentesco or "")
        self.em_parentesco.setPlaceholderText("Abuela, tío, papá…")
        self.em_telefono = QLineEdit(svc.telefono_texto(t.emergencia_telefono))
        self.firmo = QCheckBox("Firmó el aviso de privacidad")
        self.firmo.setChecked(t.consentimiento_fecha is not None)
        self.fecha_firma = CampoFecha(de_iso(t.consentimiento_fecha) if t.consentimiento_fecha else hoy())
        self.notas = QLineEdit(t.notas or "")
        for campo in (self.telefono, self.telefono2, self.em_telefono):
            campo.setMaximumWidth(180)
        firma = QHBoxLayout()
        firma.addWidget(self.firmo)
        firma.addWidget(self.fecha_firma)
        firma.addStretch()

        self.formulario.addRow("Nombre completo", self.nombre)
        self.formulario.addRow("Teléfono (WhatsApp)", self.telefono)
        self.formulario.addRow("Otro teléfono", self.telefono2)
        self.formulario.addRow("Correo", self.correo)
        self.seccion("Contacto de emergencia")
        self.formulario.addRow("Nombre", self.em_nombre)
        self.formulario.addRow("Parentesco", self.em_parentesco)
        self.formulario.addRow("Teléfono", self.em_telefono)
        self.seccion("Aviso de privacidad")
        self.formulario.addRow("", firma)
        self.formulario.addRow(etiqueta("Sin el aviso firmado no se puede capturar la ficha médica de sus hijos. "
                                        "Se imprime desde la lista de tutores.", "ayuda"))
        self.formulario.addRow("Notas", self.notas)
        self.firmo.toggled.connect(self.fecha_firma.setEnabled)
        self.fecha_firma.setEnabled(self.firmo.isChecked())

    def guardar(self) -> bool | None:
        firma = iso(self.fecha_firma.fecha("la fecha de firma")) if self.firmo.isChecked() else None
        t = svc.Tutor(self.tutor_id, self.nombre.text(), self.telefono.text(), self.telefono2.text(),
                      self.correo.text(), self.em_nombre.text(), self.em_parentesco.text(), self.em_telefono.text(),
                      firma, self.notas.text())
        if self.tutor_id is None:
            mismos = svc.tutores_con_telefono(self.con, self.telefono.text())
            if mismos and not confirmar(self, "Ya hay un tutor con ese teléfono: "
                                        + ", ".join(x.nombre for x in mismos)
                                        + ".\n\n¿Registrar otro tutor de todas formas?"):
                return False
        self.tutor_id = svc.guardar_tutor(self.con, self.sesion, t)
        return None


class DialogoJugador(Formulario):
    """Inscribir (con botón para seguir con el siguiente hermano) o editar a un jugador."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 jugador: svc.Jugador | None = None, tutor_id: int | None = None) -> None:
        super().__init__(padre, "Inscribir jugador" if jugador is None else "Editar jugador")
        self.setMinimumWidth(520)
        self.con, self.sesion, self.original = con, sesion, jugador
        self.inscritos: list[str] = []
        self.tutor = SelectorTutor(con, jugador.tutor_id if jugador else tutor_id)
        nuevo_tutor = boton("Nuevo tutor…")
        nuevo_tutor.clicked.connect(self._nuevo_tutor)
        fila_tutor = QHBoxLayout()
        fila_tutor.addWidget(self.tutor, 1)
        fila_tutor.addWidget(nuevo_tutor)
        self.nombre = QLineEdit(jugador.nombre if jugador else "")
        self.nacimiento = CampoFecha(de_iso(jugador.fecha_nac) if jugador else None)
        self.categoria = combo_categorias(con, automatica=jugador is None,
                                          actual=jugador.categoria_id if jugador else None)
        self.que_toca = etiqueta("", "ayuda")
        self.numero = QSpinBox()
        self.numero.setRange(1, svc.MAX_NUMERO)
        self.numero.setValue(jugador.numero if jugador else svc.siguiente_numero(con))
        self.numero.setFixedWidth(110)
        self.formulario.addRow("Tutor", fila_tutor)
        self.formulario.addRow("Nombre del jugador", self.nombre)
        self.formulario.addRow("Fecha de nacimiento", self.nacimiento)
        self.formulario.addRow("Categoría", self.categoria)
        self.formulario.addRow("", self.que_toca)
        self.formulario.addRow("Número de jugador", self.numero)
        self.alta = CampoFecha(hoy())
        self.exito = etiqueta("", "exito")
        self.exito.hide()
        if jugador is None:
            self.formulario.addRow("Fecha de alta", self.alta)
            self.formulario.addRow(etiqueta("Para jugadores que ya estaban en el club, pon la fecha en que "
                                            "entraron.", "ayuda"))
            self.formulario.addRow(self.exito)
            otro = self.botones.addButton("Guardar e inscribir a otro hermano",
                                          QDialogButtonBox.ButtonRole.ActionRole)
            otro.clicked.connect(self._guardar_y_otro)
        self.nacimiento.textChanged.connect(self._actualizar_categoria)
        self.categoria.currentIndexChanged.connect(self._actualizar_categoria)
        self._actualizar_categoria()

    def _nuevo_tutor(self) -> None:
        d = DialogoTutor(self, self.con, self.sesion)
        if d.exec() and d.tutor_id is not None:
            self.tutor.cargar(d.tutor_id)

    def _actualizar_categoria(self) -> None:
        try:
            nacimiento = leer_fecha(self.nacimiento.text())
        except ValueError:
            self.que_toca.setText("Escribe la fecha de nacimiento como día/mes/año.")
            return
        anios = edad(nacimiento)
        elegida = self.categoria.currentData()
        if elegida is not None:
            self.que_toca.setText(f"{anios} años. Categoría elegida a mano.")
            return
        c = categoria_para_anio(self.con, nacimiento.year)
        if c is None:
            self.que_toca.setText(f"{anios} años. No hay categoría para nacidos en {nacimiento.year}: "
                                  "elígela a mano.")
        else:
            self.que_toca.setText(f"{anios} años. Le toca la categoría {c.nombre} "
                                  f"(mensualidad {formato(c.cuota)}).")

    def guardar(self) -> bool | None:
        tutor_id = self.tutor.tutor_id()
        if tutor_id is None:
            raise ErrorUsuario("Elige al tutor de la lista o registra uno nuevo.")
        nacimiento = self.nacimiento.fecha("la fecha de nacimiento")
        categoria = self.categoria.currentData()
        if self.original is None:
            svc.inscribir_jugador(self.con, self.sesion, tutor_id, self.nombre.text(), nacimiento, categoria,
                                  self.numero.value(), self.alta.fecha("la fecha de alta"))
            self.inscritos.append(" ".join(self.nombre.text().split()))
        else:
            svc.editar_jugador(self.con, self.sesion, self.original.id, tutor_id, self.nombre.text(), nacimiento,
                               categoria, self.numero.value())
        return None

    def _guardar_y_otro(self) -> None:
        try:
            self.guardar()
        except (ErrorUsuario, ValueError) as e:
            self.mensaje.setText(str(e))
            self.mensaje.show()
            return
        self.mensaje.hide()
        self.exito.setText(f"✓ Se inscribió a {self.inscritos[-1]} con el número {self.numero.value()}. "
                           "Escribe los datos del siguiente hermano.")
        self.exito.show()
        self.nombre.clear()
        self.nacimiento.clear()
        self.categoria.setCurrentIndex(0)
        self.numero.setValue(svc.siguiente_numero(self.con))
        self.nombre.setFocus()


class DialogoBaja(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, fila: svc.FilaJugador) -> None:
        super().__init__(padre, "Dar de baja")
        self.con, self.sesion, self.jugador = con, sesion, fila.jugador
        self.motivo = QComboBox()
        self.motivo.setEditable(True)
        self.motivo.addItems(svc.MOTIVOS_BAJA)
        self.motivo.setCurrentIndex(-1)
        linea = self.motivo.lineEdit()
        assert linea is not None
        linea.setPlaceholderText("Elige o escribe el motivo")
        self.fecha = CampoFecha(hoy())
        self.formulario.addRow("Jugador", etiqueta(f"#{fila.jugador.numero} {fila.jugador.nombre} · {fila.categoria}"))
        self.formulario.addRow("Motivo", self.motivo)
        self.formulario.addRow("Fecha de baja", self.fecha)
        self.formulario.addRow(etiqueta("La baja no borra nada: su historial y sus pagos se conservan y puede "
                                        "reingresar después.", "ayuda"))
        self.boton_guardar.setText("Dar de baja")

    def guardar(self) -> bool | None:
        svc.dar_de_baja(self.con, self.sesion, self.jugador.id, self.motivo.currentText(),
                        self.fecha.fecha("la fecha de baja"))
        return None


class DialogoReingreso(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, fila: svc.FilaJugador) -> None:
        super().__init__(padre, "Reingreso")
        self.con, self.sesion, self.jugador = con, sesion, fila.jugador
        self.fecha = CampoFecha(hoy())
        self.categoria = combo_categorias(con, automatica=True)
        self.nota = QLineEdit()
        self.nota.setPlaceholderText("Opcional")
        self.formulario.addRow("Jugador", etiqueta(f"#{fila.jugador.numero} {fila.jugador.nombre}"))
        self.formulario.addRow("Fecha de reingreso", self.fecha)
        self.formulario.addRow("Categoría", self.categoria)
        self.formulario.addRow("Nota", self.nota)
        self.formulario.addRow(etiqueta("Conserva su número de jugador. Si su categoría cambió de temporada, "
                                        "entra a la que le toca ahora.", "ayuda"))
        self.boton_guardar.setText("Reingresar")

    def guardar(self) -> bool | None:
        svc.reingresar(self.con, self.sesion, self.jugador.id, self.fecha.fecha("la fecha de reingreso"),
                       self.categoria.currentData(), self.nota.text())
        return None


class DialogoHistorial(QDialog):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, fila: svc.FilaJugador) -> None:
        super().__init__(padre)
        self.setWindowTitle(f"Historial de {fila.jugador.nombre}")
        self.setMinimumSize(560, 300)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 20, 20, 16)
        caja.addWidget(etiqueta(f"#{fila.jugador.numero} {fila.jugador.nombre}", "titulo2"))
        self.tabla = tabla(["Movimiento", "Fecha", "Motivo o nota", "Registró"])
        movimientos = svc.historial(con, fila.jugador.id)
        self.tabla.setRowCount(len(movimientos))
        for i, m in enumerate(movimientos):
            self.tabla.setItem(i, 0, celda(svc.MOVIMIENTOS[m.tipo]))
            self.tabla.setItem(i, 1, celda(fecha_corta(m.fecha)))
            self.tabla.setItem(i, 2, celda(m.motivo or ""))
            self.tabla.setItem(i, 3, celda(m.usuario or ""))
        ajustar_columnas(self.tabla)
        caja.addWidget(self.tabla)
        cerrar = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        cerrar.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        cerrar.rejected.connect(self.reject)
        caja.addWidget(cerrar)


class DialogoFicha(Formulario):
    """Ficha médica (solo administradores). Abrirla queda registrado en la bitácora."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, fila: svc.FilaJugador) -> None:
        super().__init__(padre, f"Ficha médica — {fila.jugador.nombre}")
        self.setMinimumWidth(500)
        self.con, self.sesion, self.jugador = con, sesion, fila.jugador
        f = ficha_medica.leer_ficha(con, sesion, fila.jugador.id)
        self.sangre = QComboBox()
        self.sangre.addItem("No se sabe", "")
        for tipo in ficha_medica.TIPOS_SANGRE:
            self.sangre.addItem(tipo, tipo)
        self.sangre.setCurrentIndex(max(0, self.sangre.findData(f.tipo_sangre)))
        self.sangre.setFixedWidth(140)
        self.alergias = QLineEdit(f.alergias)
        self.padecimientos = QLineEdit(f.padecimientos)
        self.medicamentos = QLineEdit(f.medicamentos)
        self.servicio = QComboBox()
        self.servicio.setEditable(True)
        self.servicio.addItems(ficha_medica.SERVICIOS_MEDICOS)
        self.servicio.setEditText(f.servicio_medico)
        self.notas = QLineEdit(f.notas)
        for campo, ejemplo in ((self.alergias, "Medicamentos, alimentos, picaduras…"),
                               (self.padecimientos, "Asma, diabetes, lesiones…"),
                               (self.medicamentos, "Los que toma de forma regular")):
            campo.setPlaceholderText(ejemplo)
        self.cert_fecha = CampoFecha(de_iso(f.certificado_fecha) if f.certificado_fecha else None)
        self.cert_vence = CampoFecha(de_iso(f.certificado_vence) if f.certificado_vence else None)
        self.estado = etiqueta(ficha_medica.estado_certificado(f.certificado_vence).texto, "ayuda")
        if not ficha_medica.tiene_consentimiento(con, fila.jugador.id):
            alerta = etiqueta("El tutor todavía no firma el aviso de privacidad. Regístralo en sus datos antes de "
                              "capturar la ficha médica.", "advertencia")
            self.formulario.addRow(alerta)
            for w in (self.sangre, self.alergias, self.padecimientos, self.medicamentos, self.servicio, self.notas,
                      self.cert_fecha, self.cert_vence, self.boton_guardar):
                w.setEnabled(False)
        self.formulario.addRow("Jugador", etiqueta(f"#{fila.jugador.numero} {fila.jugador.nombre} · "
                                                   f"tutor {fila.tutor}"))
        self.formulario.addRow("Tipo de sangre", self.sangre)
        self.formulario.addRow("Alergias", self.alergias)
        self.formulario.addRow("Padecimientos", self.padecimientos)
        self.formulario.addRow("Medicamentos", self.medicamentos)
        self.formulario.addRow("Servicio médico", self.servicio)
        self.formulario.addRow("Notas", self.notas)
        self.seccion("Certificado médico")
        self.formulario.addRow("Fecha del certificado", self.cert_fecha)
        self.formulario.addRow("Vence", self.cert_vence)
        self.formulario.addRow("", self.estado)
        self.formulario.addRow(etiqueta("Dato confidencial: solo lo ven los administradores y cada consulta queda "
                                        "registrada.", "ayuda"))
        self.cert_fecha.editingFinished.connect(self._sugerir_vencimiento)

    def _sugerir_vencimiento(self) -> None:
        """Al escribir la fecha del certificado, propone que venza en un año."""
        if self.cert_vence.vacia() and not self.cert_fecha.vacia():
            try:
                self.cert_vence.poner(sumar_anios(self.cert_fecha.fecha(), 1))
            except ValueError:
                pass

    def guardar(self) -> bool | None:
        expedido = None if self.cert_fecha.vacia() else iso(self.cert_fecha.fecha("la fecha del certificado"))
        vence = None if self.cert_vence.vacia() else iso(self.cert_vence.fecha("el vencimiento del certificado"))
        ficha_medica.guardar_ficha(self.con, self.sesion, self.jugador.id, ficha_medica.Ficha(
            self.sangre.currentData() or "", self.alergias.text(), self.padecimientos.text(),
            self.medicamentos.text(), self.servicio.currentText(), self.notas.text(), expedido, vence))
        return None


# --- Pestañas ------------------------------------------------------------------------

class PestanaJugadores(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, al_cambiar: Callable[[], None]) -> None:
        super().__init__()
        self.con, self.sesion, self.al_cambiar = con, sesion, al_cambiar
        caja = caja_pestana(self)
        self.buscar = QLineEdit()
        self.buscar.setPlaceholderText("Buscar por nombre, número, tutor o teléfono")
        self.buscar.setClearButtonEnabled(True)
        self.buscar.setMinimumWidth(340)
        self.categoria = QComboBox()
        self.estado = QComboBox()
        for texto, valor in (("Activos", "activo"), ("Bajas", "baja"), ("Todos", None)):
            self.estado.addItem(texto, valor)
        self.contador = etiqueta("", "contador")
        filtros = QHBoxLayout()
        filtros.addWidget(self.buscar)
        filtros.addWidget(self.categoria)
        filtros.addWidget(self.estado)
        filtros.addStretch()
        filtros.addWidget(self.contador)
        caja.addLayout(filtros)

        inscribir, editar = boton("Inscribir jugador", "primario"), boton("Editar")
        baja, reingreso, historia = boton("Dar de baja"), boton("Reingreso"), boton("Historial")
        inscribir.clicked.connect(self._inscribir)
        editar.clicked.connect(self._editar)
        baja.clicked.connect(self._baja)
        reingreso.clicked.connect(self._reingreso)
        historia.clicked.connect(self._historial)
        botones: list[QWidget] = [inscribir, editar, baja, reingreso, historia]
        if sesion.es_admin:
            ficha = boton("Ficha médica")
            ficha.clicked.connect(self._ficha)
            botones.append(ficha)
        caja.addLayout(barra(*botones))

        columnas = ["No.", "Jugador", "Nacimiento", "Categoría", "Tutor", "Teléfono", "Estado"]
        if sesion.es_admin:
            columnas.append("Certificado médico")
        self.tabla = tabla(columnas)
        self.tabla.doubleClicked.connect(self._editar)
        caja.addWidget(self.tabla)

        self.cargar_categorias()
        self.buscar.textChanged.connect(self.cargar)
        self.categoria.currentIndexChanged.connect(self.cargar)
        self.estado.currentIndexChanged.connect(self.cargar)
        self.cargar()

    def cargar_categorias(self) -> None:
        elegida = self.categoria.currentData()
        self.categoria.blockSignals(True)
        self.categoria.clear()
        self.categoria.addItem("Todas las categorías", None)
        for c in ajustes.listar_categorias(self.con, solo_activas=True):
            self.categoria.addItem(c.nombre, c.id)
        self.categoria.setCurrentIndex(max(0, self.categoria.findData(elegida)))
        self.categoria.blockSignals(False)

    def cargar(self) -> None:
        filas = svc.buscar_jugadores(self.con, self.buscar.text(), self.categoria.currentData(),
                                     self.estado.currentData())
        vencimientos = ficha_medica.vencimientos_certificado(self.con, self.sesion) if self.sesion.es_admin else {}
        self.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            j = f.jugador
            nacimiento = de_iso(j.fecha_nac)
            activo = j.estatus == "activo"
            self.tabla.setItem(i, 0, celda(str(j.numero), dato=f))
            self.tabla.setItem(i, 1, celda(j.nombre))
            self.tabla.setItem(i, 2, celda(fecha_corta(nacimiento), ayuda=f"{edad(nacimiento)} años"))
            self.tabla.setItem(i, 3, celda(f.categoria))
            self.tabla.setItem(i, 4, celda(f.tutor))
            self.tabla.setItem(i, 5, celda(svc.telefono_texto(f.telefono)))
            self.tabla.setItem(i, 6, celda(svc.ESTATUS[j.estatus], color="" if activo else ROJO))
            if self.sesion.es_admin:
                if activo:
                    e = ficha_medica.estado_certificado(vencimientos.get(j.id))
                    self.tabla.setItem(i, 7, celda(e.texto, color=COLOR_CERTIFICADO[e.clave]))
                else:
                    self.tabla.setItem(i, 7, celda(""))
        # Con el filtro «Activos» la columna Estado sobra.
        self.tabla.setColumnHidden(6, self.estado.currentData() == "activo")
        ajustar_columnas(self.tabla, maximos={1: 260, 4: 220})
        n = len(filas)
        self.contador.setText(f"{n} jugador" + ("" if n == 1 else "es"))

    def _seleccion(self) -> svc.FilaJugador | None:
        f = dato_seleccionado(self.tabla)
        if not isinstance(f, svc.FilaJugador):
            aviso(self, "Primero elige un jugador de la lista.")
            return None
        return f

    def _inscribir(self) -> None:
        DialogoJugador(self, self.con, self.sesion).exec()
        self.al_cambiar()

    def _editar(self) -> None:
        f = self._seleccion()
        if f and DialogoJugador(self, self.con, self.sesion, f.jugador).exec():
            self.al_cambiar()

    def _baja(self) -> None:
        f = self._seleccion()
        if not f:
            return
        if f.jugador.estatus == "baja":
            aviso(self, f"{f.jugador.nombre} ya está dado de baja.")
            return
        if DialogoBaja(self, self.con, self.sesion, f).exec():
            self.al_cambiar()

    def _reingreso(self) -> None:
        f = self._seleccion()
        if not f:
            return
        if f.jugador.estatus == "activo":
            aviso(self, f"{f.jugador.nombre} está activo. Para ver sus bajas, filtra por «Bajas».")
            return
        if DialogoReingreso(self, self.con, self.sesion, f).exec():
            self.al_cambiar()

    def _historial(self) -> None:
        f = self._seleccion()
        if f:
            DialogoHistorial(self, self.con, f).exec()

    def _ficha(self) -> None:
        f = self._seleccion()
        if not f:
            return
        try:
            d = DialogoFicha(self, self.con, self.sesion, f)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        if d.exec():
            self.cargar()


class PestanaTutores(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, al_cambiar: Callable[[], None]) -> None:
        super().__init__()
        self.con, self.sesion, self.al_cambiar = con, sesion, al_cambiar
        caja = caja_pestana(self)
        self.buscar = QLineEdit()
        self.buscar.setPlaceholderText("Buscar por tutor, teléfono o nombre de sus hijos")
        self.buscar.setClearButtonEnabled(True)
        self.buscar.setMinimumWidth(340)
        self.contador = etiqueta("", "contador")
        filtros = QHBoxLayout()
        filtros.addWidget(self.buscar)
        filtros.addStretch()
        filtros.addWidget(self.contador)
        caja.addLayout(filtros)
        nuevo, editar = boton("Nuevo tutor", "primario"), boton("Editar")
        hijo, aviso_pdf = boton("Inscribir hijo"), boton("Imprimir aviso de privacidad")
        nuevo.clicked.connect(self._nuevo)
        editar.clicked.connect(self._editar)
        hijo.clicked.connect(self._hijo)
        aviso_pdf.clicked.connect(self._aviso)
        caja.addLayout(barra(nuevo, editar, hijo, aviso_pdf))
        self.tabla = tabla(["Tutor", "Teléfono", "Hijos activos", "Contacto de emergencia", "Aviso de privacidad"])
        self.tabla.doubleClicked.connect(self._editar)
        caja.addWidget(self.tabla)
        self.buscar.textChanged.connect(self.cargar)
        self.cargar()

    def cargar(self) -> None:
        lista = svc.listar_tutores(self.con, self.buscar.text())
        self.tabla.setRowCount(len(lista))
        for i, r in enumerate(lista):
            t = r.tutor
            emergencia = " · ".join(x for x in (t.emergencia_nombre, t.emergencia_parentesco,
                                                svc.telefono_texto(t.emergencia_telefono)) if x)
            firmado = (celda(f"Firmado {fecha_corta(t.consentimiento_fecha)}", color=VERDE)
                       if t.consentimiento_fecha else celda("Pendiente", color=ROJO))
            activos = ", ".join(r.activos) or "Ninguno"
            self.tabla.setItem(i, 0, celda(t.nombre, dato=t))
            self.tabla.setItem(i, 1, celda(svc.telefono_texto(t.telefono)))
            self.tabla.setItem(i, 2, celda(activos, ayuda="\n".join(r.hijos), color="" if r.activos else SUAVE))
            self.tabla.setItem(i, 3, celda(emergencia))
            self.tabla.setItem(i, 4, firmado)
        ajustar_columnas(self.tabla, maximos={0: 240, 2: 340, 3: 300})
        n = len(lista)
        self.contador.setText(f"{n} tutor" + ("" if n == 1 else "es"))

    def _seleccion(self) -> svc.Tutor | None:
        t = dato_seleccionado(self.tabla)
        if not isinstance(t, svc.Tutor):
            aviso(self, "Primero elige un tutor de la lista.")
            return None
        return t

    def _nuevo(self) -> None:
        d = DialogoTutor(self, self.con, self.sesion)
        if not d.exec() or d.tutor_id is None:
            return
        self.al_cambiar()
        if confirmar(self, "Se registró al tutor. ¿Inscribir ahora a sus hijos?"):
            DialogoJugador(self, self.con, self.sesion, tutor_id=d.tutor_id).exec()
            self.al_cambiar()

    def _editar(self) -> None:
        t = self._seleccion()
        if t and DialogoTutor(self, self.con, self.sesion, t).exec():
            self.al_cambiar()

    def _hijo(self) -> None:
        t = self._seleccion()
        if t:
            DialogoJugador(self, self.con, self.sesion, tutor_id=t.id).exec()
            self.al_cambiar()

    def _aviso(self) -> None:
        t = self._seleccion()
        if not t or t.id is None:
            return
        html = html_aviso(ajustes.leer_general(self.con), t, svc.hijos_de(self.con, t.id, solo_activos=True),
                          ajustes.logos(self.con))
        ruta = ajustes.carpeta_de(self.con) / "documentos" / f"aviso_privacidad_{t.id}.pdf"
        try:
            guardar_pdf(html, ruta)
        except OSError as e:
            error(self, f"No se pudo crear el PDF: {e}")
            return
        abrir_archivo(ruta)


class PaginaJugadores(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Jugadores", "Inscripciones, tutores, bajas y reingresos.")
        self.pestanas = QTabWidget()
        self.jugadores = PestanaJugadores(con, sesion, self.recargar)
        self.tutores = PestanaTutores(con, sesion, self.recargar)
        self.pestanas.addTab(self.jugadores, "Jugadores")
        self.pestanas.addTab(self.tutores, "Tutores y familias")
        caja.addWidget(self.pestanas, 1)

    def recargar(self) -> None:
        self.jugadores.cargar()
        self.tutores.cargar()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        # Las categorías pudieron cambiar en Ajustes.
        self.jugadores.cargar_categorias()
        self.recargar()
        super().showEvent(evento)
