"""Pantallas de Uniformes y Utilería, y el aviso de utilería en el inicio (sin abrir ventanas)."""
from datetime import date

import pytest
from PySide6.QtWidgets import QApplication

from nido_aguila.servicios import ajustes, cobros, uniformes
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import inventario as inv
from nido_aguila.servicios import jugadores as j
from nido_aguila.ui import inicio as ui_inicio
from nido_aguila.ui import uniformes as ui_uni
from nido_aguila.ui import utileria as ui_util
from nido_aguila.ui.cargos import DialogoCargo
from nido_aguila.ui.estilos import QSS

HOY = date(2026, 12, 4)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j, inv, ui_util, ui_inicio):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    for modulo in (uniformes, inv):  # entregas y devoluciones se anotan con la hora
        monkeypatch.setattr(modulo, "ahora", lambda: f"{HOY.isoformat()} 10:00:00")


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def mensajes(monkeypatch) -> list[str]:
    textos: list[str] = []
    for modulo in (ui_uni, ui_util):
        monkeypatch.setattr(modulo, "aviso", lambda _p, t: textos.append(t))
    monkeypatch.setattr(ui_uni, "error", lambda _p, t: textos.append(t))
    return textos


@pytest.fixture
def respuesta(monkeypatch) -> list[bool]:
    """Lo que contesta la persona a las preguntas de confirmación (por omisión, sí)."""
    valor = [True]
    monkeypatch.setattr(ui_uni, "confirmar", lambda _p, _t: valor[0])
    return valor


class NavFalso:
    def __init__(self) -> None:
        self.llamadas: list[tuple[str, object]] = []

    def ir(self, clave: str) -> None:
        self.llamadas.append(("ir", clave))

    def cobrar_a(self, tutor_id: int) -> None:
        self.llamadas.append(("cobrar", tutor_id))

    def estado_de_cuenta(self, tutor_id: int) -> None:
        self.llamadas.append(("cuenta", tutor_id))

    def ver_jugador(self, texto: str) -> None:
        self.llamadas.append(("jugador", texto))


@pytest.fixture
def club(con, admin) -> dict[str, int]:
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    uniforme = cg.concepto_de_tipo(con, "uniforme")
    assert uniforme.id is not None
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(uniforme.id, "Uniforme", "uniforme", 45000, False))
    return {"ana": ana, "uniforme": uniforme.id,
            "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=HOY)}


def test_dialogo_de_pedido(con, admin, club):
    d = ui_uni.DialogoPedido(None, con, admin, club["luis"])
    assert d.prenda.count() == 1 and d.precio.text() == "$450.00"
    d.cantidad.setValue(2)
    assert d.total.text() == "$900.00"
    d._intentar()
    assert "talla" in d.mensaje.text()                     # falta la talla: el diálogo sigue abierto
    d.talla.setEditText("12")
    d.numero.setText("9")
    d._intentar()
    assert d.pedido_id is not None
    p = uniformes.obtener_pedido(con, d.pedido_id)
    assert (p.talla, p.cantidad, p.numero_playera, p.importe) == ("12", 2, "9", 90000)


def test_sin_prendas_no_deja_pedir(con, admin, club):
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(club["uniforme"], "Uniforme", "uniforme", 45000, False,
                                                          activo=False))
    d = ui_uni.DialogoPedido(None, con, admin)
    assert not d.boton_guardar.isEnabled() and "Ajustes" in d.mensaje.text()


def test_pedidos_entregar_y_cobrar(con, admin, cajero, club, mensajes, respuesta):
    pid = uniformes.pedir(con, cajero, club["luis"], club["uniforme"], "10")
    nav = NavFalso()
    p = ui_uni.PestanaPedidos(con, cajero, nav)
    assert p.tabla.rowCount() == 1 and p.tabla.item(0, 6).text() == "$450.00"  # type: ignore[union-attr]
    p._entregar()
    assert "Primero elige" in mensajes[-1]
    p.tabla.selectRow(0)
    p._cobrar()
    assert nav.llamadas == [("cobrar", club["ana"])]
    respuesta[0] = False                                    # «todavía debe»: no se entrega
    p._entregar()
    assert uniformes.obtener_pedido(con, pid).estado == "pendiente"
    respuesta[0] = True
    p._entregar()
    assert uniformes.obtener_pedido(con, pid).estado == "entregado"
    assert p.tabla.rowCount() == 0                          # el filtro es «Por entregar»
    p.estado.setCurrentIndex(p.estado.findData("entregado"))
    assert p.tabla.item(0, 8).text() == "Entregado el 04/12/2026"  # type: ignore[union-attr]


def test_cancelar_solo_administrador(con, admin, cajero, club, monkeypatch):
    uniformes.pedir(con, admin, club["luis"], club["uniforme"], "10")
    textos = [b.text() for b in ui_uni.PestanaPedidos(con, cajero, NavFalso()).findChildren(ui_uni.QPushButton)]
    assert "Cancelar pedido" not in textos
    p = ui_uni.PestanaPedidos(con, admin, NavFalso())
    p.tabla.selectRow(0)
    d = ui_uni.DialogoCancelarPedido(None, con, admin, uniformes.pedidos(con)[0])
    d.motivo.setText("Talla equivocada")
    d._intentar()
    assert uniformes.pedidos(con)[0].estado == "cancelado"


def test_nuevo_pedido_ofrece_cobrar(con, admin, club, monkeypatch, respuesta):
    class Dialogo:
        pedido_id: int | None = None

        def __init__(self, *_args) -> None:
            Dialogo.pedido_id = uniformes.pedir(con, admin, club["luis"], club["uniforme"], "8")

        def exec(self) -> int:
            return 1

    monkeypatch.setattr(ui_uni, "DialogoPedido", Dialogo)
    nav = NavFalso()
    p = ui_uni.PestanaPedidos(con, admin, nav)
    p._nuevo()
    assert nav.llamadas == [("cobrar", club["ana"])] and p.tabla.rowCount() == 1


def test_por_talla_copia_la_lista(con, admin, club, mensajes):
    pid = uniformes.pedir(con, admin, club["luis"], club["uniforme"], "10", 2)
    cobros.cobrar(con, admin, club["ana"], {uniformes.obtener_pedido(con, pid).cargo.id: 90000}, "efectivo")
    t = ui_uni.PestanaPorTalla(con, admin)
    assert t.tabla.rowCount() == 1 and t.tabla.item(0, 3).text() == "2"  # type: ignore[union-attr]
    t._copiar()
    portapapeles = QApplication.clipboard()
    assert portapapeles is not None and "• Talla 10: 2 piezas" in portapapeles.text()
    assert "copiada" in mensajes[-1]


def test_dialogo_de_cargo_ya_no_ofrece_uniformes(con, admin, club):
    d = DialogoCargo(None, con, admin, club["ana"])
    tipos = {d.concepto.itemData(i).tipo for i in range(d.concepto.count())}
    assert "uniforme" not in tipos and "inscripcion" in tipos


def test_articulos_y_prestamos(con, admin, cajero, mensajes):
    balones = inv.guardar_articulo(con, admin, None, "Balones", 8, existencia_inicial=10)
    a = ui_util.PestanaArticulos(con, admin)
    assert a.tabla.rowCount() == 1 and not a.alerta.isVisibleTo(a)
    a.tabla.selectRow(0)
    d = ui_util.DialogoMovimiento(None, con, admin, inv.obtener_articulo(con, balones), "baja")
    d.cantidad.setValue(4)
    d.motivo.setText("Ponchados")
    d._intentar()
    a.cargar()
    assert a.alerta.isVisibleTo(a) and "Balones (hay 6, mínimo 8)" in a.alerta_texto.text()
    assert a.tabla.item(0, 5).text() == "Faltan 2 para el mínimo"  # type: ignore[union-attr]
    # El cajero presta y recibe; no ve los botones de administrador
    c = ui_util.PestanaArticulos(con, cajero)
    textos = {b.text() for b in c.findChildren(ui_util.QPushButton)}
    assert {"Entrada", "Prestar", "Historial"} <= textos and not {"Baja", "Nuevo artículo"} & textos
    p = ui_util.DialogoPrestamo(None, con, cajero, inv.obtener_articulo(con, balones))
    p.cantidad.setValue(3)
    p.a_quien.setText("Profe Juan")
    p.devolver.setText("03/12/2026")
    p._intentar()
    assert "ya pasó" in p.mensaje.text()
    p.devolver.setText("")
    p._intentar()
    t = ui_util.PestanaPrestamos(con, cajero)
    assert t.tabla.rowCount() == 1 and t.tabla.item(0, 5).text() == "Prestado"  # type: ignore[union-attr]
    t.tabla.selectRow(0)
    prestamo = inv.prestamos(con)[0]
    dev = ui_util.DialogoDevolucion(None, con, cajero, prestamo)
    dev.devueltos.setValue(2)
    assert dev.nota.text() == "Faltan 1: se darán de baja como «no se devolvió»."
    dev._intentar()
    assert dev.faltaron == 1 and inv.obtener_articulo(con, balones).existencia == 5
    t.ver_devueltos.setChecked(True)
    assert t.tabla.item(0, 5).text() == "Devuelto el 04/12/2026 (2 de 3)"  # type: ignore[union-attr]
    h = ui_util.DialogoHistorial(None, con, inv.obtener_articulo(con, balones))
    assert h.tabla.rowCount() == 5


def test_ajuste_y_alta_desde_la_pantalla(con, admin):
    d = ui_util.DialogoArticulo(None, con, admin)
    d.nombre.setText("Conos")
    d.minimo.setValue(10)
    d.existencia.setValue(12)
    d._intentar()
    conos = inv.listar_articulos(con)[0]
    assert (conos.nombre, conos.existencia, conos.minimo) == ("Conos", 12, 10)
    m = ui_util.DialogoMovimiento(None, con, admin, conos, "ajuste")
    assert m.cantidad.value() == 12
    m.cantidad.setValue(9)
    m._intentar()
    assert inv.obtener_articulo(con, conos.id).existencia == 9


def test_inicio_avisa_utileria_bajo_el_minimo(con, admin):
    p = ui_inicio.PaginaInicio(con, admin, NavFalso())
    assert not p.aviso_utileria.isVisibleTo(p)
    inv.guardar_articulo(con, admin, None, "Petos", 20, existencia_inicial=12)
    p.cargar()
    assert p.aviso_utileria.isVisibleTo(p)
    assert p.aviso_utileria_texto.text() == "Utilería por debajo del mínimo: Petos (hay 12 de 20)"
