"""Pantalla de Cargos sin abrir ventanas (QT_QPA_PLATFORM=offscreen)."""
from datetime import date

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit

from nido_aguila.servicios import ajustes
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.ui import cargos as ui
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
def familia(con, admin) -> dict[str, int]:
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    return {"ana": ana,
            "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=ALTA),
            "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=ALTA)}


def textos(tabla, col: int) -> list[str]:
    return [tabla.item(i, col).text() for i in range(tabla.rowCount())]  # type: ignore[union-attr]


def elegir_tutor(selector, tutor_id: int) -> None:
    selector.setCurrentIndex(selector.findData(tutor_id))


def test_generar_mensualidades_desde_la_pantalla(con, cajero, familia, mensajes):
    p = ui.PestanaGenerar(con, cajero)
    assert p.periodo.currentData() == cg.periodo_de(date.today())
    assert p.tabla.rowCount() == 2 and p.generar.text() == "Generar 2 cargos"
    assert "Hermanos 10% (2 hermanos)" in textos(p.tabla, 5)
    assert "1 por generar" not in p.info.text() and "$1,140.00" in p.info.text()
    p._generar()
    assert mensajes[-1].startswith("Se generaron 2 cargos")
    assert textos(p.tabla, 7) == ["Ya generado", "Ya generado"] and not p.generar.isEnabled()


def test_inscripcion_sin_precio_avisa(con, cajero, familia, mensajes):
    p = ui.PestanaGenerar(con, cajero)
    p.tipo.setCurrentIndex(p.tipo.findData("inscripcion"))
    assert "no tiene precio" in p.info.text() and p.tabla.rowCount() == 0 and not p.generar.isEnabled()


def test_estado_de_cuenta_y_cargo_extra(con, admin, familia, mensajes):
    cg.generar(con, admin, "mensualidad", cg.periodo_de(date.today()))
    p = ui.PestanaCuenta(con, admin)
    elegir_tutor(p.tutor, familia["ana"])
    assert p.tabla.rowCount() == 2 and p.saldo.text() == "Saldo pendiente: $1,140.00"
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(None, "Torneo", "otro", 45000, False))
    d = ui.DialogoCargo(None, con, admin, familia["ana"])
    d.concepto.setCurrentIndex(d.concepto.findText("Torneo"))
    assert not d.anio.isVisibleTo(d) and d.importe.text() == "$450.00"
    d.detalle.setText("Copa Saltillo")
    d._intentar()
    assert d.result() == 1
    p.cargar()
    assert "Torneo — Copa Saltillo" in textos(p.tabla, 1) and p.saldo.text() == "Saldo pendiente: $1,590.00"


def test_cancelar_cargo_desde_la_pantalla(con, admin, familia, mensajes):
    cg.generar(con, admin, "mensualidad", cg.periodo_de(date.today()))
    cargo = cg.cargos_de_jugador(con, familia["luis"])[0]
    d = ui.DialogoCancelarCargo(None, con, admin, cargo)
    d._intentar()
    assert "motivo" in d.mensaje.text()
    d.motivo.setText("Se lesionó")
    d._intentar()
    p = ui.PestanaCuenta(con, admin)
    elegir_tutor(p.tutor, familia["ana"])
    assert p.tabla.rowCount() == 1
    p.cancelados.setChecked(True)
    assert any(t.startswith("Cancelado: Se lesionó") for t in textos(p.tabla, 7))


def test_cajero_no_ve_becas_ni_saldos_ni_cancelar(con, cajero):
    p = ui.PaginaCargos(con, cajero)
    assert p.pestanas.count() == 2 and p.becas is None and p.saldos is None
    botones = [b.text() for b in p.cuenta.findChildren(type(ui.boton("x")))]
    assert "Cancelar cargo" not in botones


def test_nueva_beca_y_terminarla(con, admin, familia, mensajes):
    d = ui.DialogoBeca(None, con, admin)
    d.jugador.setCurrentIndex(d.jugador.findData(familia["luis"]))
    d.porcentaje.setText("50")
    d._intentar()
    assert "motivo" in d.mensaje.text()
    d.motivo.setText("Buen promedio")
    d._intentar()
    assert d.result() == 1
    beca = cg.listar_becas(con)[0]
    assert (beca.porcentaje, beca.hasta) == (5000, None)
    p = ui.PestanaBecas(con, admin)
    assert textos(p.tabla, 1) == ["50%"] and textos(p.tabla, 5) == ["Vigente"]
    t = ui.DialogoTerminarBeca(None, con, admin, beca)
    t._intentar()
    assert cg.listar_becas(con)[0].hasta == cg.periodo_de(date.today())


def test_capturar_saldos_iniciales(con, admin, familia, mensajes):
    p = ui.PestanaSaldos(con, admin)
    p.jugador.setCurrentIndex(p.jugador.findData(familia["luis"]))
    meses = date.today().month
    assert p.tabla.rowCount() == meses
    p._marcar_todo("pagado")
    ultimo = p.tabla.cellWidget(meses - 1, 4)
    assert isinstance(ultimo, QComboBox)
    ultimo.setCurrentIndex(ultimo.findData("debe"))
    if meses > 1:
        penultimo, abono = p.tabla.cellWidget(meses - 2, 4), p.tabla.cellWidget(meses - 2, 5)
        assert isinstance(penultimo, QComboBox) and isinstance(abono, QLineEdit)
        penultimo.setCurrentIndex(penultimo.findData("abono"))
        assert abono.isEnabled()
        abono.setText("900")
        p._guardar()
        assert "menor a $540.00" in mensajes[-1]        # Luis tiene 10% por hermanos: $540
        abono.setText("200")
    p._guardar()
    assert mensajes[-1] == "Se guardaron los saldos iniciales."
    cargos = cg.cargos_de_jugador(con, familia["luis"])
    assert len(cargos) == meses
    esperado = 54000 + (34000 if meses > 1 else 0)
    assert cg.total_saldo(cargos) == esperado
    assert set(textos(p.tabla, 4)) == {"Ya registrado"}


def test_pagina_completa_admin(con, admin, familia):
    p = ui.PaginaCargos(con, admin)
    assert p.pestanas.count() == 4
    p.show()
    p.hide()
