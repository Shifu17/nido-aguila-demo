from dataclasses import replace

import pytest

from nido_aguila.servicios import ajustes as a
from nido_aguila.servicios import usuarios as u
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario


def ultima_bitacora(con) -> tuple[str, str]:
    f = con.execute("SELECT accion, detalle FROM bitacora ORDER BY id DESC LIMIT 1").fetchone()
    return f["accion"], f["detalle"]


# --- General -------------------------------------------------------------------------

def test_general_por_omision(con):
    g = a.leer_general(con)
    assert (g.club_nombre, g.dia_vencimiento, g.dias_aviso, g.logo) == ("Club Nido Águila", 10, 3, None)


def test_guardar_general(con, admin):
    a.guardar_general(con, admin, "  Club   Nido Águila FC ", 5, 2)
    g = a.leer_general(con)
    assert (g.club_nombre, g.dia_vencimiento, g.dias_aviso) == ("Club Nido Águila FC", 5, 2)
    accion, detalle = ultima_bitacora(con)
    assert accion == "ajustes generales" and "vencimiento: 10 → 5" in detalle


@pytest.mark.parametrize("nombre, dia, aviso, mensaje", [
    ("", 10, 3, "nombre"), ("Club", 0, 3, "1 al 28"), ("Club", 29, 3, "1 al 28"),
    ("Club", 10, -1, "0 a 15"), ("Club", 10, 16, "0 a 15"),
])
def test_general_invalido(con, admin, nombre, dia, aviso, mensaje):
    with pytest.raises(ErrorUsuario, match=mensaje):
        a.guardar_general(con, admin, nombre, dia, aviso)


def test_cajero_no_cambia_ajustes(con, cajero):
    with pytest.raises(ErrorPermiso):
        a.guardar_general(con, cajero, "Otro", 10, 3)
    with pytest.raises(ErrorPermiso):
        a.guardar_descuentos_hermanos(con, cajero, [(2, 1000)])


# --- Logo ----------------------------------------------------------------------------

def test_guardar_logo_lo_copia_a_la_carpeta_de_datos(con, admin, tmp_path):
    origen = tmp_path / "descargas" / "Logo Club.PNG"
    origen.parent.mkdir()
    origen.write_bytes(b"\x89PNG prueba")
    destino = a.guardar_logo(con, admin, origen)
    assert destino == a.carpeta_de(con) / "logo.png"
    assert destino.read_bytes() == b"\x89PNG prueba"
    assert a.ruta_logo(con) == destino
    origen.unlink()
    assert a.ruta_logo(con) == destino  # ya no depende del archivo original


def test_logos_de_fabrica_y_del_club_hermano(con, admin, tmp_path):
    # Sin subir nada: el escudo de Nido Águila y el de Deportivo Nazario que trae el programa.
    assert [x.name for x in a.logos(con)] == ["escudo.png", "nazario.png"]
    assert all(x.is_file() for x in a.logos(con))
    origen = tmp_path / "hermano.jpg"
    origen.write_bytes(b"\xff\xd8 prueba")
    destino = a.guardar_logo(con, admin, origen, segundo=True)
    assert destino == a.carpeta_de(con) / "logo2.jpg"
    assert a.ruta_logo(con) is None and a.ruta_logo(con, segundo=True) == destino
    assert a.logos(con) == [a.logo_de_fabrica(), destino]
    assert a.leer_general(con).logo2 == "logo2.jpg"
    assert ultima_bitacora(con)[0] == "cambio de logo del club hermano"


def test_cajero_no_cambia_logos(con, cajero, tmp_path):
    origen = tmp_path / "logo.png"
    origen.write_bytes(b"\x89PNG prueba")
    with pytest.raises(ErrorPermiso):
        a.guardar_logo(con, cajero, origen, segundo=True)


def test_logo_invalido(con, admin, tmp_path):
    texto = tmp_path / "logo.txt"
    texto.write_text("no soy imagen")
    with pytest.raises(ErrorUsuario, match="PNG o JPG"):
        a.guardar_logo(con, admin, texto)
    with pytest.raises(ErrorUsuario, match="No se encontró"):
        a.guardar_logo(con, admin, tmp_path / "no-existe.png")


# --- Categorías ----------------------------------------------------------------------

def nombre_categoria(con, anio):
    c = a.categoria_para_anio(con, anio)
    return c.nombre if c else None


def test_categoria_para_anio(con):
    assert nombre_categoria(con, 2010) == "2009-2010"
    assert nombre_categoria(con, 2015) == "2015"
    assert nombre_categoria(con, 2005) is None


def test_cambiar_cuota_queda_en_bitacora(con, admin):
    cat = next(c for c in a.listar_categorias(con) if c.nombre == "2015")
    a.guardar_categoria(con, admin, replace(cat, cuota=65000))
    assert next(c for c in a.listar_categorias(con) if c.nombre == "2015").cuota == 65000
    assert ultima_bitacora(con) == ("cambio de cuota", "2015: $600.00 → $650.00")


def test_nueva_categoria_y_anios_que_se_enciman(con, admin):
    with pytest.raises(ErrorUsuario, match="'2016'"):
        a.guardar_categoria(con, admin, a.Categoria(None, "2016-2017", 2016, 2017, 60000))
    # Se desactivan 2016 y 2017 y entonces sí se puede crear la categoría combinada.
    for c in a.listar_categorias(con):
        if c.nombre in ("2016", "2017"):
            a.guardar_categoria(con, admin, replace(c, activa=False))
    nueva = a.guardar_categoria(con, admin, a.Categoria(None, "2016-2017", 2016, 2017, 55000, orden=7))
    assert nombre_categoria(con, 2017) == "2016-2017"
    assert nueva > 0


@pytest.mark.parametrize("cat, mensaje", [
    (a.Categoria(None, " ", None, None, 0), "nombre"),
    (a.Categoria(None, "X", 2019, None, 0), "los dos años"),
    (a.Categoria(None, "X", 2020, 2019, 0), "no puede ser mayor"),
    (a.Categoria(None, "X", 1980, 1981, 0), "entre 1990"),
    (a.Categoria(None, "X", None, None, -1), "negativa"),
    (a.Categoria(None, "femenil", None, None, 0), "Ya existe"),
])
def test_categoria_invalida(con, admin, cat, mensaje):
    with pytest.raises(ErrorUsuario, match=mensaje):
        a.guardar_categoria(con, admin, cat)


# --- Descuento por hermanos ----------------------------------------------------------

def test_tabla_de_hermanos(con, admin):
    a.guardar_descuentos_hermanos(con, admin, [(3, 1500), (2, 1000), (4, 2000)])
    assert a.leer_descuentos_hermanos(con) == [(2, 1000), (3, 1500), (4, 2000)]
    assert ultima_bitacora(con)[1] == "2 hermanos: 10%, 3 hermanos: 15%, 4 hermanos: 20%"
    a.guardar_descuentos_hermanos(con, admin, [])
    assert a.leer_descuentos_hermanos(con) == []


@pytest.mark.parametrize("filas, mensaje", [
    ([(1, 500)], "desde 2"), ([(2, 1000), (2, 1500)], "repetido"), ([(2, 10001)], "0% y 100%"),
])
def test_tabla_de_hermanos_invalida(con, admin, filas, mensaje):
    with pytest.raises(ErrorUsuario, match=mensaje):
        a.guardar_descuentos_hermanos(con, admin, filas)


@pytest.mark.parametrize("hermanos, pct", [(1, 0), (2, 1000), (3, 1500), (4, 2000), (7, 2000)])
def test_descuento_por_hermanos_n_o_mas(hermanos, pct):
    tabla = [(2, 1000), (3, 1500), (4, 2000)]
    assert a.descuento_por_hermanos(tabla, hermanos) == pct


def test_sin_tabla_no_hay_descuento():
    assert a.descuento_por_hermanos([], 5) == 0


# --- Conceptos -----------------------------------------------------------------------

def test_conceptos_iniciales_en_orden(con):
    assert [c.tipo for c in a.listar_conceptos(con)] == ["mensualidad", "inscripcion", "uniforme"]


def test_nuevo_concepto_y_cambio_de_precio(con, admin):
    cid = a.guardar_concepto(con, admin, a.Concepto(None, "Torneo de verano", "otro", 25000, False))
    torneo = next(c for c in a.listar_conceptos(con) if c.id == cid)
    a.guardar_concepto(con, admin, replace(torneo, precio=30000))
    assert ultima_bitacora(con) == ("cambio de precio", "Torneo de verano: $250.00 → $300.00")


def test_reglas_de_conceptos(con, admin):
    mensualidad = a.listar_conceptos(con)[0]
    with pytest.raises(ErrorUsuario, match="Uniforme u Otro"):
        a.guardar_concepto(con, admin, a.Concepto(None, "Otra mensualidad", "mensualidad", 0, True))
    with pytest.raises(ErrorUsuario, match="no se puede desactivar"):
        a.guardar_concepto(con, admin, replace(mensualidad, activo=False))
    with pytest.raises(ErrorUsuario, match="tipo"):
        a.guardar_concepto(con, admin, replace(mensualidad, tipo="otro"))
    with pytest.raises(ErrorUsuario, match="Ya existe"):
        a.guardar_concepto(con, admin, a.Concepto(None, "uniforme", "uniforme", 0, False))
    # La mensualidad nunca guarda precio propio: usa la cuota de la categoría.
    a.guardar_concepto(con, admin, replace(mensualidad, precio=99900))
    assert a.listar_conceptos(con)[0].precio == 0
