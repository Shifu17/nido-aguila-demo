"""Actualizaciones desde GitHub Releases.

Se actualiza solo, sin preguntar y sin interrumpir el trabajo: al abrir, el programa pregunta a
GitHub cuál es la última versión publicada y, si es más nueva, descarga su instalador en segundo plano.
Al cerrar el programa se respalda y se instala en silencio (sin volver a abrirlo). Si quedó un instalador
descargado sin instalar, se instala al abrir, antes del inicio de sesión, y el programa se reabre solo.
El instalador se descarga solo del repositorio del club, y se revisa su huella SHA-256 (publicada junto a
él) antes de darle su nombre: un instalador con nombre en la carpeta de descargas ya fue revisado.

Sin Qt. Las funciones de red reciben `abrir_url` para probarlas sin internet.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

from nido_aguila import __version__

REPO = "Shifu17/nido-aguila"
# Por número de repositorio: sigue funcionando aunque el repositorio cambie de nombre.
API = "https://api.github.com/repositories/1472405512/releases/latest"
DESCARGAS = f"https://github.com/{REPO}/releases/download/"
# Nombre que tuvo el repositorio (nido-aguila-demo): GitHub puede seguir dando descargas con él.
DESCARGAS_ANTES = "https://github.com/Shifu17/nido-aguila-demo/releases/download/"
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
    origenes = (DESCARGAS, DESCARGAS_ANTES)
    if not (url_exe.startswith(origenes) and url_huella.startswith(origenes)):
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


def carpeta_descargas() -> Path:
    """Donde se guardan los instaladores descargados (carpeta temporal del usuario de Windows)."""
    return Path(tempfile.gettempdir()) / "NidoAguila-actualizacion"


_INSTALADOR = re.compile(r"^NidoAguila-Setup-(\d+(?:\.\d+)*)\.exe$")


def descargar_si_hay(carpeta: Path, actual: str = __version__, abrir_url: AbrirUrl = _abrir_url) -> Path | None:
    """Si hay versión nueva, deja su instalador revisado en `carpeta` (si ya estaba, no lo baja otra vez)."""
    n = buscar(actual, abrir_url)
    if n is None:
        return None
    ya = carpeta / n.nombre_instalador
    if ya.is_file():
        return ya
    return descargar(n, carpeta, abrir_url=abrir_url)


def pendiente(carpeta: Path, actual: str = __version__) -> tuple[str, Path] | None:
    """El instalador descargado más nuevo que la versión actual (versión, ruta). Borra los que ya no sirven."""
    if not carpeta.is_dir():
        return None
    mejor: tuple[str, Path] | None = None
    for archivo in carpeta.glob("NidoAguila-Setup-*.exe"):
        m = _INSTALADOR.match(archivo.name)
        if not m:
            continue
        version = m.group(1)
        if not es_mas_nueva(version, actual):
            archivo.unlink(missing_ok=True)        # ya instalado: solo ocupa lugar
            marca_intento(archivo).unlink(missing_ok=True)
        elif mejor is None or numero(version) > numero(mejor[0]):
            mejor = (version, archivo)
    return mejor


def marca_intento(instalador: Path) -> Path:
    """Marca de que ya se intentó instalar al abrir: si falló, no se reintenta al abrir (sería un ciclo)."""
    return instalador.with_name(instalador.name + ".intento")


# El instalador que ya se abrió en esta sesión (a mano o solo): no se abre dos veces.
instalador_abierto: Path | None = None


def instalar(instalador: Path, abrir_despues: bool = True) -> None:
    """Abre el instalador sin preguntas: espera a que Nido Águila se cierre, instala y, si
    `abrir_despues`, lo vuelve a abrir (al cerrar el programa se instala sin reabrirlo)."""
    if sys.platform != "win32":
        raise ErrorActualizacion("Las actualizaciones solo se instalan en Windows.")
    banderas = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    argumentos = [str(instalador), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
    if not abrir_despues:
        argumentos.append("/ABRIR=no")             # lo lee el instalador (nido_aguila.iss, DebeAbrir)
    subprocess.Popen(argumentos, creationflags=banderas, close_fds=True)
    global instalador_abierto
    instalador_abierto = instalador


def es_programa_instalado() -> bool:
    """Solo el programa empaquetado busca actualizaciones (no al correrlo desde el código)."""
    return bool(getattr(sys, "frozen", False))
