"""Actualizaciones desde GitHub Releases.

Al abrir, el programa pregunta a GitHub cuál es la última versión publicada. Si es más nueva, la
pantalla pregunta si se instala; antes de instalar se hace un respaldo. El instalador se descarga solo
del repositorio del club, y se revisa su huella SHA-256 (publicada junto a él) antes de abrirlo.

Sin Qt. Las funciones de red reciben `abrir_url` para probarlas sin internet.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

from nido_aguila import __version__

REPO = "Shifu17/nido-aguila-demo"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
DESCARGAS = f"https://github.com/{REPO}/releases/download/"
PAGINA = f"https://github.com/{REPO}/releases/latest"
TIEMPO = 8                       # segundos de espera por respuesta
MAX_INSTALADOR = 300 * 1024 * 1024


class ErrorActualizacion(Exception):
    """Algo salió mal al buscar o descargar. El mensaje se muestra al usuario."""


class _Respuesta(Protocol):
    def read(self, n: int = -1, /) -> bytes: ...
    def __enter__(self) -> _Respuesta: ...
    def __exit__(self, *args: object) -> None: ...


AbrirUrl = Callable[[urllib.request.Request], "_Respuesta | IO[bytes]"]


def _abrir_url(pedido: urllib.request.Request) -> _Respuesta:
    return urllib.request.urlopen(pedido, timeout=TIEMPO)  # noqa: S310 (solo https, ver abajo)


@dataclass(frozen=True)
class Novedad:
    version: str
    notas: str
    url_instalador: str
    url_huella: str
    tamano: int

    @property
    def nombre_instalador(self) -> str:
        return self.url_instalador.rsplit("/", 1)[-1]


def numero(texto: str) -> tuple[int, ...]:
    """'v1.2.0' → (1, 2, 0). Lo que no es versión vale (0,)."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", texto.strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else (0,)


def es_mas_nueva(publicada: str, actual: str = __version__) -> bool:
    a, b = numero(publicada), numero(actual)
    largo = max(len(a), len(b))
    return a + (0,) * (largo - len(a)) > b + (0,) * (largo - len(b))


def nombre_instalador(version: str) -> str:
    return f"NidoAguila-Setup-{version}.exe"


def _pedido(url: str, tipo: str = "application/octet-stream") -> urllib.request.Request:
    if not url.startswith("https://"):
        raise ErrorActualizacion("Dirección de descarga no válida.")
    return urllib.request.Request(url, headers={"Accept": tipo, "User-Agent": f"NidoAguila/{__version__}"})


def buscar(actual: str = __version__, abrir_url: AbrirUrl = _abrir_url) -> Novedad | None:
    """La versión publicada más nueva que la actual, o None si ya está al día."""
    try:
        with abrir_url(_pedido(API, "application/vnd.github+json")) as r:
            datos = json.loads(r.read(2 * 1024 * 1024))
    except (OSError, ValueError) as e:
        raise ErrorActualizacion("No se pudo consultar si hay actualizaciones (¿hay internet?).") from e
    if not isinstance(datos, dict):
        raise ErrorActualizacion("GitHub respondió algo inesperado.")
    etiqueta = str(datos.get("tag_name", ""))
    version = etiqueta.lstrip("v")
    if datos.get("draft") or datos.get("prerelease") or not es_mas_nueva(version, actual):
        return None
    archivos = {str(a.get("name")): a for a in datos.get("assets", []) if isinstance(a, dict)}
    exe, huella = archivos.get(nombre_instalador(version)), archivos.get(nombre_instalador(version) + ".sha256")
    if exe is None or huella is None:
        return None                          # publicada sin instalador: todavía no se ofrece
    url_exe, url_huella = str(exe.get("browser_download_url", "")), str(huella.get("browser_download_url", ""))
    if not (url_exe.startswith(DESCARGAS) and url_huella.startswith(DESCARGAS)):
        raise ErrorActualizacion("La descarga no viene del repositorio del club.")
    return Novedad(version, str(datos.get("body") or ""), url_exe, url_huella, int(exe.get("size") or 0))


def descargar(n: Novedad, carpeta: Path, avance: Callable[[int, int], None] | None = None,
              abrir_url: AbrirUrl = _abrir_url) -> Path:
    """Descarga el instalador y revisa su SHA-256. Si no coincide, lo borra y avisa."""
    try:
        with abrir_url(_pedido(n.url_huella)) as r:
            texto = r.read(4096).decode("ascii", "replace")
    except OSError as e:
        raise ErrorActualizacion("No se pudo descargar la actualización (¿hay internet?).") from e
    m = re.search(r"\b[0-9a-fA-F]{64}\b", texto)
    if not m:
        raise ErrorActualizacion("La huella del instalador no es válida.")
    esperada = m.group(0).lower()
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / n.nombre_instalador
    parcial = destino.with_name(destino.name + ".part")
    h, llevamos = hashlib.sha256(), 0
    try:
        with abrir_url(_pedido(n.url_instalador)) as r, open(parcial, "wb") as f:
            while bloque := r.read(256 * 1024):
                llevamos += len(bloque)
                if llevamos > MAX_INSTALADOR:
                    raise ErrorActualizacion("La descarga es demasiado grande.")
                h.update(bloque)
                f.write(bloque)
                if avance:
                    avance(llevamos, n.tamano)
    except OSError as e:
        parcial.unlink(missing_ok=True)
        raise ErrorActualizacion("Se cortó la descarga. Inténtalo de nuevo.") from e
    except ErrorActualizacion:
        parcial.unlink(missing_ok=True)
        raise
    if h.hexdigest() != esperada:
        parcial.unlink(missing_ok=True)
        raise ErrorActualizacion("El instalador descargado no coincide con el publicado; no se instaló nada.")
    parcial.replace(destino)
    return destino


def instalar(instalador: Path) -> None:
    """Abre el instalador sin preguntas: cierra Nido Águila, instala y lo vuelve a abrir."""
    if sys.platform != "win32":
        raise ErrorActualizacion("Las actualizaciones solo se instalan en Windows.")
    banderas = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(instalador), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                     creationflags=banderas, close_fds=True)


def es_programa_instalado() -> bool:
    """Solo el programa empaquetado busca actualizaciones (no al correrlo desde el código)."""
    return bool(getattr(sys, "frozen", False))
