"""Utilería: existencia por movimientos, préstamos y devoluciones, bajas, ajustes por conteo y mínimos."""
from datetime import date

import pytest

from nido_aguila.servicios import inventario as inv
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

HOY = date(2026, 12, 4)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    monkeypatch.setattr(inv, "hoy", lambda: HOY)


@pytest.fixture
def balones(con, admin) -> int:
    return inv.guardar_articulo(con, admin, None, "  Balones  del 5 ", 8, "Bodega 1", existencia_inicial=10)


def test_alta_con_existencia_inicial(con, admin, balones):
    a = inv.obtener_articulo(con, balones)
    assert (a.nombre, a.minimo, a.notas, a.existencia, a.prestado, a.disponible, a.faltan) == (
        "Balones del 5", 8, "Bodega 1", 10, 0, 10, 0)
    assert [e.detalle for e in inv.historial(con, balones)] == ["Existencia inicial"]
    with pytest.raises(ErrorUsuario, match="Ya existe"):
        inv.guardar_articulo(con, admin, None, "balones DEL 5", 0)


def test_solo_el_administrador_da_de_alta_y_de_baja(con, cajero, balones):
    with pytest.raises(ErrorPermiso):
        inv.guardar_articulo(con, cajero, None, "Conos", 0)
    with pytest.raises(ErrorPermiso):
        inv.baja(con, cajero, balones, 1, "Ponchado")
    with pytest.raises(ErrorPermiso):
        inv.ajustar(con, cajero, balones, 9)
    inv.entrada(con, cajero, balones, 2, "Donación")          # entradas y préstamos, cualquiera
    inv.prestar(con, cajero, balones, 3, "Profe Juan")
    assert inv.obtener_articulo(con, balones).disponible == 9


def test_prestamo_y_devolucion_completa(con, admin, cajero, balones):
    pid = inv.prestar(con, cajero, balones, 4, " Profe  Juan ", date(2026, 12, 6), "Torneo")
    a = inv.obtener_articulo(con, balones)
    assert (a.existencia, a.prestado, a.disponible) == (10, 4, 6)
    p = inv.obtener_prestamo(con, pid)
    assert (p.a_quien, p.devolver_el, p.notas, p.abierto, p.vencido(HOY)) == ("Profe Juan", "2026-12-06", "Torneo",
                                                                               True, False)
    assert p.vencido(date(2026, 12, 7))
    with pytest.raises(ErrorUsuario, match="Solo hay 6"):
        inv.prestar(con, admin, balones, 7, "Otro")
    assert inv.devolver(con, cajero, pid, 4) == 0
    a = inv.obtener_articulo(con, balones)
    assert (a.existencia, a.prestado) == (10, 0)
    assert not inv.obtener_prestamo(con, pid).abierto
    with pytest.raises(ErrorUsuario, match="ya se había devuelto"):
        inv.devolver(con, cajero, pid, 4)


def test_devolucion_incompleta_da_de_baja_lo_que_falta(con, admin, balones):
    pid = inv.prestar(con, admin, balones, 5, "Categoría 2015")
    with pytest.raises(ErrorUsuario, match="de 0 a 5"):
        inv.devolver(con, admin, pid, 6)
    assert inv.devolver(con, admin, pid, 3) == 2
    a = inv.obtener_articulo(con, balones)
    assert (a.existencia, a.prestado, a.disponible, a.faltan) == (8, 0, 8, 0)
    eventos = inv.historial(con, balones)
    assert {(e.que, e.cantidad, e.detalle) for e in eventos} >= {
        ("No se devolvió", -2, "No se devolvió (préstamo a Categoría 2015)"),
        ("Devolución", 0, "Categoría 2015 devolvió 3 de 5"),
        ("Préstamo", 0, "5 piezas a Categoría 2015")}
    assert con.execute("SELECT COUNT(*) FROM bitacora WHERE accion='utilería no devuelta'").fetchone()[0] == 1


def test_baja_y_minimo(con, admin, balones):
    inv.prestar(con, admin, balones, 6, "Profe Juan")
    with pytest.raises(ErrorUsuario, match="Solo hay 4 piezas de Balones del 5 en la bodega \\(6 prestadas\\)"):
        inv.baja(con, admin, balones, 5, "Ponchados")
    inv.baja(con, admin, balones, 3, "Ponchados")
    a = inv.obtener_articulo(con, balones)
    assert (a.existencia, a.disponible, a.faltan) == (7, 1, 1)
    assert [x.nombre for x in inv.bajo_minimo(con)] == ["Balones del 5"]


def test_ajuste_por_conteo(con, admin, balones):
    inv.prestar(con, admin, balones, 2, "Profe Juan")
    assert inv.ajustar(con, admin, balones, 7) == -1          # 8 disponibles, se contaron 7
    assert inv.obtener_articulo(con, balones).existencia == 9
    assert inv.ajustar(con, admin, balones, 9, "Aparecieron en la bodega 2") == 2
    with pytest.raises(ErrorUsuario, match="coincide"):
        inv.ajustar(con, admin, balones, 9)


@pytest.mark.parametrize("funcion, args, error", [
    ("entrada", (0, "Compra"), "cantidad"),
    ("entrada", (3, "  "), "de dónde vienen"),
    ("prestar", (1, " "), "a quién"),
    ("prestar", (0, "Juan"), "cantidad"),
])
def test_datos_invalidos(con, admin, balones, funcion, args, error):
    with pytest.raises(ErrorUsuario, match=error):
        getattr(inv, funcion)(con, admin, balones, *args)


def test_fecha_de_devolucion_pasada(con, admin, balones):
    with pytest.raises(ErrorUsuario, match="ya pasó"):
        inv.prestar(con, admin, balones, 1, "Juan", date(2026, 12, 3))


def test_desactivar_articulo(con, admin, balones):
    pid = inv.prestar(con, admin, balones, 1, "Juan")
    with pytest.raises(ErrorUsuario, match="prestadas"):
        inv.guardar_articulo(con, admin, balones, "Balones del 5", 8, activo=False)
    inv.devolver(con, admin, pid, 1)
    inv.guardar_articulo(con, admin, balones, "Balones viejos", 0, activo=False)
    assert inv.listar_articulos(con) == [] and inv.listar_articulos(con, solo_activos=False)[0].nombre == \
        "Balones viejos"
    with pytest.raises(ErrorUsuario, match="ya no está"):
        inv.prestar(con, admin, balones, 1, "Juan")


def test_los_movimientos_no_se_borran(con, balones):
    with pytest.raises(Exception, match="no se borran"):
        con.execute("DELETE FROM movimientos_inventario")
    with pytest.raises(Exception, match="no se modifican"):
        con.execute("UPDATE movimientos_inventario SET cantidad=99")


def test_prestamos_abiertos_y_devueltos(con, admin, balones):
    conos = inv.guardar_articulo(con, admin, None, "Conos", 20, existencia_inicial=30)
    a = inv.prestar(con, admin, balones, 1, "Juan")
    b = inv.prestar(con, admin, conos, 10, "Pedro")
    inv.devolver(con, admin, a, 1)
    assert [p.id for p in inv.prestamos(con)] == [b]
    assert [p.id for p in inv.prestamos(con, solo_abiertos=False)] == [b, a]
