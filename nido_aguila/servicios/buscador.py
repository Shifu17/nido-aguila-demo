"""Buscador general: jugadores, tutores y recibos desde una sola caja de texto.

Encuentra por nombre (sin importar acentos), número de jugador, teléfono o folio (`12`, `0012` o `12/26`).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from nido_aguila.servicios.cobros import buscar_recibos
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.jugadores import buscar_jugadores, listar_tutores, telefono_texto
from nido_aguila.servicios.tiempo import fecha_corta

TIPOS = {"jugador": "Jugador", "tutor": "Tutor", "recibo": "Recibo"}
LIMITE = 60


@dataclass(frozen=True)
class Resultado:
    tipo: str          # 'jugador', 'tutor' o 'recibo'
    id: int
    titulo: str
    detalle: str
    tutor_id: int
    tutor: str
    telefono: str


def _parece_folio(texto: str) -> bool:
    return re.fullmatch(r"\d{1,5}(\s*/\s*(\d{2}|\d{4}))?", texto) is not None


def buscar(con: sqlite3.Connection, texto: str) -> list[Resultado]:
    texto = texto.strip()
    if not texto or (len(texto) < 2 and not texto.isdigit()):
        return []
    jugadores = [
        Resultado("jugador", f.jugador.id, f.jugador.nombre,
                  f"#{f.jugador.numero} · {f.categoria}" + (" · baja" if f.jugador.estatus == "baja" else ""),
                  f.jugador.tutor_id, f.tutor, telefono_texto(f.telefono))
        for f in buscar_jugadores(con, texto, estatus=None)]
    tutores = [
        Resultado("tutor", r.tutor.id or 0, r.tutor.nombre,
                  ("Hijos: " + ", ".join(r.hijos)) if r.hijos else "Sin hijos registrados",
                  r.tutor.id or 0, r.tutor.nombre, telefono_texto(r.tutor.telefono))
        for r in listar_tutores(con, texto)]
    recibos = []
    if _parece_folio(texto):
        recibos = [
            Resultado("recibo", r.id, f"Folio {r.folio}",
                      f"{fecha_corta(r.fecha)} · {formato(r.total)} · {r.metodo_texto}"
                      + (" · CANCELADO" if r.cancelado else ""),
                      r.tutor_id, r.tutor, telefono_texto(r.telefono))
            for r in buscar_recibos(con, texto)]
    # Con «/» se busca un folio: los recibos van primero.
    grupos = [recibos, jugadores, tutores] if "/" in texto else [jugadores, tutores, recibos]
    return [r for grupo in grupos for r in grupo][:LIMITE]
