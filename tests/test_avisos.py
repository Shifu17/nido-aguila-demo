"""Avisos por WhatsApp: quién recibe recordatorio o aviso de adeudo, plantillas, mensaje y enlace."""
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from nido_aguila.servicios import ajustes, avisos, cobros
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

HOY = date(2026, 12, 8)          # noviembre venció el 10/11; diciembre vence el 10/12 (en 2 días)
ALTA = date(2026, 11, 1)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j, avisos):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)


def cargo(con, jugador_id: int, periodo: str) -> cg.Cargo:
    return next(c for c in cg.cargos_de_jugador(con, jugador_id) if c.periodo == periodo)


@pytest.fixture
def club(con, admin) -> dict[str, int]:
    """Ana (Sofía $600 y Luis $540 con 10% de hermanos) debe noviembre de Luis; José (Mateo) debe todo."""
    ajustes.guardar_general(con, admin, "Club Nido Águila", 10, 3, telefono="844 555 0000")
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López Martínez", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    ids = {"ana": ana, "jose": jose,
           "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=ALTA),
           "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=ALTA),
           "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2015, 1, 2), fecha_alta=ALTA)}
    for periodo in ("2026-11", "2026-12"):
        cg.generar(con, admin, "mensualidad", periodo)
    cobros.cobrar(con, admin, ana, {cargo(con, ids["sofia"], "2026-11").id: 60000}, "efectivo")
    cobros.cobrar(con, admin, jose, {cargo(con, ids["mateo"], "2026-11").id: 10000}, "efectivo")
    return ids


def test_adeudos_por_familia(con, club):
    lista = avisos.pendientes(con, "adeudo", HOY)
    assert [(a.tutor, a.total, len(a.cargos)) for a in lista] == [("Ana López Martínez", 54000, 1),
                                                                 ("José Peña", 50000, 1)]
    assert lista[0].vence == date(2026, 11, 10) and lista[0].hijos == ["Luis López"]
    assert not lista[0].ya_avisado and lista[0].ultimo is None


def test_recordatorio_usa_los_dias_de_aviso(con, club):
    assert [(a.tutor, a.total) for a in avisos.pendientes(con, "recordatorio", HOY)] == [
        ("Ana López Martínez", 114000), ("José Peña", 60000)]
    assert avisos.pendientes(con, "recordatorio", date(2026, 12, 4)) == []          # faltan 6 días
    assert len(avisos.pendientes(con, "recordatorio", date(2026, 12, 4), dias=6)) == 2
    assert avisos.pendientes(con, "recordatorio", date(2026, 12, 11)) == []         # ya venció: es adeudo


def test_lo_pagado_no_se_avisa(con, admin, club):
    luis = cargo(con, club["luis"], "2026-11")
    cobros.cobrar(con, admin, club["ana"], {luis.id: luis.saldo}, "efectivo")
    assert [a.tutor for a in avisos.pendientes(con, "adeudo", HOY)] == ["José Peña"]


def test_mensaje_de_adeudo(con, club):
    a = avisos.aviso_de(con, "adeudo", club["jose"], HOY)
    assert a is not None
    texto = avisos.mensaje(con, a)
    assert texto.startswith("Hola, José Peña. Le saludamos de Club Nido Águila.")
    assert "vencidos desde el 10 de noviembre de 2026:" in texto
    assert "• Mensualidad noviembre 2026 (Mateo): $500.00" in texto
    assert "Total pendiente: *$500.00*" in texto


def test_mensaje_de_recordatorio_con_varios_hijos(con, club):
    a = avisos.aviso_de(con, "recordatorio", club["ana"], HOY)
    assert a is not None
    texto = avisos.mensaje(con, a, "{nombre}: {hijos} deben {total} el {vence}.\n{detalle}\nTel. {telefono_club}")
    assert texto == ("Ana: Luis y Sofía deben $1,140.00 el 10 de diciembre de 2026.\n"
                     "• Mensualidad diciembre 2026 (Luis): $540.00\n"
                     "• Mensualidad diciembre 2026 (Sofía): $600.00\n"
                     "Tel. 844 555 0000")


def test_detalle_con_fechas_distintas(con, admin, club):
    inscripcion = con.execute("SELECT id FROM conceptos WHERE tipo='inscripcion'").fetchone()[0]
    cg.agregar_cargo(con, admin, club["mateo"], inscripcion, 80000, vence=date(2026, 11, 20))
    a = avisos.aviso_de(con, "adeudo", club["jose"], HOY)
    assert a is not None and a.total == 130000
    assert avisos.detalle(a).splitlines() == [
        "• Mensualidad noviembre 2026 (Mateo): $500.00, venció el 10/11/2026",
        "• Inscripción 2026 (Mateo): $800.00, venció el 20/11/2026"]


def test_enlace_de_whatsapp(con, club):
    url = avisos.enlace("8441234567", "Hola, Ana & familia\n¿Todo bien? 100%")
    partes = urlparse(url)
    assert (partes.scheme, partes.netloc, partes.path) == ("https", "wa.me", "/528441234567")
    assert parse_qs(partes.query)["text"] == ["Hola, Ana & familia\n¿Todo bien? 100%"]
    with pytest.raises(ErrorUsuario, match="10 dígitos"):
        avisos.enlace("12345", "Hola")


def test_plantillas_editables(con, admin, cajero):
    assert avisos.leer_plantillas(con) == avisos.PLANTILLAS_BASE
    avisos.guardar_plantilla(con, admin, "adeudo", "  Hola {nombre}, debe {total}.  ")
    assert avisos.leer_plantillas(con)["adeudo"] == "Hola {nombre}, debe {total}."
    assert avisos.leer_plantillas(con)["recordatorio"] == avisos.PLANTILLAS_BASE["recordatorio"]
    assert con.execute("SELECT detalle FROM bitacora WHERE accion='plantilla de aviso'").fetchone()[0] == \
        "Adeudo vencido"
    with pytest.raises(ErrorPermiso):
        avisos.guardar_plantilla(con, cajero, "adeudo", "Hola")


@pytest.mark.parametrize("texto, error", [
    ("   ", "Escribe el texto"),
    ("Hola {papa}", r"No existe la variable \{papa\}"),
    ("Hola {}", r"No existe la variable \{\}"),
    ("Hola {tutor", "sin cerrar"),
    ("Debe } pesos", "sin cerrar"),
    ("x" * (avisos.LARGO_MAXIMO + 1), "muy largo"),
])
def test_plantilla_invalida(texto, error):
    with pytest.raises(ErrorUsuario, match=error):
        avisos.validar_plantilla(texto)


def test_ejemplo_de_plantilla(con, club):
    texto = avisos.ejemplo(con, "recordatorio", avisos.PLANTILLAS_BASE["recordatorio"])
    assert "Hola, Ana López Martínez" in texto and "(Luis): $540.00" in texto and "*$1,140.00*" in texto
    assert "el 11 de diciembre de 2026" in texto


def test_registrar_aviso_y_ya_avisado(con, admin, club, monkeypatch):
    a = avisos.aviso_de(con, "adeudo", club["jose"], HOY)
    assert a is not None
    monkeypatch.setattr(avisos, "ahora", lambda: "2026-12-08 09:30:00")
    avisos.registrar_aviso(con, admin, a, "  Hola José  ")
    otra = avisos.aviso_de(con, "adeudo", club["jose"], HOY)
    assert otra is not None and otra.ya_avisado and otra.ultimo == "2026-12-08 09:30:00"
    assert not avisos.aviso_de(con, "adeudo", club["jose"], date(2026, 12, 15)).ya_avisado  # type: ignore[union-attr]
    assert avisos.aviso_de(con, "adeudo", club["jose"], date(2026, 12, 14)).ya_avisado      # type: ignore[union-attr]
    # Un adeudo avisado no cuenta como recordatorio
    assert not avisos.aviso_de(con, "recordatorio", club["jose"], HOY).ya_avisado          # type: ignore[union-attr]
    enviado = avisos.historial(con)[0]
    assert (enviado.tutor, enviado.tipo, enviado.total, enviado.mensaje, enviado.usuario) == (
        "José Peña", "adeudo", 50000, "Hola José", "Oscar Elías")
    assert avisos.historial(con, desde=date(2026, 12, 9)) == []
    assert len(avisos.historial(con, hasta=date(2026, 12, 8), tutor_id=club["jose"])) == 1
    with pytest.raises(ErrorUsuario):
        avisos.registrar_aviso(con, None, a, "Hola")
    with pytest.raises(ErrorUsuario):
        avisos.registrar_aviso(con, admin, a, "   ")


def test_recordatorio_ya_avisado_hasta_el_siguiente_vencimiento(con, admin, club, monkeypatch):
    a = avisos.aviso_de(con, "recordatorio", club["ana"], HOY)
    assert a is not None
    monkeypatch.setattr(avisos, "ahora", lambda: "2026-12-07 18:00:00")   # dentro de los 3 días antes del 10
    avisos.registrar_aviso(con, admin, a, "Hola")
    assert avisos.aviso_de(con, "recordatorio", club["ana"], HOY).ya_avisado    # type: ignore[union-attr]
    cg.generar(con, admin, "mensualidad", "2027-01")
    enero = avisos.aviso_de(con, "recordatorio", club["ana"], date(2027, 1, 8))
    assert enero is not None and not enero.ya_avisado
