"""Utilería: artículos con existencia, préstamos y alerta cuando quedan menos del mínimo.

La existencia es la suma de los movimientos (entradas, bajas, ajustes por conteo y piezas que no se
devolvieron); los movimientos no se borran ni se editan. Lo prestado son los préstamos sin devolver y lo
disponible, la existencia menos lo prestado. Entradas, préstamos y devoluciones los registra cualquier
usuario; dar de alta artículos, bajas y ajustes por conteo, solo un administrador.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import ahora, de_iso, hoy, iso
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

MAX_PIEZAS = 100_000
TIPOS = {"entrada": "Entrada", "baja": "Baja", "ajuste": "Ajuste por conteo", "no_devuelto": "No se devolvió"}


@dataclass(frozen=True)
class Articulo:
    id: int
    nombre: str
    minimo: int
    notas: str
    activo: bool
    existencia: int
    prestado: int

    @property
    def disponible(self) -> int:
        return self.existencia - self.prestado

    @property
    def faltan(self) -> int:
        """Cuántas piezas faltan para llegar al mínimo (0 si está bien)."""
        return max(0, self.minimo - self.existencia)


@dataclass(frozen=True)
class Prestamo:
    id: int
    articulo_id: int
    articulo: str
    cantidad: int
    a_quien: str
    fecha: str
    devolver_el: str | None
    notas: str
    devuelto: str | None
    devueltos: int | None

    @property
    def abierto(self) -> bool:
        return self.devuelto is None

    def vencido(self, al: date | None = None) -> bool:
        return self.abierto and self.devolver_el is not None and de_iso(self.devolver_el) < (al or hoy())


@dataclass(frozen=True)
class Evento:
    """Un renglón del historial de un artículo."""
    fecha: str
    que: str
    cantidad: int          # cómo cambió la existencia (0 en préstamos y devoluciones)
    detalle: str
    usuario: str


def _sesion(por: Sesion | None) -> Sesion:
    if por is None:
        raise ErrorUsuario("Inicia sesión para registrar movimientos de utilería.")
    return por


def _piezas(cantidad: int, que: str = "La cantidad") -> int:
    if not 1 <= cantidad <= MAX_PIEZAS:
        raise ErrorUsuario(f"{que} debe ser de 1 pieza o más.")
    return cantidad


def _texto(texto: str, que: str) -> str:
    texto = " ".join(texto.split())
    if not texto:
        raise ErrorUsuario(f"Escribe {que}.")
    return texto


_SQL = """
SELECT a.*,
  COALESCE((SELECT SUM(cantidad) FROM movimientos_inventario m WHERE m.articulo_id = a.id), 0) AS existencia,
  COALESCE((SELECT SUM(cantidad) FROM prestamos p WHERE p.articulo_id = a.id AND p.devuelto IS NULL), 0)
    AS prestado
FROM articulos a"""


def _articulo(f: sqlite3.Row) -> Articulo:
    return Articulo(f["id"], f["nombre"], f["minimo"], f["notas"] or "", bool(f["activo"]), f["existencia"],
                    f["prestado"])


def listar_articulos(con: sqlite3.Connection, solo_activos: bool = True) -> list[Articulo]:
    sql = _SQL + (" WHERE a.activo=1" if solo_activos else "") + " ORDER BY a.nombre COLLATE NOCASE"
    return [_articulo(f) for f in con.execute(sql)]


def obtener_articulo(con: sqlite3.Connection, articulo_id: int) -> Articulo:
    f = con.execute(_SQL + " WHERE a.id=?", (articulo_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("El artículo no existe.")
    return _articulo(f)


def bajo_minimo(con: sqlite3.Connection) -> list[Articulo]:
    """Artículos activos con menos piezas que su mínimo (para comprar)."""
    return [a for a in listar_articulos(con) if a.faltan]


def _movimiento(con: sqlite3.Connection, sesion: Sesion, articulo_id: int, tipo: str, cantidad: int, motivo: str,
                prestamo_id: int | None = None) -> None:
    con.execute("INSERT INTO movimientos_inventario (articulo_id, fecha, tipo, cantidad, motivo, prestamo_id,"
                " usuario_id) VALUES (?,?,?,?,?,?,?)",
                (articulo_id, ahora(), tipo, cantidad, motivo, prestamo_id, sesion.id))


def guardar_articulo(con: sqlite3.Connection, por: Sesion | None, articulo_id: int | None, nombre: str,
                     minimo: int, notas: str = "", existencia_inicial: int = 0, activo: bool = True) -> int:
    """Crea (articulo_id=None) o modifica un artículo. La existencia inicial solo vale al crearlo."""
    sesion = requiere_admin(por)
    nombre = _texto(nombre, "el nombre del artículo")
    notas = " ".join(notas.split())
    if not 0 <= minimo <= MAX_PIEZAS:
        raise ErrorUsuario("El mínimo debe ser 0 o más.")
    if not 0 <= existencia_inicial <= MAX_PIEZAS:
        raise ErrorUsuario("La existencia inicial debe ser 0 o más.")
    with transaccion(con):
        try:
            if articulo_id is None:
                nuevo = con.execute("INSERT INTO articulos (nombre, minimo, notas, creado) VALUES (?,?,?,?)",
                                    (nombre, minimo, notas or None, ahora())).lastrowid
                assert nuevo is not None
                articulo_id = nuevo
                if existencia_inicial:
                    _movimiento(con, sesion, articulo_id, "entrada", existencia_inicial, "Existencia inicial")
                registrar(con, sesion, "alta de artículo", f"{nombre}: {existencia_inicial} piezas")
            else:
                antes = obtener_articulo(con, articulo_id)
                if not activo and antes.prestado:
                    raise ErrorUsuario(f"Hay {antes.prestado} piezas prestadas de {antes.nombre}: "
                                       "registra la devolución antes de quitarlo de la lista.")
                con.execute("UPDATE articulos SET nombre=?, minimo=?, notas=?, activo=? WHERE id=?",
                            (nombre, minimo, notas or None, int(activo), articulo_id))
                registrar(con, sesion, "cambio de artículo", nombre + ("" if activo else " (ya no se usa)"))
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"Ya existe un artículo que se llama «{nombre}».") from None
    return articulo_id


def entrada(con: sqlite3.Connection, por: Sesion | None, articulo_id: int, cantidad: int, motivo: str) -> None:
    """Piezas que llegan: compra, donación, reposición."""
    sesion = _sesion(por)
    _piezas(cantidad)
    motivo = _texto(motivo, "de dónde vienen (compra, donación…)")
    with transaccion(con):
        obtener_articulo(con, articulo_id)
        _movimiento(con, sesion, articulo_id, "entrada", cantidad, motivo)


def baja(con: sqlite3.Connection, por: Sesion | None, articulo_id: int, cantidad: int, motivo: str) -> None:
    """Piezas que ya no sirven o se perdieron (solo administradores)."""
    sesion = requiere_admin(por)
    _piezas(cantidad)
    motivo = _texto(motivo, "el motivo de la baja")
    with transaccion(con):
        a = obtener_articulo(con, articulo_id)
        if cantidad > a.disponible:
            raise ErrorUsuario(f"Solo hay {a.disponible} piezas de {a.nombre} en la bodega"
                               + (f" ({a.prestado} prestadas)." if a.prestado else "."))
        _movimiento(con, sesion, articulo_id, "baja", -cantidad, motivo)
        registrar(con, sesion, "baja de utilería", f"{a.nombre}: {cantidad} ({motivo})")


def ajustar(con: sqlite3.Connection, por: Sesion | None, articulo_id: int, contadas: int,
            motivo: str = "Conteo físico") -> int:
    """Iguala lo disponible a lo que se contó en la bodega (solo administradores). Regresa la diferencia."""
    sesion = requiere_admin(por)
    if not 0 <= contadas <= MAX_PIEZAS:
        raise ErrorUsuario("Escribe cuántas piezas contaste (0 o más).")
    motivo = _texto(motivo, "el motivo del ajuste")
    with transaccion(con):
        a = obtener_articulo(con, articulo_id)
        diferencia = contadas - a.disponible
        if diferencia == 0:
            raise ErrorUsuario(f"El conteo coincide: hay {a.disponible} piezas de {a.nombre} en la bodega.")
        _movimiento(con, sesion, articulo_id, "ajuste", diferencia, motivo)
        registrar(con, sesion, "ajuste de utilería", f"{a.nombre}: {a.disponible} → {contadas} ({motivo})")
    return diferencia


def prestar(con: sqlite3.Connection, por: Sesion | None, articulo_id: int, cantidad: int, a_quien: str,
            devolver_el: date | None = None, notas: str = "") -> int:
    sesion = _sesion(por)
    _piezas(cantidad)
    a_quien = _texto(a_quien, "a quién se le presta")
    notas = " ".join(notas.split())
    if devolver_el is not None and devolver_el < hoy():
        raise ErrorUsuario("La fecha de devolución ya pasó.")
    with transaccion(con):
        a = obtener_articulo(con, articulo_id)
        if not a.activo:
            raise ErrorUsuario(f"{a.nombre} ya no está en la lista de utilería.")
        if cantidad > a.disponible:
            raise ErrorUsuario(f"Solo hay {a.disponible} piezas de {a.nombre} disponibles"
                               + (f" ({a.prestado} prestadas)." if a.prestado else "."))
        nuevo = con.execute(
            "INSERT INTO prestamos (articulo_id, cantidad, a_quien, fecha, devolver_el, notas, usuario_id)"
            " VALUES (?,?,?,?,?,?,?)",
            (articulo_id, cantidad, a_quien, ahora(), iso(devolver_el) if devolver_el else None, notas or None,
             sesion.id)).lastrowid
        assert nuevo is not None
        return nuevo


def devolver(con: sqlite3.Connection, por: Sesion | None, prestamo_id: int, devueltos: int) -> int:
    """Registra la devolución. Las piezas que no regresaron se dan de baja; regresa cuántas faltaron."""
    sesion = _sesion(por)
    with transaccion(con):
        p = obtener_prestamo(con, prestamo_id)
        if not p.abierto:
            raise ErrorUsuario("Ese préstamo ya se había devuelto.")
        if not 0 <= devueltos <= p.cantidad:
            raise ErrorUsuario(f"Se prestaron {p.cantidad} piezas: escribe de 0 a {p.cantidad}.")
        con.execute("UPDATE prestamos SET devuelto=?, devueltos=?, recibio_por=? WHERE id=?",
                    (ahora(), devueltos, sesion.id, prestamo_id))
        faltan = p.cantidad - devueltos
        if faltan:
            _movimiento(con, sesion, p.articulo_id, "no_devuelto", -faltan, f"No se devolvió (préstamo a {p.a_quien})",
                        prestamo_id)
            registrar(con, sesion, "utilería no devuelta", f"{p.articulo}: {faltan} de {p.cantidad} ({p.a_quien})")
    return faltan


_SQL_PRESTAMOS = "SELECT p.*, a.nombre AS articulo FROM prestamos p JOIN articulos a ON a.id = p.articulo_id"


def _prestamo(f: sqlite3.Row) -> Prestamo:
    return Prestamo(f["id"], f["articulo_id"], f["articulo"], f["cantidad"], f["a_quien"], f["fecha"],
                    f["devolver_el"], f["notas"] or "", f["devuelto"], f["devueltos"])


def obtener_prestamo(con: sqlite3.Connection, prestamo_id: int) -> Prestamo:
    f = con.execute(_SQL_PRESTAMOS + " WHERE p.id=?", (prestamo_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("El préstamo no existe.")
    return _prestamo(f)


def prestamos(con: sqlite3.Connection, solo_abiertos: bool = True) -> list[Prestamo]:
    """Los abiertos primero (los más viejos arriba); después, los devueltos más recientes."""
    sql = _SQL_PRESTAMOS + (" WHERE p.devuelto IS NULL" if solo_abiertos else "") \
        + " ORDER BY p.devuelto IS NOT NULL, CASE WHEN p.devuelto IS NULL THEN p.fecha END, p.devuelto DESC, p.id"
    return [_prestamo(f) for f in con.execute(sql)]


def historial(con: sqlite3.Connection, articulo_id: int) -> list[Evento]:
    """Movimientos y préstamos del artículo, del más nuevo al más viejo."""
    eventos: list[Evento] = []
    for f in con.execute("SELECT m.*, COALESCE(u.nombre, '') AS quien FROM movimientos_inventario m"
                         " LEFT JOIN usuarios u ON u.id = m.usuario_id WHERE m.articulo_id=?", (articulo_id,)):
        eventos.append(Evento(f["fecha"], TIPOS[f["tipo"]], f["cantidad"], f["motivo"], f["quien"]))
    for f in con.execute("SELECT p.*, COALESCE(u.nombre, '') AS quien, COALESCE(r.nombre, '') AS recibio"
                         " FROM prestamos p LEFT JOIN usuarios u ON u.id = p.usuario_id"
                         " LEFT JOIN usuarios r ON r.id = p.recibio_por WHERE p.articulo_id=?", (articulo_id,)):
        piezas = f"{f['cantidad']} pieza{'s' if f['cantidad'] != 1 else ''}"
        eventos.append(Evento(f["fecha"], "Préstamo", 0, f"{piezas} a {f['a_quien']}", f["quien"]))
        if f["devuelto"]:
            eventos.append(Evento(f["devuelto"], "Devolución", 0,
                                  f"{f['a_quien']} devolvió {f['devueltos']} de {f['cantidad']}", f["recibio"]))
    orden = {"Préstamo": 1, "Devolución": 2, "No se devolvió": 3}     # a la misma hora, en el orden en que pasan
    return sorted(eventos, key=lambda e: (e.fecha, orden.get(e.que, 0)), reverse=True)
