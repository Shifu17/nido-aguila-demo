"""Imágenes del programa (logo e íconos)."""
from pathlib import Path

CARPETA = Path(__file__).resolve().parent


def ruta(nombre: str) -> str:
    return str(CARPETA / nombre)
