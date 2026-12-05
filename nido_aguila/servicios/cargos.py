"""Cargos: lo que debe cada jugador (mensualidades, inscripción, uniformes y otros), becas y saldos iniciales.

Reglas de descuento (se guardan en el cargo al generarlo, así cambiar la tabla no altera lo ya cobrado):
- Hermanos: con N hermanos activos se aplica el % de la tabla del 2.º hijo en adelante; el de cuota más
  alta paga completo (empate: el mayor de edad).
- Beca: porcentaje por jugador, con vigencia por meses.
- Beca + hermanos: se aplica solo el mayor, nunca se suman.
Solo se aplican descuentos a los conceptos marcados con «Se le aplican becas y descuento por hermanos».
"""
from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios.ajustes import Concepto, descuento_por_hermanos, leer_descuentos_hermanos, leer_general
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.dinero import formato, porcentaje_de, porcentaje_texto
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import obtener_jugador
from nido_aguila.servicios.tiempo import MESES, ahora, de_iso, hoy, iso
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

ESTADOS = {"pagado": "Pagado", "pendiente": "Pendiente", "abonado": "Con abono", "vencido": "Vencido",
           "cancelado": "Cancelado"}


def _requiere_sesion(por: Sesion | None) -> Sesion:
    if por is None:
        raise ErrorUsuario("Inicia sesión para hacer cambios.")
    return por


# --- Periodos ('AAAA-MM' para mensualidades, 'AAAA' para la inscripción) ----------------------

def periodo_de(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def sumar_meses(periodo: str, n: int) -> str:
    anio, mes = int(periodo[:4]), int(periodo[5:7])
    total = anio * 12 + (mes - 1) + n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def meses(desde: str, hasta: str) -> list[str]:
    lista, p = [], desde
    while p <= hasta:
        lista.append(p)
        p = sumar_meses(p, 1)
    return lista


def periodo_texto(periodo: str | None) -> str:
    """'2026-12' → 'diciembre 2026'; '2026' → '2026'."""
    if not periodo:
        return ""
    if len(periodo) == 4:
        return periodo
    return f"{MESES[int(periodo[5:7]) - 1]} {periodo[:4]}"


def validar_mes(periodo: str) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", periodo or ""):
        raise ErrorUsuario("El mes no es válido.")
    return periodo


def vencimiento_de(con: sqlite3.Connection, periodo: str) -> date:
    """La mensualidad de un mes vence el día configurado en Ajustes."""
    return date(int(periodo[:4]), int(periodo[5:7]), leer_general(con).dia_vencimiento)


# --- Becas ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Beca:
    id: int
    jugador_id: int
    numero: int
    jugador: str
    porcentaje: int          # centésimas
    motivo: str
    desde: str               # 'AAAA-MM'
    hasta: str | None        # último mes con beca; None = sin fecha de fin

    def vigente_en(self, periodo: str) -> bool:
        return self.desde <= periodo and (self.hasta is None or periodo <= self.hasta)

    def estado(self, periodo: str | None = None) -> str:
        periodo = periodo or periodo_de(hoy())
        if self.vigente_en(periodo):
            return "Vigente"
        return "Terminada" if self.hasta and self.hasta < periodo else f"Empieza en {periodo_texto(self.desde)}"


def listar_becas(con: sqlite3.Connection, jugador_id: int | None = None) -> list[Beca]:
    sql = ("SELECT b.*, j.nombre AS jugador, j.numero FROM becas b JOIN jugadores j ON j.id=b.jugador_id"
           + (" WHERE b.jugador_id=?" if jugador_id is not None else "") + " ORDER BY j.nombre, b.desde")
    filas = con.execute(sql, (jugador_id,) if jugador_id is not None else ())
    return [Beca(f["id"], f["jugador_id"], f["numero"], f["jugador"], f["porcentaje"], f["motivo"], f["desde"],
                 f["hasta"]) for f in filas]


def _se_enciman(a_desde: str, a_hasta: str | None, b_desde: str, b_hasta: str | None) -> bool:
    return (a_hasta is None or b_desde <= a_hasta) and (b_hasta is None or a_desde <= b_hasta)


def asignar_beca(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, porcentaje: int, motivo: str,
                 desde: str, hasta: str | None = None) -> int:
    """Una beca por jugador a la vez: si ya tiene una en esos meses, hay que terminarla primero."""
    sesion = requiere_admin(por)
    if not 1 <= porcentaje <= 10000:
        raise ErrorUsuario("El porcentaje de la beca debe ser de 1% a 100%.")
    motivo = " ".join(motivo.split())
    if not motivo:
        raise ErrorUsuario("Escribe el motivo de la beca.")
    validar_mes(desde)
    if hasta is not None and validar_mes(hasta) < desde:
        raise ErrorUsuario("La beca no puede terminar antes de empezar.")
    with transaccion(con):
        j = obtener_jugador(con, jugador_id)
        for otra in listar_becas(con, jugador_id):
            if _se_enciman(desde, hasta, otra.desde, otra.hasta):
                raise ErrorUsuario(f"{j.nombre} ya tiene una beca de {porcentaje_texto(otra.porcentaje)} en esos "
                                   "meses. Termínala antes de asignar otra.")
        nueva = con.execute("INSERT INTO becas (jugador_id, porcentaje, motivo, desde, hasta, creado, creado_por)"
                            " VALUES (?,?,?,?,?,?,?)",
                            (jugador_id, porcentaje, motivo, desde, hasta, ahora(), sesion.id)).lastrowid
        assert nueva is not None
        vigencia = f"desde {periodo_texto(desde)}" + (f" hasta {periodo_texto(hasta)}" if hasta else "")
        registrar(con, sesion, "beca asignada",
                  f"#{j.numero} {j.nombre}: {porcentaje_texto(porcentaje)} {vigencia} ({motivo})")
        return nueva


def terminar_beca(con: sqlite3.Connection, por: Sesion | None, beca_id: int, ultimo_mes: str) -> None:
    sesion = requiere_admin(por)
    validar_mes(ultimo_mes)
    with transaccion(con):
        beca = next((b for b in listar_becas(con) if b.id == beca_id), None)
        if beca is None:
            raise ErrorUsuario("La beca no existe.")
        if ultimo_mes < beca.desde:
            raise ErrorUsuario(f"La beca empieza en {periodo_texto(beca.desde)}: el último mes no puede ser antes.")
        if beca.hasta is not None and ultimo_mes >= beca.hasta:
            raise ErrorUsuario(f"La beca ya termina en {periodo_texto(beca.hasta)}.")
        con.execute("UPDATE becas SET hasta=? WHERE id=?", (ultimo_mes, beca_id))
        registrar(con, sesion, "beca terminada",
                  f"#{beca.numero} {beca.jugador}: último mes {periodo_texto(ultimo_mes)}")


# --- Cálculo de descuentos ------------------------------------------------------------

@dataclass(frozen=True)
class Descuento:
    porcentaje: int          # centésimas
    motivo: str | None


def _elegibles(con: sqlite3.Connection, hasta_alta: str) -> list[sqlite3.Row]:
    """Jugadores activos dados de alta a más tardar en ese periodo ('AAAA-MM' o 'AAAA')."""
    return con.execute(
        "SELECT j.id, j.numero, j.nombre, j.tutor_id, j.fecha_nac, c.nombre AS categoria, c.cuota, c.orden,"
        " t.nombre AS tutor FROM jugadores j JOIN categorias c ON c.id=j.categoria_id"
        " JOIN tutores t ON t.id=j.tutor_id"
        " WHERE j.estatus='activo' AND substr(j.fecha_alta, 1, ?) <= ? ORDER BY c.orden, j.nombre COLLATE NOCASE",
        (len(hasta_alta), hasta_alta)).fetchall()


def calcular_descuentos(con: sqlite3.Connection, filas: list[sqlite3.Row], mes: str) -> dict[int, Descuento]:
    """Descuento de cada jugador en un mes: beca o hermanos, el que sea mayor."""
    tabla = leer_descuentos_hermanos(con)
    becas: dict[int, Beca] = {}
    for b in listar_becas(con):
        if b.vigente_en(mes) and (b.jugador_id not in becas or b.porcentaje > becas[b.jugador_id].porcentaje):
            becas[b.jugador_id] = b
    familias: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for f in filas:
        familias[f["tutor_id"]].append(f)
    resultado: dict[int, Descuento] = {}
    for hijos in familias.values():
        n = len(hijos)
        pct_hermanos = descuento_por_hermanos(tabla, n) if n >= 2 else 0
        # Paga completo el de cuota más alta; si empatan, el mayor de edad.
        completo = min(hijos, key=lambda f: (-f["cuota"], f["fecha_nac"], f["id"]))["id"]
        for f in hijos:
            hermanos = 0 if f["id"] == completo else pct_hermanos
            beca = becas.get(f["id"])
            if beca and beca.porcentaje >= hermanos:
                resultado[f["id"]] = Descuento(beca.porcentaje,
                                               f"Beca {porcentaje_texto(beca.porcentaje)}: {beca.motivo}")
            elif hermanos:
                resultado[f["id"]] = Descuento(hermanos, f"Hermanos {porcentaje_texto(hermanos)} ({n} hermanos)")
            else:
                resultado[f["id"]] = Descuento(0, None)
    return resultado


# --- Generación de mensualidades e inscripciones -----------------------------------------

@dataclass(frozen=True)
class Propuesta:
    """Un cargo que se generaría (o que ya existe, si existente=True)."""
    jugador_id: int
    numero: int
    jugador: str
    categoria: str
    tutor: str
    concepto_id: int
    tipo: str
    periodo: str
    descripcion: str
    importe: int
    porcentaje: int
    descuento: int
    motivo: str | None
    vence: str
    existente: bool

    @property
    def neto(self) -> int:
        return self.importe - self.descuento


def concepto_de_tipo(con: sqlite3.Connection, tipo: str) -> Concepto:
    f = con.execute("SELECT * FROM conceptos WHERE tipo=? AND activo=1 ORDER BY id LIMIT 1", (tipo,)).fetchone()
    if f is None:
        raise ErrorUsuario(f"No hay un concepto activo de tipo {tipo}. Revísalo en Ajustes.")
    return Concepto(f["id"], f["nombre"], f["tipo"], f["precio"], bool(f["aplica_descuentos"]), bool(f["activo"]))


def proponer(con: sqlite3.Connection, tipo: str, periodo: str) -> list[Propuesta]:
    """Lo que se cobraría a cada jugador activo por la mensualidad de un mes o la inscripción de un año."""
    concepto = concepto_de_tipo(con, tipo)
    assert concepto.id is not None
    if tipo == "mensualidad":
        mes = validar_mes(periodo)
        filas = _elegibles(con, mes)
        vence = iso(vencimiento_de(con, mes))
        descripcion = f"{concepto.nombre} {periodo_texto(mes)}"
    elif tipo == "inscripcion":
        if not re.fullmatch(r"\d{4}", periodo or ""):
            raise ErrorUsuario("El año de la inscripción no es válido.")
        if concepto.precio <= 0:
            raise ErrorUsuario("La inscripción no tiene precio. Ponlo en Ajustes → Conceptos de cobro.")
        actual = periodo_de(hoy())
        mes = actual if actual[:4] == periodo else f"{periodo}-01"
        filas = _elegibles(con, periodo)
        vence = iso(hoy())
        descripcion = f"{concepto.nombre} {periodo}"
    else:
        raise ErrorUsuario("Solo se generan mensualidades e inscripciones; lo demás se agrega por jugador.")
    existentes = {f[0] for f in con.execute(
        "SELECT jugador_id FROM cargos WHERE concepto_id=? AND periodo=? AND cancelado=0", (concepto.id, periodo))}
    descuentos = calcular_descuentos(con, filas, mes) if concepto.aplica_descuentos else {}
    propuestas = []
    for f in filas:
        importe = f["cuota"] if tipo == "mensualidad" else concepto.precio
        if importe <= 0:
            continue
        d = descuentos.get(f["id"], Descuento(0, None))
        propuestas.append(Propuesta(f["id"], f["numero"], f["nombre"], f["categoria"], f["tutor"], concepto.id, tipo,
                                    periodo, descripcion, importe, d.porcentaje, porcentaje_de(importe, d.porcentaje),
                                    d.motivo, vence, f["id"] in existentes))
    return propuestas


def _insertar(con: sqlite3.Connection, sesion: Sesion, p: Propuesta, pagado_previo: int = 0) -> int:
    nuevo = con.execute(
        "INSERT INTO cargos (jugador_id, concepto_id, periodo, descripcion, importe, descuento, motivo_descuento,"
        " pagado_previo, vence, creado, creado_por) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (p.jugador_id, p.concepto_id, p.periodo, p.descripcion, p.importe, p.descuento, p.motivo, pagado_previo,
         p.vence, ahora(), sesion.id)).lastrowid
    assert nuevo is not None
    return nuevo


def generar(con: sqlite3.Connection, por: Sesion | None, tipo: str, periodo: str) -> int:
    """Crea los cargos que faltan (los que ya existen no se tocan). Devuelve cuántos se crearon."""
    sesion = _requiere_sesion(por)
    siguiente = sumar_meses(periodo_de(hoy()), 1)
    if tipo == "mensualidad" and periodo > siguiente:
        raise ErrorUsuario(f"Solo se pueden generar mensualidades hasta {periodo_texto(siguiente)}.")
    if tipo == "inscripcion" and periodo > str(hoy().year + 1):
        raise ErrorUsuario(f"Solo se pueden generar inscripciones hasta {hoy().year + 1}.")
    with transaccion(con):
        nuevas = [p for p in proponer(con, tipo, periodo) if not p.existente]
        for p in nuevas:
            _insertar(con, sesion, p)
        if nuevas:
            que = "mensualidades" if tipo == "mensualidad" else "inscripciones"
            registrar(con, sesion, f"generación de {que}",
                      f"{periodo_texto(periodo)}: {len(nuevas)} cargos por {formato(sum(p.neto for p in nuevas))}")
        return len(nuevas)


# --- Cargos y estado de cuenta ----------------------------------------------------------

@dataclass(frozen=True)
class Cargo:
    id: int
    jugador_id: int
    numero: int
    jugador: str
    concepto: str
    tipo: str
    periodo: str | None
    descripcion: str
    importe: int
    descuento: int
    motivo_descuento: str | None
    pagado_previo: int       # saldos iniciales: lo que ya se había pagado antes del sistema
    pagado: int              # pagos con folio que no están cancelados
    vence: str | None
    cancelado: bool
    motivo_cancelacion: str | None
    tutor_id: int = 0

    @property
    def neto(self) -> int:
        return self.importe - self.descuento

    @property
    def abonado(self) -> int:
        return self.pagado_previo + self.pagado

    @property
    def saldo(self) -> int:
        return 0 if self.cancelado else max(0, self.neto - self.abonado)

    def estado(self, al: date | None = None) -> str:
        if self.cancelado:
            return "cancelado"
        if self.saldo == 0:
            return "pagado"
        if self.vence and de_iso(self.vence) < (al or hoy()):
            return "vencido"
        return "abonado" if self.abonado else "pendiente"


_SQL_CARGOS = """
SELECT c.*, j.nombre AS jugador, j.numero, j.tutor_id, co.nombre AS concepto, co.tipo,
       COALESCE((SELECT SUM(a.monto) FROM aplicaciones a JOIN pagos p ON p.id=a.pago_id
                 WHERE a.cargo_id=c.id AND p.cancelado=0), 0) AS pagado
FROM cargos c JOIN jugadores j ON j.id=c.jugador_id JOIN conceptos co ON co.id=c.concepto_id
"""


def _cargo(f: sqlite3.Row) -> Cargo:
    return Cargo(f["id"], f["jugador_id"], f["numero"], f["jugador"], f["concepto"], f["tipo"], f["periodo"],
                 f["descripcion"], f["importe"], f["descuento"], f["motivo_descuento"], f["pagado_previo"],
                 f["pagado"], f["vence"], bool(f["cancelado"]), f["motivo_cancelacion"], f["tutor_id"])


def _listar(con: sqlite3.Connection, donde: str, valor: int, incluir_cancelados: bool) -> list[Cargo]:
    sql = _SQL_CARGOS + f" WHERE {donde}=?" + ("" if incluir_cancelados else " AND c.cancelado=0")
    sql += " ORDER BY COALESCE(c.vence, substr(c.creado, 1, 10)), j.nombre, c.id"
    return [_cargo(f) for f in con.execute(sql, (valor,))]


def cargos_de_tutor(con: sqlite3.Connection, tutor_id: int, incluir_cancelados: bool = False) -> list[Cargo]:
    return _listar(con, "j.tutor_id", tutor_id, incluir_cancelados)


def cargos_de_jugador(con: sqlite3.Connection, jugador_id: int, incluir_cancelados: bool = False) -> list[Cargo]:
    return _listar(con, "c.jugador_id", jugador_id, incluir_cancelados)


def cargos_vigentes(con: sqlite3.Connection) -> list[Cargo]:
    """Todos los cargos sin cancelar (para el inicio y los reportes)."""
    return [_cargo(f) for f in con.execute(_SQL_CARGOS + " WHERE c.cancelado=0 ORDER BY c.vence, c.id")]


def obtener_cargo(con: sqlite3.Connection, cargo_id: int) -> Cargo:
    f = con.execute(_SQL_CARGOS + " WHERE c.id=?", (cargo_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("El cargo no existe.")
    return _cargo(f)


def total_saldo(cargos: list[Cargo]) -> int:
    return sum(c.saldo for c in cargos)


def agregar_cargo(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, concepto_id: int, importe: int,
                  detalle: str = "", vence: date | None = None, anio: int | None = None) -> int:
    """Cargo de inscripción u otro concepto a un jugador. Las mensualidades se generan por mes y los
    uniformes se piden en la sección Uniformes."""
    sesion = _requiere_sesion(por)
    if importe <= 0:
        raise ErrorUsuario("Escribe el importe del cargo.")
    with transaccion(con):
        return crear_cargo(con, sesion, jugador_id, concepto_id, importe, detalle, vence, anio)


def crear_cargo(con: sqlite3.Connection, sesion: Sesion, jugador_id: int, concepto_id: int, importe: int,
                detalle: str = "", vence: date | None = None, anio: int | None = None,
                uniforme: bool = False) -> int:
    """El cargo de `agregar_cargo`, dentro de una transacción ya abierta. `uniforme` lo usan los pedidos."""
    detalle = " ".join(detalle.split())
    j = obtener_jugador(con, jugador_id)
    f = con.execute("SELECT * FROM conceptos WHERE id=?", (concepto_id,)).fetchone()
    if f is None or not f["activo"]:
        raise ErrorUsuario("El concepto no existe o está desactivado.")
    if f["tipo"] == "mensualidad":
        raise ErrorUsuario("Las mensualidades se generan en la pestaña «Generar cargos».")
    if (f["tipo"] == "uniforme") != uniforme:
        raise ErrorUsuario("Los uniformes se piden en la sección Uniformes (con talla y entrega)." if not uniforme
                           else "Elige una prenda de uniforme.")
    periodo = str(anio or hoy().year) if f["tipo"] == "inscripcion" else None
    descripcion = f["nombre"] + (f" {periodo}" if periodo else "") + (f" — {detalle}" if detalle else "")
    d = Descuento(0, None)
    if f["aplica_descuentos"]:
        mes = periodo_de(hoy())
        d = calcular_descuentos(con, _elegibles(con, mes), mes).get(jugador_id, d)
    p = Propuesta(jugador_id, j.numero, j.nombre, "", "", concepto_id, f["tipo"], periodo or "", descripcion,
                  importe, d.porcentaje, porcentaje_de(importe, d.porcentaje), d.motivo, iso(vence or hoy()),
                  False)
    try:
        nuevo = con.execute(
            "INSERT INTO cargos (jugador_id, concepto_id, periodo, descripcion, importe, descuento,"
            " motivo_descuento, vence, creado, creado_por) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (jugador_id, concepto_id, periodo, descripcion, importe, p.descuento, p.motivo, p.vence, ahora(),
             sesion.id)).lastrowid
    except sqlite3.IntegrityError:
        raise ErrorUsuario(f"{j.nombre} ya tiene el cargo de {descripcion}.") from None
    assert nuevo is not None
    registrar(con, sesion, "cargo agregado", f"#{j.numero} {j.nombre}: {descripcion}, {formato(p.neto)}")
    return nuevo


def cancelar_cargo(con: sqlite3.Connection, por: Sesion | None, cargo_id: int, motivo: str) -> None:
    """Solo administradores. Un cargo con pagos aplicados no se cancela: primero se cancela el recibo."""
    sesion = requiere_admin(por)
    motivo = " ".join(motivo.split())
    if not motivo:
        raise ErrorUsuario("Escribe el motivo de la cancelación.")
    with transaccion(con):
        c = obtener_cargo(con, cargo_id)
        if c.cancelado:
            raise ErrorUsuario("Ese cargo ya estaba cancelado.")
        if c.pagado:
            raise ErrorUsuario(f"El cargo tiene pagos con recibo por {formato(c.pagado)}. "
                               "Primero cancela esos recibos.")
        con.execute("UPDATE cargos SET cancelado=1, motivo_cancelacion=?, fecha_cancelacion=?, cancelado_por=?"
                    " WHERE id=?", (motivo, ahora(), sesion.id, cargo_id))
        registrar(con, sesion, "cancelación de cargo",
                  f"#{c.numero} {c.jugador}: {c.descripcion}, {formato(c.neto)} ({motivo})")


# --- Saldos iniciales (parte 11) --------------------------------------------------------

@dataclass(frozen=True)
class SaldoInicial:
    tipo: str        # 'mensualidad' o 'inscripcion'
    periodo: str
    pagado: int      # centavos que ya había pagado antes de usar el sistema (0 = lo debe completo)


def propuestas_saldos(con: sqlite3.Connection, jugador_id: int) -> list[Propuesta]:
    """Los meses del año (desde su alta hasta el mes actual) y la inscripción del año, para capturar qué pagó."""
    j = obtener_jugador(con, jugador_id)
    if j.estatus != "activo":
        raise ErrorUsuario(f"{j.nombre} está dado de baja.")
    actual = periodo_de(hoy())
    desde = max(f"{actual[:4]}-01", j.fecha_alta[:7])
    lista: list[Propuesta] = []
    for mes in meses(desde, actual):
        lista.extend(p for p in proponer(con, "mensualidad", mes) if p.jugador_id == jugador_id)
    try:
        lista.extend(p for p in proponer(con, "inscripcion", actual[:4]) if p.jugador_id == jugador_id)
    except ErrorUsuario:
        pass   # sin inscripción con precio
    return lista


def capturar_saldos(con: sqlite3.Connection, por: Sesion | None, jugador_id: int,
                    filas: list[SaldoInicial]) -> int:
    """Crea los cargos de los meses capturados con lo que ya se había pagado. Solo administradores."""
    sesion = requiere_admin(por)
    if not filas:
        raise ErrorUsuario("No hay nada que guardar.")
    with transaccion(con):
        j = obtener_jugador(con, jugador_id)
        posibles = {(p.tipo, p.periodo): p for p in propuestas_saldos(con, jugador_id)}
        pagado_total = debe_total = 0
        for fila in filas:
            p = posibles.get((fila.tipo, fila.periodo))
            if p is None:
                raise ErrorUsuario(f"{periodo_texto(fila.periodo)} no se puede capturar para {j.nombre}.")
            if p.existente:
                raise ErrorUsuario(f"{j.nombre} ya tiene el cargo de {p.descripcion}.")
            if not 0 <= fila.pagado <= p.neto:
                raise ErrorUsuario(f"{p.descripcion}: lo pagado debe ser de $0.00 a {formato(p.neto)}.")
            _insertar(con, sesion, p, fila.pagado)
            pagado_total += fila.pagado
            debe_total += p.neto - fila.pagado
        registrar(con, sesion, "saldos iniciales",
                  f"#{j.numero} {j.nombre}: {len(filas)} cargos, ya pagado {formato(pagado_total)}, "
                  f"debe {formato(debe_total)}")
        return len(filas)
