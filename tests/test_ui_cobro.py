"""Pantalla de Cobro sin abrir ventanas (QT_QPA_PLATFORM=offscreen)."""
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from nido_aguila.servicios import ajustes, cobros
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.ui import cobro as ui
from nido_aguila.ui.estilos import QSS

ALTA = date(2026, 1, 15)


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def mensajes(monkeypatch):
    vistos: list[str] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(ui, nombre, lambda _padre, texto: vistos.append(texto))
    monkeypatch.setattr(ui, "confirmar", lambda _padre, texto: vistos.append(texto) or True)
    return vistos


@pytest.fixture
def recibos_vistos(monkeypatch) -> list[int]:
    """En lugar de abrir la vista previa, anota el pago."""
    vistos: list[int] = []
    monkeypatch.setattr(ui.PestanaCobrar, "mostrar_recibo", lambda _self, pago_id: vistos.append(pago_id))
    return vistos


@pytest.fixture
def familia(con, admin) -> dict[str, int]:
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    ids = {"ana": ana,
           "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=ALTA),
           "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=ALTA)}
    cg.generar(con, admin, "mensualidad", cg.periodo_de(date.today()))
    return ids


def elegir_tutor(selector, tutor_id: int) -> None:
    selector.setCurrentIndex(selector.findData(tutor_id))


def marcar(p, fila: int, si: bool = True) -> None:
    p._marca(fila).setCheckState(Qt.CheckState.Checked if si else Qt.CheckState.Unchecked)


def test_cobrar_completo_y_con_abono(con, cajero, familia, mensajes, recibos_vistos):
    p = ui.PestanaCobrar(con, cajero)
    assert not p.cobrar.isEnabled()
    elegir_tutor(p.tutor, familia["ana"])
    assert p.tabla.rowCount() == 2 and p.adeudo.text() == "Debe $1,140.00"
    marcar(p, 0)
    assert p.campo(0).text() == "$540.00" and p.cobrar.text() == "Cobrar $540.00"
    p.campo(1).setText("100")
    p.campo(1).textEdited.emit("100")             # como si lo escribiera la persona
    assert p._marca(1).checkState() == Qt.CheckState.Checked
    assert p.total.text() == "Total: $640.00"
    p.recibido.setText("700")
    assert p.cambio.text() == "Cambio: $60.00"
    p._cobrar()
    assert "Cambio: $60.00" in mensajes[-1] and len(recibos_vistos) == 1
    r = cobros.obtener_recibo(con, recibos_vistos[0])
    assert (r.folio, r.total, r.saldo) == ("0001/26", 64000, 50000)
    assert p.tabla.rowCount() == 1 and p.adeudo.text() == "Debe $500.00" and p.recibido.text() == ""


def test_no_cobra_de_mas_ni_con_efectivo_insuficiente(con, cajero, familia, mensajes, recibos_vistos):
    p = ui.PestanaCobrar(con, cajero)
    elegir_tutor(p.tutor, familia["ana"])
    marcar(p, 0)
    p.campo(0).setText("900")
    p._cobrar()
    assert "escribe de $0.01 a $540.00" in mensajes[-1]
    p.campo(0).setText("540")
    p.recibido.setText("500")
    assert p.cambio.text() == "Faltan $40.00"
    p._cobrar()
    assert "es menos que el total" in mensajes[-1] and not recibos_vistos


def test_repartir_y_transferencia(con, cajero, familia, mensajes, recibos_vistos):
    p = ui.PestanaCobrar(con, cajero)
    elegir_tutor(p.tutor, familia["ana"])
    p.metodo.setCurrentIndex(p.metodo.findData("transferencia"))
    assert p.referencia.isEnabled() and not p.recibido.isEnabled()
    p.monto_repartir.setText("1000")
    p._repartir()
    assert [p.campo(i).text() for i in range(2)] == ["$540.00", "$460.00"]
    p.referencia.setText("SPEI 123")
    p._cobrar()
    r = cobros.obtener_recibo(con, recibos_vistos[0])
    assert (r.metodo, r.referencia, r.total) == ("transferencia", "SPEI 123", 100000)
    p.monto_repartir.setText("5000")
    p._repartir()
    assert "sobran $4,860.00" in mensajes[-1]


def test_marcar_todo_y_quitar(con, cajero, familia):
    p = ui.PestanaCobrar(con, cajero)
    elegir_tutor(p.tutor, familia["ana"])
    p._marcar_todo(True)
    assert p.cobrar.text() == "Cobrar $1,140.00"
    p._marcar_todo(False)
    assert p.campo(0).text() == "" and not p.cobrar.isEnabled()


def test_recibos_buscar_y_cancelar(con, admin, cajero, familia, mensajes):
    adeudos = cobros.adeudos_de_tutor(con, familia["ana"])
    pago = cobros.cobrar(con, cajero, familia["ana"], {adeudos[0].id: 54000}, "efectivo")
    p = ui.PestanaRecibos(con, admin)
    assert p.tabla.rowCount() == 1 and p.resumen.text() == "1 recibo · $540.00"
    p.buscar.setText("sofia")
    assert p.tabla.rowCount() == 0
    p.buscar.setText("0001")
    assert p.tabla.rowCount() == 1
    d = ui.DialogoCancelarRecibo(None, con, admin, cobros.obtener_recibo(con, pago))
    d._intentar()
    assert "motivo" in d.mensaje.text()
    d.motivo.setText("Se cobró dos veces")
    d._intentar()
    p.cargar()
    assert p.tabla.item(0, 7).text() == "Cancelado: Se cobró dos veces"  # type: ignore[union-attr]
    assert p.resumen.text() == "0 recibos · $0.00 · 1 cancelado"
    p.cancelados.setChecked(False)
    assert p.tabla.rowCount() == 0


def test_cajero_no_cancela_recibos(con, cajero):
    p = ui.PestanaRecibos(con, cajero)
    textos = [b.text() for b in p.findChildren(type(ui.boton("x")))]
    assert "Cancelar recibo" not in textos and "Ver / reimprimir" in textos


def test_dialogo_recibo_pdf_e_impresion(con, admin, familia, monkeypatch, tmp_path):
    adeudos = cobros.adeudos_de_tutor(con, familia["ana"])
    pago = cobros.cobrar(con, admin, familia["ana"], {adeudos[0].id: 54000}, "efectivo")
    abiertos: list = []
    monkeypatch.setattr(ui, "abrir_archivo", abiertos.append)
    monkeypatch.setattr(ui, "imprimir_recibo", lambda _padre, htmls: len(htmls) == 2)
    nuevo = ui.DialogoRecibo(None, con, admin, pago, nuevo=True)
    nuevo._pdf()
    nuevo._imprimir()
    assert abiertos[0].name == "recibo_0001-26.pdf" and abiertos[0].stat().st_size > 1000
    reimpresiones = "SELECT COUNT(*) FROM bitacora WHERE accion='reimpresión de recibo'"
    assert con.execute(reimpresiones).fetchone()[0] == 0          # la primera impresión no es reimpresión
    ui.DialogoRecibo(None, con, admin, pago)._imprimir()
    assert con.execute(reimpresiones).fetchone()[0] == 1


def test_pagina_completa(con, admin, familia):
    p = ui.PaginaCobro(con, admin)
    p.show()
    p.pestanas.setCurrentIndex(1)
    p.pestanas.setCurrentIndex(0)
    p.hide()
