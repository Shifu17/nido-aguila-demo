"""Utilería: artículos con existencia y mínimo, entradas, bajas, conteo, préstamos y devoluciones."""
from __future__ import annotations

import sqlite3

from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLineEdit, QPushButton, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from nido_aguila.servicios import inventario as inv
from nido_aguila.servicios.tiempo import fecha_corta, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (CampoFecha, Formulario, ajustar_columnas, aviso, barra, boton, caja_pestana, celda,
                                  dato_seleccionado, encabezado, etiqueta, tabla)
from nido_aguila.ui.estilos import DORADO_OSCURO, ROJO, SUAVE, VERDE


def _piezas(maximo: int = inv.MAX_PIEZAS, minimo: int = 1) -> QSpinBox:
    s = QSpinBox()
    s.setRange(minimo, maximo)
    s.setFixedWidth(110)
    return s


def _repulir(b: QPushButton, nombre: str) -> None:
    b.setObjectName(nombre)
    b.style().unpolish(b)
    b.style().polish(b)


# --- Diálogos -----------------------------------------------------------------------------------

class DialogoArticulo(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 articulo: inv.Articulo | None = None) -> None:
        super().__init__(padre, "Editar artículo" if articulo else "Nuevo artículo")
        self.con, self.sesion, self.articulo = con, sesion, articulo
        self.nombre = QLineEdit(articulo.nombre if articulo else "")
        self.nombre.setPlaceholderText("Balones del 5, conos, petos…")
        self.minimo = _piezas(minimo=0)
        self.minimo.setValue(articulo.minimo if articulo else 0)
        self.minimo.setToolTip("Si hay menos piezas, el inicio avisa que hay que comprar. 0 = sin aviso.")
        self.notas = QLineEdit(articulo.notas if articulo else "")
        self.notas.setPlaceholderText("Opcional: dónde se guarda, marca…")
        self.formulario.addRow("Nombre", self.nombre)
        self.formulario.addRow("Mínimo", self.minimo)
        self.existencia = _piezas(minimo=0)
        self.activo = QCheckBox("Se sigue usando")
        if articulo is None:
            self.formulario.addRow("Piezas que hay hoy", self.existencia)
        else:
            self.activo.setChecked(articulo.activo)
            self.formulario.addRow("", self.activo)
            self.formulario.addRow(etiqueta("La existencia se cambia con Entrada, Baja o Ajustar conteo, para que "
                                            "quede en el historial.", "ayuda"))
        self.formulario.addRow("Notas", self.notas)

    def guardar(self) -> bool | None:
        a = self.articulo
        inv.guardar_articulo(self.con, self.sesion, a.id if a else None, self.nombre.text(), self.minimo.value(),
                             self.notas.text(), self.existencia.value() if a is None else 0,
                             self.activo.isChecked() if a else True)
        return None


class DialogoMovimiento(Formulario):
    """Entrada (llegan piezas), baja (salen) o ajuste por conteo."""

    TITULOS = {"entrada": "Entrada de utilería", "baja": "Baja de utilería", "ajuste": "Ajustar conteo"}

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, articulo: inv.Articulo,
                 tipo: str) -> None:
        super().__init__(padre, self.TITULOS[tipo])
        self.con, self.sesion, self.articulo, self.tipo = con, sesion, articulo, tipo
        self.formulario.addRow("Artículo", etiqueta(articulo.nombre))
        en_bodega = f"{articulo.disponible} en la bodega" + (f" · {articulo.prestado} prestadas"
                                                             if articulo.prestado else "")
        self.formulario.addRow("Hay", etiqueta(en_bodega))
        self.cantidad = _piezas(minimo=0 if tipo == "ajuste" else 1,
                                maximo=max(1, articulo.disponible) if tipo == "baja" else inv.MAX_PIEZAS)
        self.motivo = QLineEdit()
        if tipo == "entrada":
            self.formulario.addRow("Piezas que llegan", self.cantidad)
            self.motivo.setPlaceholderText("Compra, donación de…")
            self.formulario.addRow("De dónde", self.motivo)
        elif tipo == "baja":
            self.formulario.addRow("Piezas que salen", self.cantidad)
            self.motivo.setPlaceholderText("Ponchados, rotos, se perdieron…")
            self.formulario.addRow("Motivo", self.motivo)
            self.boton_guardar.setText("Dar de baja")
            _repulir(self.boton_guardar, "peligro")
        else:
            self.cantidad.setValue(articulo.disponible)
            self.motivo.setText("Conteo físico")
            self.formulario.addRow("Piezas contadas", self.cantidad)
            self.formulario.addRow("Motivo", self.motivo)
            self.formulario.addRow(etiqueta("Cuenta lo que hay en la bodega (sin lo prestado). La diferencia queda "
                                            "en el historial.", "ayuda"))

    def guardar(self) -> bool | None:
        n, motivo = self.cantidad.value(), self.motivo.text()
        if self.tipo == "entrada":
            inv.entrada(self.con, self.sesion, self.articulo.id, n, motivo)
        elif self.tipo == "baja":
            inv.baja(self.con, self.sesion, self.articulo.id, n, motivo)
        else:
            inv.ajustar(self.con, self.sesion, self.articulo.id, n, motivo)
        return None


class DialogoPrestamo(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 articulo: inv.Articulo) -> None:
        super().__init__(padre, "Prestar utilería")
        self.con, self.sesion, self.articulo = con, sesion, articulo
        self.formulario.addRow("Artículo", etiqueta(f"{articulo.nombre} · {articulo.disponible} disponibles"))
        self.cantidad = _piezas(maximo=max(1, articulo.disponible))
        self.a_quien = QLineEdit()
        self.a_quien.setPlaceholderText("Entrenador, categoría o persona")
        self.devolver = CampoFecha()
        self.devolver.setPlaceholderText("dd/mm/aaaa (opcional)")
        self.notas = QLineEdit()
        self.notas.setPlaceholderText("Opcional: para qué es")
        self.formulario.addRow("Piezas", self.cantidad)
        self.formulario.addRow("A quién", self.a_quien)
        self.formulario.addRow("Devolver el", self.devolver)
        self.formulario.addRow("Notas", self.notas)
        self.boton_guardar.setText("Prestar")

    def guardar(self) -> bool | None:
        devolver = None if self.devolver.vacia() else self.devolver.fecha("la fecha de devolución")
        inv.prestar(self.con, self.sesion, self.articulo.id, self.cantidad.value(), self.a_quien.text(), devolver,
                    self.notas.text())
        return None


class DialogoDevolucion(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, p: inv.Prestamo) -> None:
        super().__init__(padre, "Registrar devolución")
        self.con, self.sesion, self.prestamo = con, sesion, p
        self.faltaron = 0
        self.formulario.addRow("Préstamo", etiqueta(f"{p.cantidad} × {p.articulo} a {p.a_quien}"))
        self.formulario.addRow("Desde", etiqueta(fecha_corta(p.fecha)))
        self.devueltos = _piezas(maximo=p.cantidad, minimo=0)
        self.devueltos.setValue(p.cantidad)
        self.nota = etiqueta("", "error")
        self.devueltos.valueChanged.connect(self._nota)
        self.formulario.addRow("Piezas que regresan", self.devueltos)
        self.formulario.addRow(self.nota)
        self.boton_guardar.setText("Registrar")
        self._nota()

    def _nota(self) -> None:
        faltan = self.prestamo.cantidad - self.devueltos.value()
        self.nota.setText(f"Faltan {faltan}: se darán de baja como «no se devolvió»." if faltan else "")
        self.nota.setVisible(bool(faltan))

    def guardar(self) -> bool | None:
        self.faltaron = inv.devolver(self.con, self.sesion, self.prestamo.id, self.devueltos.value())
        return None


class DialogoHistorial(QDialog):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, articulo: inv.Articulo) -> None:
        super().__init__(padre)
        self.setWindowTitle(f"Historial — {articulo.nombre}")
        self.resize(920, 480)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 16)
        caja.addWidget(etiqueta(f"{articulo.nombre}: {articulo.existencia} piezas · {articulo.prestado} prestadas · "
                                f"{articulo.disponible} en la bodega", "titulo2"))
        self.tabla = tabla(["Fecha", "Movimiento", "Existencia", "Detalle", "Usuario"])
        eventos = inv.historial(con, articulo.id)
        self.tabla.setRowCount(len(eventos))
        for i, e in enumerate(eventos):
            self.tabla.setItem(i, 0, celda(f"{fecha_corta(e.fecha)} {e.fecha[11:16]}"))
            self.tabla.setItem(i, 1, celda(e.que))
            cambio = f"{e.cantidad:+d}" if e.cantidad else ""
            self.tabla.setItem(i, 2, celda(cambio, derecha=True, color=VERDE if e.cantidad > 0 else ROJO))
            self.tabla.setItem(i, 3, celda(e.detalle, ayuda=e.detalle))
            self.tabla.setItem(i, 4, celda(e.usuario))
        ajustar_columnas(self.tabla, maximos={3: 320})
        caja.addWidget(self.tabla, 1)
        cerrar = boton("Cerrar")
        cerrar.clicked.connect(self.accept)
        cerrar.setDefault(True)
        cerrar.setFocus()
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cerrar)
        caja.addLayout(fila)


# --- Pestañas -----------------------------------------------------------------------------------

class PestanaArticulos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        self.alerta = QFrame()
        self.alerta.setObjectName("avisoInicio")
        fila = QHBoxLayout(self.alerta)
        fila.setContentsMargins(16, 10, 16, 10)
        self.alerta_texto = etiqueta("")
        fila.addWidget(self.alerta_texto, 1)
        caja.addWidget(self.alerta)
        fila = QHBoxLayout()
        self.ver_todos = QCheckBox("Mostrar los que ya no se usan")
        self.ver_todos.toggled.connect(self.cargar)
        fila.addWidget(self.ver_todos)
        fila.addStretch()
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        acciones: list[tuple[str, str, object]] = []
        if sesion.es_admin:
            acciones.append(("Nuevo artículo", "primario", self._nuevo))
        acciones += [("Entrada", "", lambda: self._movimiento("entrada")), ("Prestar", "", self._prestar)]
        if sesion.es_admin:
            acciones += [("Baja", "peligro", lambda: self._movimiento("baja")),
                         ("Ajustar conteo", "", lambda: self._movimiento("ajuste")), ("Editar", "", self._editar)]
        acciones.append(("Historial", "", self._historial))
        botones = []
        for texto, nombre, accion in acciones:
            b = boton(texto, nombre)
            b.clicked.connect(accion)
            botones.append(b)
        caja.addLayout(barra(*botones))
        self.tabla = tabla(["Artículo", "Existencia", "Prestadas", "En bodega", "Mínimo", "Estado", "Notas"])
        self.tabla.doubleClicked.connect(lambda _i: self._historial())
        caja.addWidget(self.tabla, 1)
        self.cargar()

    def cargar(self, *_args) -> None:
        lista = inv.listar_articulos(self.con, solo_activos=not self.ver_todos.isChecked())
        self.tabla.setRowCount(len(lista))
        for i, a in enumerate(lista):
            self.tabla.setItem(i, 0, celda(a.nombre, dato=a))
            self.tabla.setItem(i, 1, celda(str(a.existencia), derecha=True))
            self.tabla.setItem(i, 2, celda(str(a.prestado) if a.prestado else "", derecha=True))
            self.tabla.setItem(i, 3, celda(str(a.disponible), derecha=True))
            self.tabla.setItem(i, 4, celda(str(a.minimo) if a.minimo else "", derecha=True))
            if not a.activo:
                estado, color = "Ya no se usa", SUAVE
            elif a.faltan:
                estado, color = f"Faltan {a.faltan} para el mínimo", ROJO
            else:
                estado, color = "Bien", VERDE
            self.tabla.setItem(i, 5, celda(estado, color=color))
            self.tabla.setItem(i, 6, celda(a.notas, ayuda=a.notas))
        ajustar_columnas(self.tabla, maximos={0: 260})
        bajos = inv.bajo_minimo(self.con)
        self.alerta.setVisible(bool(bajos))
        self.alerta_texto.setText("Por debajo del mínimo: " + ", ".join(f"{a.nombre} (hay {a.existencia}, mínimo "
                                                                         f"{a.minimo})" for a in bajos))
        n = len(lista)
        self.resumen.setText(f"{n} artículo{'s' if n != 1 else ''}")

    def _elegido(self) -> inv.Articulo | None:
        a = dato_seleccionado(self.tabla)
        if not isinstance(a, inv.Articulo):
            aviso(self, "Primero elige un artículo de la lista.")
            return None
        return a

    def _nuevo(self) -> None:
        if DialogoArticulo(self, self.con, self.sesion).exec():
            self.cargar()

    def _editar(self) -> None:
        a = self._elegido()
        if a and DialogoArticulo(self, self.con, self.sesion, a).exec():
            self.cargar()

    def _movimiento(self, tipo: str) -> None:
        a = self._elegido()
        if a is None:
            return
        if tipo == "baja" and not a.disponible:
            aviso(self, f"No hay piezas de {a.nombre} en la bodega para dar de baja.")
            return
        if DialogoMovimiento(self, self.con, self.sesion, a, tipo).exec():
            self.cargar()

    def _prestar(self) -> None:
        a = self._elegido()
        if a is None:
            return
        if not a.disponible:
            aviso(self, f"No hay piezas de {a.nombre} disponibles: todas están prestadas o no hay existencia.")
            return
        if DialogoPrestamo(self, self.con, self.sesion, a).exec():
            self.cargar()

    def _historial(self) -> None:
        a = self._elegido()
        if a:
            DialogoHistorial(self, self.con, a).exec()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar()
        super().showEvent(evento)


class PestanaPrestamos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        devolver = boton("Registrar devolución", "primario")
        devolver.clicked.connect(self._devolver)
        self.ver_devueltos = QCheckBox("Mostrar devueltos")
        self.ver_devueltos.toggled.connect(self.cargar)
        fila = barra(devolver, self.ver_devueltos)
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        self.tabla = tabla(["Prestado", "Artículo", "Piezas", "A quién", "Devolver el", "Estado", "Notas"])
        self.tabla.doubleClicked.connect(lambda _i: self._devolver())
        caja.addWidget(self.tabla, 1)
        self.cargar()

    def cargar(self, *_args) -> None:
        lista = inv.prestamos(self.con, solo_abiertos=not self.ver_devueltos.isChecked())
        al = hoy()
        self.tabla.setRowCount(len(lista))
        for i, p in enumerate(lista):
            self.tabla.setItem(i, 0, celda(fecha_corta(p.fecha), dato=p))
            self.tabla.setItem(i, 1, celda(p.articulo))
            self.tabla.setItem(i, 2, celda(str(p.cantidad), derecha=True))
            self.tabla.setItem(i, 3, celda(p.a_quien))
            self.tabla.setItem(i, 4, celda(fecha_corta(p.devolver_el)))
            if not p.abierto:
                completo = p.devueltos == p.cantidad
                estado = f"Devuelto el {fecha_corta(p.devuelto)}" + ("" if completo else
                                                                      f" ({p.devueltos} de {p.cantidad})")
                color = SUAVE if completo else ROJO
            elif p.vencido(al):
                estado, color = "Ya debió devolverse", ROJO
            else:
                estado, color = "Prestado", DORADO_OSCURO
            self.tabla.setItem(i, 5, celda(estado, color=color))
            self.tabla.setItem(i, 6, celda(p.notas, ayuda=p.notas))
        ajustar_columnas(self.tabla, maximos={1: 220, 3: 220})
        abiertos = sum(1 for p in lista if p.abierto)
        self.resumen.setText(f"{abiertos} préstamo{'s' if abiertos != 1 else ''} sin devolver")

    def _devolver(self) -> None:
        p = dato_seleccionado(self.tabla)
        if not isinstance(p, inv.Prestamo):
            aviso(self, "Primero elige un préstamo de la lista.")
            return
        if not p.abierto:
            aviso(self, "Ese préstamo ya se devolvió.")
            return
        d = DialogoDevolucion(self, self.con, self.sesion, p)
        if d.exec():
            self.cargar()
            if d.faltaron:
                aviso(self, f"Se dieron de baja {d.faltaron} piezas de {p.articulo} que no se devolvieron.")

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar()
        super().showEvent(evento)


class PaginaUtileria(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Utilería", "Existencias, préstamos y aviso cuando quedan menos del mínimo.")
        self.pestanas = QTabWidget()
        self.articulos = PestanaArticulos(con, sesion)
        self.prestamos = PestanaPrestamos(con, sesion)
        self.pestanas.addTab(self.articulos, "Artículos")
        self.pestanas.addTab(self.prestamos, "Préstamos")
        caja.addWidget(self.pestanas, 1)
