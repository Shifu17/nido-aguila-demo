"""Registro de acciones sensibles: quién hizo qué y cuándo."""
from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from nido_aguila.servicios.tiempo import ahora

if TYPE_CHECKING:
    from nido_aguila.servicios.usuarios import Sesion


def registrar(con: sqlite3.Connection, sesion: Sesion | None, accion: str, detalle: str = "") -> None:
    con.execute("INSERT INTO bitacora (fecha, usuario_id, accion, detalle) VALUES (?,?,?,?)",
                (ahora(), sesion.id if sesion else None, accion, detalle or None))
