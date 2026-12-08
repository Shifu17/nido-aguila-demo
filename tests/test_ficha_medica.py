"""Ficha médica (solo administradores, con bitácora y consentimiento), aviso de privacidad y fechas."""
from datetime import date, timedelta

import pytest

from nido_aguila.servicios import ajustes
from nido_aguila.servicios import ficha_medica as fm
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario
from nido_aguila.servicios.privacidad import html_aviso
from nido_aguila.servicios.tiempo import edad, fecha_corta, fecha_larga, hoy, leer_fecha, sumar_anios


@pytest.fixture
def jugador(con, cajero) -> int:
    t = j.guardar_tutor(con, cajero, j.Tutor(None, "Ana López", "8441234567", consentimiento_fecha="2026-11-01"))
    return j.inscribir_jugador(con, cajero, t, "Luis López", date(2015, 3, 4))


def bitacora(con) -> list[tuple[str, str]]:
    return [(f[0], f[1]) for f in con.execute("SELECT accion, detalle FROM bitacora ORDER BY id")]


FICHA = fm.Ficha(tipo_sangre="O+", alergias=" Penicilina ", padecimientos="Asma", medicamentos="Salbutamol",
                 servicio_medico="IMSS", notas="", certificado_fecha="2026-08-01", certificado_vence="2027-08-01")


def test_guardar_y_leer_ficha(con, admin, jugador):
    assert fm.leer_ficha(con, admin, jugador).vacia
    fm.guardar_ficha(con, admin, jugador, FICHA)
    f = fm.leer_ficha(con, admin, jugador)
    assert f.alergias == "Penicilina" and f.tipo_sangre == "O+" and f.certificado_vence == "2027-08-01"
    assert bitacora(con)[-3:] == [("consulta de ficha médica", "#1 Luis López"),
                                  ("cambio de ficha médica", "#1 Luis López"),
                                  ("consulta de ficha médica", "#1 Luis López")]


def test_cajero_no_ve_ni_cambia_la_ficha(con, cajero, jugador):
    with pytest.raises(ErrorPermiso):
        fm.leer_ficha(con, cajero, jugador)
    with pytest.raises(ErrorPermiso):
        fm.guardar_ficha(con, cajero, jugador, FICHA)
    with pytest.raises(ErrorPermiso):
        fm.vencimientos_certificado(con, cajero)
    assert not any(a == "consulta de ficha médica" for a, _ in bitacora(con))


def test_sin_consentimiento_no_se_captura(con, admin, cajero):
    t = j.guardar_tutor(con, cajero, j.Tutor(None, "Pedro", "8440000000"))
    a = j.inscribir_jugador(con, cajero, t, "Hijo", date(2015, 1, 1))
    assert not fm.tiene_consentimiento(con, a)
    with pytest.raises(ErrorUsuario, match="aviso de privacidad"):
        fm.guardar_ficha(con, admin, a, FICHA)
    assert con.execute("SELECT COUNT(*) FROM fichas_medicas").fetchone()[0] == 0


@pytest.mark.parametrize("cambios, mensaje", [
    ({"tipo_sangre": "Z+"}, "tipo de sangre"),
    ({"certificado_vence": None}, "dos fechas"),
    ({"certificado_vence": "2026-07-01"}, "vencer después"),
    ({"certificado_fecha": (hoy() + timedelta(days=1)).isoformat(),
      "certificado_vence": (hoy() + timedelta(days=400)).isoformat()}, "futura"),
])
def test_ficha_invalida(con, admin, jugador, cambios, mensaje):
    datos = {**FICHA.__dict__, **cambios}
    with pytest.raises(ErrorUsuario, match=mensaje):
        fm.guardar_ficha(con, admin, jugador, fm.Ficha(**datos))


def test_ficha_sin_certificado(con, admin, jugador):
    fm.guardar_ficha(con, admin, jugador, fm.Ficha(alergias="Ninguna"))
    assert fm.vencimientos_certificado(con, admin) == {jugador: None}


@pytest.mark.parametrize("dias, clave, texto", [
    (None, "sin", "Sin certificado"),
    (-1, "vencido", "Vencido el 30/11/2026"),
    (0, "por_vencer", "Vence hoy"),
    (1, "por_vencer", "Vence mañana"),
    (30, "por_vencer", "Vence en 30 días"),
    (31, "vigente", "Vigente al 01/01/2027"),
])
def test_estado_del_certificado(dias, clave, texto):
    al = date(2026, 12, 1)
    vence = None if dias is None else (al + timedelta(days=dias)).isoformat()
    e = fm.estado_certificado(vence, al)
    assert (e.clave, e.texto) == (clave, texto)


def test_vencimientos_solo_de_activos(con, admin, cajero, jugador):
    fm.guardar_ficha(con, admin, jugador, FICHA)
    t = j.obtener_jugador(con, jugador).tutor_id
    otro = j.inscribir_jugador(con, cajero, t, "Sofía", date(2013, 1, 1))
    j.dar_de_baja(con, cajero, otro, "Lesión")
    assert fm.vencimientos_certificado(con, admin) == {jugador: "2027-08-01"}


# --- Aviso de privacidad -------------------------------------------------------------

def test_aviso_de_privacidad_con_datos_del_club_y_los_hijos(con, admin, cajero, jugador):
    ajustes.guardar_general(con, admin, "Club Nido Águila", 10, 3, domicilio="Calle 5 #10, Saltillo",
                            telefono="844 111 2222")
    t = j.obtener_tutor(con, j.obtener_jugador(con, jugador).tutor_id)
    html = html_aviso(ajustes.leer_general(con), t, j.hijos_de(con, t.id or 0))
    assert "Calle 5 #10, Saltillo" in html and "844 111 2222" in html
    assert "Luis López (nacimiento: 04/03/2015)" in html and "Ana López" in html
    assert "datos de salud" in html and "ARCO" in html


def test_aviso_lleva_los_dos_logos(con, tmp_path):
    t = j.Tutor(1, "Ana López", "8441234567")
    general = ajustes.leer_general(con)
    con_logos = html_aviso(general, t, [], ajustes.logos(con))
    assert con_logos.count("<img") == 2 and "escudo.png" in con_logos and "nazario.png" in con_logos
    assert "Aviso de privacidad" in con_logos
    # Un logo que ya no existe no deja una imagen rota.
    assert html_aviso(general, t, [], [tmp_path / "no_existe.png"]).count("<img") == 0
    assert html_aviso(general, t, []).count("<img") == 0


def test_aviso_escapa_html(con, cajero):
    t = j.Tutor(1, "<b>Ana</b>", "8441234567")
    html = html_aviso(ajustes.leer_general(con), t, [])
    assert "<b>Ana</b>" not in html and "&lt;b&gt;Ana&lt;/b&gt;" in html


def test_domicilio_se_conserva_si_no_se_manda(con, admin):
    ajustes.guardar_general(con, admin, "Club", 10, 3, domicilio="Calle 5", telefono="844")
    ajustes.guardar_general(con, admin, "Club Nido", 10, 3)
    g = ajustes.leer_general(con)
    assert (g.club_nombre, g.domicilio, g.telefono) == ("Club Nido", "Calle 5", "844")


# --- Fechas --------------------------------------------------------------------------

@pytest.mark.parametrize("texto, esperado", [
    ("04/03/2015", date(2015, 3, 4)),
    ("4/3/2015", date(2015, 3, 4)),
    (" 04-03-2015 ", date(2015, 3, 4)),
    ("29.02.2016", date(2016, 2, 29)),
])
def test_leer_fecha(texto, esperado):
    assert leer_fecha(texto) == esperado


@pytest.mark.parametrize("texto, mensaje", [
    ("", "día/mes/año"),
    ("2015-03-04", "día/mes/año"),
    ("  /  /    ", "día/mes/año"),
    ("31/02/2015", "no existe"),
])
def test_leer_fecha_invalida(texto, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        leer_fecha(texto, "la fecha de nacimiento")


def test_formatos_de_fecha():
    assert fecha_corta("2015-03-04") == "04/03/2015" and fecha_corta(None) == ""
    assert fecha_larga(date(2026, 12, 4)) == "4 de diciembre de 2026"
    assert edad(date(2015, 3, 4), date(2026, 3, 3)) == 10
    assert edad(date(2015, 3, 4), date(2026, 3, 4)) == 11
    assert sumar_anios(date(2024, 2, 29), 1) == date(2025, 2, 28)
