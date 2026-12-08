"""Conexión a SQLite: dónde viven los datos, ajustes de la conexión y migraciones."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from nido_aguila.datos.migraciones import MIGRACIONES


class ErrorBase(Exception):
    """La base de datos no se pudo abrir o actualizar. El mensaje se muestra al usuario."""


def carpeta_datos() -> Path:
    """Carpeta de datos del club: %LOCALAPPDATA%\\NidoAguila, nunca junto al programa.

    La variable NIDO_CARPETA la cambia (pruebas y capturas no tocan los datos reales).
    """
    propia = os.environ.get("NIDO_CARPETA")
    if propia:
        return Path(propia)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "NidoAguila"


def ruta_base() -> Path:
    return carpeta_datos() / "club.db"


def carpeta_respaldos(ruta_db: Path) -> Path:
    return ruta_db.parent / "respaldos"


def nombre_respaldo(cuando: datetime, tipo: str) -> str:
    """club_2026-12-04_201530_diario.db: el orden alfabético es el orden por fecha."""
    return f"club_{cuando:%Y-%m-%d_%H%M%S}_{tipo}.db"


def copiar_base(con: sqlite3.Connection, destino: Path) -> Path:
    """Copia completa y consistente de la base abierta (API de respaldo de SQLite, sirve con WAL).

    Se escribe en un archivo temporal, se revisa con integrity_check y solo entonces toma su nombre:
    nunca queda un respaldo a medias con nombre de respaldo.
    """
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    temporal.unlink(missing_ok=True)
    copia = sqlite3.connect(temporal)
    try:
        con.backup(copia)
        copia.execute("PRAGMA journal_mode = DELETE")     # un solo archivo, sin -wal
        estado = copia.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        copia.close()
    if estado != "ok":
        temporal.unlink(missing_ok=True)
        raise ErrorBase(f"La copia de la base salió dañada ({estado}).")
    temporal.replace(destino)
    return destino


def abrir(ruta: str | Path | None = None) -> sqlite3.Connection:
    """Abre (o crea) la base y la deja en la última versión del esquema."""
    ruta = Path(ruta) if ruta else ruta_base()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: sin transacciones implícitas; se abren con transaccion().
    con = sqlite3.connect(ruta, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 5000")
    con.execute("PRAGMA journal_mode = WAL")
    try:
        actual, ultima = version(con), MIGRACIONES[-1][0]
        if 0 < actual < ultima:
            # Una versión nueva del programa va a cambiar el esquema: antes, una copia como estaba.
            copiar_base(con, carpeta_respaldos(ruta) / nombre_respaldo(datetime.now(), "antes-de-actualizar"))
        migrar(con)
    except Exception:
        con.close()
        raise
    return con


def version(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def _nombre_archivo(con: sqlite3.Connection) -> str:
    """Ruta del archivo de la base abierta (para los mensajes al usuario)."""
    return con.execute("PRAGMA database_list").fetchone()[2] or "club.db"


def migrar(con: sqlite3.Connection,
           migraciones: Sequence[tuple[int, str, str]] = MIGRACIONES) -> None:
    """Aplica en orden las migraciones pendientes, cada una en su transacción."""
    actual = version(con)
    ultima = migraciones[-1][0]
    if actual > ultima:
        raise ErrorBase(
            f"Estos datos son de una versión más nueva del programa (esquema {actual}). "
            "Instala la versión más reciente de Nido Águila.")
    if actual == 0 and con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]:
        # Sin versión pero con tablas: no la creó este programa (por ejemplo, la demo anterior,
        # que guardaba en la misma carpeta). Migrarla fallaría a medias; no se toca.
        raise ErrorBase(
            "El archivo de datos no es de este programa (puede ser de la demo anterior de Nido Águila). "
            "No se modificó. Para empezar con datos nuevos, cierra la demo y cámbiale el nombre al archivo "
            f"{_nombre_archivo(con)}, por ejemplo a club-demo-vieja.db.")
    for numero, nombre, sql in migraciones:
        if numero <= actual:
            continue
        try:
            con.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {int(numero)};\nCOMMIT;")
        except sqlite3.Error as e:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise ErrorBase(f"No se pudo actualizar la base de datos (paso {numero}, {nombre}): {e}") from e


@contextmanager
def transaccion(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Bloque que se guarda completo o no se guarda nada.

    BEGIN IMMEDIATE toma el candado de escritura desde el inicio, así dos cobros
    al mismo tiempo nunca obtienen el mismo folio.
    """
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")
