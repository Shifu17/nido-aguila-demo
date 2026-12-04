"""Cobro por tutor: un recibo con folio puede pagar varios cargos de varios hijos, completos o en abonos.

- Folio `0001/26`: consecutivo por año, se asigna dentro de la transacción (BEGIN IMMEDIATE), nunca se repite
  ni se reutiliza, aunque el recibo se cancele.
- Un recibo no se borra ni se modifica: un administrador lo cancela con motivo y sus cargos vuelven a deberse.
- El saldo de cada cargo sale de `cargos.Cargo.saldo` (importe − descuento − saldo inicial − pagos vigentes).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.cargos import Cargo, cargos_de_tutor
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import normalizar, obtener_tutor
from nido_aguila.servicios.tiempo import ahora, iso
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

METODOS = {"efectivo": "Efectivo", "transferencia": "Transferencia", "deposito": "Depósito"}


def folio_texto(anio: int, consecutivo: int) -> str:
    """(2026, 12) → '0012/26'."""
    return f"{consecutivo:04d}/{anio % 100:02d}"


def adeudos_de_tutor(con: sqlite3.Connection, tutor_id: int) -> list[Cargo]:
    """Cargos con saldo de todos los hijos del tutor (también de los que ya se dieron de baja), del más antiguo."""
    return [c for c in cargos_de_tutor(con, tutor_id) if c.saldo > 0]


def repartir(adeudos: list[Cargo], monto: int) -> dict[int, int]:
    """Reparte un monto entre los adeudos, del más antiguo al más nuevo: {cargo_id: monto}."""
    reparto: dict[int, int] = {}
    for c in adeudos:
        if monto <= 0:
            break
        parte = min(monto, c.saldo)
        if parte > 0:
            reparto[c.id] = parte
            monto -= parte
    return reparto


def cobrar(con: sqlite3.Connection, por: Sesion | None, tutor_id: int, abonos: dict[int, int], metodo: str,
           referencia: str = "") -> int:
    """Registra un recibo con lo que se paga de cada cargo ({cargo_id: centavos}). Devuelve el id del pago."""
    if por is None:
        raise ErrorUsuario("Inicia sesión para cobrar.")
    if metodo not in METODOS:
        raise ErrorUsuario("Elige la forma de pago.")
    referencia = " ".join(referencia.split())
    abonos = {cargo_id: monto for cargo_id, monto in abonos.items() if monto}
    if not abonos:
        raise ErrorUsuario("Elige qué se va a pagar.")
    with transaccion(con):
        tutor = obtener_tutor(con, tutor_id)
        suyos = {c.id: c for c in cargos_de_tutor(con, tutor_id)}
        for cargo_id, monto in abonos.items():
            c = suyos.get(cargo_id)
            if c is None:
                raise ErrorUsuario("Uno de los cargos no es de los hijos de este tutor o ya está cancelado.")
            if monto < 0:
                raise ErrorUsuario(f"{c.jugador} — {c.descripcion}: el importe no puede ser negativo.")
            if monto > c.saldo:
                raise ErrorUsuario(f"{c.jugador} — {c.descripcion}: debe {formato(c.saldo)} y se quiere cobrar "
                                   f"{formato(monto)}.")
        total = sum(abonos.values())
        fecha = ahora()
        anio = int(fecha[:4])
        consecutivo = con.execute("SELECT COALESCE(MAX(consecutivo), 0) + 1 FROM pagos WHERE anio_folio=?",
                                  (anio,)).fetchone()[0]
        pago_id = con.execute(
            "INSERT INTO pagos (anio_folio, consecutivo, fecha, tutor_id, total, metodo, referencia, usuario_id)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (anio, consecutivo, fecha, tutor_id, total, metodo, referencia or None, por.id)).lastrowid
        assert pago_id is not None
        for cargo_id, monto in abonos.items():
            con.execute("INSERT INTO aplicaciones (pago_id, cargo_id, monto) VALUES (?,?,?)",
                        (pago_id, cargo_id, monto))
        registrar(con, por, "cobro", f"Folio {folio_texto(anio, consecutivo)}: {tutor.nombre}, {formato(total)}, "
                                     f"{METODOS[metodo].lower()}")
        return pago_id


# --- Recibos ----------------------------------------------------------------------------

@dataclass(frozen=True)
class LineaRecibo:
    jugador: str
    numero: int
    descripcion: str
    monto: int
    saldo: int        # lo que quedó debiendo de ese cargo justo después de este recibo


@dataclass(frozen=True)
class Recibo:
    id: int
    folio: str
    fecha: str                     # 'AAAA-MM-DD HH:MM:SS'
    tutor_id: int
    tutor: str
    telefono: str
    total: int
    metodo: str
    referencia: str | None
    cobro: str                     # nombre del usuario que cobró
    cancelado: bool
    motivo_cancelacion: str | None
    fecha_cancelacion: str | None
    cancelado_por: str | None
    lineas: tuple[LineaRecibo, ...]

    @property
    def metodo_texto(self) -> str:
        return METODOS[self.metodo]

    @property
    def saldo(self) -> int:
        return sum(linea.saldo for linea in self.lineas)

    @property
    def jugadores(self) -> list[str]:
        vistos: list[str] = []
        for linea in self.lineas:
            if linea.jugador not in vistos:
                vistos.append(linea.jugador)
        return vistos


_SQL_RECIBOS = """
SELECT p.*, t.nombre AS tutor, t.telefono, u.nombre AS cobro, uc.nombre AS cancelo
FROM pagos p JOIN tutores t ON t.id=p.tutor_id JOIN usuarios u ON u.id=p.usuario_id
LEFT JOIN usuarios uc ON uc.id=p.cancelado_por
"""


def _lineas(con: sqlite3.Connection, pago_id: int) -> tuple[LineaRecibo, ...]:
    # El saldo cuenta los pagos vigentes hasta este folio (y este, aunque se haya cancelado):
    # así una reimpresión dice lo mismo que el original.
    filas = con.execute("""
        SELECT j.nombre AS jugador, j.numero, c.descripcion, a.monto,
               c.importe - c.descuento - c.pagado_previo
                 - (SELECT COALESCE(SUM(a2.monto), 0) FROM aplicaciones a2 JOIN pagos p2 ON p2.id=a2.pago_id
                    WHERE a2.cargo_id=c.id AND p2.id<=:pago AND (p2.cancelado=0 OR p2.id=:pago)) AS saldo
        FROM aplicaciones a JOIN cargos c ON c.id=a.cargo_id JOIN jugadores j ON j.id=c.jugador_id
        WHERE a.pago_id=:pago
        ORDER BY j.nombre, COALESCE(c.vence, substr(c.creado, 1, 10)), c.id""", {"pago": pago_id})
    return tuple(LineaRecibo(f["jugador"], f["numero"], f["descripcion"], f["monto"], max(0, f["saldo"]))
                 for f in filas)


def _recibo(con: sqlite3.Connection, f: sqlite3.Row, con_lineas: bool = True) -> Recibo:
    return Recibo(f["id"], folio_texto(f["anio_folio"], f["consecutivo"]), f["fecha"], f["tutor_id"], f["tutor"],
                  f["telefono"], f["total"], f["metodo"], f["referencia"], f["cobro"], bool(f["cancelado"]),
                  f["motivo_cancelacion"], f["fecha_cancelacion"], f["cancelo"],
                  _lineas(con, f["id"]) if con_lineas else ())


def obtener_recibo(con: sqlite3.Connection, pago_id: int) -> Recibo:
    f = con.execute(_SQL_RECIBOS + " WHERE p.id=?", (pago_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("El recibo no existe.")
    return _recibo(con, f)


def _folio_buscado(texto: str) -> tuple[int, int | None] | None:
    """'12', '0012' o '12/26' → (12, 2026 o None)."""
    m = re.fullmatch(r"(\d{1,5})(?:\s*/\s*(\d{2}|\d{4}))?", texto)
    if not m:
        return None
    anio = m.group(2)
    return int(m.group(1)), (2000 + int(anio) if anio and len(anio) == 2 else int(anio) if anio else None)


def buscar_recibos(con: sqlite3.Connection, texto: str = "", desde: date | None = None, hasta: date | None = None,
                   tutor_id: int | None = None, incluir_cancelados: bool = True) -> list[Recibo]:
    """Recibos del más nuevo al más viejo. El texto busca folio, tutor o jugador (sin importar acentos)."""
    condiciones, valores = [], []
    if desde:
        condiciones.append("p.fecha >= ?")
        valores.append(iso(desde))
    if hasta:
        condiciones.append("p.fecha < date(?, '+1 day')")
        valores.append(iso(hasta))
    if tutor_id:
        condiciones.append("p.tutor_id = ?")
        valores.append(tutor_id)
    if not incluir_cancelados:
        condiciones.append("p.cancelado = 0")
    texto = texto.strip()
    folio = _folio_buscado(texto)
    if folio:
        condiciones.append("p.consecutivo = ?")
        valores.append(folio[0])
        if folio[1]:
            condiciones.append("p.anio_folio = ?")
            valores.append(folio[1])
    sql = _SQL_RECIBOS + (" WHERE " + " AND ".join(condiciones) if condiciones else "")
    sql += " ORDER BY p.fecha DESC, p.id DESC"
    recibos = [_recibo(con, f) for f in con.execute(sql, valores)]
    if texto and not folio:
        buscado = normalizar(texto)
        recibos = [r for r in recibos
                   if buscado in normalizar(" ".join([r.tutor, *r.jugadores]))]
    return recibos


def total_cobrado(recibos: list[Recibo]) -> int:
    return sum(r.total for r in recibos if not r.cancelado)


def cancelar_recibo(con: sqlite3.Connection, por: Sesion | None, pago_id: int, motivo: str) -> None:
    """Solo administradores. El folio se queda (marcado como cancelado) y los cargos vuelven a deberse."""
    sesion = requiere_admin(por)
    motivo = " ".join(motivo.split())
    if not motivo:
        raise ErrorUsuario("Escribe el motivo de la cancelación.")
    with transaccion(con):
        r = obtener_recibo(con, pago_id)
        if r.cancelado:
            raise ErrorUsuario(f"El recibo {r.folio} ya estaba cancelado.")
        con.execute("UPDATE pagos SET cancelado=1, motivo_cancelacion=?, fecha_cancelacion=?, cancelado_por=?"
                    " WHERE id=?", (motivo, ahora(), sesion.id, pago_id))
        registrar(con, sesion, "cancelación de recibo",
                  f"Folio {r.folio}: {r.tutor}, {formato(r.total)} ({motivo})")


def registrar_reimpresion(con: sqlite3.Connection, por: Sesion | None, pago_id: int) -> None:
    """Cada reimpresión de un recibo queda en la bitácora."""
    r = obtener_recibo(con, pago_id)
    with transaccion(con):
        registrar(con, por, "reimpresión de recibo", f"Folio {r.folio}: {r.tutor}, {formato(r.total)}")
