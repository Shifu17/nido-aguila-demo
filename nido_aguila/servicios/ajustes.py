"""Ajustes del club: datos generales, logos, categorías, descuento por hermanos y conceptos.

Todo lo que cambia se hace solo con sesión de administrador y queda en la bitácora.
"""
from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

from nido_aguila.datos.conexion import transaccion
from nido_aguila.recursos import CARPETA as RECURSOS
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.dinero import formato, porcentaje_texto
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import hoy
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

EXTENSIONES_LOGO = {".png", ".jpg", ".jpeg"}
MAX_LOGO_BYTES = 5 * 1024 * 1024
# Dos logos: el del club y el del club hermano. Clave en `ajustes` → imagen de fábrica (en recursos) y nombre.
LOGOS = {"logo": ("escudo.png", "logo del club"), "logo2": ("nazario.png", "logo del club hermano")}
TIPOS_CONCEPTO = {"mensualidad": "Mensualidad", "inscripcion": "Inscripción",
                  "uniforme": "Uniforme", "otro": "Otro"}


def carpeta_de(con: sqlite3.Connection) -> Path:
    """Carpeta donde vive el archivo de la base abierta (ahí se guarda el logo)."""
    for fila in con.execute("PRAGMA database_list"):
        if fila["name"] == "main" and fila["file"]:
            return Path(fila["file"]).parent
    raise ErrorUsuario("La base de datos no está guardada en un archivo.")


# --- Datos generales -----------------------------------------------------------------

@dataclass(frozen=True)
class General:
    club_nombre: str
    dia_vencimiento: int
    dias_aviso: int
    logo: str | None  # nombre del archivo dentro de la carpeta de datos (None: el de fábrica)
    domicilio: str = ""   # aparece en el aviso de privacidad y en los recibos
    telefono: str = ""
    logo2: str | None = None  # el del club hermano


def _valores(con: sqlite3.Connection) -> dict[str, str]:
    return {f["clave"]: f["valor"] for f in con.execute("SELECT clave, valor FROM ajustes")}


def leer_general(con: sqlite3.Connection) -> General:
    v = _valores(con)
    return General(v.get("club_nombre", "Club"), int(v.get("dia_vencimiento", "10")),
                   int(v.get("dias_aviso", "3")), v.get("logo"), v.get("club_domicilio", ""),
                   v.get("club_telefono", ""), v.get("logo2"))


def _poner(con: sqlite3.Connection, clave: str, valor: str) -> None:
    con.execute("INSERT INTO ajustes (clave, valor) VALUES (?,?) "
                "ON CONFLICT (clave) DO UPDATE SET valor=excluded.valor", (clave, valor))


def guardar_general(con: sqlite3.Connection, por: Sesion, club_nombre: str,
                    dia_vencimiento: int, dias_aviso: int,
                    domicilio: str | None = None, telefono: str | None = None) -> None:
    """Domicilio y teléfono en None conservan lo que ya estaba guardado."""
    requiere_admin(por)
    club_nombre = " ".join(club_nombre.split())
    if not club_nombre:
        raise ErrorUsuario("Escribe el nombre del club.")
    if not 1 <= dia_vencimiento <= 28:
        raise ErrorUsuario("El día de vencimiento debe ser del 1 al 28 (así existe en todos los meses).")
    if not 0 <= dias_aviso <= 15:
        raise ErrorUsuario("Los días de aviso deben ser de 0 a 15.")
    with transaccion(con):
        antes = leer_general(con)
        domicilio = antes.domicilio if domicilio is None else " ".join(domicilio.split())
        telefono = antes.telefono if telefono is None else " ".join(telefono.split())
        _poner(con, "club_nombre", club_nombre)
        _poner(con, "dia_vencimiento", str(dia_vencimiento))
        _poner(con, "dias_aviso", str(dias_aviso))
        _poner(con, "club_domicilio", domicilio)
        _poner(con, "club_telefono", telefono)
        cambios = [f"{n}: {a} → {d}" for n, a, d in (
            ("nombre", antes.club_nombre, club_nombre),
            ("vencimiento", antes.dia_vencimiento, dia_vencimiento),
            ("aviso", antes.dias_aviso, dias_aviso),
            ("domicilio", antes.domicilio, domicilio),
            ("teléfono", antes.telefono, telefono)) if a != d]
        if cambios:
            registrar(con, por, "ajustes generales", "; ".join(cambios))


def _clave_logo(segundo: bool) -> str:
    return "logo2" if segundo else "logo"


def ruta_logo(con: sqlite3.Connection, segundo: bool = False) -> Path | None:
    """El logo que subió el club (None si no ha subido uno o si ya no está el archivo)."""
    nombre = _valores(con).get(_clave_logo(segundo))
    if not nombre:
        return None
    ruta = carpeta_de(con) / nombre
    return ruta if ruta.is_file() else None


def logo_de_fabrica(segundo: bool = False) -> Path:
    return RECURSOS / LOGOS[_clave_logo(segundo)][0]


def logo(con: sqlite3.Connection, segundo: bool = False) -> Path:
    """El logo que se muestra: el que subió el club o, si no hay, el que trae el programa."""
    return ruta_logo(con, segundo) or logo_de_fabrica(segundo)


def logos(con: sqlite3.Connection) -> list[Path]:
    """Los dos logos en orden (club y club hermano), para recibos, reportes y pantallas."""
    return [logo(con), logo(con, segundo=True)]


def guardar_logo(con: sqlite3.Connection, por: Sesion, origen: str | Path, segundo: bool = False) -> Path:
    """Copia la imagen elegida a la carpeta de datos (así no depende de dónde estaba)."""
    requiere_admin(por)
    origen = Path(origen)
    extension = origen.suffix.lower()
    if extension not in EXTENSIONES_LOGO:
        raise ErrorUsuario("El logo debe ser una imagen PNG o JPG.")
    if not origen.is_file():
        raise ErrorUsuario("No se encontró la imagen.")
    if origen.stat().st_size > MAX_LOGO_BYTES:
        raise ErrorUsuario("La imagen pesa más de 5 MB; usa una más ligera.")
    clave = _clave_logo(segundo)
    nombre = f"{clave}{extension}"
    destino = carpeta_de(con) / nombre
    if origen.resolve() != destino.resolve():
        shutil.copyfile(origen, destino)
    with transaccion(con):
        _poner(con, clave, nombre)
        registrar(con, por, f"cambio de {LOGOS[clave][1]}")
    return destino


# --- Categorías ----------------------------------------------------------------------

@dataclass(frozen=True)
class Categoria:
    id: int | None
    nombre: str
    anio_desde: int | None
    anio_hasta: int | None
    cuota: int          # centavos
    orden: int = 0
    activa: bool = True

    @property
    def por_anio(self) -> bool:
        return self.anio_desde is not None


def listar_categorias(con: sqlite3.Connection, solo_activas: bool = False) -> list[Categoria]:
    sql = "SELECT * FROM categorias" + (" WHERE activa=1" if solo_activas else "") + " ORDER BY orden, nombre"
    return [Categoria(f["id"], f["nombre"], f["anio_desde"], f["anio_hasta"], f["cuota"], f["orden"],
                      bool(f["activa"])) for f in con.execute(sql)]


def _validar_categoria(con: sqlite3.Connection, c: Categoria) -> Categoria:
    nombre = " ".join(c.nombre.split())
    if not nombre:
        raise ErrorUsuario("Escribe el nombre de la categoría.")
    if (c.anio_desde is None) != (c.anio_hasta is None):
        raise ErrorUsuario("Escribe los dos años (desde y hasta) o ninguno.")
    if c.anio_desde is not None and c.anio_hasta is not None:
        actual = hoy().year
        if not (1990 <= c.anio_desde <= actual and 1990 <= c.anio_hasta <= actual):
            raise ErrorUsuario(f"Los años de nacimiento deben estar entre 1990 y {actual}.")
        if c.anio_desde > c.anio_hasta:
            raise ErrorUsuario("El año 'desde' no puede ser mayor que el año 'hasta'.")
    if c.cuota < 0:
        raise ErrorUsuario("La cuota no puede ser negativa.")
    if c.activa and c.anio_desde is not None:
        for otra in listar_categorias(con, solo_activas=True):
            if otra.id == c.id or not otra.por_anio:
                continue
            assert otra.anio_desde is not None and otra.anio_hasta is not None
            assert c.anio_hasta is not None
            if c.anio_desde <= otra.anio_hasta and otra.anio_desde <= c.anio_hasta:
                raise ErrorUsuario(f"Esos años ya están en la categoría '{otra.nombre}'. "
                                   "Un año de nacimiento solo puede estar en una categoría.")
    return replace(c, nombre=nombre)


def guardar_categoria(con: sqlite3.Connection, por: Sesion, c: Categoria) -> int:
    """Crea (id=None) o modifica una categoría. Las categorías no se borran: se desactivan."""
    requiere_admin(por)
    with transaccion(con):
        c = _validar_categoria(con, c)
        valores = (c.nombre, c.anio_desde, c.anio_hasta, c.cuota, c.orden, int(c.activa))
        try:
            if c.id is None:
                nuevo = con.execute("INSERT INTO categorias (nombre, anio_desde, anio_hasta, cuota, orden, activa)"
                                    " VALUES (?,?,?,?,?,?)", valores).lastrowid
                assert nuevo is not None
                registrar(con, por, "alta de categoría", f"{c.nombre}, cuota {formato(c.cuota)}")
                return nuevo
            antes = con.execute("SELECT * FROM categorias WHERE id=?", (c.id,)).fetchone()
            if antes is None:
                raise ErrorUsuario("La categoría no existe.")
            con.execute("UPDATE categorias SET nombre=?, anio_desde=?, anio_hasta=?, cuota=?, orden=?, activa=?"
                        " WHERE id=?", (*valores, c.id))
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"Ya existe una categoría llamada '{c.nombre}'.") from None
        if antes["cuota"] != c.cuota:
            registrar(con, por, "cambio de cuota",
                      f"{c.nombre}: {formato(antes['cuota'])} → {formato(c.cuota)}")
        if bool(antes["activa"]) != c.activa:
            registrar(con, por, "categoría activada" if c.activa else "categoría desactivada", c.nombre)
        return c.id


def categoria_para_anio(con: sqlite3.Connection, anio: int) -> Categoria | None:
    """Categoría activa que corresponde a un año de nacimiento (Femenil se elige a mano)."""
    for c in listar_categorias(con, solo_activas=True):
        if c.anio_desde is not None and c.anio_hasta is not None and c.anio_desde <= anio <= c.anio_hasta:
            return c
    return None


# --- Descuento por hermanos ----------------------------------------------------------

def leer_descuentos_hermanos(con: sqlite3.Connection) -> list[tuple[int, int]]:
    """[(número de hermanos, porcentaje en centésimas)], ordenado. La última fila vale para 'N o más'."""
    return [(f[0], f[1]) for f in con.execute("SELECT hermanos, porcentaje FROM descuentos_hermanos ORDER BY hermanos")]


def guardar_descuentos_hermanos(con: sqlite3.Connection, por: Sesion, filas: list[tuple[int, int]]) -> None:
    requiere_admin(por)
    vistos: set[int] = set()
    for hermanos, pct in filas:
        if hermanos < 2:
            raise ErrorUsuario("El descuento por hermanos empieza desde 2 hermanos.")
        if hermanos in vistos:
            raise ErrorUsuario(f"El número de hermanos {hermanos} está repetido.")
        if not 0 <= pct <= 10000:
            raise ErrorUsuario("El porcentaje debe estar entre 0% y 100%.")
        vistos.add(hermanos)
    filas = sorted(filas)
    with transaccion(con):
        antes = leer_descuentos_hermanos(con)
        con.execute("DELETE FROM descuentos_hermanos")
        con.executemany("INSERT INTO descuentos_hermanos (hermanos, porcentaje) VALUES (?,?)", filas)
        if antes != filas:
            texto = ", ".join(f"{h} hermanos: {porcentaje_texto(p)}" for h, p in filas) or "sin descuento"
            registrar(con, por, "cambio de descuento por hermanos", texto)


def descuento_por_hermanos(tabla: list[tuple[int, int]], hermanos_activos: int) -> int:
    """Porcentaje (centésimas) que toca con N hermanos activos. La fila más alta vale para 'N o más'."""
    pct = 0
    for hermanos, porcentaje in sorted(tabla):
        if hermanos <= hermanos_activos:
            pct = porcentaje
    return pct


# --- Conceptos de cobro --------------------------------------------------------------

@dataclass(frozen=True)
class Concepto:
    id: int | None
    nombre: str
    tipo: str
    precio: int         # centavos; la mensualidad usa la cuota de la categoría
    aplica_descuentos: bool
    activo: bool = True


def listar_conceptos(con: sqlite3.Connection, solo_activos: bool = False) -> list[Concepto]:
    sql = ("SELECT * FROM conceptos" + (" WHERE activo=1" if solo_activos else "")
           + " ORDER BY CASE tipo WHEN 'mensualidad' THEN 0 WHEN 'inscripcion' THEN 1"
             " WHEN 'uniforme' THEN 2 ELSE 3 END, nombre")
    return [Concepto(f["id"], f["nombre"], f["tipo"], f["precio"], bool(f["aplica_descuentos"]), bool(f["activo"]))
            for f in con.execute(sql)]


def guardar_concepto(con: sqlite3.Connection, por: Sesion, c: Concepto) -> int:
    """Crea (id=None) o modifica un concepto. Los nuevos solo pueden ser 'uniforme' u 'otro'."""
    requiere_admin(por)
    nombre = " ".join(c.nombre.split())
    if not nombre:
        raise ErrorUsuario("Escribe el nombre del concepto.")
    if c.precio < 0:
        raise ErrorUsuario("El precio no puede ser negativo.")
    with transaccion(con):
        if c.id is None:
            if c.tipo not in ("uniforme", "otro"):
                raise ErrorUsuario("Solo se pueden agregar conceptos de tipo Uniforme u Otro.")
            try:
                nuevo = con.execute("INSERT INTO conceptos (nombre, tipo, precio, aplica_descuentos, activo)"
                                    " VALUES (?,?,?,?,?)",
                                    (nombre, c.tipo, c.precio, int(c.aplica_descuentos), int(c.activo))).lastrowid
            except sqlite3.IntegrityError:
                raise ErrorUsuario(f"Ya existe un concepto llamado '{nombre}'.") from None
            assert nuevo is not None
            registrar(con, por, "alta de concepto", f"{nombre}, {formato(c.precio)}")
            return nuevo
        antes = con.execute("SELECT * FROM conceptos WHERE id=?", (c.id,)).fetchone()
        if antes is None:
            raise ErrorUsuario("El concepto no existe.")
        if antes["tipo"] != c.tipo:
            raise ErrorUsuario("El tipo de un concepto no se puede cambiar.")
        if antes["tipo"] == "mensualidad" and not c.activo:
            raise ErrorUsuario("La mensualidad no se puede desactivar.")
        precio = 0 if antes["tipo"] == "mensualidad" else c.precio
        try:
            con.execute("UPDATE conceptos SET nombre=?, precio=?, aplica_descuentos=?, activo=? WHERE id=?",
                        (nombre, precio, int(c.aplica_descuentos), int(c.activo), c.id))
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"Ya existe un concepto llamado '{nombre}'.") from None
        if antes["precio"] != precio:
            registrar(con, por, "cambio de precio", f"{nombre}: {formato(antes['precio'])} → {formato(precio)}")
        return c.id
