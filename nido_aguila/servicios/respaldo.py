"""Respaldos: copia diaria automática en la carpeta de datos, copia a la USB del club y restauración.

- Automático: al abrir el programa (si no hay respaldo de hoy) y al cerrarlo. Se guarda uno por día
  (el del cierre reemplaza al de la mañana) y se conservan los últimos 30 días.
- Otros (manual, antes de restaurar, antes de actualizar): se conservan los últimos 10 de cada tipo.
- USB: solo la que un administrador marcó como «USB de respaldos» (lleva un archivo con el
  identificador del club), para no dejar datos del club en una USB cualquiera. Cada vez que hay un
  respaldo nuevo y la USB está conectada, se copia; si pasan varios días sin copiar, el inicio avisa.
- Restaurar: primero se respalda lo actual; luego la base abierta se reemplaza con el respaldo.

Sin Qt.
"""
from __future__ import annotations

import re
import secrets
import shutil
import sqlite3
import string
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from nido_aguila.datos.conexion import (ErrorBase, carpeta_respaldos, copiar_base, migrar, nombre_respaldo,
                                        transaccion, version)
from nido_aguila.datos.migraciones import MIGRACIONES
from nido_aguila.servicios.ajustes import carpeta_de
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.usuarios import Sesion, hay_usuarios, requiere_admin

TIPOS = {
    "diario": "Automático",
    "manual": "Manual",
    "antes-de-restaurar": "Antes de restaurar",
    "antes-de-actualizar": "Antes de actualizar",
}
CONSERVAR_DIARIOS = 30
CONSERVAR_OTROS = 10
DIAS_SIN_USB = 7
CARPETA_USB = "NidoAguila respaldos"
MARCA_USB = "nido_aguila_respaldos.txt"
_PATRON = re.compile(r"^club_(\d{4}-\d{2}-\d{2})_(\d{6})_([a-z-]+)\.db$")


@dataclass(frozen=True)
class Respaldo:
    ruta: Path
    fecha: datetime
    tipo: str
    tamano: int

    @property
    def tipo_texto(self) -> str:
        return TIPOS.get(self.tipo, self.tipo)


def _leer(ruta: Path) -> Respaldo | None:
    m = _PATRON.match(ruta.name)
    if not m or not ruta.is_file():
        return None
    try:
        fecha = datetime.strptime(m.group(1) + m.group(2), "%Y-%m-%d%H%M%S")
    except ValueError:
        return None
    return Respaldo(ruta, fecha, m.group(3), ruta.stat().st_size)


def _en(carpeta: Path) -> list[Respaldo]:
    """Respaldos de una carpeta, del más nuevo al más viejo."""
    if not carpeta.is_dir():
        return []
    encontrados = (_leer(r) for r in carpeta.glob("club_*.db"))
    return sorted((r for r in encontrados if r), key=lambda r: r.fecha, reverse=True)


def carpeta(con: sqlite3.Connection) -> Path:
    return carpeta_respaldos(carpeta_de(con) / "club.db")


def listar(con: sqlite3.Connection) -> list[Respaldo]:
    return _en(carpeta(con))


def _depurar(lugar: Path) -> None:
    """Deja un respaldo automático por día (el más nuevo), los últimos 30 días, y 10 de cada otro tipo."""
    vistos_dias: set[date] = set()
    cuenta: dict[str, int] = {}
    for r in _en(lugar):
        if r.tipo == "diario":
            dia = r.fecha.date()
            quitar = dia in vistos_dias or len(vistos_dias) >= CONSERVAR_DIARIOS
            vistos_dias.add(dia)
        else:
            cuenta[r.tipo] = cuenta.get(r.tipo, 0) + 1
            quitar = cuenta[r.tipo] > CONSERVAR_OTROS
        if quitar:
            r.ruta.unlink(missing_ok=True)


def _ahora() -> datetime:
    return datetime.now().replace(microsecond=0)


def crear(con: sqlite3.Connection, tipo: str = "manual") -> Respaldo:
    """Hace un respaldo ahora, lo copia a la USB si está conectada y borra los que sobran."""
    if tipo not in TIPOS:
        raise ValueError(tipo)
    lugar = carpeta(con)
    cuando = _ahora()
    destino = lugar / nombre_respaldo(cuando, tipo)
    while destino.exists():                     # dos en el mismo segundo
        cuando = cuando.replace(second=(cuando.second + 1) % 60)
        destino = lugar / nombre_respaldo(cuando, tipo)
    try:
        copiar_base(con, destino)
    except (OSError, sqlite3.Error) as e:
        raise ErrorUsuario(f"No se pudo hacer el respaldo: {e}") from e
    _depurar(lugar)
    nuevo = _leer(destino)
    assert nuevo is not None
    copiar_a_usb(con)
    return nuevo


def automatico(con: sqlite3.Connection, al_cerrar: bool = False) -> Respaldo | None:
    """Al abrir: solo si todavía no hay respaldo de hoy. Al cerrar: siempre (queda el último del día)."""
    hoy = _ahora().date()
    if not al_cerrar and any(r.tipo == "diario" and r.fecha.date() == hoy for r in listar(con)):
        copiar_a_usb(con)
        return None
    return crear(con, "diario")


def respaldar_manual(con: sqlite3.Connection, por: Sesion | None) -> Respaldo:
    sesion = requiere_admin(por)
    r = crear(con, "manual")
    with transaccion(con):
        registrar(con, sesion, "respaldo manual", r.ruta.name)
    return r


# --- USB -------------------------------------------------------------------------------------------

def unidades_extraibles() -> list[Path]:
    """Raíces de las unidades extraíbles conectadas (E:\\, F:\\…). Fuera de Windows, ninguna."""
    if sys.platform != "win32":
        return []
    import ctypes
    kernel = ctypes.windll.kernel32
    mascara = kernel.GetLogicalDrives()
    unidades = []
    for i, letra in enumerate(string.ascii_uppercase):
        if mascara & (1 << i):
            raiz = f"{letra}:\\"
            if kernel.GetDriveTypeW(ctypes.c_wchar_p(raiz)) == 2:      # DRIVE_REMOVABLE
                unidades.append(Path(raiz))
    return unidades


def _valor(con: sqlite3.Connection, clave: str) -> str | None:
    f = con.execute("SELECT valor FROM ajustes WHERE clave=?", (clave,)).fetchone()
    return f["valor"] if f else None


def _poner(con: sqlite3.Connection, clave: str, valor: str) -> None:
    con.execute("INSERT INTO ajustes (clave, valor) VALUES (?,?) "
                "ON CONFLICT (clave) DO UPDATE SET valor=excluded.valor", (clave, valor))


def _es_del_club(raiz: Path, identificador: str) -> bool:
    try:
        texto = (raiz / CARPETA_USB / MARCA_USB).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return (texto.splitlines() or [""])[0].strip() == identificador


def usb_conectada(con: sqlite3.Connection) -> Path | None:
    """Carpeta de respaldos de la USB del club, si está conectada."""
    identificador = _valor(con, "respaldo_usb_id")
    if not identificador:
        return None
    for raiz in unidades_extraibles():
        if _es_del_club(raiz, identificador):
            return raiz / CARPETA_USB
    return None


def usb_configurada(con: sqlite3.Connection) -> bool:
    return _valor(con, "respaldo_usb_id") is not None


def ultima_copia_usb(con: sqlite3.Connection) -> datetime | None:
    v = _valor(con, "respaldo_usb_ultima")
    return datetime.fromisoformat(v) if v else None


def marcar_usb(con: sqlite3.Connection, por: Sesion | None, raiz: Path) -> Path:
    """Esta USB pasa a ser la de respaldos del club (la anterior deja de usarse) y recibe una copia."""
    sesion = requiere_admin(por)
    if raiz not in unidades_extraibles():
        raise ErrorUsuario("Esa unidad ya no está conectada. Vuelve a conectarla e inténtalo de nuevo.")
    identificador = _valor(con, "respaldo_usb_id") or secrets.token_hex(16)
    destino = raiz / CARPETA_USB
    try:
        destino.mkdir(exist_ok=True)
        (destino / MARCA_USB).write_text(
            identificador + "\n\nCarpeta de respaldos del programa Nido Águila. Contiene datos personales "
            "de jugadores y tutores: guarda esta USB en un lugar seguro.\n", encoding="utf-8")
    except OSError as e:
        raise ErrorUsuario(f"No se pudo escribir en la USB: {e}") from e
    with transaccion(con):
        _poner(con, "respaldo_usb_id", identificador)
        registrar(con, sesion, "USB de respaldos", str(raiz))
    if not listar(con):
        crear(con, "manual")
    else:
        copiar_a_usb(con)
    return destino


def copiar_a_usb(con: sqlite3.Connection) -> Path | None:
    """Copia a la USB del club los respaldos que le falten (si está conectada). Nunca falla: si no se
    puede, el aviso de «días sin copiar» lo hará notar."""
    destino = usb_conectada(con)
    if destino is None:
        return None
    try:
        en_usb = {r.ruta.name for r in _en(destino)}
        for r in reversed(listar(con)):
            if r.ruta.name not in en_usb:
                temporal = destino / (r.ruta.name + ".tmp")
                shutil.copyfile(r.ruta, temporal)
                temporal.replace(destino / r.ruta.name)
        _depurar(destino)
    except OSError:
        return None
    with transaccion(con):
        _poner(con, "respaldo_usb_ultima", _ahora().isoformat())
    return destino


def aviso_usb(con: sqlite3.Connection, hoy: date | None = None) -> str:
    """Texto para el inicio si hace falta copiar a la USB; vacío si todo está bien."""
    hoy = hoy or _ahora().date()
    if not usb_configurada(con):
        return ("Todavía no hay USB de respaldos. Conecta una USB y márcala en Ajustes → Respaldos: así una copia "
                "de los datos queda fuera de esta computadora.")
    ultima = ultima_copia_usb(con)
    if ultima is None:
        return "El respaldo todavía no se ha copiado a la USB del club. Conéctala para copiarlo."
    dias = (hoy - ultima.date()).days
    if dias >= DIAS_SIN_USB:
        return f"Hace {dias} días que no se copia el respaldo a la USB del club. Conéctala para copiarlo."
    return ""


# --- Restaurar -------------------------------------------------------------------------------------

def revisar(ruta: Path) -> int:
    """Revisa que el archivo sea un respaldo sano de Nido Águila; regresa su versión de esquema."""
    try:
        fuente = sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as e:
        raise ErrorUsuario(f"No se pudo abrir el archivo: {e}") from e
    try:
        estado = fuente.execute("PRAGMA integrity_check").fetchone()[0]
        esquema = fuente.execute("PRAGMA user_version").fetchone()[0]
        tablas = {f[0] for f in fuente.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        raise ErrorUsuario("Ese archivo no es un respaldo de Nido Águila.") from None
    finally:
        fuente.close()
    if estado != "ok":
        raise ErrorUsuario("El respaldo está dañado; elige otro.")
    if esquema < 1 or not {"usuarios", "pagos", "cargos", "jugadores"} <= tablas:
        raise ErrorUsuario("Ese archivo no es un respaldo de Nido Águila.")
    if esquema > MIGRACIONES[-1][0]:
        raise ErrorUsuario("Ese respaldo es de una versión más nueva del programa. Actualiza Nido Águila primero.")
    return esquema


def restaurar(con: sqlite3.Connection, por: Sesion | None, ruta: Path) -> Respaldo | None:
    """Reemplaza los datos actuales con los del respaldo. Lo actual queda en un respaldo «antes de
    restaurar» (que se regresa). Sin usuarios todavía (programa recién instalado) no pide sesión.
    Después hay que volver a iniciar sesión."""
    if hay_usuarios(con):
        requiere_admin(por)
    ruta = Path(ruta)
    revisar(ruta)
    previo = crear(con, "antes-de-restaurar") if hay_usuarios(con) else None
    fuente = sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro", uri=True)
    try:
        fuente.backup(con)
    except sqlite3.Error as e:
        raise ErrorUsuario(f"No se pudo restaurar: {e}") from e
    finally:
        fuente.close()
    try:
        con.execute("PRAGMA journal_mode = WAL")
        migrar(con)
    except ErrorBase as e:
        raise ErrorUsuario(str(e)) from e
    with transaccion(con):
        registrar(con, None, "respaldo restaurado",
                  f"{ruta.name} (por {por.usuario if por else 'instalación nueva'}, esquema {version(con)})")
    return previo
