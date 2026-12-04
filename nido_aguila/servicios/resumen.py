"""Resumen de la pantalla de inicio: cobrado y pendiente, avance por categoría, vencimientos y adeudos.

Los saldos salen de `cargos.Cargo.saldo`; lo cobrado, de los recibos vigentes (los saldos iniciales no
son cobros: no tienen folio).
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.jugadores import buscar_jugadores
from nido_aguila.servicios.tiempo import de_iso, hoy, iso


@dataclass(frozen=True)
class Tarjetas:
    cobrado_hoy: int
    recibos_hoy: int
    cobrado_mes: int
    recibos_mes: int
    esperado_mes: int      # neto de los cargos que vencen este mes
    abonado_mes: int       # lo pagado de esos cargos (con recibo o saldo inicial)
    vencido: int           # saldo de lo que ya venció
    familias_vencidas: int
    jugadores_activos: int
    faltan_generar: int    # mensualidades del mes que todavía no se generan

    @property
    def pendiente_mes(self) -> int:
        return self.esperado_mes - self.abonado_mes

    @property
    def avance_mes(self) -> int:
        """Porcentaje entero de lo cobrado de los cargos del mes."""
        return round(self.abonado_mes * 100 / self.esperado_mes) if self.esperado_mes else 0


@dataclass(frozen=True)
class AvanceCategoria:
    categoria: str
    jugadores: int         # jugadores con mensualidad del mes
    pagados: int           # de esos, cuántos ya no deben nada del mes
    neto: int
    abonado: int

    @property
    def avance(self) -> int:
        return round(self.abonado * 100 / self.neto) if self.neto else 100


@dataclass(frozen=True)
class AdeudoFamilia:
    tutor_id: int
    tutor: str
    telefono: str
    hijos: list[str]
    saldo: int
    cargos: int
    desde: date            # la fecha de vencimiento más antigua de esos cargos


def _mes(al: date) -> tuple[str, str]:
    """Primer día del mes y primer día del siguiente, en ISO."""
    inicio = al.replace(day=1)
    siguiente = (inicio + timedelta(days=32)).replace(day=1)
    return iso(inicio), iso(siguiente)


def _cobrado(con: sqlite3.Connection, desde: str, hasta: str) -> tuple[int, int]:
    f = con.execute("SELECT COALESCE(SUM(total), 0), COUNT(*) FROM pagos"
                    " WHERE cancelado=0 AND fecha >= ? AND fecha < ?", (desde, hasta)).fetchone()
    return f[0], f[1]


def _vence(c: cg.Cargo) -> date | None:
    return de_iso(c.vence) if c.vence else None


def tarjetas(con: sqlite3.Connection, al: date | None = None) -> Tarjetas:
    al = al or hoy()
    inicio, siguiente = _mes(al)
    cobrado_hoy, recibos_hoy = _cobrado(con, iso(al), iso(al + timedelta(days=1)))
    cobrado_mes, recibos_mes = _cobrado(con, inicio, siguiente)
    todos = cg.cargos_vigentes(con)
    del_mes = [c for c in todos if c.vence and inicio <= c.vence < siguiente]
    vencidos = [c for c in todos if c.saldo and (v := _vence(c)) and v < al]
    activos = con.execute("SELECT COUNT(*) FROM jugadores WHERE estatus='activo'").fetchone()[0]
    faltan = sum(1 for p in cg.proponer(con, "mensualidad", cg.periodo_de(al)) if not p.existente)
    return Tarjetas(cobrado_hoy, recibos_hoy, cobrado_mes, recibos_mes,
                    sum(c.neto for c in del_mes), sum(min(c.abonado, c.neto) for c in del_mes),
                    sum(c.saldo for c in vencidos), len({c.tutor_id for c in vencidos}), activos, faltan)


def avance_por_categoria(con: sqlite3.Connection, periodo: str) -> list[AvanceCategoria]:
    """Mensualidades del mes por categoría actual del jugador, en el orden de las categorías."""
    categoria = {f.jugador.id: f.categoria for f in buscar_jugadores(con, estatus=None)}
    orden = [n for n, in con.execute("SELECT nombre FROM categorias ORDER BY orden, nombre")]
    grupos: dict[str, list[cg.Cargo]] = defaultdict(list)
    for c in cg.cargos_vigentes(con):
        if c.tipo == "mensualidad" and c.periodo == periodo:
            grupos[categoria.get(c.jugador_id, "")].append(c)
    return [AvanceCategoria(nombre, len(grupos[nombre]), sum(1 for c in grupos[nombre] if c.saldo == 0),
                            sum(c.neto for c in grupos[nombre]),
                            sum(min(c.abonado, c.neto) for c in grupos[nombre]))
            for nombre in orden if grupos.get(nombre)]


def _por_familia(con: sqlite3.Connection, lista: list[cg.Cargo]) -> list[AdeudoFamilia]:
    tutores = {f["id"]: f for f in con.execute("SELECT id, nombre, telefono FROM tutores")}
    grupos: dict[int, list[cg.Cargo]] = defaultdict(list)
    for c in lista:
        grupos[c.tutor_id].append(c)
    resultado = []
    for tutor_id, suyos in grupos.items():
        fechas = [v for c in suyos if (v := _vence(c))]
        hijos = list(dict.fromkeys(c.jugador for c in suyos))
        t = tutores[tutor_id]
        resultado.append(AdeudoFamilia(tutor_id, t["nombre"], t["telefono"], hijos, sum(c.saldo for c in suyos),
                                       len(suyos), min(fechas)))
    return resultado


def cargos_vencidos(con: sqlite3.Connection, al: date) -> list[cg.Cargo]:
    """Cargos con saldo cuya fecha de vencimiento ya pasó."""
    return [c for c in cg.cargos_vigentes(con) if c.saldo and (v := _vence(c)) and v < al]


def cargos_por_vencer(con: sqlite3.Connection, al: date, dias: int) -> list[cg.Cargo]:
    """Cargos con saldo que vencen de `al` a `dias` días después (los dos incluidos)."""
    limite = al + timedelta(days=dias)
    return [c for c in cg.cargos_vigentes(con) if c.saldo and (v := _vence(c)) and al <= v <= limite]


def adeudos_vencidos(con: sqlite3.Connection, al: date | None = None) -> list[AdeudoFamilia]:
    """Familias con algo vencido, de la que más debe a la que menos."""
    vencidos = cargos_vencidos(con, al or hoy())
    return sorted(_por_familia(con, vencidos), key=lambda a: (-a.saldo, a.tutor))


def proximos_vencimientos(con: sqlite3.Connection, al: date | None = None,
                          dias: int | None = None) -> list[AdeudoFamilia]:
    """Familias con cargos que vencen de hoy a `dias` días (por omisión, los días de aviso de Ajustes)."""
    al = al or hoy()
    dias = leer_general(con).dias_aviso if dias is None else dias
    proximos = cargos_por_vencer(con, al, dias)
    return sorted(_por_familia(con, proximos), key=lambda a: (a.desde, a.tutor))
