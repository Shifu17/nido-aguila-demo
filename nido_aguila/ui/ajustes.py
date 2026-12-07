"""Pantalla de Ajustes (solo administradores): general, categorías, hermanos, conceptos y usuarios."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from nido_aguila.servicios import ajustes, usuarios
from nido_aguila.servicios.dinero import a_centesimas, formato, porcentaje_texto
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.respaldos import PestanaRespaldos
from nido_aguila.ui.comun import (CampoDinero, Formulario, ajustar_columnas, aviso, barra, boton, caja_pestana,
                                  celda, confirmar, dato_seleccionado, encabezado, error, etiqueta, imagen,
                                  tabla)


class PaginaAjustes(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion,
                 al_restaurar: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Ajustes", "Datos del club, cuotas, descuentos, conceptos de cobro, usuarios y respaldos.")
        self.pestanas = QTabWidget()
        self.general = PestanaGeneral(con, sesion)
        self.categorias = PestanaCategorias(con, sesion)
        self.hermanos = PestanaHermanos(con, sesion)
        self.conceptos = PestanaConceptos(con, sesion)
        self.usuarios = PestanaUsuarios(con, sesion)
        self.pestanas.addTab(self.general, "General")
        self.pestanas.addTab(self.categorias, "Categorías y cuotas")
        self.pestanas.addTab(self.hermanos, "Descuento por hermanos")
        self.pestanas.addTab(self.conceptos, "Conceptos de cobro")
        self.respaldos = PestanaRespaldos(con, sesion, al_restaurar)
        self.pestanas.addTab(self.usuarios, "Usuarios")
        self.pestanas.addTab(self.respaldos, "Respaldos")
        self.pestanas.currentChanged.connect(lambda _i: self.respaldos.cargar()
                                             if self.pestanas.currentWidget() is self.respaldos else None)
        caja.addWidget(self.pestanas, 1)


# --- General -------------------------------------------------------------------------

class PestanaGeneral(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        g = ajustes.leer_general(con)

        self.nombre = QLineEdit(g.club_nombre)
        self.dia = QSpinBox()
        self.dia.setRange(1, 28)
        self.dia.setValue(g.dia_vencimiento)
        self.aviso = QSpinBox()
        self.aviso.setRange(0, 15)
        self.aviso.setSuffix(" días antes")
        self.aviso.setValue(g.dias_aviso)
        self.domicilio = QLineEdit(g.domicilio)
        self.domicilio.setPlaceholderText("Calle, número, colonia y ciudad")
        self.telefono = QLineEdit(g.telefono)
        self.telefono.setPlaceholderText("Teléfono o WhatsApp del club")
        self.nombre.setMaximumWidth(420)
        self.domicilio.setMaximumWidth(420)
        self.telefono.setMaximumWidth(220)
        self.dia.setFixedWidth(110)
        self.aviso.setFixedWidth(160)

        forma = QFormLayout()
        forma.setSpacing(10)
        forma.addRow("Nombre del club", self.nombre)
        forma.addRow("Domicilio", self.domicilio)
        forma.addRow("Teléfono", self.telefono)
        forma.addRow("La mensualidad vence el día", self.dia)
        forma.addRow("Recordatorio por WhatsApp", self.aviso)
        caja.addLayout(forma)
        guardar = boton("Guardar cambios", "primario")
        guardar.clicked.connect(self._guardar)
        caja.addLayout(barra(guardar))

        caja.addSpacing(10)
        caja.addWidget(etiqueta("Logos", "titulo2"))
        caja.addWidget(etiqueta("Aparecen juntos en el inicio de sesión, la barra del menú, los recibos y los reportes. "
                                "PNG o JPG, de preferencia cuadrados. Los cambios se ven al volver a abrir el programa.",
                                "ayuda"))
        fila = QHBoxLayout()
        self.vistas_logo: dict[bool, QLabel] = {}
        for segundo, texto in ((False, "Cambiar logo del club…"), (True, "Cambiar logo del club hermano…")):
            vista = imagen(str(ajustes.logo(self.con, segundo)), 96)
            vista.setFixedSize(110, 110)
            self.vistas_logo[segundo] = vista
            columna = QVBoxLayout()
            columna.addWidget(vista, alignment=Qt.AlignmentFlag.AlignHCenter)
            cambiar = boton(texto)
            cambiar.clicked.connect(lambda _=False, s=segundo: self._cambiar_logo(s))
            columna.addWidget(cambiar)
            fila.addLayout(columna)
            fila.addSpacing(18)
        fila.addStretch()
        caja.addLayout(fila)
        caja.addStretch()

    def _guardar(self) -> None:
        try:
            ajustes.guardar_general(self.con, self.sesion, self.nombre.text(), self.dia.value(), self.aviso.value(),
                                    self.domicilio.text(), self.telefono.text())
        except ErrorUsuario as e:
            error(self, str(e))
            return
        aviso(self, "Se guardaron los ajustes.")

    def _cambiar_logo(self, segundo: bool = False) -> None:
        titulo = "Elige el logo del club hermano" if segundo else "Elige el logo del club"
        archivo, _ = QFileDialog.getOpenFileName(self, titulo, "", "Imágenes (*.png *.jpg *.jpeg)")
        if not archivo:
            return
        try:
            destino = ajustes.guardar_logo(self.con, self.sesion, archivo, segundo)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        nuevo = imagen(str(destino), 96)
        self.vistas_logo[segundo].setPixmap(nuevo.pixmap())


# --- Categorías ----------------------------------------------------------------------

class DialogoCategoria(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 categoria: ajustes.Categoria | None) -> None:
        super().__init__(padre, "Nueva categoría" if categoria is None else "Editar categoría")
        self.con, self.sesion = con, sesion
        self.original = categoria or ajustes.Categoria(None, "", None, None, 0, orden=99)
        c = self.original
        anio = hoy().year
        self.nombre = QLineEdit(c.nombre)
        self.por_anio = QCheckBox("Se asigna por año de nacimiento")
        self.por_anio.setChecked(c.por_anio or categoria is None)
        self.desde, self.hasta = QSpinBox(), QSpinBox()
        for s, v in ((self.desde, c.anio_desde), (self.hasta, c.anio_hasta)):
            s.setRange(1990, anio)
            s.setValue(v or anio - 10)
            s.setFixedWidth(110)
        self.cuota = CampoDinero(c.cuota)
        self.orden = QSpinBox()
        self.orden.setRange(0, 999)
        self.orden.setValue(c.orden)
        self.orden.setFixedWidth(110)
        self.activa = QCheckBox("Activa")
        self.activa.setChecked(c.activa)
        anios = QHBoxLayout()
        anios.addWidget(self.desde)
        anios.addWidget(etiqueta("a"))
        anios.addWidget(self.hasta)
        anios.addStretch()
        self.formulario.addRow("Nombre", self.nombre)
        self.formulario.addRow("", self.por_anio)
        self.formulario.addRow("Nacidos de", anios)
        self.formulario.addRow("Mensualidad", self.cuota)
        self.formulario.addRow("Orden en listas", self.orden)
        self.formulario.addRow("", self.activa)
        self.formulario.addRow(etiqueta("Sin año de nacimiento (por ejemplo Femenil), la categoría se elige a mano "
                                        "al dar de alta al jugador.", "ayuda"))
        self.por_anio.toggled.connect(self._anios_visibles)
        self._anios_visibles(self.por_anio.isChecked())

    def _anios_visibles(self, visible: bool) -> None:
        self.desde.setEnabled(visible)
        self.hasta.setEnabled(visible)

    def guardar(self) -> None:
        por_anio = self.por_anio.isChecked()
        c = replace(self.original, nombre=self.nombre.text(),
                    anio_desde=self.desde.value() if por_anio else None,
                    anio_hasta=self.hasta.value() if por_anio else None,
                    cuota=self.cuota.centavos(), orden=self.orden.value(), activa=self.activa.isChecked())
        ajustes.guardar_categoria(self.con, self.sesion, c)


class PestanaCategorias(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        caja.addWidget(etiqueta("Cada año de nacimiento pertenece a una sola categoría. Las categorías no se borran: "
                                "se desactivan al cambiar de temporada. Cambiar una cuota no altera lo ya cobrado.",
                                "ayuda"))
        nueva, editar = boton("Nueva categoría", "primario"), boton("Editar")
        nueva.clicked.connect(lambda: self._abrir(None))
        editar.clicked.connect(self._editar)
        caja.addLayout(barra(nueva, editar))
        self.tabla = tabla(["Categoría", "Años de nacimiento", "Mensualidad", "Estado"])
        self.tabla.doubleClicked.connect(self._editar)
        caja.addWidget(self.tabla)
        self.cargar()

    def cargar(self) -> None:
        cats = ajustes.listar_categorias(self.con)
        self.tabla.setRowCount(len(cats))
        for i, c in enumerate(cats):
            if c.anio_desde is None:
                anios = "Se elige a mano"
            elif c.anio_desde == c.anio_hasta:
                anios = str(c.anio_desde)
            else:
                anios = f"{c.anio_desde} a {c.anio_hasta}"
            self.tabla.setItem(i, 0, celda(c.nombre, dato=c))
            self.tabla.setItem(i, 1, celda(anios))
            self.tabla.setItem(i, 2, celda(formato(c.cuota), derecha=True))
            self.tabla.setItem(i, 3, celda("Activa" if c.activa else "Inactiva"))
        ajustar_columnas(self.tabla)

    def _editar(self) -> None:
        c = dato_seleccionado(self.tabla)
        if isinstance(c, ajustes.Categoria):
            self._abrir(c)

    def _abrir(self, c: ajustes.Categoria | None) -> None:
        if DialogoCategoria(self, self.con, self.sesion, c).exec():
            self.cargar()


# --- Descuento por hermanos ----------------------------------------------------------

class PestanaHermanos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        caja.addWidget(etiqueta(
            "Descuento en la mensualidad según cuántos hermanos activos tiene el tutor. El hijo con la cuota más "
            "alta paga completo y el descuento se aplica del 2.º hijo en adelante. La última fila vale también "
            "para más hermanos (por ejemplo, la fila de 4 se usa con 5 o 6). Si el jugador tiene beca, se aplica "
            "solo el descuento mayor.", "ayuda"))
        agregar, quitar, guardar = boton("Agregar fila"), boton("Quitar fila"), boton("Guardar tabla", "primario")
        agregar.clicked.connect(self._agregar)
        quitar.clicked.connect(self._quitar)
        guardar.clicked.connect(self._guardar)
        caja.addLayout(barra(guardar, agregar, quitar))
        self.tabla = QTableWidget(0, 2)
        self.tabla.setHorizontalHeaderLabels(["Hermanos activos", "Descuento (%)"])
        self.tabla.verticalHeader().hide()
        self.tabla.setColumnWidth(0, 180)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.setMaximumWidth(380)
        caja.addWidget(self.tabla)
        self.cargar()

    def cargar(self) -> None:
        filas = ajustes.leer_descuentos_hermanos(self.con)
        self.tabla.setRowCount(0)
        for hermanos, pct in filas:
            self._fila(str(hermanos), porcentaje_texto(pct).rstrip("%"))

    def _fila(self, hermanos: str, pct: str) -> None:
        i = self.tabla.rowCount()
        self.tabla.insertRow(i)
        self.tabla.setItem(i, 0, QTableWidgetItem(hermanos))
        self.tabla.setItem(i, 1, QTableWidgetItem(pct))
        for col in (0, 1):
            item = self.tabla.item(i, col)
            if item:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    def _agregar(self) -> None:
        siguiente = 2
        for i in range(self.tabla.rowCount()):
            item = self.tabla.item(i, 0)
            if item and item.text().strip().isdigit():
                siguiente = max(siguiente, int(item.text()) + 1)
        self._fila(str(siguiente), "0")

    def _quitar(self) -> None:
        fila = self.tabla.currentRow()
        if fila >= 0:
            self.tabla.removeRow(fila)

    def leer(self) -> list[tuple[int, int]]:
        filas: list[tuple[int, int]] = []
        for i in range(self.tabla.rowCount()):
            h_item, p_item = self.tabla.item(i, 0), self.tabla.item(i, 1)
            h_txt = h_item.text().strip() if h_item else ""
            p_txt = p_item.text().strip() if p_item else ""
            if not h_txt.isdigit():
                raise ErrorUsuario(f"Fila {i + 1}: escribe el número de hermanos (2, 3, 4…).")
            filas.append((int(h_txt), a_centesimas(p_txt or "0")))
        return filas

    def _guardar(self) -> None:
        try:
            ajustes.guardar_descuentos_hermanos(self.con, self.sesion, self.leer())
        except (ErrorUsuario, ValueError) as e:
            error(self, str(e))
            return
        self.cargar()
        aviso(self, "Se guardó la tabla de descuentos por hermanos.")


# --- Conceptos -----------------------------------------------------------------------

class DialogoConcepto(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 concepto: ajustes.Concepto | None) -> None:
        super().__init__(padre, "Nuevo concepto" if concepto is None else "Editar concepto")
        self.con, self.sesion = con, sesion
        self.original = concepto or ajustes.Concepto(None, "", "otro", 0, False)
        c = self.original
        self.nombre = QLineEdit(c.nombre)
        self.tipo = QComboBox()
        if concepto is None:
            self.tipo.addItem("Otro (torneo, viaje…)", "otro")
            self.tipo.addItem("Uniforme", "uniforme")
        else:
            self.tipo.addItem(ajustes.TIPOS_CONCEPTO[c.tipo], c.tipo)
            self.tipo.setEnabled(False)
        self.precio = CampoDinero(c.precio)
        self.descuentos = QCheckBox("Se le aplican becas y descuento por hermanos")
        self.descuentos.setChecked(c.aplica_descuentos)
        self.activo = QCheckBox("Activo")
        self.activo.setChecked(c.activo)
        self.formulario.addRow("Nombre", self.nombre)
        self.formulario.addRow("Tipo", self.tipo)
        self.formulario.addRow("Precio", self.precio)
        self.formulario.addRow("", self.descuentos)
        self.formulario.addRow("", self.activo)
        if c.tipo == "mensualidad":
            self.precio.setEnabled(False)
            self.precio.setText("Según la categoría")
            self.activo.setEnabled(False)

    def guardar(self) -> None:
        precio = 0 if self.original.tipo == "mensualidad" else self.precio.centavos()
        c = replace(self.original, nombre=self.nombre.text(), tipo=self.tipo.currentData(), precio=precio,
                    aplica_descuentos=self.descuentos.isChecked(), activo=self.activo.isChecked())
        ajustes.guardar_concepto(self.con, self.sesion, c)


class PestanaConceptos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        caja.addWidget(etiqueta("Lo que se le puede cobrar a un jugador. La mensualidad toma el precio de su "
                                "categoría. Agrega aquí torneos, viajes u otros cargos.", "ayuda"))
        nuevo, editar = boton("Nuevo concepto", "primario"), boton("Editar")
        nuevo.clicked.connect(lambda: self._abrir(None))
        editar.clicked.connect(self._editar)
        caja.addLayout(barra(nuevo, editar))
        self.tabla = tabla(["Concepto", "Tipo", "Precio", "Becas y hermanos", "Estado"])
        self.tabla.doubleClicked.connect(self._editar)
        caja.addWidget(self.tabla)
        self.cargar()

    def cargar(self) -> None:
        conceptos = ajustes.listar_conceptos(self.con)
        self.tabla.setRowCount(len(conceptos))
        for i, c in enumerate(conceptos):
            precio = "Según categoría" if c.tipo == "mensualidad" else formato(c.precio)
            self.tabla.setItem(i, 0, celda(c.nombre, dato=c))
            self.tabla.setItem(i, 1, celda(ajustes.TIPOS_CONCEPTO[c.tipo]))
            self.tabla.setItem(i, 2, celda(precio, derecha=True))
            self.tabla.setItem(i, 3, celda("Sí" if c.aplica_descuentos else "No"))
            self.tabla.setItem(i, 4, celda("Activo" if c.activo else "Inactivo"))
        ajustar_columnas(self.tabla)

    def _editar(self) -> None:
        c = dato_seleccionado(self.tabla)
        if isinstance(c, ajustes.Concepto):
            self._abrir(c)

    def _abrir(self, c: ajustes.Concepto | None) -> None:
        if DialogoConcepto(self, self.con, self.sesion, c).exec():
            self.cargar()


# --- Usuarios ------------------------------------------------------------------------

class DialogoUsuario(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 usuario: usuarios.Usuario | None) -> None:
        super().__init__(padre, "Nuevo usuario" if usuario is None else "Editar usuario")
        self.con, self.sesion, self.original = con, sesion, usuario
        self.nombre = QLineEdit(usuario.nombre if usuario else "")
        self.rol = QComboBox()
        for clave, texto in usuarios.ROLES.items():
            self.rol.addItem(texto, clave)
        self.rol.setCurrentIndex(max(0, self.rol.findData(usuario.rol if usuario else "cajero")))
        self.formulario.addRow("Nombre", self.nombre)
        if usuario is None:
            self.usuario = QLineEdit()
            self.clave, self.confirmacion = QLineEdit(), QLineEdit()
            for c in (self.clave, self.confirmacion):
                c.setEchoMode(QLineEdit.EchoMode.Password)
            self.formulario.addRow("Usuario", self.usuario)
            self.formulario.addRow("Rol", self.rol)
            self.formulario.addRow("Contraseña", self.clave)
            self.formulario.addRow("Repite la contraseña", self.confirmacion)
        else:
            self.formulario.addRow("Usuario", etiqueta(usuario.usuario))
            self.formulario.addRow("Rol", self.rol)
        self.formulario.addRow(etiqueta("Administrador: todo, incluidos ajustes, cancelaciones y ficha médica. "
                                        "Cajero: alta de jugadores y cobros.", "ayuda"))

    def guardar(self) -> None:
        if self.original is None:
            if self.clave.text() != self.confirmacion.text():
                raise ErrorUsuario("Las contraseñas no coinciden.")
            usuarios.crear_usuario(self.con, self.sesion, self.usuario.text(), self.nombre.text(),
                                   self.rol.currentData(), self.clave.text())
        else:
            usuarios.editar_usuario(self.con, self.sesion, self.original.id, self.nombre.text(),
                                    self.rol.currentData())


class DialogoClave(Formulario):
    """Cambiar contraseña: la propia (pide la actual) o la de otro usuario (solo administrador)."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 usuario_id: int, nombre: str) -> None:
        super().__init__(padre, "Cambiar contraseña")
        self.con, self.sesion, self.usuario_id = con, sesion, usuario_id
        self.propia = usuario_id == sesion.id
        self.actual, self.nueva, self.confirmacion = QLineEdit(), QLineEdit(), QLineEdit()
        for c in (self.actual, self.nueva, self.confirmacion):
            c.setEchoMode(QLineEdit.EchoMode.Password)
        self.formulario.addRow("Usuario", etiqueta(nombre))
        if self.propia:
            self.formulario.addRow("Contraseña actual", self.actual)
        self.formulario.addRow("Contraseña nueva", self.nueva)
        self.formulario.addRow("Repite la nueva", self.confirmacion)

    def guardar(self) -> None:
        if self.nueva.text() != self.confirmacion.text():
            raise ErrorUsuario("Las contraseñas nuevas no coinciden.")
        usuarios.cambiar_clave(self.con, self.sesion, self.usuario_id, self.nueva.text(),
                               self.actual.text() if self.propia else None)


class PestanaUsuarios(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        caja.addWidget(etiqueta("Cada persona que cobra entra con su usuario: el recibo y el corte de caja dicen "
                                "quién cobró. Los usuarios no se borran, se desactivan.", "ayuda"))
        nuevo, editar = boton("Nuevo usuario", "primario"), boton("Editar")
        clave, activar = boton("Cambiar contraseña"), boton("Activar / desactivar")
        nuevo.clicked.connect(lambda: self._abrir(None))
        editar.clicked.connect(self._editar)
        clave.clicked.connect(self._clave)
        activar.clicked.connect(self._activar)
        caja.addLayout(barra(nuevo, editar, clave, activar))
        self.tabla = tabla(["Nombre", "Usuario", "Rol", "Estado"])
        self.tabla.doubleClicked.connect(self._editar)
        caja.addWidget(self.tabla)
        self.cargar()

    def cargar(self) -> None:
        lista = usuarios.listar_usuarios(self.con)
        self.tabla.setRowCount(len(lista))
        for i, x in enumerate(lista):
            self.tabla.setItem(i, 0, celda(x.nombre, dato=x))
            self.tabla.setItem(i, 1, celda(x.usuario))
            self.tabla.setItem(i, 2, celda(usuarios.ROLES[x.rol]))
            self.tabla.setItem(i, 3, celda("Activo" if x.activo else "Desactivado"))
        ajustar_columnas(self.tabla)

    def _seleccion(self) -> usuarios.Usuario | None:
        x = dato_seleccionado(self.tabla)
        if not isinstance(x, usuarios.Usuario):
            aviso(self, "Primero elige un usuario de la lista.")
            return None
        return x

    def _abrir(self, x: usuarios.Usuario | None) -> None:
        if DialogoUsuario(self, self.con, self.sesion, x).exec():
            self.cargar()

    def _editar(self) -> None:
        x = self._seleccion()
        if x:
            self._abrir(x)

    def _clave(self) -> None:
        x = self._seleccion()
        if x and DialogoClave(self, self.con, self.sesion, x.id, x.nombre).exec():
            aviso(self, f"Se cambió la contraseña de {x.nombre}.")

    def _activar(self) -> None:
        x = self._seleccion()
        if not x:
            return
        verbo = "desactivar" if x.activo else "activar"
        if not confirmar(self, f"¿Seguro que quieres {verbo} a {x.nombre}?"):
            return
        try:
            usuarios.cambiar_activo(self.con, self.sesion, x.id, not x.activo)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()
