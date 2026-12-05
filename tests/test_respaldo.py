"""Respaldos: automático, depuración, USB del club, avisos y restauración."""
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from nido_aguila.datos import conexion
from nido_aguila.datos.conexion import abrir, version
from nido_aguila.datos.migraciones import MIGRACIONES
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios import respaldo as r
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario


@pytest.fixture
def reloj(monkeypatch):
    """Hora controlada: reloj['t'] avanza a mano."""
    estado = {"t": datetime(2026, 12, 4, 9, 0, 0)}
    monkeypatch.setattr(r, "_ahora", lambda: estado["t"])
    return estado


@pytest.fixture
def usb(tmp_path, monkeypatch):
    """Una «unidad extraíble» falsa (carpeta) que se conecta y desconecta."""
    raiz = tmp_path / "USB"
    raiz.mkdir()
    conectadas = [raiz]
    monkeypatch.setattr(r, "unidades_extraibles", lambda: list(conectadas))
    return conectadas


def nombres(lista) -> list[str]:
    return [x.ruta.name for x in lista]


def test_crear_respaldo_es_una_copia_sana(con, admin, reloj):
    j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    nuevo = r.crear(con, "manual")
    assert nuevo.ruta.name == "club_2026-12-04_090000_manual.db" and nuevo.tipo_texto == "Manual"
    copia = sqlite3.connect(nuevo.ruta)
    assert copia.execute("SELECT nombre FROM tutores").fetchone()[0] == "Ana López"
    assert copia.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    copia.close()
    assert not list(nuevo.ruta.parent.glob("*.tmp"))
    assert r.crear(con, "manual").ruta.name == "club_2026-12-04_090001_manual.db"   # mismo segundo


def test_automatico_uno_por_dia_y_30_dias(con, reloj):
    assert r.automatico(con) is not None
    reloj["t"] += timedelta(hours=2)
    assert r.automatico(con) is None                       # al abrir: ya hay de hoy
    reloj["t"] += timedelta(hours=8)
    r.automatico(con, al_cerrar=True)                      # al cerrar: reemplaza el de la mañana
    assert nombres(r.listar(con)) == ["club_2026-12-04_190000_diario.db"]
    for _ in range(35):
        reloj["t"] += timedelta(days=1)
        r.automatico(con)
    diarios = r.listar(con)
    assert len(diarios) == r.CONSERVAR_DIARIOS and diarios[0].fecha.date() == date(2027, 1, 8)


def test_otros_tipos_guardan_10(con, reloj):
    for _ in range(12):
        reloj["t"] += timedelta(minutes=1)
        r.crear(con, "manual")
    r.automatico(con)
    assert [x.tipo for x in r.listar(con)].count("manual") == r.CONSERVAR_OTROS
    assert [x.tipo for x in r.listar(con)].count("diario") == 1


def test_respaldo_manual_solo_admin(con, admin, cajero, reloj):
    with pytest.raises(ErrorPermiso):
        r.respaldar_manual(con, cajero)
    r.respaldar_manual(con, admin)
    assert con.execute("SELECT accion FROM bitacora ORDER BY id DESC").fetchone()[0] == "respaldo manual"


def test_usb_del_club(con, admin, usb, reloj, tmp_path):
    assert "Todavía no hay USB" in r.aviso_usb(con, date(2026, 12, 4))
    r.automatico(con)                                      # sin USB marcada: no copia
    assert not (usb[0] / r.CARPETA_USB).exists()
    with pytest.raises(ErrorUsuario, match="ya no está conectada"):
        r.marcar_usb(con, admin, tmp_path / "otra")
    destino = r.marcar_usb(con, admin, usb[0])
    assert nombres(r._en(destino)) == ["club_2026-12-04_090000_diario.db"]
    assert "datos personales" in (destino / r.MARCA_USB).read_text(encoding="utf-8")
    assert r.aviso_usb(con, date(2026, 12, 4)) == ""
    # Desconectada varios días: los respaldos siguen localmente y el inicio avisa
    usb.clear()
    for _ in range(7):
        reloj["t"] += timedelta(days=1)
        r.automatico(con)
    assert "Hace 7 días" in r.aviso_usb(con, date(2026, 12, 11))
    # Al conectarla se copian los que faltan
    usb.append(tmp_path / "USB")
    assert r.copiar_a_usb(con) == destino
    assert len(r._en(destino)) == 8 and r.aviso_usb(con, date(2026, 12, 11)) == ""


def test_usb_cualquiera_no_recibe_datos(con, admin, usb, reloj, tmp_path):
    r.marcar_usb(con, admin, usb[0])
    ajena = tmp_path / "AJENA"
    (ajena / r.CARPETA_USB).mkdir(parents=True)
    (ajena / r.CARPETA_USB / r.MARCA_USB).write_text("otro-club", encoding="utf-8")
    usb[:] = [ajena]
    reloj["t"] += timedelta(days=1)
    r.automatico(con)
    assert r._en(ajena / r.CARPETA_USB) == [] and r.usb_conectada(con) is None


def test_marcar_usb_solo_admin(con, cajero, usb):
    with pytest.raises(ErrorPermiso):
        r.marcar_usb(con, cajero, usb[0])


def test_restaurar(con, admin, cajero, reloj):
    j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    copia = r.crear(con, "manual")
    j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    with pytest.raises(ErrorPermiso):
        r.restaurar(con, cajero, copia.ruta)
    reloj["t"] += timedelta(minutes=5)
    previo = r.restaurar(con, admin, copia.ruta)
    assert [f[0] for f in con.execute("SELECT nombre FROM tutores")] == ["Ana López"]
    assert previo is not None and previo.tipo == "antes-de-restaurar"
    assert sqlite3.connect(previo.ruta).execute("SELECT COUNT(*) FROM tutores").fetchone()[0] == 2
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert con.execute("SELECT accion FROM bitacora ORDER BY id DESC").fetchone()[0] == "respaldo restaurado"


def test_restaurar_en_programa_recien_instalado(tmp_path, admin, con, reloj):
    """Sin usuarios (PC nueva) se puede restaurar sin sesión."""
    copia = r.crear(con, "manual")
    nueva = abrir(tmp_path / "nueva" / "club.db")
    try:
        assert r.restaurar(nueva, None, copia.ruta) is None
        assert nueva.execute("SELECT usuario FROM usuarios").fetchone()[0] == "oscar"
    finally:
        nueva.close()


def test_restaurar_respaldo_viejo_lo_actualiza(tmp_path, con, admin):
    vieja = tmp_path / "vieja.db"
    c = sqlite3.connect(vieja, isolation_level=None)
    conexion.migrar(c, MIGRACIONES[:3])
    c.execute("INSERT INTO usuarios (usuario, nombre, rol, clave_hash, creado) VALUES ('ana','Ana','admin','x','2026')")
    c.close()
    r.restaurar(con, admin, vieja)
    assert version(con) == MIGRACIONES[-1][0]


@pytest.mark.parametrize("contenido, mensaje", [(b"no soy una base", "no es un respaldo"),
                                                 (None, "no es un respaldo")])
def test_restaurar_rechaza_archivos_malos(con, admin, tmp_path, contenido, mensaje):
    ruta = tmp_path / "malo.db"
    if contenido is None:
        sqlite3.connect(ruta).execute("CREATE TABLE cosa (x)").connection.close()
    else:
        ruta.write_bytes(contenido * 100)
    with pytest.raises(ErrorUsuario, match=mensaje):
        r.restaurar(con, admin, ruta)
    assert con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1      # nada cambió


def test_restaurar_rechaza_version_mas_nueva(con, admin, tmp_path, reloj):
    copia = r.crear(con, "manual")
    c = sqlite3.connect(copia.ruta)
    c.execute("PRAGMA user_version = 999")
    c.close()
    with pytest.raises(ErrorUsuario, match="más nueva"):
        r.restaurar(con, admin, copia.ruta)


def test_respaldo_antes_de_actualizar_el_esquema(tmp_path):
    ruta = tmp_path / "club.db"
    c = sqlite3.connect(ruta, isolation_level=None)
    conexion.migrar(c, MIGRACIONES[:4])
    c.close()
    nueva = abrir(ruta)
    nueva.close()
    respaldos = list((tmp_path / "respaldos").glob("club_*_antes-de-actualizar.db"))
    assert len(respaldos) == 1
    assert sqlite3.connect(respaldos[0]).execute("PRAGMA user_version").fetchone()[0] == 4
    abrir(ruta).close()                                   # ya al día: no hace otro
    assert len(list((tmp_path / "respaldos").glob("*.db"))) == 1
