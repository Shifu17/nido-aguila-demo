"""Fecha y hora en el formato que guarda la base ('AAAA-MM-DD HH:MM:SS')."""
from datetime import date, datetime


def ahora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hoy() -> date:
    return date.today()
