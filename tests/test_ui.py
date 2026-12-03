"""Pantallas sin abrir ventanas (QT_QPA_PLATFORM=offscreen)."""
import pytest
from PySide6.QtWidgets import QApplication

from nido_aguila import __version__
from nido_aguila.servicios import ajustes, usuarios
from nido_aguila.ui import ajustes as ui_ajustes
from nido_aguila.ui.estilos import QSS
from nido_aguila.ui.login import DialogoLogin, DialogoPrimerAdmin
from nido_aguila.ui.ventana_principal import VentanaPrincipal


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture(autouse=True)
def sin_mensajes(monkeypatch):
    """Los avisos modales bloquearían la prueba: se guardan en una lista."""
    vistos: list[str] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(ui_ajustes, nombre, lambda _padre, texto: vistos.append(texto))
    monkeypatch.setattr(ui_ajustes, "confirmar", lambda _padre, _texto: True)
    return vistos


def item(t, fila, col):
    i = t.item(fila, col)
    assert i is not None
    return i


@pytest.fixture
def admin(con):
    usuarios.crear_usuario(con, None, "oscar", "Oscar Elías", "admin", "secreta1")
    return usuarios.iniciar_sesion(con, "oscar", "secreta1")


@pytest.fixture
def cajero(con, admin):
    usuarios.crear_usuario(con, admin, "caja", "María Caja", "cajero", "cajera1")
    return usuarios.iniciar_sesion(con, "caja", "cajera1")


# --- Inicio de sesión ----------------------------------------------------------------

def test_primer_admin_desde_la_pantalla(con):
    d = DialogoPrimerAdmin(con)
    d.nombre.setText("Oscar Elías")
    d.usuario.setText("oscar")
    d.clave.setText("secreta1")
    d.confirmacion.setText("otra")
    d._crear()
    assert d.sesion is None and "no coinciden" in d.mensaje.text()
    d.confirmacion.setText("secreta1")
    d._crear()
    assert d.sesion is not None and d.sesion.es_admin


def test_login_incorrecto_y_correcto(con, admin):
    d = DialogoLogin(con)
    titulo = d.findChild(type(d.mensaje), "titulo")
    assert titulo is not None and "Club Nido Águila" in titulo.text()
    d.usuario.setText("oscar")
    d.clave.setText("mala")
    d._entrar()
    assert d.sesion is None and "incorrectos" in d.mensaje.text() and d.clave.text() == ""
    d.clave.setText("secreta1")
    d._entrar()
    assert d.sesion == admin


# --- Ventana principal ---------------------------------------------------------------

def test_admin_ve_ajustes(con, admin):
    v = VentanaPrincipal(con, admin)
    assert __version__ in v.windowTitle()
    assert not v.windowIcon().isNull()
    assert set(v.botones) == {"inicio", "ajustes"}
    v.ir("ajustes")
    assert isinstance(v.paginas.currentWidget(), ui_ajustes.PaginaAjustes)
    v.close()


def test_cajero_no_ve_ajustes(con, cajero):
    v = VentanaPrincipal(con, cajero)
    assert set(v.botones) == {"inicio"}
    v.close()


def test_cerrar_sesion(con, admin):
    v = VentanaPrincipal(con, admin)
    v._cerrar_sesion()
    assert v.cerrar_sesion_pedido


# --- Ajustes -------------------------------------------------------------------------

def test_pestanas_cargan_datos(con, admin, cajero):
    p = ui_ajustes.PaginaAjustes(con, admin)
    assert p.pestanas.count() == 5
    assert p.categorias.tabla.rowCount() == 10
    assert p.conceptos.tabla.rowCount() == 3
    assert p.usuarios.tabla.rowCount() == 2
    assert item(p.categorias.tabla, 0, 2).text() == "$600.00"


def test_guardar_general(con, admin, sin_mensajes):
    g = ui_ajustes.PestanaGeneral(con, admin)
    g.nombre.setText("Nido Águila FC")
    g.dia.setValue(5)
    g._guardar()
    assert ajustes.leer_general(con).club_nombre == "Nido Águila FC"
    assert sin_mensajes == ["Se guardaron los ajustes."]


def test_tabla_de_hermanos_desde_la_pantalla(con, admin, sin_mensajes):
    h = ui_ajustes.PestanaHermanos(con, admin)
    h._agregar()
    h._agregar()
    item(h.tabla, 0, 1).setText("10")
    item(h.tabla, 1, 1).setText("12.5%")
    h._guardar()
    assert ajustes.leer_descuentos_hermanos(con) == [(2, 1000), (3, 1250)]
    item(h.tabla, 0, 0).setText("dos")
    h._guardar()
    assert "Fila 1" in sin_mensajes[-1]
    assert ajustes.leer_descuentos_hermanos(con) == [(2, 1000), (3, 1250)]


def test_dialogo_categoria_valida_y_guarda(con, admin):
    d = ui_ajustes.DialogoCategoria(None, con, admin, None)
    d.nombre.setText("2019")
    d.desde.setValue(2015)
    d.hasta.setValue(2015)
    d.cuota.setText("550")
    d._intentar()
    assert d.result() == 0 and "'2015'" in d.mensaje.text()
    d.por_anio.setChecked(False)
    d.cuota.setText("abc")
    d._intentar()
    assert "importe" in d.mensaje.text()
    d.cuota.setText("$550")
    d._intentar()
    assert any(c.nombre == "2019" and c.cuota == 55000 and not c.por_anio for c in ajustes.listar_categorias(con))


def test_dialogo_concepto_mensualidad_sin_precio(con, admin):
    mensualidad = ajustes.listar_conceptos(con)[0]
    d = ui_ajustes.DialogoConcepto(None, con, admin, mensualidad)
    assert not d.precio.isEnabled() and not d.activo.isEnabled()
    d.nombre.setText("Mensualidad")
    d._intentar()
    assert d.mensaje.isHidden()


def test_nuevo_usuario_desde_la_pantalla(con, admin):
    d = ui_ajustes.DialogoUsuario(None, con, admin, None)
    d.nombre.setText("Pedro")
    d.usuario.setText("pedro")
    d.clave.setText("123456")
    d.confirmacion.setText("123456")
    d._intentar()
    assert [x.usuario for x in usuarios.listar_usuarios(con) if x.rol == "cajero"] == ["pedro"]


def test_cambiar_mi_contrasena_pide_la_actual(con, cajero):
    d = ui_ajustes.DialogoClave(None, con, cajero, cajero.id, cajero.nombre)
    d.nueva.setText("nueva123")
    d.confirmacion.setText("nueva123")
    d._intentar()
    assert "actual" in d.mensaje.text()
    d.actual.setText("cajera1")
    d._intentar()
    assert usuarios.iniciar_sesion(con, "caja", "nueva123")
