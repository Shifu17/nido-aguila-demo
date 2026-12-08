"""Esquema, migraciones y candados de la base de datos."""
import sqlite3

import pytest

from nido_aguila.datos import conexion
from nido_aguila.datos.conexion import ErrorBase, abrir, migrar, transaccion, version
from nido_aguila.datos.migraciones import MIGRACIONES

from .conftest import AHORA

ULTIMA = MIGRACIONES[-1][0]


# --- Migraciones -----------------------------------------------------------------

def test_base_nueva_queda_en_la_ultima_version(con):
    assert version(con) == ULTIMA
    tablas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"usuarios", "tutores", "jugadores", "cargos", "pagos", "aplicaciones",
            "becas", "descuentos_hermanos", "fichas_medicas"} <= tablas


def test_abrir_dos_veces_no_repite_migraciones(tmp_path):
    ruta = tmp_path / "club.db"
    abrir(ruta).close()
    con = abrir(ruta)
    assert version(con) == ULTIMA
    assert con.execute("SELECT COUNT(*) FROM categorias").fetchone()[0] == 10
    con.close()


def test_pragmas_activos(con):
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_datos_de_version_mas_nueva_no_se_abren(tmp_path):
    ruta = tmp_path / "club.db"
    abrir(ruta).close()
    raw = sqlite3.connect(ruta)
    raw.execute(f"PRAGMA user_version = {ULTIMA + 1}")
    raw.close()
    with pytest.raises(ErrorBase, match="más nueva"):
        abrir(ruta)


def test_base_de_la_demo_anterior_no_se_toca(tmp_path):
    """La demo anterior guardaba en la misma carpeta, sin versión de esquema y con dinero en REAL."""
    ruta = tmp_path / "club.db"
    raw = sqlite3.connect(ruta)
    raw.executescript("""
        CREATE TABLE ajustes (clave TEXT PRIMARY KEY, valor TEXT);
        CREATE TABLE pagos (id INTEGER PRIMARY KEY, total REAL NOT NULL);
        INSERT INTO pagos VALUES (1, 600.0);
    """)
    raw.close()
    with pytest.raises(ErrorBase, match="demo anterior") as error:
        abrir(ruta)
    assert "club.db" in str(error.value)
    raw = sqlite3.connect(ruta)
    assert raw.execute("PRAGMA user_version").fetchone()[0] == 0
    assert {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")} == {"ajustes", "pagos"}
    assert raw.execute("SELECT total FROM pagos").fetchone()[0] == 600.0
    raw.close()
    assert not (tmp_path / "respaldos").exists()


def test_migracion_con_error_no_deja_nada_a_medias(con):
    malas = list(MIGRACIONES) + [
        (ULTIMA + 1, "rota", "CREATE TABLE temporal (x INTEGER); INSERT INTO no_existe VALUES (1);"),
    ]
    with pytest.raises(ErrorBase, match="rota"):
        migrar(con, malas)
    assert version(con) == ULTIMA
    assert con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='temporal'").fetchone()[0] == 0
    assert not con.in_transaction


def test_carpeta_de_datos_respeta_nido_carpeta(monkeypatch, tmp_path):
    monkeypatch.setenv("NIDO_CARPETA", str(tmp_path))
    assert conexion.ruta_base() == tmp_path / "club.db"


def test_carpeta_de_datos_por_omision_en_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("NIDO_CARPETA", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert conexion.ruta_base() == tmp_path / "NidoAguila" / "club.db"


# --- Transacciones ---------------------------------------------------------------

def test_transaccion_deshace_todo_si_falla(con):
    with pytest.raises(RuntimeError):
        with transaccion(con):
            con.execute("UPDATE ajustes SET valor='Otro' WHERE clave='club_nombre'")
            raise RuntimeError("falla a la mitad")
    assert con.execute("SELECT valor FROM ajustes WHERE clave='club_nombre'").fetchone()[0] == "Club Nido Águila"


def test_transaccion_guarda_si_termina_bien(con):
    with transaccion(con):
        con.execute("UPDATE ajustes SET valor='15' WHERE clave='dia_vencimiento'")
    assert con.execute("SELECT valor FROM ajustes WHERE clave='dia_vencimiento'").fetchone()[0] == "15"


# --- Valores iniciales -----------------------------------------------------------

def test_valores_iniciales(con):
    cats = con.execute("SELECT nombre, anio_desde, anio_hasta, cuota FROM categorias ORDER BY orden").fetchall()
    assert [c["nombre"] for c in cats][0] == "2009-2010"
    assert cats[-1]["nombre"] == "Femenil" and cats[-1]["anio_desde"] is None
    assert all(c["cuota"] == 60000 for c in cats)
    tipos = {r[0] for r in con.execute("SELECT tipo FROM conceptos")}
    assert tipos == {"mensualidad", "inscripcion", "uniforme"}


def test_solo_un_concepto_de_mensualidad(con):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO conceptos (nombre, tipo) VALUES ('Mensualidad 2', 'mensualidad')")
    con.execute("INSERT INTO conceptos (nombre, tipo, precio) VALUES ('Torneo', 'otro', 25000)")
    con.execute("INSERT INTO conceptos (nombre, tipo, precio) VALUES ('Viaje', 'otro', 80000)")


# --- Candados del dinero ---------------------------------------------------------

def test_los_pagos_no_se_borran(con, datos):
    with pytest.raises(sqlite3.IntegrityError, match="no se borran"):
        con.execute("DELETE FROM pagos WHERE id=?", (datos["pago"],))


@pytest.mark.parametrize("campo, valor", [
    ("total", 1), ("consecutivo", 99), ("fecha", "2020-01-01"), ("metodo", "transferencia"),
])
def test_los_pagos_no_se_modifican(con, datos, campo, valor):
    with pytest.raises(sqlite3.IntegrityError, match="no se modifica"):
        con.execute(f"UPDATE pagos SET {campo}=? WHERE id=?", (valor, datos["pago"]))


def test_cancelar_pago_requiere_motivo_y_es_definitivo(con, datos):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE pagos SET cancelado=1 WHERE id=?", (datos["pago"],))
    con.execute("UPDATE pagos SET cancelado=1, motivo_cancelacion='Error de captura', fecha_cancelacion=?,"
                " cancelado_por=? WHERE id=?", (AHORA, datos["usuario"], datos["pago"]))
    with pytest.raises(sqlite3.IntegrityError, match="no se puede reactivar"):
        con.execute("UPDATE pagos SET cancelado=0 WHERE id=?", (datos["pago"],))
    with pytest.raises(sqlite3.IntegrityError, match="no se puede reactivar"):
        con.execute("UPDATE pagos SET motivo_cancelacion='otro' WHERE id=?", (datos["pago"],))


def test_folio_no_se_repite(con, datos):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO pagos (anio_folio, consecutivo, fecha, tutor_id, total, metodo, usuario_id)"
                    " VALUES (2026,1,?,?,100,'efectivo',?)", (AHORA, datos["tutor"], datos["usuario"]))


def test_aplicaciones_no_se_borran_ni_modifican(con, datos):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("DELETE FROM aplicaciones WHERE id=?", (datos["aplicacion"],))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE aplicaciones SET monto=1 WHERE id=?", (datos["aplicacion"],))


def test_cargos_no_se_borran_y_cancelar_es_definitivo(con, datos):
    with pytest.raises(sqlite3.IntegrityError, match="no se borran"):
        con.execute("DELETE FROM cargos WHERE id=?", (datos["cargo"],))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE cargos SET cancelado=1 WHERE id=?", (datos["cargo"],))  # sin motivo
    con.execute("UPDATE cargos SET cancelado=1, motivo_cancelacion='Baja' WHERE id=?", (datos["cargo"],))
    with pytest.raises(sqlite3.IntegrityError, match="no se puede reactivar"):
        con.execute("UPDATE cargos SET cancelado=0 WHERE id=?", (datos["cargo"],))


@pytest.mark.parametrize("campo, valor", [
    ("importe", 1), ("descuento", 100), ("pagado_previo", 100), ("periodo", "2027-01"), ("vence", "2027-01-10"),
    ("descripcion", "otra"), ("jugador_id", 1), ("motivo_descuento", "x"),
])
def test_cargos_no_se_modifican(con, datos, campo, valor):
    with pytest.raises(sqlite3.IntegrityError, match="no se modifica"):
        con.execute(f"UPDATE cargos SET {campo}=? WHERE id=?", (valor, datos["cargo"]))


def test_cancelacion_de_cargo_guarda_quien_y_cuando(con, datos):
    con.execute("UPDATE cargos SET cancelado=1, motivo_cancelacion='Error', fecha_cancelacion=?, cancelado_por=?"
                " WHERE id=?", (AHORA, datos["usuario"], datos["cargo"]))
    with pytest.raises(sqlite3.IntegrityError, match="no se puede reactivar"):
        con.execute("UPDATE cargos SET motivo_cancelacion='otro' WHERE id=?", (datos["cargo"],))


def test_mensualidad_del_mismo_mes_no_se_duplica(con, datos):
    sql = ("INSERT INTO cargos (jugador_id, concepto_id, periodo, descripcion, importe, creado)"
           " VALUES (?,?,'2026-12','Mensualidad Dic 2026',60000,?)")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(sql, (datos["jugador"], datos["concepto"], AHORA))
    # Si el cargo anterior se canceló, sí se puede volver a generar.
    con.execute("UPDATE cargos SET cancelado=1, motivo_cancelacion='Importe equivocado' WHERE id=?",
                (datos["cargo"],))
    con.execute(sql, (datos["jugador"], datos["concepto"], AHORA))


@pytest.mark.parametrize("importe, descuento, previo", [
    (60000, 60001, 0),       # descuento mayor que el importe
    (60000, 9000, 51001),    # pagado antes más de lo que se debe
    (-1, 0, 0),              # importe negativo
])
def test_cargos_con_montos_imposibles(con, datos, importe, descuento, previo):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO cargos (jugador_id, concepto_id, periodo, descripcion, importe, descuento,"
                    " pagado_previo, creado) VALUES (?,?,'2027-01','x',?,?,?,?)",
                    (datos["jugador"], datos["concepto"], importe, descuento, previo, AHORA))


def test_llaves_foraneas_activas(con):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO jugadores (tutor_id, numero, nombre, fecha_nac, categoria_id, fecha_alta, creado)"
                    " VALUES (999,5,'Nadie','2015-01-01',1,'2026-12-02',?)", (AHORA,))


def test_baja_requiere_motivo(con, datos):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO movimientos_jugador (jugador_id, tipo, fecha) VALUES (?,'baja','2026-12-02')",
                    (datos["jugador"],))


@pytest.mark.parametrize("pct", [0, 10001])
def test_beca_fuera_de_rango(con, datos, pct):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO becas (jugador_id, porcentaje, motivo, desde, creado) VALUES (?,?,'x','2026-01',?)",
                    (datos["jugador"], pct, AHORA))


def test_descuento_hermanos_desde_dos(con):
    con.execute("INSERT INTO descuentos_hermanos VALUES (2, 1000), (3, 1500)")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO descuentos_hermanos VALUES (1, 500)")


def test_base_de_la_version_1_se_actualiza(tmp_path):
    """Una base creada con la primera versión recibe las migraciones nuevas sin perder datos."""
    raw = sqlite3.connect(tmp_path / "club.db", isolation_level=None)
    migrar(raw, MIGRACIONES[:1])
    raw.execute("INSERT INTO tutores (nombre, telefono, creado) VALUES ('Ana', '8441234567', '2026-12-01')")
    raw.close()
    con = abrir(tmp_path / "club.db")
    assert version(con) == ULTIMA
    assert tuple(con.execute("SELECT nombre, telefono2 FROM tutores").fetchone()) == ("Ana", None)
    con.close()
