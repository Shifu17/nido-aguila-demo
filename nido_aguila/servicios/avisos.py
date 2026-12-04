"""Avisos por WhatsApp: recordatorio antes del vencimiento y aviso de adeudo vencido.

El programa no manda mensajes por su cuenta (WhatsApp no lo permite sin un servicio de pago): arma el
texto con la plantilla del club y abre WhatsApp (`wa.me`) con el mensaje listo para que quien cobra lo
revise y lo envíe. Cada aviso que se abre queda en la tabla `avisos`, así se sabe a quién ya se avisó.
"""
from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import quote

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import resumen
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import ahora, de_iso, fecha_corta, fecha_larga, hoy, iso
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

TIPOS = {"recordatorio": "Recordatorio de pago", "adeudo": "Adeudo vencido"}
REPETIR_ADEUDO_DIAS = 7     # un adeudo se vuelve a avisar después de una semana
LARGO_MAXIMO = 1500         # caracteres de una plantilla

VARIABLES = {
    "tutor": "Nombre completo del tutor",
    "nombre": "Primer nombre del tutor",
    "club": "Nombre del club",
    "hijos": "Hijos con pagos pendientes (Luis y Sofía)",
    "detalle": "Un renglón por concepto con lo que falta pagar",
    "total": "Total a pagar",
    "vence": "Fecha de vencimiento (en el adeudo, la más antigua)",
    "telefono_club": "Teléfono del club (de Ajustes)",
}

PLANTILLAS_BASE = {
    "recordatorio": (
        "Hola, {tutor}. Le saludamos de {club}.\n\n"
        "Le recordamos que el {vence} vence el pago de:\n{detalle}\n\n"
        "Total: *{total}*\n\n"
        "Si ya lo realizó, no haga caso de este mensaje. ¡Gracias!"),
    "adeudo": (
        "Hola, {tutor}. Le saludamos de {club}.\n\n"
        "Según nuestros registros, tiene pagos vencidos desde el {vence}:\n{detalle}\n\n"
        "Total pendiente: *{total}*\n\n"
        "Le pedimos ponerse al corriente. Si ya pagó, por favor envíenos su comprobante para "
        "revisarlo. ¡Gracias!"),
}

_VARIABLE = re.compile(r"\{(\w*)\}")


@dataclass(frozen=True)
class Aviso:
    """Lo que hay que avisarle a una familia: sus cargos con saldo de un tipo de aviso."""
    tipo: str
    tutor_id: int
    tutor: str
    telefono: str
    cargos: tuple[cg.Cargo, ...]
    ultimo: str | None = None      # fecha y hora del último aviso de este tipo
    ya_avisado: bool = False       # ya se le avisó de esto (ver `pendientes`)

    @property
    def total(self) -> int:
        return sum(c.saldo for c in self.cargos)

    @property
    def vence(self) -> date:
        return min(de_iso(c.vence) for c in self.cargos if c.vence)

    @property
    def hijos(self) -> list[str]:
        return sorted({c.jugador for c in self.cargos})


@dataclass(frozen=True)
class AvisoEnviado:
    id: int
    fecha: str
    tipo: str
    tutor_id: int
    tutor: str
    telefono: str
    total: int
    mensaje: str
    usuario: str


# --- Plantillas ------------------------------------------------------------------------------

def _validar_tipo(tipo: str) -> str:
    if tipo not in TIPOS:
        raise ErrorUsuario("Tipo de aviso no válido.")
    return tipo


def leer_plantillas(con: sqlite3.Connection) -> dict[str, str]:
    guardadas = {f["clave"]: f["valor"] for f in con.execute(
        "SELECT clave, valor FROM ajustes WHERE clave LIKE 'plantilla_%'")}
    return {tipo: guardadas.get(f"plantilla_{tipo}", base) for tipo, base in PLANTILLAS_BASE.items()}


def validar_plantilla(texto: str) -> str:
    """Quita los espacios de las orillas; revisa que solo use variables conocidas y que sus llaves cierren."""
    texto = texto.strip()
    if not texto:
        raise ErrorUsuario("Escribe el texto del mensaje.")
    if len(texto) > LARGO_MAXIMO:
        raise ErrorUsuario(f"El mensaje es muy largo ({len(texto)} letras); el máximo es {LARGO_MAXIMO}.")
    desconocidas = [m.group(0) for m in _VARIABLE.finditer(texto) if m.group(1) not in VARIABLES]
    if desconocidas:
        validas = ", ".join("{" + v + "}" for v in VARIABLES)
        raise ErrorUsuario(f"No existe la variable {desconocidas[0]}. Las que se pueden usar son: {validas}.")
    if "{" in _VARIABLE.sub("", texto) or "}" in _VARIABLE.sub("", texto):
        raise ErrorUsuario("Hay una llave { o } sin cerrar. Las variables se escriben así: {tutor}.")
    return texto


def guardar_plantilla(con: sqlite3.Connection, por: Sesion | None, tipo: str, texto: str) -> str:
    requiere_admin(por)
    _validar_tipo(tipo)
    texto = validar_plantilla(texto)
    with transaccion(con):
        con.execute("INSERT INTO ajustes (clave, valor) VALUES (?,?) "
                    "ON CONFLICT (clave) DO UPDATE SET valor=excluded.valor", (f"plantilla_{tipo}", texto))
        registrar(con, por, "plantilla de aviso", TIPOS[tipo])
    return texto


def rellenar(plantilla: str, valores: dict[str, str]) -> str:
    return _VARIABLE.sub(lambda m: valores.get(m.group(1), m.group(0)), plantilla)


# --- Mensaje y enlace ---------------------------------------------------------------------------

def _lista(nombres: list[str]) -> str:
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _primer_nombre(nombre: str) -> str:
    return nombre.split()[0] if nombre.split() else nombre


def detalle(a: Aviso) -> str:
    """Un renglón por cargo: «• Mensualidad diciembre 2026 (Luis): $540.00». Con varias fechas, la de cada uno."""
    fechas = {c.vence for c in a.cargos}
    palabra = "venció" if a.tipo == "adeudo" else "vence"
    renglones = []
    for c in sorted(a.cargos, key=lambda c: (c.vence or "", c.jugador)):
        texto = f"• {c.descripcion} ({_primer_nombre(c.jugador)}): {formato(c.saldo)}"
        if len(fechas) > 1 and c.vence:
            texto += f", {palabra} el {fecha_corta(c.vence)}"
        renglones.append(texto)
    return "\n".join(renglones)


def valores(con: sqlite3.Connection, a: Aviso) -> dict[str, str]:
    club = leer_general(con)
    return {"tutor": a.tutor, "nombre": _primer_nombre(a.tutor), "club": club.club_nombre,
            "hijos": _lista([_primer_nombre(h) for h in a.hijos]), "detalle": detalle(a),
            "total": formato(a.total), "vence": fecha_larga(a.vence), "telefono_club": club.telefono}


def mensaje(con: sqlite3.Connection, a: Aviso, plantilla: str | None = None) -> str:
    plantilla = leer_plantillas(con)[a.tipo] if plantilla is None else plantilla
    return rellenar(plantilla, valores(con, a))


def ejemplo(con: sqlite3.Connection, tipo: str, plantilla: str) -> str:
    """El mensaje con una familia inventada, para ver cómo queda una plantilla antes de guardarla."""
    al = hoy()
    vence = al - timedelta(days=24) if tipo == "adeudo" else al + timedelta(days=3)
    periodo = cg.periodo_de(vence)
    cargos = tuple(cg.Cargo(0, 0, 0, nombre, "Mensualidad", "mensualidad", periodo,
                            f"Mensualidad {cg.periodo_texto(periodo)}", importe, 0, None, 0, 0, iso(vence), False, None)
                   for nombre, importe in (("Luis López", 54000), ("Sofía López", 60000)))
    return rellenar(plantilla, valores(con, Aviso(tipo, 0, "Ana López Martínez", "8441234567", cargos)))


def enlace(telefono: str, texto: str) -> str:
    """Enlace que abre WhatsApp con el mensaje escrito para ese número de México."""
    digitos = re.sub(r"\D", "", telefono or "")
    if len(digitos) != 10:
        raise ErrorUsuario("El teléfono del tutor no tiene 10 dígitos; corrígelo en Jugadores → Tutores.")
    return f"https://wa.me/52{digitos}?text={quote(texto, safe='')}"


# --- Quién recibe aviso --------------------------------------------------------------------------

def _ultimos(con: sqlite3.Connection, tipo: str) -> dict[int, str]:
    return {f[0]: f[1] for f in con.execute(
        "SELECT tutor_id, MAX(fecha) FROM avisos WHERE tipo=? GROUP BY tutor_id", (tipo,))}


def pendientes(con: sqlite3.Connection, tipo: str, al: date | None = None,
               dias: int | None = None) -> list[Aviso]:
    """Familias a las que les toca el aviso, con sus cargos.

    - recordatorio: cargos con saldo que vencen de hoy a `dias` días (por omisión, los de Ajustes). Ya se le
      avisó si el último recordatorio es de la ventana de aviso del vencimiento más próximo o posterior.
    - adeudo: cargos con saldo ya vencidos. Ya se le avisó si fue en los últimos 7 días.
    """
    _validar_tipo(tipo)
    al = al or hoy()
    if tipo == "recordatorio":
        dias = leer_general(con).dias_aviso if dias is None else dias
        lista = resumen.cargos_por_vencer(con, al, dias)
    else:
        lista = resumen.cargos_vencidos(con, al)
    grupos: dict[int, list[cg.Cargo]] = defaultdict(list)
    for c in lista:
        grupos[c.tutor_id].append(c)
    tutores = {f["id"]: f for f in con.execute("SELECT id, nombre, telefono FROM tutores")}
    ultimos = _ultimos(con, tipo)
    resultado = []
    for tutor_id, suyos in grupos.items():
        a = Aviso(tipo, tutor_id, tutores[tutor_id]["nombre"], tutores[tutor_id]["telefono"], tuple(suyos))
        ultimo = ultimos.get(tutor_id)
        if ultimo:
            desde = a.vence - timedelta(days=dias or 0) if tipo == "recordatorio" \
                else al - timedelta(days=REPETIR_ADEUDO_DIAS - 1)
            a = Aviso(tipo, a.tutor_id, a.tutor, a.telefono, a.cargos, ultimo, de_iso(ultimo) >= desde)
        resultado.append(a)
    if tipo == "adeudo":
        return sorted(resultado, key=lambda a: (-a.total, a.tutor))
    return sorted(resultado, key=lambda a: (a.vence, a.tutor))


def aviso_de(con: sqlite3.Connection, tipo: str, tutor_id: int, al: date | None = None) -> Aviso | None:
    return next((a for a in pendientes(con, tipo, al) if a.tutor_id == tutor_id), None)


def registrar_aviso(con: sqlite3.Connection, por: Sesion | None, a: Aviso, texto: str) -> int:
    """Anota que se abrió WhatsApp con el mensaje para esa familia (lo que se envió de verdad no se puede saber)."""
    if por is None:
        raise ErrorUsuario("Inicia sesión para enviar avisos.")
    _validar_tipo(a.tipo)
    if not texto.strip():
        raise ErrorUsuario("El mensaje está vacío.")
    with transaccion(con):
        return con.execute(
            "INSERT INTO avisos (fecha, tutor_id, tipo, telefono, total, mensaje, usuario_id) VALUES (?,?,?,?,?,?,?)",
            (ahora(), a.tutor_id, a.tipo, a.telefono, a.total, texto.strip(), por.id)).lastrowid or 0


def historial(con: sqlite3.Connection, desde: date | None = None, hasta: date | None = None,
              tutor_id: int | None = None) -> list[AvisoEnviado]:
    """Avisos abiertos, del más nuevo al más viejo."""
    donde, params = [], []
    if desde:
        donde.append("a.fecha >= ?")
        params.append(iso(desde))
    if hasta:
        donde.append("a.fecha < ?")
        params.append(iso(hasta + timedelta(days=1)))
    if tutor_id:
        donde.append("a.tutor_id = ?")
        params.append(tutor_id)
    sql = ("SELECT a.*, t.nombre AS tutor, COALESCE(u.nombre, '') AS quien FROM avisos a"
           " JOIN tutores t ON t.id = a.tutor_id LEFT JOIN usuarios u ON u.id = a.usuario_id"
           + (" WHERE " + " AND ".join(donde) if donde else "") + " ORDER BY a.fecha DESC, a.id DESC")
    return [AvisoEnviado(f["id"], f["fecha"], f["tipo"], f["tutor_id"], f["tutor"], f["telefono"], f["total"],
                         f["mensaje"], f["quien"]) for f in con.execute(sql, params)]
