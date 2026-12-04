"""Pantalla de avisos por WhatsApp y botones del inicio (sin abrir ventanas ni WhatsApp)."""
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from nido_aguila.servicios import ajustes, avisos, cobros, resumen
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.ui import avisos as ui_avisos
from nido_aguila.ui import inicio as ui_inicio
from nido_aguila.ui.estilos import QSS

HOY = date(2026, 12, 8)          # noviembre ya venció; diciembre vence el 10 (en 2 días)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j, resumen, avisos, ui_avisos, ui_inicio):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    monkeypatch.setattr(avisos, "ahora", lambda: "2026-12-08 10:00:00")


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def abiertos(monkeypatch) -> list[str]:
    """Los enlaces que se habrían abierto en WhatsApp."""
    urls: list[str] = []
    monkeypatch.setattr(ui_avisos, "abrir_enlace", lambda url: urls.append(url) or True)
    return urls


@pytest.fixture
def mensajes(monkeypatch) -> list[str]:
    textos: list[str] = []
    monkeypatch.setattr(ui_avisos, "error", lambda _p, t: textos.append(t))
    monkeypatch.setattr(ui_avisos, "aviso", lambda _p, t: textos.append(t))
    return textos


@pytest.fixture
def club(con, admin) -> dict[str, int]:
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    alta = date(2026, 11, 1)
    ids = {"ana": ana, "jose": jose,
           "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=alta),
           "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2015, 1, 2), fecha_alta=alta)}
    for periodo in ("2026-11", "2026-12"):
        cg.generar(con, admin, "mensualidad", periodo)
    return ids


def texto(p: ui_avisos.PestanaEnviar, fila: int, col: int) -> str:
    item = p.tabla.item(fila, col)
    return item.text() if item else ""


def test_por_enviar_recordatorio_y_adeudo(con, admin, club):
    p = ui_avisos.PestanaEnviar(con, admin)
    assert p.tipo_elegido() == "recordatorio" and p.dias.value() == 3
    assert p.tabla.rowCount() == 2 and texto(p, 0, 3) == "10/12/2026"
    assert "2 familias · $1,200.00 · faltan 2 por avisar" == p.resumen.text()
    assert not p.editor.abrir.isEnabled()                     # nada elegido todavía
    p.tipo.setCurrentIndex(p.tipo.findData("adeudo"))
    assert not p.dias.isVisibleTo(p) and p.tabla.rowCount() == 2
    p.tabla.selectRow(1)
    assert p.editor.aviso is not None and p.editor.aviso.tipo == "adeudo"
    assert "Total pendiente: *$600.00*" in p.editor.texto.toPlainText()
    assert p.editor.titulo.text() == f"Adeudo vencido para {p.editor.aviso.tutor}"


def test_abrir_whatsapp_registra_y_pasa_a_la_siguiente(con, admin, club, abiertos):
    p = ui_avisos.PestanaEnviar(con, admin)
    p.tabla.selectRow(0)
    primero = p.editor.aviso
    assert primero is not None
    p.editor.texto.setPlainText("Hola, mensaje cambiado a mano")
    p.editor._abrir()
    url = urlparse(abiertos[-1])
    assert url.netloc == "wa.me" and url.path == "/52" + primero.telefono
    assert parse_qs(url.query)["text"] == ["Hola, mensaje cambiado a mano"]
    assert avisos.historial(con)[0].mensaje == "Hola, mensaje cambiado a mano"
    # La familia queda marcada como avisada y se elige sola la siguiente
    assert p.editor.aviso is not None and p.editor.aviso.tutor_id != primero.tutor_id
    assert "faltan 1 por avisar" in p.resumen.text()
    fila_avisada = next(f for f in range(2) if texto(p, f, 0) == primero.tutor)
    assert texto(p, fila_avisada, 4) == "Hoy 10:00"
    p.ocultar.setChecked(True)
    assert p.tabla.rowCount() == 1


def test_no_se_registra_si_no_abre_whatsapp(con, admin, club, monkeypatch, mensajes):
    monkeypatch.setattr(ui_avisos, "abrir_enlace", lambda url: False)
    p = ui_avisos.PestanaEnviar(con, admin)
    p.tabla.selectRow(0)
    p.editor._abrir()
    assert "No se pudo abrir WhatsApp" in mensajes[-1] and avisos.historial(con) == []
    p.editor.texto.setPlainText("   ")
    p.editor._abrir()
    assert mensajes[-1] == "El mensaje está vacío."


def test_copiar_mensaje(con, admin, club, mensajes):
    p = ui_avisos.PestanaEnviar(con, admin)
    p.tabla.selectRow(0)
    p.editor._copiar()
    portapapeles = QApplication.clipboard()
    assert portapapeles is not None and portapapeles.text() == p.editor.texto.toPlainText().strip()
    assert "copiado" in mensajes[-1]


def test_enviados(con, admin, club, abiertos):
    p = ui_avisos.PaginaAvisos(con, admin)
    p.mostrar("adeudo")
    p.enviar.tabla.selectRow(0)
    p.enviar.editor._abrir()
    p.pestanas.setCurrentWidget(p.enviados)
    assert p.enviados.tabla.rowCount() == 1 and p.enviados.resumen.text() == "1 aviso"
    p.enviados.tabla.selectRow(0)
    assert p.enviados.texto.toPlainText().startswith("Hola, ")


def test_plantillas_solo_las_cambia_el_administrador(con, admin, cajero, mensajes, monkeypatch):
    p = ui_avisos.PestanaPlantillas(con, admin)
    assert "Hola, Ana López Martínez" in p.vista.toPlainText()
    p.texto.setPlainText("Hola {nombre}: debe {total}. {papa}")
    p._guardar()
    assert "No existe la variable {papa}" in mensajes[-1]
    p.texto.setPlainText("Hola {nombre}: debe ")
    p.texto.moveCursor(QTextCursor.MoveOperation.End)
    p._insertar("{total}")
    assert p.vista.toPlainText() == "Hola Ana: debe $1,140.00" and p.estado.text() == "Cambios sin guardar"
    p._guardar()
    assert avisos.leer_plantillas(con)["recordatorio"] == "Hola {nombre}: debe {total}"
    assert p.estado.text() == "Plantilla guardada."
    # Cambiar de plantilla con cambios pendientes pregunta antes
    p.texto.setPlainText("Otro texto")
    monkeypatch.setattr(ui_avisos, "confirmar", lambda _p, _t: False)
    p.tipo.setCurrentIndex(p.tipo.findData("adeudo"))
    assert p.tipo_actual == "recordatorio" and p.tipo.currentData() == "recordatorio"
    monkeypatch.setattr(ui_avisos, "confirmar", lambda _p, _t: True)
    p.tipo.setCurrentIndex(p.tipo.findData("adeudo"))
    assert p.tipo_actual == "adeudo" and p.texto.toPlainText() == avisos.PLANTILLAS_BASE["adeudo"]
    p.texto.setPlainText("x")
    p.restaurar.click()
    assert not p.cambios_sin_guardar()

    c = ui_avisos.PestanaPlantillas(con, cajero)
    assert c.texto.isReadOnly() and c.guardar.isHidden() and "Solo un administrador" in c.estado.text()


def test_whatsapp_desde_el_inicio(con, admin, club, monkeypatch):
    abiertos: list[avisos.Aviso] = []
    monkeypatch.setattr(ui_inicio.PaginaInicio, "mostrar_aviso", lambda _s, a: abiertos.append(a))
    p = ui_inicio.PaginaInicio(con, admin, None)  # type: ignore[arg-type]
    cobros.cobrar(con, admin, club["ana"], {c.id: c.saldo for c in cg.cargos_de_tutor(con, club["ana"])
                                             if c.periodo == "2026-11"}, "efectivo")
    p.cargar()
    assert p.adeudos.rowCount() == 1 and p.proximos.rowCount() == 2
    p.adeudos.selectRow(0)
    p._whatsapp(p.adeudos, "adeudo")
    p.proximos.selectRow(0)
    p._whatsapp(p.proximos, "recordatorio")
    assert [(a.tipo, a.tutor) for a in abiertos] == [("adeudo", "José Peña"), ("recordatorio", "Ana López")]


def test_dialogo_de_aviso(con, admin, club, abiertos):
    a = avisos.aviso_de(con, "adeudo", club["jose"], HOY)
    assert a is not None
    d = ui_avisos.DialogoAviso(None, con, admin, a)
    assert "José Peña" in d.editor.texto.toPlainText()
    d.editor._abrir()
    assert abiertos and d.result() == d.DialogCode.Accepted
