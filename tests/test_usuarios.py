import pytest

from nido_aguila.servicios import usuarios as u
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario


@pytest.fixture
def admin(con) -> u.Sesion:
    u.crear_usuario(con, None, "oscar", "Oscar Elías", "admin", "secreta1")
    return u.iniciar_sesion(con, "oscar", "secreta1")


@pytest.fixture
def cajero(con, admin) -> u.Sesion:
    u.crear_usuario(con, admin, "caja", "María Caja", "cajero", "cajera1")
    return u.iniciar_sesion(con, "caja", "cajera1")


def bitacora(con) -> list[str]:
    return [f["accion"] for f in con.execute("SELECT accion FROM bitacora ORDER BY id")]


# --- Contraseñas ---------------------------------------------------------------------

def test_hash_no_guarda_la_contrasena_y_usa_sal():
    h1, h2 = u.hash_clave("secreta1"), u.hash_clave("secreta1")
    assert "secreta1" not in h1
    assert h1 != h2
    assert u.verificar_clave("secreta1", h1) and u.verificar_clave("secreta1", h2)
    assert not u.verificar_clave("Secreta1", h1)


@pytest.mark.parametrize("guardado", ["", "basura", "md5$1$2$3$4$5", "scrypt$x$8$1$AAAA$AAAA"])
def test_hash_danado_no_deja_entrar(guardado):
    assert not u.verificar_clave("lo-que-sea", guardado)


# --- Primer administrador ------------------------------------------------------------

def test_base_nueva_no_tiene_usuarios(con):
    assert not u.hay_usuarios(con)


def test_primera_cuenta_debe_ser_admin(con):
    with pytest.raises(ErrorUsuario, match="administrador"):
        u.crear_usuario(con, None, "caja", "Caja", "cajero", "cajera1")
    assert not u.hay_usuarios(con)


def test_primer_admin_e_inicio_de_sesion(con, admin):
    assert admin.es_admin and admin.nombre == "Oscar Elías"
    assert bitacora(con) == ["alta de usuario", "inicio de sesión"]


# --- Inicio de sesión ----------------------------------------------------------------

def test_usuario_sin_importar_mayusculas(con, admin):
    assert u.iniciar_sesion(con, "  OSCAR ", "secreta1").id == admin.id


@pytest.mark.parametrize("usuario, clave", [("oscar", "mala"), ("nadie", "secreta1")])
def test_login_incorrecto_no_dice_que_fallo(con, admin, usuario, clave):
    with pytest.raises(ErrorUsuario, match="Usuario o contraseña incorrectos"):
        u.iniciar_sesion(con, usuario, clave)


def test_usuario_desactivado_no_entra(con, admin, cajero):
    u.cambiar_activo(con, admin, cajero.id, False)
    with pytest.raises(ErrorUsuario, match="desactivado"):
        u.iniciar_sesion(con, "caja", "cajera1")
    u.cambiar_activo(con, admin, cajero.id, True)
    assert u.iniciar_sesion(con, "caja", "cajera1").id == cajero.id


# --- Alta y validaciones -------------------------------------------------------------

def test_cajero_no_crea_usuarios(con, cajero):
    with pytest.raises(ErrorPermiso):
        u.crear_usuario(con, cajero, "otro", "Otro", "cajero", "123456")


def test_sin_sesion_no_crea_usuarios_si_ya_hay(con, admin):
    with pytest.raises(ErrorPermiso):
        u.crear_usuario(con, None, "otro", "Otro", "admin", "123456")


def test_usuario_repetido(con, admin):
    with pytest.raises(ErrorUsuario, match="Ya existe"):
        u.crear_usuario(con, admin, "Oscar", "Otro Oscar", "cajero", "123456")


@pytest.mark.parametrize("usuario, nombre, rol, clave, mensaje", [
    ("ab", "Nombre", "cajero", "123456", "3 a 30"),
    ("con espacio", "Nombre", "cajero", "123456", "3 a 30"),
    ("josé", "Nombre", "cajero", "123456", "3 a 30"),
    ("valido", "   ", "cajero", "123456", "nombre"),
    ("valido", "Nombre", "jefe", "123456", "rol"),
    ("valido", "Nombre", "cajero", "12345", "al menos 6"),
])
def test_validaciones_de_alta(con, admin, usuario, nombre, rol, clave, mensaje):
    with pytest.raises(ErrorUsuario, match=mensaje):
        u.crear_usuario(con, admin, usuario, nombre, rol, clave)


# --- Siempre debe quedar un administrador --------------------------------------------

def test_no_se_puede_quitar_el_ultimo_admin(con, admin, cajero):
    with pytest.raises(ErrorUsuario, match="al menos un administrador"):
        u.editar_usuario(con, admin, admin.id, "Oscar", "cajero")
    with pytest.raises(ErrorUsuario, match="propio usuario"):
        u.cambiar_activo(con, admin, admin.id, False)


def test_con_dos_admins_si_se_puede_cambiar_uno(con, admin, cajero):
    u.editar_usuario(con, admin, cajero.id, "María Caja", "admin")
    u.editar_usuario(con, admin, admin.id, "Oscar Elías", "cajero")
    roles = {x.usuario: x.rol for x in u.listar_usuarios(con)}
    assert roles == {"oscar": "cajero", "caja": "admin"}
    assert "cambio de rol" in bitacora(con)


def test_cajero_no_edita_ni_desactiva(con, admin, cajero):
    with pytest.raises(ErrorPermiso):
        u.editar_usuario(con, cajero, cajero.id, "María", "admin")
    with pytest.raises(ErrorPermiso):
        u.cambiar_activo(con, cajero, admin.id, False)


# --- Contraseñas ---------------------------------------------------------------------

def test_cambiar_mi_contrasena_pide_la_actual(con, cajero):
    with pytest.raises(ErrorUsuario, match="actual"):
        u.cambiar_clave(con, cajero, cajero.id, "nueva123")
    with pytest.raises(ErrorUsuario, match="actual"):
        u.cambiar_clave(con, cajero, cajero.id, "nueva123", "equivocada")
    u.cambiar_clave(con, cajero, cajero.id, "nueva123", "cajera1")
    assert u.iniciar_sesion(con, "caja", "nueva123").id == cajero.id


def test_admin_pone_contrasena_a_otro_y_cajero_no(con, admin, cajero):
    u.cambiar_clave(con, admin, cajero.id, "olvidada1")
    assert u.iniciar_sesion(con, "caja", "olvidada1")
    with pytest.raises(ErrorPermiso):
        u.cambiar_clave(con, cajero, admin.id, "hackeada")
    assert u.iniciar_sesion(con, "oscar", "secreta1")
