"""Uniformes: pedidos por jugador con talla, su cargo (se cobra en Cobrar, completo o en abonos) y la entrega.

Las prendas son los conceptos de tipo «uniforme» de Ajustes, con su precio. El estado del pedido sale de su
cargo: si el cargo se cancela, el pedido queda cancelado; lo pagado y el saldo son los del cargo.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import normalizar, obtener_jugador
from nido_aguila.servicios.tiempo import ahora
from nido_aguila.servicios.usuarios import Sesion

TALLAS = ["4", "6", "8", "10", "12", "14", "16", "CH", "M", "G", "XG"]
MAX_PIEZAS = 20
ESTADOS = {"pendiente": "Por entregar", "entregado": "Entregado", "cancelado": "Cancelado"}


@dataclass(frozen=True)
class Pedido:
    id: int
    jugador_id: int
    numero: int
    jugador: str
    tutor_id: int
    tutor: str
    prenda: str
    talla: str
    cantidad: int
    numero_playera: str
    notas: str
    creado: str
    entregado: str | None
    cargo: cg.Cargo

    @property
    def estado(self) -> str:
        if self.entregado:
            return "entregado"
        return "cancelado" if self.cargo.cancelado else "pendiente"

    @property
    def importe(self) -> int:
        return self.cargo.neto

    @property
    def saldo(self) -> int:
        return self.cargo.saldo

    @property
    def pagado(self) -> bool:
        return not self.cargo.cancelado and self.cargo.saldo == 0


def _orden_talla(talla: str) -> tuple[int, int, str]:
    """Primero las tallas de niño (números), luego CH, M, G, XG y al final cualquier otra."""
    if talla.isdigit():
        return (0, int(talla), "")
    letras = ["XCH", "CH", "M", "G", "XG", "XXG"]
    return (1, letras.index(talla), "") if talla in letras else (2, 0, talla)


def normalizar_talla(talla: str) -> str:
    talla = " ".join(talla.split()).upper()
    if not talla:
        raise ErrorUsuario("Escribe la talla.")
    if len(talla) > 12:
        raise ErrorUsuario("La talla es muy larga (máximo 12 letras).")
    return talla


def prendas(con: sqlite3.Connection) -> list[tuple[int, str, int]]:
    """(concepto_id, nombre, precio) de los conceptos de uniforme activos."""
    return [(f["id"], f["nombre"], f["precio"]) for f in con.execute(
        "SELECT id, nombre, precio FROM conceptos WHERE tipo='uniforme' AND activo=1 ORDER BY nombre")]


def pedir(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, concepto_id: int, talla: str,
          cantidad: int = 1, precio: int | None = None, numero_playera: str = "", notas: str = "",
          vence: date | None = None) -> int:
    """Registra el pedido y su cargo (precio por pieza × cantidad; por omisión, el precio del concepto)."""
    if por is None:
        raise ErrorUsuario("Inicia sesión para registrar pedidos.")
    talla = normalizar_talla(talla)
    if not 1 <= cantidad <= MAX_PIEZAS:
        raise ErrorUsuario(f"La cantidad debe ser de 1 a {MAX_PIEZAS} piezas.")
    numero_playera = " ".join(numero_playera.split())
    if len(numero_playera) > 10:
        raise ErrorUsuario("El número de la playera es muy largo.")
    notas = " ".join(notas.split())
    with transaccion(con):
        j = obtener_jugador(con, jugador_id)
        if j.estatus != "activo":
            raise ErrorUsuario(f"{j.nombre} está dado de baja.")
        f = con.execute("SELECT nombre, tipo, precio FROM conceptos WHERE id=?", (concepto_id,)).fetchone()
        if f is None or f["tipo"] != "uniforme":
            raise ErrorUsuario("Elige una prenda de uniforme.")
        unitario = f["precio"] if precio is None else precio
        if unitario <= 0:
            raise ErrorUsuario(f"Escribe el precio de «{f['nombre']}» (o ponlo en Ajustes → Conceptos).")
        detalle = (f"{cantidad} piezas, " if cantidad > 1 else "") + f"talla {talla}" \
            + (f", núm. {numero_playera}" if numero_playera else "")
        cargo_id = cg.crear_cargo(con, por, jugador_id, concepto_id, unitario * cantidad, detalle, vence,
                                  uniforme=True)
        pedido = con.execute(
            "INSERT INTO pedidos_uniforme (jugador_id, cargo_id, prenda, talla, cantidad, numero_playera, notas,"
            " creado, creado_por) VALUES (?,?,?,?,?,?,?,?,?)",
            (jugador_id, cargo_id, f["nombre"], talla, cantidad, numero_playera or None, notas or None, ahora(),
             por.id)).lastrowid
        assert pedido is not None
        return pedido


_SQL = ("SELECT p.*, j.numero, j.nombre AS jugador, j.tutor_id, t.nombre AS tutor FROM pedidos_uniforme p"
        " JOIN jugadores j ON j.id = p.jugador_id JOIN tutores t ON t.id = j.tutor_id")


def _pedido(con: sqlite3.Connection, f: sqlite3.Row) -> Pedido:
    return Pedido(f["id"], f["jugador_id"], f["numero"], f["jugador"], f["tutor_id"], f["tutor"], f["prenda"],
                  f["talla"], f["cantidad"], f["numero_playera"] or "", f["notas"] or "", f["creado"],
                  f["entregado"], cg.obtener_cargo(con, f["cargo_id"]))


def obtener_pedido(con: sqlite3.Connection, pedido_id: int) -> Pedido:
    f = con.execute(_SQL + " WHERE p.id=?", (pedido_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("El pedido no existe.")
    return _pedido(con, f)


def pedidos(con: sqlite3.Connection, estado: str | None = None, texto: str = "",
            jugador_id: int | None = None) -> list[Pedido]:
    """Del más nuevo al más viejo. `texto` busca en jugador, tutor, prenda y talla, sin importar acentos."""
    filas = con.execute(_SQL + (" WHERE p.jugador_id=?" if jugador_id else "") + " ORDER BY p.creado DESC, p.id DESC",
                        (jugador_id,) if jugador_id else ()).fetchall()
    lista = [_pedido(con, f) for f in filas]
    if estado:
        lista = [p for p in lista if p.estado == estado]
    palabras = normalizar(texto).split()
    if palabras:
        def coincide(p: Pedido) -> bool:
            todo = normalizar(f"{p.jugador} {p.tutor} {p.prenda} talla {p.talla} #{p.numero}")
            return all(x in todo for x in palabras)
        lista = [p for p in lista if coincide(p)]
    return lista


def entregar(con: sqlite3.Connection, por: Sesion | None, pedido_id: int) -> None:
    if por is None:
        raise ErrorUsuario("Inicia sesión para registrar entregas.")
    with transaccion(con):
        p = obtener_pedido(con, pedido_id)
        if p.estado == "entregado":
            raise ErrorUsuario("Ese uniforme ya se había entregado.")
        if p.estado == "cancelado":
            raise ErrorUsuario("El pedido está cancelado.")
        con.execute("UPDATE pedidos_uniforme SET entregado=?, entregado_por=? WHERE id=?", (ahora(), por.id, p.id))
        registrar(con, por, "entrega de uniforme", f"#{p.numero} {p.jugador}: {p.prenda} talla {p.talla}"
                  + (f" (debía {formato(p.saldo)})" if p.saldo else ""))


def cancelar_pedido(con: sqlite3.Connection, por: Sesion | None, pedido_id: int, motivo: str) -> None:
    """Cancela el cargo del pedido (solo administradores y si no tiene pagos con recibo)."""
    p = obtener_pedido(con, pedido_id)
    if p.estado == "entregado":
        raise ErrorUsuario("Ese uniforme ya se entregó; no se puede cancelar el pedido.")
    if p.estado == "cancelado":
        raise ErrorUsuario("El pedido ya estaba cancelado.")
    cg.cancelar_cargo(con, por, p.cargo.id, motivo)


@dataclass(frozen=True)
class PorTalla:
    prenda: str
    talla: str
    piezas: int
    pagadas: int           # piezas de pedidos ya pagados completos


def por_talla(con: sqlite3.Connection) -> list[PorTalla]:
    """Piezas por entregar, por prenda y talla (la lista para el proveedor)."""
    grupos: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for p in pedidos(con, "pendiente"):
        g = grupos[(p.prenda, p.talla)]
        g[0] += p.cantidad
        g[1] += p.cantidad if p.pagado else 0
    return [PorTalla(prenda, talla, n, pagadas) for (prenda, talla), (n, pagadas)
            in sorted(grupos.items(), key=lambda x: (x[0][0].casefold(), _orden_talla(x[0][1])))]


def lista_proveedor(club: str, filas: list[PorTalla]) -> str:
    """Texto para mandar al proveedor (por WhatsApp o correo)."""
    renglones = [f"Pedido de uniformes — {club}"]
    prenda = None
    for f in filas:
        if f.prenda != prenda:
            prenda = f.prenda
            renglones.append(f"\n{prenda}:")
        renglones.append(f"• Talla {f.talla}: {f.piezas} pieza{'s' if f.piezas != 1 else ''}")
    total = sum(f.piezas for f in filas)
    renglones.append(f"\nTotal: {total} pieza{'s' if total != 1 else ''}")
    return "\n".join(renglones)
