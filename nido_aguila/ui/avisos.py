"""Avisos por WhatsApp: a quién le toca, el mensaje listo para revisar, lo ya enviado y las plantillas."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QPlainTextEdit, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from nido_aguila.servicios import avisos
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import telefono_texto
from nido_aguila.servicios.tiempo import de_iso, fecha_corta, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (CampoFecha, ajustar_columnas, aviso, barra, boton, caja_pestana, celda, confirmar,
                                  dato_seleccionado, encabezado, error, etiqueta, tabla)
from nido_aguila.ui.documentos import abrir_enlace
from nido_aguila.ui.estilos import DORADO_OSCURO, ROJO, SUAVE, VERDE


def _cuando(fecha_hora: str | None, al: date) -> str:
    """'Hoy 09:30', 'Ayer 18:00' o '02/12/2026'."""
    if not fecha_hora:
        return ""
    dia = de_iso(fecha_hora)
    if dia == al:
        return f"Hoy {fecha_hora[11:16]}"
    if dia == al - timedelta(days=1):
        return f"Ayer {fecha_hora[11:16]}"
    return fecha_corta(dia)


def _copiar(texto: str) -> None:
    portapapeles = QGuiApplication.clipboard()
    if portapapeles is not None:
        portapapeles.setText(texto)


class EditorMensaje(QWidget):
    """El mensaje de una familia, editable antes de enviarlo, con los botones para abrir WhatsApp o copiarlo."""

    enviado = Signal(object)          # el Aviso que se abrió en WhatsApp

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.aviso: avisos.Aviso | None = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(8)
        self.titulo = etiqueta("", "titulo2")
        self.para = etiqueta("", "contador")
        self.texto = QPlainTextEdit()
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.setPlaceholderText("Elige una familia de la lista para ver su mensaje.")
        self.nota = etiqueta("Puedes cambiar el texto antes de enviarlo. WhatsApp se abre con el mensaje escrito: "
                             "revísalo ahí y presiona enviar.", "ayuda")
        self.abrir = boton("Abrir WhatsApp", "primario")
        self.copiar = boton("Copiar mensaje")
        self.original = boton("Volver al texto original")
        self.abrir.clicked.connect(self._abrir)
        self.copiar.clicked.connect(self._copiar)
        self.original.clicked.connect(lambda: self.poner(self.aviso))
        for w in (self.titulo, self.para):
            caja.addWidget(w)
        caja.addWidget(self.texto, 1)
        caja.addWidget(self.nota)
        caja.addLayout(barra(self.abrir, self.copiar, self.original))
        self.poner(None)

    def poner(self, a: avisos.Aviso | None) -> None:
        self.aviso = a
        for b in (self.abrir, self.copiar, self.original):
            b.setEnabled(a is not None)
        self.texto.setReadOnly(a is None)
        if a is None:
            self.titulo.setText("Mensaje")
            self.para.setText("")
            self.texto.setPlainText("")
            return
        self.titulo.setText(f"{avisos.TIPOS[a.tipo]} para {a.tutor}")
        ultimo = f" · último aviso: {_cuando(a.ultimo, hoy())}" if a.ultimo else ""
        self.para.setText(f"WhatsApp {telefono_texto(a.telefono)} · {formato(a.total)}{ultimo}")
        self.texto.setPlainText(avisos.mensaje(self.con, a))

    def _abrir(self) -> None:
        a = self.aviso
        if a is None:
            return
        texto = self.texto.toPlainText().strip()
        try:
            if not texto:
                raise ErrorUsuario("El mensaje está vacío.")
            url = avisos.enlace(a.telefono, texto)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        if not abrir_enlace(url):
            error(self, "No se pudo abrir WhatsApp. Usa «Copiar mensaje» y pégalo en WhatsApp.")
            return
        avisos.registrar_aviso(self.con, self.sesion, a, texto)
        self.enviado.emit(a)

    def _copiar(self) -> None:
        _copiar(self.texto.toPlainText().strip())
        aviso(self, "Mensaje copiado. Pégalo en el chat del tutor en WhatsApp.")


class DialogoAviso(QDialog):
    """El aviso de una sola familia (se abre desde el inicio)."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, a: avisos.Aviso) -> None:
        super().__init__(padre)
        self.setWindowTitle("Aviso por WhatsApp")
        self.resize(560, 520)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(22, 20, 22, 18)
        self.editor = EditorMensaje(con, sesion)
        self.editor.poner(a)
        self.editor.enviado.connect(lambda _a: self.accept())
        caja.addWidget(self.editor, 1)
        cerrar = boton("Cerrar")
        cerrar.clicked.connect(self.reject)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cerrar)
        caja.addLayout(fila)


# --- Por enviar ---------------------------------------------------------------------------------

class PestanaEnviar(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        self.tipo = QComboBox()
        self.tipo.addItem("Recordatorio: vence pronto", "recordatorio")
        self.tipo.addItem("Adeudo: ya venció", "adeudo")
        self.dias = QSpinBox()
        self.dias.setRange(0, 31)
        self.dias.setSuffix(" días")
        self.dias.setValue(leer_general(con).dias_aviso)
        self.dias.setFixedWidth(100)
        self.dias.setToolTip("Cargos que vencen de hoy a estos días (en Ajustes se cambia el valor de siempre)")
        self.etiqueta_dias = etiqueta("Vencen en los próximos")
        self.etiqueta_dias.setWordWrap(False)
        self.ocultar = QCheckBox("Ocultar a los ya avisados")
        self.ocultar.setToolTip("Recordatorio: ya se avisó de este vencimiento. Adeudo: se avisó en los últimos "
                                f"{avisos.REPETIR_ADEUDO_DIAS} días.")
        self.tipo.currentIndexChanged.connect(self.cargar)
        self.dias.valueChanged.connect(self.cargar)
        self.ocultar.toggled.connect(self.cargar)
        for w in (self.tipo, self.etiqueta_dias, self.dias, self.ocultar):
            fila.addWidget(w)
        fila.addStretch()
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)

        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        self.tabla = tabla(["Tutor", "Hijos", "Debe", "Vence", "Último aviso"])
        self.tabla.currentCellChanged.connect(lambda *_: self._elegir())
        cuerpo.addWidget(self.tabla, 3)
        self.editor = EditorMensaje(con, sesion)
        self.editor.enviado.connect(self._enviado)
        cuerpo.addWidget(self.editor, 2)
        caja.addLayout(cuerpo, 1)
        self.cargar()

    def tipo_elegido(self) -> str:
        return self.tipo.currentData() or "recordatorio"

    def cargar(self, *_args, elegir: int | None = None) -> None:
        tipo = self.tipo_elegido()
        recordatorio = tipo == "recordatorio"
        self.etiqueta_dias.setVisible(recordatorio)
        self.dias.setVisible(recordatorio)
        al = hoy()
        lista = avisos.pendientes(self.con, tipo, al, self.dias.value() if recordatorio else None)
        por_avisar = [a for a in lista if not a.ya_avisado]
        mostrar = por_avisar if self.ocultar.isChecked() else lista
        color = DORADO_OSCURO if recordatorio else ROJO
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(len(mostrar))
        for i, a in enumerate(mostrar):
            self.tabla.setItem(i, 0, celda(a.tutor, dato=a, ayuda=telefono_texto(a.telefono)))
            self.tabla.setItem(i, 1, celda(", ".join(h.split()[0] for h in a.hijos), ayuda="\n".join(a.hijos)))
            self.tabla.setItem(i, 2, celda(formato(a.total), derecha=True, color=color))
            self.tabla.setItem(i, 3, celda(fecha_corta(a.vence)))
            self.tabla.setItem(i, 4, celda(_cuando(a.ultimo, al) or "—", color=VERDE if a.ya_avisado else SUAVE))
        ajustar_columnas(self.tabla, maximos={0: 260, 1: 200})
        self.tabla.setCurrentCell(-1, -1)
        self.tabla.blockSignals(False)
        n = len(lista)
        if not n:
            self.resumen.setText("Nadie tiene pagos por vencer en esos días." if recordatorio
                                 else "Nadie tiene pagos vencidos.")
        else:
            self.resumen.setText(f"{n} familia{'s' if n != 1 else ''} · {formato(sum(a.total for a in lista))} · "
                                 f"faltan {len(por_avisar)} por avisar")
        fila = self._fila_siguiente(elegir)
        if fila is not None:
            self.tabla.selectRow(fila)
        self._elegir()

    def _fila_siguiente(self, despues_de: int | None) -> int | None:
        """La primera familia sin aviso después de `despues_de` (o desde arriba)."""
        if despues_de is None:
            return None
        filas = range(self.tabla.rowCount())
        orden = [f for f in filas if f > despues_de] + [f for f in filas if f <= despues_de]
        for f in orden:
            a = self._aviso(f)
            if a is not None and not a.ya_avisado:
                return f
        return None

    def _aviso(self, fila: int) -> avisos.Aviso | None:
        item = self.tabla.item(fila, 0)
        a = item.data(Qt.ItemDataRole.UserRole) if item else None
        return a if isinstance(a, avisos.Aviso) else None

    def _elegir(self) -> None:
        a = dato_seleccionado(self.tabla)
        self.editor.poner(a if isinstance(a, avisos.Aviso) else None)

    def _enviado(self, a: avisos.Aviso) -> None:
        # La familia queda marcada y se pasa sola a la siguiente que falta.
        fila = next((f for f in range(self.tabla.rowCount())
                     if (x := self._aviso(f)) is not None and x.tutor_id == a.tutor_id), -1)
        self.cargar(elegir=fila)

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar()
        super().showEvent(evento)


# --- Enviados -----------------------------------------------------------------------------------

class PestanaEnviados(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        self.desde, self.hasta = CampoFecha(hoy() - timedelta(days=30)), CampoFecha(hoy())
        buscar = boton("Buscar")
        buscar.clicked.connect(self.cargar)
        for w in (etiqueta("Del"), self.desde, etiqueta("al"), self.hasta, buscar):
            fila.addWidget(w)
        fila.addStretch()
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        self.tabla = tabla(["Fecha", "Aviso", "Tutor", "Total", "Envió"])
        self.tabla.currentCellChanged.connect(lambda *_: self._elegir())
        cuerpo.addWidget(self.tabla, 3)
        derecha = QVBoxLayout()
        derecha.addWidget(etiqueta("Mensaje enviado", "titulo2"))
        self.texto = QPlainTextEdit()
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.setReadOnly(True)
        self.texto.setPlaceholderText("Elige un aviso para ver el mensaje.")
        derecha.addWidget(self.texto, 1)
        cuerpo.addLayout(derecha, 2)
        caja.addLayout(cuerpo, 1)
        self.cargar()

    def cargar(self) -> None:
        try:
            desde, hasta = self.desde.fecha("la fecha inicial"), self.hasta.fecha("la fecha final")
        except ValueError as e:
            error(self, str(e))
            return
        lista = avisos.historial(self.con, desde, hasta)
        self.tabla.setRowCount(len(lista))
        for i, a in enumerate(lista):
            self.tabla.setItem(i, 0, celda(f"{fecha_corta(a.fecha)} {a.fecha[11:16]}", dato=a))
            self.tabla.setItem(i, 1, celda(avisos.TIPOS[a.tipo],
                                            color=ROJO if a.tipo == "adeudo" else DORADO_OSCURO))
            self.tabla.setItem(i, 2, celda(a.tutor, ayuda=f"WhatsApp {telefono_texto(a.telefono)}"))
            self.tabla.setItem(i, 3, celda(formato(a.total), derecha=True))
            self.tabla.setItem(i, 4, celda(a.usuario))
        ajustar_columnas(self.tabla, maximos={2: 240})
        n = len(lista)
        self.resumen.setText(f"{n} aviso{'s' if n != 1 else ''}")
        self.texto.setPlainText("")

    def _elegir(self) -> None:
        a = dato_seleccionado(self.tabla)
        self.texto.setPlainText(a.mensaje if isinstance(a, avisos.AvisoEnviado) else "")


# --- Plantillas ---------------------------------------------------------------------------------

class PestanaPlantillas(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.guardadas = avisos.leer_plantillas(con)
        self.tipo_actual = "recordatorio"
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        self.tipo = QComboBox()
        for clave, texto in avisos.TIPOS.items():
            self.tipo.addItem(texto, clave)
        self.tipo.currentIndexChanged.connect(self._cambiar_tipo)
        fila.addWidget(etiqueta("Plantilla"))
        fila.addWidget(self.tipo)
        fila.addStretch()
        caja.addLayout(fila)

        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        izquierda = QVBoxLayout()
        izquierda.addWidget(etiqueta("Texto", "titulo2"))
        self.texto = QPlainTextEdit()
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.textChanged.connect(self._vista)
        izquierda.addWidget(self.texto, 1)
        izquierda.addWidget(etiqueta("Variables (doble clic para agregarla donde está el cursor). "
                                     "*texto* sale en negritas en WhatsApp.", "ayuda"))
        self.variables = QListWidget()
        for nombre, que in avisos.VARIABLES.items():
            item = QListWidgetItem(f"{{{nombre}}}  —  {que}")
            item.setSizeHint(QSize(0, 26))
            self.variables.addItem(item)
        self.variables.setFixedHeight(26 * len(avisos.VARIABLES) + 16)
        self.variables.itemDoubleClicked.connect(lambda item: self._insertar(item.text().split()[0]))
        izquierda.addWidget(self.variables)
        cuerpo.addLayout(izquierda, 1)
        derecha = QVBoxLayout()
        derecha.addWidget(etiqueta("Así se verá (familia de ejemplo)", "titulo2"))
        self.vista = QPlainTextEdit()
        self.vista.setObjectName("mensajeWhatsApp")
        self.vista.setReadOnly(True)
        derecha.addWidget(self.vista, 1)
        cuerpo.addLayout(derecha, 1)
        caja.addLayout(cuerpo, 1)

        self.guardar = boton("Guardar plantilla", "primario")
        self.restaurar = boton("Volver al texto original")
        self.guardar.clicked.connect(self._guardar)
        self.restaurar.clicked.connect(lambda: self.texto.setPlainText(avisos.PLANTILLAS_BASE[self.tipo_actual]))
        self.estado = etiqueta("", "contador")
        fila = barra(self.guardar, self.restaurar)
        fila.addWidget(self.estado)
        caja.addLayout(fila)
        if not sesion.es_admin:
            self.texto.setReadOnly(True)
            self.variables.setEnabled(False)
            self.guardar.hide()
            self.restaurar.hide()
            self.estado.setText("Solo un administrador puede cambiar las plantillas.")
        self._poner()

    def _poner(self) -> None:
        self.texto.setPlainText(self.guardadas[self.tipo_actual])
        self._vista()

    def cambios_sin_guardar(self) -> bool:
        return self.texto.toPlainText().strip() != self.guardadas[self.tipo_actual]

    def _vista(self) -> None:
        self.vista.setPlainText(avisos.ejemplo(self.con, self.tipo_actual, self.texto.toPlainText()))
        if self.sesion.es_admin:
            self.estado.setText("Cambios sin guardar" if self.cambios_sin_guardar() else "")

    def _insertar(self, variable: str) -> None:
        self.texto.insertPlainText(variable)
        self.texto.setFocus()

    def _cambiar_tipo(self) -> None:
        nuevo = self.tipo.currentData()
        if nuevo == self.tipo_actual:
            return
        if self.cambios_sin_guardar() and not confirmar(self, "La plantilla tiene cambios sin guardar. "
                                                              "¿Descartarlos?"):
            self.tipo.blockSignals(True)
            self.tipo.setCurrentIndex(self.tipo.findData(self.tipo_actual))
            self.tipo.blockSignals(False)
            return
        self.tipo_actual = nuevo
        self._poner()

    def _guardar(self) -> None:
        try:
            texto = avisos.guardar_plantilla(self.con, self.sesion, self.tipo_actual, self.texto.toPlainText())
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.guardadas[self.tipo_actual] = texto
        self.texto.setPlainText(texto)
        self.estado.setText("Plantilla guardada.")


class PaginaAvisos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Avisos por WhatsApp",
                   "Recordatorio antes del vencimiento y aviso de adeudo, con el mensaje listo para enviar.")
        self.pestanas = QTabWidget()
        self.enviar = PestanaEnviar(con, sesion)
        self.enviados = PestanaEnviados(con, sesion)
        self.plantillas = PestanaPlantillas(con, sesion)
        self.pestanas.addTab(self.enviar, "Por enviar")
        self.pestanas.addTab(self.enviados, "Enviados")
        self.pestanas.addTab(self.plantillas, "Plantillas")
        self.pestanas.currentChanged.connect(self._cambio_pestana)
        caja.addWidget(self.pestanas, 1)

    def _cambio_pestana(self, indice: int) -> None:
        w = self.pestanas.widget(indice)
        if w is self.enviados:
            self.enviados.cargar()
        elif w is self.enviar:
            self.enviar.cargar()

    def mostrar(self, tipo: str) -> None:
        self.pestanas.setCurrentWidget(self.enviar)
        self.enviar.tipo.setCurrentIndex(self.enviar.tipo.findData(tipo))
