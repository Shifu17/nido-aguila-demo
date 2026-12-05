"""Uniformes: pedido con talla y su cargo, abonos desde Cobrar, entrega, cancelación y lista por talla."""
from datetime import date

import pytest

from nido_aguila.servicios import ajustes, cobros, uniformes
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

HOY = date(2026, 12, 4)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)


@pytest.fixture
def club(con, admin) -> dict[str, int]:
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    uniforme = cg.concepto_de_tipo(con, "uniforme")
    assert uniforme.id is not None
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(uniforme.id, "Uniforme de juego", "uniforme", 45000, False))
    sudadera = ajustes.guardar_concepto(con, admin, ajustes.Concepto(None, "Sudadera", "uniforme", 0, False))
    return {"ana": ana, "uniforme": uniforme.id, "sudadera": sudadera,
            "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=HOY),
            "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=HOY)}


def test_pedido_crea_su_cargo(con, cajero, club):
    pid = uniformes.pedir(con, cajero, club["luis"], club["uniforme"], " 10 ", numero_playera="7")
    p = uniformes.obtener_pedido(con, pid)
    assert (p.prenda, p.talla, p.cantidad, p.numero_playera, p.estado) == ("Uniforme de juego", "10", 1, "7",
                                                                           "pendiente")
    assert p.cargo.descripcion == "Uniforme de juego — talla 10, núm. 7"
    assert (p.importe, p.saldo, p.pagado) == (45000, 45000, False)
    assert p.cargo.vence == "2026-12-04"
    # El cargo aparece en el cobro de la familia
    assert [a.descripcion for a in cobros.adeudos_de_tutor(con, club["ana"])] == [p.cargo.descripcion]


def test_varias_piezas_y_precio_a_mano(con, admin, club):
    pid = uniformes.pedir(con, admin, club["sofia"], club["sudadera"], "ch", cantidad=2, precio=38000)
    p = uniformes.obtener_pedido(con, pid)
    assert p.talla == "CH" and p.importe == 76000
    assert p.cargo.descripcion == "Sudadera — 2 piezas, talla CH"


@pytest.mark.parametrize("cambios, error", [
    ({"talla": "  "}, "talla"),
    ({"cantidad": 0}, "cantidad"),
    ({"cantidad": 21}, "cantidad"),
    ({"concepto": "sudadera"}, "precio de «Sudadera»"),
    ({"precio": 0}, "precio"),
    ({"numero_playera": "12345678901"}, "playera"),
])
def test_pedido_invalido(con, admin, club, cambios, error):
    datos = {"talla": "10", "cantidad": 1, "precio": None, "numero_playera": ""}
    concepto = club[cambios.pop("concepto", "uniforme")]
    datos.update(cambios)
    with pytest.raises(ErrorUsuario, match=error):
        uniformes.pedir(con, admin, club["luis"], concepto, datos["talla"], datos["cantidad"], datos["precio"],
                        datos["numero_playera"])


def test_pedido_rechazado(con, admin, club):
    mensualidad = cg.concepto_de_tipo(con, "mensualidad").id
    assert mensualidad is not None
    with pytest.raises(ErrorUsuario, match="prenda de uniforme"):
        uniformes.pedir(con, admin, club["luis"], mensualidad, "10")
    with pytest.raises(ErrorUsuario, match="Inicia sesión"):
        uniformes.pedir(con, None, club["luis"], club["uniforme"], "10")
    j.dar_de_baja(con, admin, club["luis"], "Cambio de ciudad", HOY)
    with pytest.raises(ErrorUsuario, match="dado de baja"):
        uniformes.pedir(con, admin, club["luis"], club["uniforme"], "10")
    assert con.execute("SELECT COUNT(*) FROM cargos").fetchone()[0] == 0     # nada a medias


def test_uniforme_ya_no_se_agrega_como_cargo_suelto(con, admin, club):
    with pytest.raises(ErrorUsuario, match="sección Uniformes"):
        cg.agregar_cargo(con, admin, club["luis"], club["uniforme"], 45000, "Talla 10")


def test_abonos_y_entrega(con, admin, cajero, club):
    pid = uniformes.pedir(con, cajero, club["luis"], club["uniforme"], "10")
    p = uniformes.obtener_pedido(con, pid)
    cobros.cobrar(con, cajero, club["ana"], {p.cargo.id: 20000}, "efectivo")
    p = uniformes.obtener_pedido(con, pid)
    assert (p.saldo, p.pagado) == (25000, False)
    uniformes.entregar(con, cajero, pid)            # se puede entregar aunque deba (la pantalla pregunta)
    p = uniformes.obtener_pedido(con, pid)
    assert p.estado == "entregado" and p.entregado
    assert "debía $250.00" in con.execute(
        "SELECT detalle FROM bitacora WHERE accion='entrega de uniforme'").fetchone()[0]
    with pytest.raises(ErrorUsuario, match="ya se había entregado"):
        uniformes.entregar(con, cajero, pid)
    with pytest.raises(ErrorUsuario, match="ya se entregó"):
        uniformes.cancelar_pedido(con, admin, pid, "Error")
    with pytest.raises(Exception, match="no se puede desmarcar"):
        con.execute("UPDATE pedidos_uniforme SET entregado=NULL WHERE id=?", (pid,))


def test_cancelar_pedido(con, admin, cajero, club):
    pid = uniformes.pedir(con, admin, club["luis"], club["uniforme"], "10")
    with pytest.raises(ErrorPermiso):
        uniformes.cancelar_pedido(con, cajero, pid, "Se equivocó de talla")
    uniformes.cancelar_pedido(con, admin, pid, "Se equivocó de talla")
    p = uniformes.obtener_pedido(con, pid)
    assert p.estado == "cancelado" and p.cargo.cancelado and p.saldo == 0
    with pytest.raises(ErrorUsuario, match="cancelado"):
        uniformes.entregar(con, admin, pid)
    with pytest.raises(ErrorUsuario, match="ya estaba cancelado"):
        uniformes.cancelar_pedido(con, admin, pid, "Otra vez")


def test_no_se_cancela_si_tiene_pagos(con, admin, club):
    pid = uniformes.pedir(con, admin, club["luis"], club["uniforme"], "10")
    cobros.cobrar(con, admin, club["ana"], {uniformes.obtener_pedido(con, pid).cargo.id: 45000}, "efectivo")
    with pytest.raises(ErrorUsuario, match="recibo"):
        uniformes.cancelar_pedido(con, admin, pid, "Error")


def test_lista_y_busqueda(con, admin, club):
    a = uniformes.pedir(con, admin, club["luis"], club["uniforme"], "10")
    b = uniformes.pedir(con, admin, club["sofia"], club["uniforme"], "12")
    uniformes.entregar(con, admin, a)
    assert [p.id for p in uniformes.pedidos(con)] == [b, a]
    assert [p.id for p in uniformes.pedidos(con, "pendiente")] == [b]
    assert [p.id for p in uniformes.pedidos(con, texto="sofia talla 12")] == [b]
    assert [p.id for p in uniformes.pedidos(con, texto="ana luis")] == [a]
    assert [p.id for p in uniformes.pedidos(con, jugador_id=club["luis"])] == [a]


def test_por_talla_para_el_proveedor(con, admin, club):
    for jugador, concepto, talla, n, precio in (("luis", "uniforme", "10", 1, None), ("sofia", "uniforme", "M", 1, None),
                                                ("sofia", "uniforme", "10", 2, None),
                                                ("luis", "sudadera", "8", 1, 38000)):
        uniformes.pedir(con, admin, club[jugador], club[concepto], talla, n, precio)
    pagado = uniformes.pedidos(con, texto="luis talla 10")[0]
    cobros.cobrar(con, admin, club["ana"], {pagado.cargo.id: pagado.saldo}, "efectivo")
    filas = uniformes.por_talla(con)
    assert [(f.prenda, f.talla, f.piezas, f.pagadas) for f in filas] == [
        ("Sudadera", "8", 1, 0), ("Uniforme de juego", "10", 3, 1), ("Uniforme de juego", "M", 1, 0)]
    texto = uniformes.lista_proveedor("Club Nido Águila", filas)
    assert texto.splitlines() == ["Pedido de uniformes — Club Nido Águila", "", "Sudadera:", "• Talla 8: 1 pieza",
                                  "", "Uniforme de juego:", "• Talla 10: 3 piezas", "• Talla M: 1 pieza", "",
                                  "Total: 5 piezas"]
