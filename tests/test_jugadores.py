"""Tutores y jugadores: teléfonos, número automático, categoría por año, bajas y reingresos."""
from datetime import date, timedelta

import pytest

from nido_aguila.servicios import ajustes
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import hoy


def ultima_bitacora(con) -> tuple[str, str]:
    f = con.execute("SELECT accion, detalle FROM bitacora ORDER BY id DESC LIMIT 1").fetchone()
    return f["accion"], f["detalle"]


@pytest.fixture
def tutor(con, cajero) -> int:
    return j.guardar_tutor(con, cajero, j.Tutor(None, "  Ana   López ", "844-123-4567"))


def cat(con, nombre: str) -> int:
    return next(c.id for c in ajustes.listar_categorias(con) if c.nombre == nombre and c.id is not None)


# --- Teléfonos -----------------------------------------------------------------------

@pytest.mark.parametrize("texto, esperado", [
    ("844 123 4567", "8441234567"),
    ("(844) 123-45-67", "8441234567"),
    ("+52 844 123 4567", "8441234567"),
    ("+52 1 844 123 4567", "8441234567"),
    ("", None),
    ("   ", None),
])
def test_normalizar_telefono(texto, esperado):
    assert j.normalizar_telefono(texto) == esperado


@pytest.mark.parametrize("texto", ["844 123", "84412345678", "123456789012345"])
def test_telefono_con_digitos_de_mas_o_de_menos(texto):
    with pytest.raises(ErrorUsuario, match="10 dígitos"):
        j.normalizar_telefono(texto)


def test_telefono_texto():
    assert j.telefono_texto("8441234567") == "844 123 4567"
    assert j.telefono_texto(None) == ""


# --- Tutores -------------------------------------------------------------------------

def test_alta_de_tutor_limpia_los_datos(con, tutor):
    t = j.obtener_tutor(con, tutor)
    assert (t.nombre, t.telefono, t.telefono2, t.correo) == ("Ana López", "8441234567", None, None)
    assert ultima_bitacora(con) == ("alta de tutor", "Ana López")


def test_tutor_completo(con, cajero):
    tid = j.guardar_tutor(con, cajero, j.Tutor(
        None, "Ana López", "8441234567", telefono2="844 765 4321", correo=" Ana@Correo.MX ",
        emergencia_nombre="Rosa  Pérez", emergencia_parentesco="abuela", emergencia_telefono="8440001111",
        consentimiento_fecha="2026-11-30", notas="  Recoge a las 7 "))
    t = j.obtener_tutor(con, tid)
    assert t.telefono2 == "8447654321" and t.correo == "ana@correo.mx"
    assert (t.emergencia_nombre, t.emergencia_telefono) == ("Rosa Pérez", "8440001111")
    assert t.consentimiento_fecha == "2026-11-30" and t.notas == "Recoge a las 7"
    acciones = [f[0] for f in con.execute("SELECT accion FROM bitacora ORDER BY id")]
    assert acciones[-2:] == ["alta de tutor", "aviso de privacidad firmado"]


@pytest.mark.parametrize("cambios, mensaje", [
    ({"nombre": "  "}, "nombre del tutor"),
    ({"telefono": ""}, "teléfono del tutor"),
    ({"telefono": "123"}, "10 dígitos"),
    ({"telefono2": "55"}, "otro teléfono"),
    ({"emergencia_telefono": "99"}, "emergencia"),
    ({"correo": "ana@"}, "correo"),
])
def test_tutor_invalido(con, cajero, cambios, mensaje):
    base = {"id": None, "nombre": "Ana", "telefono": "8441234567"}
    with pytest.raises(ErrorUsuario, match=mensaje):
        j.guardar_tutor(con, cajero, j.Tutor(**{**base, **cambios}))


def test_consentimiento_no_puede_ser_futuro(con, cajero):
    manana = (hoy() + timedelta(days=1)).isoformat()
    with pytest.raises(ErrorUsuario, match="futura"):
        j.guardar_tutor(con, cajero, j.Tutor(None, "Ana", "8441234567", consentimiento_fecha=manana))


def test_tutor_necesita_sesion(con):
    with pytest.raises(ErrorUsuario, match="sesión"):
        j.guardar_tutor(con, None, j.Tutor(None, "Ana", "8441234567"))


def test_editar_tutor_y_retirar_consentimiento(con, cajero, tutor):
    t = j.obtener_tutor(con, tutor)
    j.guardar_tutor(con, cajero, j.Tutor(t.id, t.nombre, t.telefono, consentimiento_fecha="2026-12-01"))
    assert ultima_bitacora(con) == ("aviso de privacidad firmado", "Ana López, 01/12/2026")
    j.guardar_tutor(con, cajero, j.Tutor(t.id, t.nombre, "8449998877"))
    assert j.obtener_tutor(con, tutor).consentimiento_fecha is None
    acciones = [f[0] for f in con.execute("SELECT accion FROM bitacora ORDER BY id DESC LIMIT 2")]
    assert set(acciones) == {"aviso de privacidad retirado", "cambio de datos de tutor"}


def test_avisa_si_el_telefono_ya_existe(con, cajero, tutor):
    assert [t.id for t in j.tutores_con_telefono(con, "+52 844 123 4567")] == [tutor]
    assert j.tutores_con_telefono(con, "8441234567", excepto=tutor) == []
    assert j.tutores_con_telefono(con, "") == []


def test_buscar_tutores_por_nombre_telefono_o_hijo(con, cajero, tutor):
    otro = j.guardar_tutor(con, cajero, j.Tutor(None, "José Peña", "8180000000"))
    j.inscribir_jugador(con, cajero, otro, "Mateo Peña", date(2015, 5, 1))
    assert [r.tutor.id for r in j.listar_tutores(con)] == [tutor, otro]
    assert [r.tutor.id for r in j.listar_tutores(con, "jose pena")] == [otro]
    assert [r.tutor.id for r in j.listar_tutores(con, "MATEO")] == [otro]
    assert [r.tutor.id for r in j.listar_tutores(con, "844 123")] == [tutor]
    r = j.listar_tutores(con, "Peña")[0]
    assert r.hijos_activos == 1 and r.activos == r.hijos == ["Mateo Peña"]


# --- Alta de jugadores ---------------------------------------------------------------

def test_inscribir_con_numero_y_categoria_automaticos(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, " Luis  López ", date(2015, 3, 4))
    b = j.inscribir_jugador(con, cajero, tutor, "Sofía López", date(2013, 8, 20))
    ja, jb = j.obtener_jugador(con, a), j.obtener_jugador(con, b)
    assert (ja.numero, ja.nombre, ja.categoria_id, ja.estatus) == (1, "Luis López", cat(con, "2015"), "activo")
    assert (jb.numero, jb.categoria_id) == (2, cat(con, "2013"))
    assert ja.fecha_alta == hoy().isoformat()
    assert [m.tipo for m in j.historial(con, a)] == ["alta"]
    assert j.historial(con, a)[0].usuario == "María Caja"
    assert ultima_bitacora(con) == ("alta de jugador", "#2 Sofía López, 2013, tutor Ana López")
    assert [h.nombre for h in j.hijos_de(con, tutor)] == ["Sofía López", "Luis López"]


def test_categoria_por_rango_de_anios(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Mayor", date(2009, 12, 31))
    assert j.obtener_jugador(con, a).categoria_id == cat(con, "2009-2010")


def test_categoria_a_mano_femenil(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Valeria López", date(2014, 1, 9), categoria_id=cat(con, "Femenil"))
    assert j.obtener_jugador(con, a).categoria_id == cat(con, "Femenil")


def test_sin_categoria_para_el_anio(con, cajero, tutor):
    with pytest.raises(ErrorUsuario, match="nacidos en 2020"):
        j.inscribir_jugador(con, cajero, tutor, "Bebé", date(2020, 1, 1))


def test_categoria_desactivada_no_se_elige(con, admin, cajero, tutor):
    c = next(c for c in ajustes.listar_categorias(con) if c.nombre == "2015")
    ajustes.guardar_categoria(con, admin, ajustes.Categoria(c.id, c.nombre, c.anio_desde, c.anio_hasta, c.cuota,
                                                            c.orden, activa=False))
    with pytest.raises(ErrorUsuario, match="nacidos en 2015"):
        j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4))
    with pytest.raises(ErrorUsuario, match="desactivada"):
        j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4), categoria_id=c.id)


def test_numero_a_mano_y_repetido(con, cajero, tutor):
    j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4), numero=10)
    assert j.siguiente_numero(con) == 11
    with pytest.raises(ErrorUsuario, match="El número 10 ya lo tiene Luis"):
        j.inscribir_jugador(con, cajero, tutor, "Pedro", date(2015, 3, 4), numero=10)


def test_mismo_jugador_dos_veces(con, cajero, tutor):
    j.inscribir_jugador(con, cajero, tutor, "Luis López", date(2015, 3, 4))
    with pytest.raises(ErrorUsuario, match="ya está registrado con el número 1"):
        j.inscribir_jugador(con, cajero, tutor, "luis lopez", date(2015, 3, 4))


@pytest.mark.parametrize("kwargs, mensaje", [
    ({"nombre": " "}, "nombre del jugador"),
    ({"fecha_nac": date(1985, 1, 1)}, "1990"),
    ({"fecha_nac": hoy() + timedelta(days=1)}, "futura"),
    ({"numero": 0}, "entre 1"),
    ({"fecha_alta": hoy() + timedelta(days=1)}, "alta no puede ser futura"),
    ({"fecha_alta": date(2014, 1, 1)}, "anterior al nacimiento"),
])
def test_alta_invalida(con, cajero, tutor, kwargs, mensaje):
    datos = {"nombre": "Luis", "fecha_nac": date(2015, 3, 4), **kwargs}
    with pytest.raises(ErrorUsuario, match=mensaje):
        j.inscribir_jugador(con, cajero, tutor, **datos)
    assert con.execute("SELECT COUNT(*) FROM jugadores").fetchone()[0] == 0


def test_alta_con_fecha_anterior(con, cajero, tutor):
    """Para capturar a los jugadores que ya estaban en el club."""
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4), fecha_alta=date(2026, 2, 1))
    assert j.obtener_jugador(con, a).fecha_alta == "2026-02-01"
    assert j.historial(con, a)[0].fecha == "2026-02-01"


# --- Edición -------------------------------------------------------------------------

def test_editar_recalcula_categoria_y_registra(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4))
    j.editar_jugador(con, cajero, a, tutor, "Luis Ángel", date(2014, 3, 4), None, 7)
    x = j.obtener_jugador(con, a)
    assert (x.nombre, x.numero, x.categoria_id, x.fecha_nac) == ("Luis Ángel", 7, cat(con, "2014"), "2014-03-04")
    accion, detalle = ultima_bitacora(con)
    assert accion == "cambio de datos de jugador"
    assert "número 1 → 7" in detalle and "categoría → 2014" in detalle and "04/03/2015 → 04/03/2014" in detalle


def test_editar_conserva_categoria_desactivada(con, admin, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4))
    c = next(c for c in ajustes.listar_categorias(con) if c.nombre == "2015")
    ajustes.guardar_categoria(con, admin, ajustes.Categoria(c.id, c.nombre, c.anio_desde, c.anio_hasta, c.cuota,
                                                            c.orden, activa=False))
    j.editar_jugador(con, cajero, a, tutor, "Luis L.", date(2015, 3, 4), c.id, 1)
    assert j.obtener_jugador(con, a).categoria_id == c.id


def test_cambiar_de_tutor(con, cajero, tutor):
    otro = j.guardar_tutor(con, cajero, j.Tutor(None, "Pedro López", "8442223344"))
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4))
    j.editar_jugador(con, cajero, a, otro, "Luis", date(2015, 3, 4), None, 1)
    assert j.obtener_jugador(con, a).tutor_id == otro
    assert j.hijos_de(con, tutor) == []


def test_editar_numero_ocupado(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4))
    j.inscribir_jugador(con, cajero, tutor, "Sofía", date(2013, 3, 4))
    with pytest.raises(ErrorUsuario, match="ya lo tiene Sofía"):
        j.editar_jugador(con, cajero, a, tutor, "Luis", date(2015, 3, 4), None, 2)


# --- Bajas y reingresos --------------------------------------------------------------

def test_baja_y_reingreso(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4), fecha_alta=date(2026, 1, 10))
    j.dar_de_baja(con, cajero, a, "  Cambio de domicilio ", date(2026, 6, 1))
    assert j.obtener_jugador(con, a).estatus == "baja"
    assert ultima_bitacora(con) == ("baja de jugador", "#1 Luis: Cambio de domicilio")
    r = j.listar_tutores(con)[0]
    assert r.hijos_activos == 0 and r.hijos == ["Luis (baja)"]
    j.reingresar(con, cajero, a, date(2026, 9, 1))
    assert j.obtener_jugador(con, a).estatus == "activo"
    h = j.historial(con, a)
    assert [(m.tipo, m.fecha, m.motivo) for m in h] == [
        ("alta", "2026-01-10", None), ("baja", "2026-06-01", "Cambio de domicilio"), ("reingreso", "2026-09-01", None)]


def test_baja_sin_motivo_o_repetida(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4))
    with pytest.raises(ErrorUsuario, match="motivo"):
        j.dar_de_baja(con, cajero, a, "  ")
    with pytest.raises(ErrorUsuario, match="ya está activo"):
        j.reingresar(con, cajero, a)
    j.dar_de_baja(con, cajero, a, "Lesión")
    with pytest.raises(ErrorUsuario, match="ya está dado de baja"):
        j.dar_de_baja(con, cajero, a, "Lesión")


def test_fechas_de_baja_y_reingreso_en_orden(con, cajero, tutor):
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4), fecha_alta=date(2026, 5, 1))
    with pytest.raises(ErrorUsuario, match="antes del 01/05/2026"):
        j.dar_de_baja(con, cajero, a, "Lesión", date(2026, 4, 30))
    j.dar_de_baja(con, cajero, a, "Lesión", date(2026, 6, 1))
    with pytest.raises(ErrorUsuario, match="antes del 01/06/2026"):
        j.reingresar(con, cajero, a, date(2026, 5, 31))
    with pytest.raises(ErrorUsuario, match="futura"):
        j.reingresar(con, cajero, a, hoy() + timedelta(days=1))


def test_reingreso_recalcula_la_categoria(con, admin, cajero, tutor):
    """Si la categoría de su año cambió de temporada, al volver entra a la nueva."""
    a = j.inscribir_jugador(con, cajero, tutor, "Luis", date(2015, 3, 4))
    j.dar_de_baja(con, cajero, a, "Lesión")
    vieja = next(c for c in ajustes.listar_categorias(con) if c.nombre == "2015")
    ajustes.guardar_categoria(con, admin, ajustes.Categoria(vieja.id, vieja.nombre, vieja.anio_desde,
                                                            vieja.anio_hasta, vieja.cuota, vieja.orden, activa=False))
    nueva = ajustes.guardar_categoria(con, admin, ajustes.Categoria(None, "Sub-12 (2015)", 2015, 2015, 65000))
    j.reingresar(con, cajero, a)
    assert j.obtener_jugador(con, a).categoria_id == nueva


# --- Búsqueda ------------------------------------------------------------------------

@pytest.fixture
def plantel(con, cajero, tutor):
    otro = j.guardar_tutor(con, cajero, j.Tutor(None, "José Peña", "8180001234"))
    ids = {
        "luis": j.inscribir_jugador(con, cajero, tutor, "Luis López", date(2015, 3, 4)),
        "sofia": j.inscribir_jugador(con, cajero, tutor, "Sofía López", date(2013, 8, 20)),
        "mateo": j.inscribir_jugador(con, cajero, otro, "Mateo Peña", date(2015, 1, 2)),
    }
    j.dar_de_baja(con, cajero, ids["sofia"], "Lesión")
    return ids


def nombres(filas) -> list[str]:
    return [f.jugador.nombre for f in filas]


def test_buscar_activos_por_omision(con, plantel):
    assert nombres(j.buscar_jugadores(con)) == ["Luis López", "Mateo Peña"]
    assert nombres(j.buscar_jugadores(con, estatus="baja")) == ["Sofía López"]
    assert len(j.buscar_jugadores(con, estatus=None)) == 3


@pytest.mark.parametrize("texto, esperado", [
    ("sofia", []),                       # está de baja
    ("pena", ["Mateo Peña"]),            # sin acento
    ("JOSÉ", ["Mateo Peña"]),            # por nombre del tutor
    ("3", ["Mateo Peña"]),               # por número de jugador
    ("#1", ["Luis López"]),
    ("844-123", ["Luis López"]),         # por teléfono del tutor
    ("López", ["Luis López"]),
])
def test_buscar_por_texto(con, plantel, texto, esperado):
    assert nombres(j.buscar_jugadores(con, texto)) == esperado


def test_buscar_por_categoria(con, plantel):
    filas = j.buscar_jugadores(con, categoria_id=cat(con, "2015"))
    assert nombres(filas) == ["Luis López", "Mateo Peña"]
    assert filas[0].categoria == "2015" and filas[0].tutor == "Ana López" and filas[0].telefono == "8441234567"
