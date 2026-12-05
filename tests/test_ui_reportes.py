"""Pantalla de Reportes (sin abrir ventanas)."""
from datetime import date

import pytest
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication

from nido_aguila.servicios import cobros, reportes
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.ui import reportes as ui_rep
from nido_aguila.ui.estilos import QSS
from nido_aguila.ui.ventana_principal import VentanaPrincipal

HOY = date(2026, 12, 4)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j, reportes, ui_rep):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    monkeypatch.setattr(cobros, "ahora", lambda: "2026-12-04 10:15:00")


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def abiertos(monkeypatch) -> list:
    rutas: list = []
    monkeypatch.setattr(ui_rep, "abrir_archivo", rutas.append)
    return rutas


@pytest.fixture
def errores(monkeypatch) -> list[str]:
    textos: list[str] = []
    monkeypatch.setattr(ui_rep, "error", lambda _p, t: textos.append(t))
    return textos


@pytest.fixture
def cobro(con, admin, cajero):
    tutor = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    luis = j.inscribir_jugador(con, admin, tutor, "Luis López", date(2015, 3, 4), fecha_alta=date(2026, 12, 1))
    cg.generar(con, admin, "mensualidad", "2026-12")
    cargo = cg.cargos_de_jugador(con, luis)[0]
    cobros.cobrar(con, cajero, tutor, {cargo.id: 25000}, "efectivo")


def test_admin_ve_todos_los_reportes(con, admin, cobro, errores):
    p = ui_rep.PaginaReportes(con, admin)
    claves = [p.tipo.itemData(i) for i in range(p.tipo.count())]
    assert claves == ["ingresos", "morosos", "becados", "altas_bajas", "corte"]
    assert p.reporte is not None and p.reporte.clave == "ingresos"
    assert [p.tablas.tabText(i) for i in range(p.tablas.count())] == [
        "Por concepto (1)", "Por forma de pago (1)", "Por día (1)", "Recibos (1)"]
    for i in range(p.tipo.count()):
        p.tipo.setCurrentIndex(i)
        assert p.reporte is not None and p.reporte.clave == claves[i] and p.tablas.count() >= 2
    assert errores == []
    # Corte de caja: visible el selector de quién cobró; la fila de total va al final
    assert not p.usuario.isHidden() and not p.dia.isHidden() and p.desde.isHidden()
    t = p.tablas.widget(0).tabla  # type: ignore[union-attr]
    assert t.item(0, 0).text() == "María Caja" and t.item(t.rowCount() - 1, 0).text() == "Total"
    assert t.item(0, 1).text() == "$250.00"


def test_cajero_solo_ve_su_corte(con, cajero, cobro):
    p = ui_rep.PaginaReportes(con, cajero)
    assert p.tipo.count() == 1 and p.clave() == "corte"
    assert p.usuario.isHidden()
    assert p.reporte is not None and dict(p.reporte.cifras)["Efectivo a entregar"] == "$250.00"
    v = VentanaPrincipal(con, cajero)
    assert "reportes" in v.botones


def test_fecha_mal_escrita(con, admin, errores):
    p = ui_rep.PaginaReportes(con, admin)
    p.desde.setText("31/02/2026")
    p.cargar()
    assert p.reporte is None and len(errores) == 1 and not p.excel.isEnabled()
    p.desde.setText("01/12/2026")
    p.hasta.setText("01/11/2026")
    p.cargar()
    assert "después" in errores[-1]


def test_guardar_excel_y_pdf(con, admin, cobro, abiertos):
    p = ui_rep.PaginaReportes(con, admin)
    p.tipo.setCurrentIndex(p.tipo.findData("corte"))
    p._excel()
    p._pdf()
    assert [r.name for r in abiertos] == ["Corte de caja 2026-12-04.xlsx", "Corte de caja 2026-12-04.pdf"]
    assert all(r.exists() and r.parent.name == "reportes" for r in abiertos)
    assert abiertos[1].read_bytes().startswith(b"%PDF")
    assert load_workbook(abiertos[0])["Recibos"]["A5"].value == "0001/26"
    assert "Guardado en" in p.estado.text()
