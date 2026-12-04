"""Tutores y jugadores: un tutor con varios hijos, número de jugador, categoría por año, bajas y reingresos.

Lo pueden hacer administradores y cajeros. Nada se borra: un jugador se da de baja con motivo y
el historial (alta, baja, reingreso) queda guardado para el reporte de altas y bajas.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import date

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios.ajustes import Categoria, categoria_para_anio, listar_categorias
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import ahora, de_iso, fecha_corta, hoy, iso
from nido_aguila.servicios.usuarios import Sesion

ESTATUS = {"activo": "Activo", "baja": "Baja"}
MOVIMIENTOS = {"alta": "Alta", "baja": "Baja", "reingreso": "Reingreso"}
MOTIVOS_BAJA = ["Dejó de asistir", "Cambio de domicilio", "Cambio de club", "Lesión", "Falta de pago",
                "Motivos personales"]
ANIO_MINIMO = 1990
MAX_NUMERO = 99999
_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _requiere_sesion(por: Sesion | None) -> Sesion:
    if por is None:
        raise ErrorUsuario("Inicia sesión para hacer cambios.")
    return por


def _limpio(texto: str | None) -> str | None:
    texto = " ".join((texto or "").split())
    return texto or None


def normalizar(texto: str) -> str:
    """Para buscar sin importar acentos ni mayúsculas: 'José Peña' → 'jose pena'."""
    sin_acentos = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sin_acentos if not unicodedata.combining(c)).casefold()


# --- Teléfonos -----------------------------------------------------------------------

def normalizar_telefono(texto: str | None, que: str = "El teléfono") -> str | None:
    """Deja solo los 10 dígitos (quita espacios, guiones y la lada +52). None si viene vacío."""
    digitos = re.sub(r"\D", "", texto or "")
    if not digitos:
        return None
    if len(digitos) == 13 and digitos.startswith("521"):
        digitos = digitos[3:]
    elif len(digitos) == 12 and digitos.startswith("52"):
        digitos = digitos[2:]
    if len(digitos) != 10:
        raise ErrorUsuario(f"{que} debe tener 10 dígitos (escribiste {len(digitos)}).")
    return digitos


def telefono_texto(digitos: str | None) -> str:
    """'8441234567' → '844 123 4567'."""
    if not digitos:
        return ""
    if len(digitos) == 10:
        return f"{digitos[:3]} {digitos[3:6]} {digitos[6:]}"
    return digitos


# --- Tutores -------------------------------------------------------------------------

@dataclass(frozen=True)
class Tutor:
    id: int | None
    nombre: str
    telefono: str
    telefono2: str | None = None
    correo: str | None = None
    emergencia_nombre: str | None = None
    emergencia_parentesco: str | None = None
    emergencia_telefono: str | None = None
    consentimiento_fecha: str | None = None   # 'AAAA-MM-DD': firmó el aviso de privacidad
    notas: str | None = None


@dataclass(frozen=True)
class ResumenTutor:
    tutor: Tutor
    activos: list[str]        # nombres de sus hijos activos
    hijos: list[str]          # nombres de todos sus hijos, con «(baja)» los que no están activos

    @property
    def hijos_activos(self) -> int:
        return len(self.activos)


def _tutor(f: sqlite3.Row) -> Tutor:
    return Tutor(f["id"], f["nombre"], f["telefono"], f["telefono2"], f["correo"], f["emergencia_nombre"],
                 f["emergencia_parentesco"], f["emergencia_telefono"], f["consentimiento_fecha"], f["notas"])


def obtener_tutor(con: sqlite3.Connection, tutor_id: int) -> Tutor:
    f = con.execute("SELECT * FROM tutores WHERE id=?", (tutor_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("El tutor no existe.")
    return _tutor(f)


def listar_tutores(con: sqlite3.Connection, texto: str = "") -> list[ResumenTutor]:
    """Todos los tutores (por nombre). El texto busca en nombre, teléfonos y nombres de sus hijos."""
    hijos: dict[int, list[tuple[str, str]]] = {}
    for f in con.execute("SELECT tutor_id, nombre, estatus FROM jugadores ORDER BY nombre"):
        hijos.setdefault(f["tutor_id"], []).append((f["nombre"], f["estatus"]))
    buscado = normalizar(texto.strip())
    digitos = re.sub(r"\D", "", texto)
    resultado = []
    for f in con.execute("SELECT * FROM tutores ORDER BY nombre COLLATE NOCASE"):
        t = _tutor(f)
        suyos = hijos.get(t.id or 0, [])
        if buscado:
            textos = [t.nombre, *(n for n, _ in suyos)]
            telefonos = [t.telefono, t.telefono2 or "", t.emergencia_telefono or ""]
            if not (any(buscado in normalizar(x) for x in textos)
                    or (len(digitos) >= 3 and any(digitos in x for x in telefonos))):
                continue
        resultado.append(ResumenTutor(t, [n for n, e in suyos if e == "activo"],
                                      [n if e == "activo" else f"{n} (baja)" for n, e in suyos]))
    return resultado


def tutores_con_telefono(con: sqlite3.Connection, telefono: str, excepto: int | None = None) -> list[Tutor]:
    """Tutores que ya tienen ese teléfono (para avisar antes de registrar a la misma familia dos veces)."""
    tel = normalizar_telefono(telefono)
    if not tel:
        return []
    filas = con.execute("SELECT * FROM tutores WHERE (telefono=? OR telefono2=?) AND id IS NOT ?",
                        (tel, tel, excepto))
    return [_tutor(f) for f in filas]


def _validar_tutor(t: Tutor) -> Tutor:
    nombre = _limpio(t.nombre)
    if not nombre:
        raise ErrorUsuario("Escribe el nombre del tutor.")
    telefono = normalizar_telefono(t.telefono, "El teléfono del tutor")
    if not telefono:
        raise ErrorUsuario("Escribe el teléfono del tutor: ahí llegan los avisos por WhatsApp.")
    correo = _limpio(t.correo)
    if correo and not _CORREO.fullmatch(correo):
        raise ErrorUsuario(f"El correo '{correo}' no parece válido.")
    consentimiento = t.consentimiento_fecha
    if consentimiento:
        if de_iso(consentimiento) > hoy():
            raise ErrorUsuario("La fecha de firma del aviso de privacidad no puede ser futura.")
        consentimiento = iso(de_iso(consentimiento))
    return Tutor(t.id, nombre, telefono,
                 normalizar_telefono(t.telefono2, "El otro teléfono"),
                 correo.lower() if correo else None,
                 _limpio(t.emergencia_nombre), _limpio(t.emergencia_parentesco),
                 normalizar_telefono(t.emergencia_telefono, "El teléfono de emergencia"),
                 consentimiento, (t.notas or "").strip() or None)


def guardar_tutor(con: sqlite3.Connection, por: Sesion | None, t: Tutor) -> int:
    """Crea (id=None) o modifica un tutor. Devuelve su id."""
    por = _requiere_sesion(por)
    t = _validar_tutor(t)
    valores = (t.nombre, t.telefono, t.telefono2, t.correo, t.emergencia_nombre, t.emergencia_parentesco,
               t.emergencia_telefono, t.consentimiento_fecha, t.notas)
    with transaccion(con):
        if t.id is None:
            nuevo = con.execute(
                "INSERT INTO tutores (nombre, telefono, telefono2, correo, emergencia_nombre, emergencia_parentesco,"
                " emergencia_telefono, consentimiento_fecha, notas, creado) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (*valores, ahora())).lastrowid
            assert nuevo is not None
            registrar(con, por, "alta de tutor", t.nombre)
            if t.consentimiento_fecha:
                registrar(con, por, "aviso de privacidad firmado", f"{t.nombre}, {fecha_corta(t.consentimiento_fecha)}")
            return nuevo
        antes = obtener_tutor(con, t.id)
        con.execute("UPDATE tutores SET nombre=?, telefono=?, telefono2=?, correo=?, emergencia_nombre=?,"
                    " emergencia_parentesco=?, emergencia_telefono=?, consentimiento_fecha=?, notas=? WHERE id=?",
                    (*valores, t.id))
        if antes.consentimiento_fecha != t.consentimiento_fecha:
            if t.consentimiento_fecha:
                registrar(con, por, "aviso de privacidad firmado", f"{t.nombre}, {fecha_corta(t.consentimiento_fecha)}")
            else:
                registrar(con, por, "aviso de privacidad retirado", t.nombre)
        if (antes.nombre, antes.telefono) != (t.nombre, t.telefono):
            registrar(con, por, "cambio de datos de tutor",
                      f"{antes.nombre} ({antes.telefono}) → {t.nombre} ({t.telefono})")
        return t.id


# --- Jugadores -----------------------------------------------------------------------

@dataclass(frozen=True)
class Jugador:
    id: int
    tutor_id: int
    numero: int
    nombre: str
    fecha_nac: str            # 'AAAA-MM-DD'
    categoria_id: int
    estatus: str
    fecha_alta: str


@dataclass(frozen=True)
class FilaJugador:
    """Un jugador con lo que se muestra junto a él en las listas."""
    jugador: Jugador
    categoria: str
    tutor: str
    telefono: str


@dataclass(frozen=True)
class Movimiento:
    tipo: str
    fecha: str
    motivo: str | None
    usuario: str | None


def _jugador(f: sqlite3.Row) -> Jugador:
    return Jugador(f["id"], f["tutor_id"], f["numero"], f["nombre"], f["fecha_nac"], f["categoria_id"],
                   f["estatus"], f["fecha_alta"])


def obtener_jugador(con: sqlite3.Connection, jugador_id: int) -> Jugador:
    f = con.execute("SELECT * FROM jugadores WHERE id=?", (jugador_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("El jugador no existe.")
    return _jugador(f)


def siguiente_numero(con: sqlite3.Connection) -> int:
    """El número que sigue (los de las bajas no se reutilizan)."""
    return (con.execute("SELECT MAX(numero) FROM jugadores").fetchone()[0] or 0) + 1


def hijos_de(con: sqlite3.Connection, tutor_id: int, solo_activos: bool = False) -> list[Jugador]:
    sql = "SELECT * FROM jugadores WHERE tutor_id=?" + (" AND estatus='activo'" if solo_activos else "")
    return [_jugador(f) for f in con.execute(sql + " ORDER BY fecha_nac, nombre", (tutor_id,))]


def buscar_jugadores(con: sqlite3.Connection, texto: str = "", categoria_id: int | None = None,
                     estatus: str | None = "activo") -> list[FilaJugador]:
    """Busca por nombre del jugador o del tutor (sin importar acentos), número de jugador o teléfono."""
    sql = ("SELECT j.*, c.nombre AS categoria, t.nombre AS tutor, t.telefono, t.telefono2"
           " FROM jugadores j JOIN categorias c ON c.id=j.categoria_id JOIN tutores t ON t.id=j.tutor_id"
           " WHERE 1=1")
    params: list[object] = []
    if categoria_id is not None:
        sql += " AND j.categoria_id=?"
        params.append(categoria_id)
    if estatus is not None:
        sql += " AND j.estatus=?"
        params.append(estatus)
    buscado = normalizar(texto.strip())
    digitos = re.sub(r"\D", "", texto)
    resultado = []
    for f in con.execute(sql + " ORDER BY c.orden, j.nombre COLLATE NOCASE", params):
        if buscado:
            por_nombre = buscado in normalizar(f["nombre"]) or buscado in normalizar(f["tutor"])
            por_numero = buscado.lstrip("#") == str(f["numero"])
            por_telefono = len(digitos) >= 4 and any(digitos in (x or "") for x in (f["telefono"], f["telefono2"]))
            if not (por_nombre or por_numero or por_telefono):
                continue
        resultado.append(FilaJugador(_jugador(f), f["categoria"], f["tutor"], f["telefono"]))
    return resultado


def categoria_que_toca(con: sqlite3.Connection, fecha_nac: date, categoria_id: int | None) -> Categoria:
    """La categoría elegida a mano, o la que corresponde al año de nacimiento si no se eligió."""
    if categoria_id is None:
        c = categoria_para_anio(con, fecha_nac.year)
        if c is None:
            raise ErrorUsuario(f"No hay una categoría activa para nacidos en {fecha_nac.year}. "
                               "Elige la categoría a mano o agrégala en Ajustes.")
        return c
    for c in listar_categorias(con):
        if c.id == categoria_id:
            if not c.activa:
                raise ErrorUsuario(f"La categoría '{c.nombre}' está desactivada.")
            return c
    raise ErrorUsuario("La categoría no existe.")


def _validar_datos(nombre: str, fecha_nac: date, numero: int) -> str:
    limpio = _limpio(nombre)
    if not limpio:
        raise ErrorUsuario("Escribe el nombre del jugador.")
    if fecha_nac.year < ANIO_MINIMO:
        raise ErrorUsuario(f"La fecha de nacimiento debe ser de {ANIO_MINIMO} en adelante.")
    if fecha_nac > hoy():
        raise ErrorUsuario("La fecha de nacimiento no puede ser futura.")
    if not 1 <= numero <= MAX_NUMERO:
        raise ErrorUsuario(f"El número de jugador debe estar entre 1 y {MAX_NUMERO}.")
    return limpio


def _numero_libre(con: sqlite3.Connection, numero: int, excepto: int | None = None) -> None:
    f = con.execute("SELECT nombre FROM jugadores WHERE numero=? AND id IS NOT ?", (numero, excepto)).fetchone()
    if f:
        raise ErrorUsuario(f"El número {numero} ya lo tiene {f['nombre']}.")


def _no_duplicado(con: sqlite3.Connection, nombre: str, fecha_nac: date, excepto: int | None = None) -> None:
    for f in con.execute("SELECT id, nombre, numero FROM jugadores WHERE fecha_nac=? AND id IS NOT ?",
                         (iso(fecha_nac), excepto)):
        if normalizar(f["nombre"]) == normalizar(nombre):
            raise ErrorUsuario(f"{f['nombre']} ya está registrado con el número {f['numero']}.")


def inscribir_jugador(con: sqlite3.Connection, por: Sesion | None, tutor_id: int, nombre: str, fecha_nac: date,
                      categoria_id: int | None = None, numero: int | None = None,
                      fecha_alta: date | None = None) -> int:
    """Da de alta a un jugador. categoria_id=None la asigna por año; numero=None toma el siguiente."""
    por = _requiere_sesion(por)
    fecha_alta = fecha_alta or hoy()
    if fecha_alta > hoy():
        raise ErrorUsuario("La fecha de alta no puede ser futura.")
    with transaccion(con):
        tutor = obtener_tutor(con, tutor_id)
        numero = siguiente_numero(con) if numero is None else numero
        nombre = _validar_datos(nombre, fecha_nac, numero)
        if fecha_alta < fecha_nac:
            raise ErrorUsuario("La fecha de alta no puede ser anterior al nacimiento.")
        categoria = categoria_que_toca(con, fecha_nac, categoria_id)
        _numero_libre(con, numero)
        _no_duplicado(con, nombre, fecha_nac)
        nuevo = con.execute(
            "INSERT INTO jugadores (tutor_id, numero, nombre, fecha_nac, categoria_id, estatus, fecha_alta, creado)"
            " VALUES (?,?,?,?,?,'activo',?,?)",
            (tutor_id, numero, nombre, iso(fecha_nac), categoria.id, iso(fecha_alta), ahora())).lastrowid
        assert nuevo is not None
        con.execute("INSERT INTO movimientos_jugador (jugador_id, tipo, fecha, usuario_id) VALUES (?,'alta',?,?)",
                    (nuevo, iso(fecha_alta), por.id))
        registrar(con, por, "alta de jugador", f"#{numero} {nombre}, {categoria.nombre}, tutor {tutor.nombre}")
        return nuevo


def editar_jugador(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, tutor_id: int, nombre: str,
                   fecha_nac: date, categoria_id: int | None, numero: int) -> None:
    """Corrige los datos de un jugador. La fecha de alta y el estatus cambian con baja y reingreso."""
    por = _requiere_sesion(por)
    with transaccion(con):
        antes = obtener_jugador(con, jugador_id)
        obtener_tutor(con, tutor_id)
        nombre = _validar_datos(nombre, fecha_nac, numero)
        if categoria_id == antes.categoria_id:
            # Ya estaba en esa categoría: se respeta aunque se haya desactivado (temporada anterior).
            categoria_nombre = con.execute("SELECT nombre FROM categorias WHERE id=?",
                                           (categoria_id,)).fetchone()[0]
        else:
            categoria = categoria_que_toca(con, fecha_nac, categoria_id)
            categoria_id, categoria_nombre = categoria.id, categoria.nombre
        _numero_libre(con, numero, jugador_id)
        _no_duplicado(con, nombre, fecha_nac, jugador_id)
        con.execute("UPDATE jugadores SET tutor_id=?, numero=?, nombre=?, fecha_nac=?, categoria_id=? WHERE id=?",
                    (tutor_id, numero, nombre, iso(fecha_nac), categoria_id, jugador_id))
        cambios = []
        if antes.numero != numero:
            cambios.append(f"número {antes.numero} → {numero}")
        if antes.nombre != nombre:
            cambios.append(f"nombre {antes.nombre} → {nombre}")
        if antes.fecha_nac != iso(fecha_nac):
            cambios.append(f"nacimiento {fecha_corta(antes.fecha_nac)} → {fecha_corta(fecha_nac)}")
        if antes.categoria_id != categoria_id:
            cambios.append(f"categoría → {categoria_nombre}")
        if antes.tutor_id != tutor_id:
            cambios.append("cambio de tutor")
        if cambios:
            registrar(con, por, "cambio de datos de jugador", f"#{numero} {nombre}: " + "; ".join(cambios))


def _ultimo_movimiento(con: sqlite3.Connection, jugador_id: int) -> date | None:
    f = con.execute("SELECT MAX(fecha) FROM movimientos_jugador WHERE jugador_id=?", (jugador_id,)).fetchone()
    return de_iso(f[0]) if f and f[0] else None


def dar_de_baja(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, motivo: str,
                fecha: date | None = None) -> None:
    por = _requiere_sesion(por)
    motivo_limpio = _limpio(motivo)
    if not motivo_limpio:
        raise ErrorUsuario("Escribe el motivo de la baja.")
    fecha = fecha or hoy()
    if fecha > hoy():
        raise ErrorUsuario("La fecha de baja no puede ser futura.")
    with transaccion(con):
        j = obtener_jugador(con, jugador_id)
        if j.estatus == "baja":
            raise ErrorUsuario(f"{j.nombre} ya está dado de baja.")
        ultimo = _ultimo_movimiento(con, jugador_id)
        if ultimo and fecha < ultimo:
            raise ErrorUsuario(f"La baja no puede ser antes del {fecha_corta(ultimo)} (su último movimiento).")
        con.execute("UPDATE jugadores SET estatus='baja' WHERE id=?", (jugador_id,))
        con.execute("INSERT INTO movimientos_jugador (jugador_id, tipo, fecha, motivo, usuario_id)"
                    " VALUES (?,'baja',?,?,?)", (jugador_id, iso(fecha), motivo_limpio, por.id))
        registrar(con, por, "baja de jugador", f"#{j.numero} {j.nombre}: {motivo_limpio}")


def reingresar(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, fecha: date | None = None,
               categoria_id: int | None = None, motivo: str = "") -> None:
    """Vuelve a activar a un jugador. La categoría se recalcula (pudo cambiar de temporada)."""
    por = _requiere_sesion(por)
    fecha = fecha or hoy()
    if fecha > hoy():
        raise ErrorUsuario("La fecha de reingreso no puede ser futura.")
    with transaccion(con):
        j = obtener_jugador(con, jugador_id)
        if j.estatus == "activo":
            raise ErrorUsuario(f"{j.nombre} ya está activo.")
        ultimo = _ultimo_movimiento(con, jugador_id)
        if ultimo and fecha < ultimo:
            raise ErrorUsuario(f"El reingreso no puede ser antes del {fecha_corta(ultimo)} (fecha de la baja).")
        categoria = categoria_que_toca(con, de_iso(j.fecha_nac), categoria_id)
        con.execute("UPDATE jugadores SET estatus='activo', categoria_id=? WHERE id=?", (categoria.id, jugador_id))
        con.execute("INSERT INTO movimientos_jugador (jugador_id, tipo, fecha, motivo, usuario_id)"
                    " VALUES (?,'reingreso',?,?,?)", (jugador_id, iso(fecha), _limpio(motivo), por.id))
        registrar(con, por, "reingreso de jugador", f"#{j.numero} {j.nombre}, {categoria.nombre}")


def historial(con: sqlite3.Connection, jugador_id: int) -> list[Movimiento]:
    filas = con.execute("SELECT m.tipo, m.fecha, m.motivo, u.nombre AS usuario FROM movimientos_jugador m"
                        " LEFT JOIN usuarios u ON u.id=m.usuario_id WHERE m.jugador_id=? ORDER BY m.fecha, m.id",
                        (jugador_id,))
    return [Movimiento(f["tipo"], f["fecha"], f["motivo"], f["usuario"]) for f in filas]

