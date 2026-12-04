"""Ficha médica del jugador y certificado médico.

Son datos sensibles de menores (LFPDPPP): solo los administradores los ven o cambian, cada
consulta queda en la bitácora y no se capturan sin el consentimiento firmado del tutor.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import obtener_jugador, obtener_tutor
from nido_aguila.servicios.tiempo import ahora, de_iso, fecha_corta, hoy, iso
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

TIPOS_SANGRE = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"]
SERVICIOS_MEDICOS = ["IMSS", "ISSSTE", "Seguro de gastos médicos", "Ninguno"]
DIAS_ALERTA_CERTIFICADO = 30


@dataclass(frozen=True)
class Ficha:
    tipo_sangre: str = ""
    alergias: str = ""
    padecimientos: str = ""
    medicamentos: str = ""
    servicio_medico: str = ""
    notas: str = ""
    certificado_fecha: str | None = None   # 'AAAA-MM-DD' en que se expidió
    certificado_vence: str | None = None

    @property
    def vacia(self) -> bool:
        return self == Ficha()


@dataclass(frozen=True)
class EstadoCertificado:
    clave: str       # 'sin', 'vencido', 'por_vencer', 'vigente'
    texto: str


def estado_certificado(vence: str | None, al: date | None = None) -> EstadoCertificado:
    al = al or hoy()
    if not vence:
        return EstadoCertificado("sin", "Sin certificado")
    dias = (de_iso(vence) - al).days
    if dias < 0:
        return EstadoCertificado("vencido", f"Vencido el {fecha_corta(vence)}")
    if dias <= DIAS_ALERTA_CERTIFICADO:
        cuando = "hoy" if dias == 0 else ("mañana" if dias == 1 else f"en {dias} días")
        return EstadoCertificado("por_vencer", f"Vence {cuando}")
    return EstadoCertificado("vigente", f"Vigente al {fecha_corta(vence)}")


def tiene_consentimiento(con: sqlite3.Connection, jugador_id: int) -> bool:
    j = obtener_jugador(con, jugador_id)
    return obtener_tutor(con, j.tutor_id).consentimiento_fecha is not None


def leer_ficha(con: sqlite3.Connection, por: Sesion | None, jugador_id: int) -> Ficha:
    """Devuelve la ficha (vacía si no tiene) y deja la consulta en la bitácora."""
    requiere_admin(por)
    j = obtener_jugador(con, jugador_id)
    f = con.execute("SELECT * FROM fichas_medicas WHERE jugador_id=?", (jugador_id,)).fetchone()
    with transaccion(con):
        registrar(con, por, "consulta de ficha médica", f"#{j.numero} {j.nombre}")
    if f is None:
        return Ficha()
    return Ficha(f["tipo_sangre"] or "", f["alergias"] or "", f["padecimientos"] or "", f["medicamentos"] or "",
                 f["servicio_medico"] or "", f["notas"] or "", f["certificado_fecha"], f["certificado_vence"])


def _texto(valor: str) -> str | None:
    return valor.strip() or None


def guardar_ficha(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, ficha: Ficha) -> None:
    sesion = requiere_admin(por)
    if ficha.tipo_sangre and ficha.tipo_sangre not in TIPOS_SANGRE:
        raise ErrorUsuario("Elige un tipo de sangre de la lista (o déjalo vacío si no se sabe).")
    expedido = de_iso(ficha.certificado_fecha) if ficha.certificado_fecha else None
    vence = de_iso(ficha.certificado_vence) if ficha.certificado_vence else None
    if (expedido is None) != (vence is None):
        raise ErrorUsuario("Del certificado médico escribe las dos fechas: cuándo se expidió y cuándo vence.")
    if expedido and vence:
        if expedido > hoy():
            raise ErrorUsuario("La fecha del certificado no puede ser futura.")
        if vence <= expedido:
            raise ErrorUsuario("El certificado debe vencer después de la fecha en que se expidió.")
    with transaccion(con):
        j = obtener_jugador(con, jugador_id)
        if not tiene_consentimiento(con, jugador_id):
            raise ErrorUsuario("El tutor todavía no firma el aviso de privacidad. Regístralo en los datos del "
                               "tutor antes de capturar la ficha médica.")
        con.execute(
            "INSERT INTO fichas_medicas (jugador_id, tipo_sangre, alergias, padecimientos, medicamentos,"
            " servicio_medico, notas, certificado_fecha, certificado_vence, actualizado, actualizado_por)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (jugador_id) DO UPDATE SET"
            " tipo_sangre=excluded.tipo_sangre, alergias=excluded.alergias, padecimientos=excluded.padecimientos,"
            " medicamentos=excluded.medicamentos, servicio_medico=excluded.servicio_medico, notas=excluded.notas,"
            " certificado_fecha=excluded.certificado_fecha, certificado_vence=excluded.certificado_vence,"
            " actualizado=excluded.actualizado, actualizado_por=excluded.actualizado_por",
            (jugador_id, _texto(ficha.tipo_sangre), _texto(ficha.alergias), _texto(ficha.padecimientos),
             _texto(ficha.medicamentos), _texto(ficha.servicio_medico), _texto(ficha.notas),
             iso(expedido) if expedido else None, iso(vence) if vence else None, ahora(), sesion.id))
        registrar(con, sesion, "cambio de ficha médica", f"#{j.numero} {j.nombre}")


def vencimientos_certificado(con: sqlite3.Connection, por: Sesion | None) -> dict[int, str | None]:
    """Fecha de vencimiento del certificado de cada jugador activo (None = no ha entregado).

    Solo la fecha, sin datos de salud: sirve para la alerta en la lista de jugadores y el inicio.
    """
    requiere_admin(por)
    filas = con.execute("SELECT j.id, f.certificado_vence FROM jugadores j"
                        " LEFT JOIN fichas_medicas f ON f.jugador_id=j.id WHERE j.estatus='activo'")
    return {f[0]: f[1] for f in filas}
