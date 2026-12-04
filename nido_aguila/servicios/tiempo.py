"""Fechas: lo que guarda la base ('AAAA-MM-DD') y lo que ve el club ('dd/mm/aaaa')."""
from __future__ import annotations

import re
from datetime import date, datetime

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]


def ahora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hoy() -> date:
    return date.today()


def iso(d: date) -> str:
    return d.isoformat()


def de_iso(texto: str) -> date:
    return date.fromisoformat(texto[:10])


def fecha_corta(valor: str | date | None) -> str:
    """'2015-03-04' → '04/03/2015'. Vacío si no hay fecha."""
    if not valor:
        return ""
    d = de_iso(valor) if isinstance(valor, str) else valor
    return d.strftime("%d/%m/%Y")


def fecha_larga(d: date) -> str:
    """4 de marzo de 2015."""
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def leer_fecha(texto: str, que: str = "la fecha") -> date:
    """Lee 'dd/mm/aaaa' (también con guiones o puntos). ValueError con mensaje para el usuario."""
    m = re.fullmatch(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\s*", texto)
    if not m:
        raise ValueError(f"Escribe {que} como día/mes/año, por ejemplo 04/03/2015.")
    dia, mes, anio = (int(x) for x in m.groups())
    try:
        return date(anio, mes, dia)
    except ValueError:
        raise ValueError(f"{que[0].upper()}{que[1:]} {texto.strip()} no existe en el calendario.") from None


def edad(nacimiento: date, al: date | None = None) -> int:
    al = al or hoy()
    return al.year - nacimiento.year - ((al.month, al.day) < (nacimiento.month, nacimiento.day))


def sumar_anios(d: date, anios: int) -> date:
    try:
        return d.replace(year=d.year + anios)
    except ValueError:  # 29 de febrero
        return d.replace(year=d.year + anios, day=28)
