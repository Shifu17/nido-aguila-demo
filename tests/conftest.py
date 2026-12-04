import os
import tempfile

# Aislado: las pruebas nunca tocan los datos reales de la computadora.
os.environ["NIDO_CARPETA"] = tempfile.mkdtemp(prefix="nido_test_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sqlite3  # noqa: E402
from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402

from nido_aguila.datos.conexion import abrir  # noqa: E402

AHORA = "2026-12-02 10:00:00"


@pytest.fixture
def con(tmp_path) -> Iterator[sqlite3.Connection]:
    c = abrir(tmp_path / "club.db")
    yield c
    c.close()


@pytest.fixture
def datos(con: sqlite3.Connection) -> dict[str, int]:
    """Un usuario, un tutor, un jugador, un cargo y un pago con su aplicación."""
    ids: dict[str, int] = {}
    ids["usuario"] = con.execute(
        "INSERT INTO usuarios (usuario, nombre, rol, clave_hash, creado) VALUES ('admin','Admin','admin','x',?)",
        (AHORA,)).lastrowid or 0
    ids["tutor"] = con.execute(
        "INSERT INTO tutores (nombre, telefono, creado) VALUES ('Ana López','8440000000',?)",
        (AHORA,)).lastrowid or 0
    categoria = con.execute("SELECT id FROM categorias WHERE nombre='2015'").fetchone()[0]
    ids["jugador"] = con.execute(
        "INSERT INTO jugadores (tutor_id, numero, nombre, fecha_nac, categoria_id, fecha_alta, creado)"
        " VALUES (?,1,'Luis López','2015-03-04',?,'2026-12-02',?)",
        (ids["tutor"], categoria, AHORA)).lastrowid or 0
    mensualidad = con.execute("SELECT id FROM conceptos WHERE tipo='mensualidad'").fetchone()[0]
    ids["concepto"] = mensualidad
    ids["cargo"] = con.execute(
        "INSERT INTO cargos (jugador_id, concepto_id, periodo, descripcion, importe, creado)"
        " VALUES (?,?,'2026-12','Mensualidad Dic 2026',60000,?)",
        (ids["jugador"], mensualidad, AHORA)).lastrowid or 0
    ids["pago"] = con.execute(
        "INSERT INTO pagos (anio_folio, consecutivo, fecha, tutor_id, total, metodo, usuario_id)"
        " VALUES (2026,1,?,?,30000,'efectivo',?)",
        (AHORA, ids["tutor"], ids["usuario"])).lastrowid or 0
    ids["aplicacion"] = con.execute(
        "INSERT INTO aplicaciones (pago_id, cargo_id, monto) VALUES (?,?,30000)",
        (ids["pago"], ids["cargo"])).lastrowid or 0
    return ids


@pytest.fixture(autouse=True)
def scrypt_rapido(monkeypatch):
    """En pruebas el hash de contraseñas usa menos memoria y tiempo (el real no cambia)."""
    from nido_aguila.servicios import usuarios
    monkeypatch.setattr(usuarios, "_SCRYPT", {"n": 2**8, "r": 8, "p": 1})


@pytest.fixture
def admin(con: sqlite3.Connection):
    from nido_aguila.servicios import usuarios
    usuarios.crear_usuario(con, None, "oscar", "Oscar Elías", "admin", "secreta1")
    return usuarios.iniciar_sesion(con, "oscar", "secreta1")


@pytest.fixture
def cajero(con: sqlite3.Connection, admin):
    from nido_aguila.servicios import usuarios
    usuarios.crear_usuario(con, admin, "caja", "María Caja", "cajero", "cajera1")
    return usuarios.iniciar_sesion(con, "caja", "cajera1")


@pytest.fixture(autouse=True)
def ventanas_limpias():
    """Destruye las ventanas que dejó cada prueba: si llegan vivas al cierre de Python, Qt aborta."""
    yield
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    for w in QApplication.topLevelWidgets():
        w.close()
        w.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
