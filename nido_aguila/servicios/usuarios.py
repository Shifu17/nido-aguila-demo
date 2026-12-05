"""Usuarios del programa: contraseñas, inicio de sesión y roles (administrador y cajero)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
from dataclasses import dataclass

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario
from nido_aguila.servicios.tiempo import ahora

ROLES = {"admin": "Administrador", "cajero": "Cajero"}
MIN_CLAVE = 6
# Sin letras ni números que se confunden al copiarlos a mano (0/O, 1/I/L): 16 de 31 símbolos ≈ 79 bits.
_ALFABETO_CODIGO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_MENSAJE_RECUPERAR = "El usuario o el código de recuperación no son correctos."
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
_MENSAJE_LOGIN = "Usuario o contraseña incorrectos."


@dataclass(frozen=True)
class Sesion:
    id: int
    usuario: str
    nombre: str
    rol: str

    @property
    def es_admin(self) -> bool:
        return self.rol == "admin"


@dataclass(frozen=True)
class Usuario:
    id: int
    usuario: str
    nombre: str
    rol: str
    activo: bool


# --- Contraseñas ---------------------------------------------------------------------

def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode("ascii")


def hash_clave(clave: str) -> str:
    """Guarda la contraseña con scrypt y sal aleatoria: 'scrypt$n$r$p$sal$hash'."""
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(clave.encode("utf-8"), salt=sal, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(sal)}${_b64(h)}"


def verificar_clave(clave: str, guardado: str) -> bool:
    try:
        alg, n, r, p, sal, h = guardado.split("$")
        if alg != "scrypt":
            return False
        esperado = base64.b64decode(h)
        calculado = hashlib.scrypt(clave.encode("utf-8"), salt=base64.b64decode(sal),
                                   n=int(n), r=int(r), p=int(p), dklen=len(esperado))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calculado, esperado)


# Hash de relleno: si el usuario no existe se verifica contra este, para tardar lo mismo.
_HASH_RELLENO = hash_clave(secrets.token_hex(8))


# --- Validaciones --------------------------------------------------------------------

def requiere_admin(sesion: Sesion | None) -> Sesion:
    if sesion is None or not sesion.es_admin:
        raise ErrorPermiso("Solo un administrador puede hacer esto.")
    return sesion


def _validar_usuario(usuario: str) -> str:
    usuario = usuario.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", usuario):
        raise ErrorUsuario("El usuario debe tener de 3 a 30 letras o números, sin espacios ni acentos.")
    return usuario


def _validar_nombre(nombre: str) -> str:
    nombre = " ".join(nombre.split())
    if not nombre:
        raise ErrorUsuario("Escribe el nombre de la persona.")
    return nombre


def _validar_clave(clave: str) -> str:
    if len(clave) < MIN_CLAVE:
        raise ErrorUsuario(f"La contraseña debe tener al menos {MIN_CLAVE} caracteres.")
    return clave


def _validar_rol(rol: str) -> str:
    if rol not in ROLES:
        raise ErrorUsuario("Elige un rol válido.")
    return rol


# --- Consultas -----------------------------------------------------------------------

def hay_usuarios(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT EXISTS (SELECT 1 FROM usuarios)").fetchone()[0] == 1


def listar_usuarios(con: sqlite3.Connection) -> list[Usuario]:
    filas = con.execute("SELECT id, usuario, nombre, rol, activo FROM usuarios ORDER BY activo DESC, nombre")
    return [Usuario(f["id"], f["usuario"], f["nombre"], f["rol"], bool(f["activo"])) for f in filas]


def _obtener(con: sqlite3.Connection, usuario_id: int) -> sqlite3.Row:
    fila = con.execute("SELECT * FROM usuarios WHERE id=?", (usuario_id,)).fetchone()
    if fila is None:
        raise ErrorUsuario("El usuario no existe.")
    return fila


def _admins_activos(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COUNT(*) FROM usuarios WHERE rol='admin' AND activo=1").fetchone()[0]


# --- Acciones ------------------------------------------------------------------------

def iniciar_sesion(con: sqlite3.Connection, usuario: str, clave: str) -> Sesion:
    fila = con.execute("SELECT * FROM usuarios WHERE usuario=?", (usuario.strip(),)).fetchone()
    if fila is None:
        verificar_clave(clave, _HASH_RELLENO)
        raise ErrorUsuario(_MENSAJE_LOGIN)
    if not verificar_clave(clave, fila["clave_hash"]):
        raise ErrorUsuario(_MENSAJE_LOGIN)
    if not fila["activo"]:
        raise ErrorUsuario("Este usuario está desactivado. Pide ayuda a un administrador.")
    sesion = Sesion(fila["id"], fila["usuario"], fila["nombre"], fila["rol"])
    with transaccion(con):
        registrar(con, sesion, "inicio de sesión")
    return sesion


def crear_usuario(con: sqlite3.Connection, por: Sesion | None, usuario: str, nombre: str,
                  rol: str, clave: str) -> int:
    """Crea un usuario. El primero de todos debe ser administrador y no requiere sesión."""
    usuario, nombre = _validar_usuario(usuario), _validar_nombre(nombre)
    rol, clave = _validar_rol(rol), _validar_clave(clave)
    with transaccion(con):
        if hay_usuarios(con):
            requiere_admin(por)
        elif rol != "admin":
            raise ErrorUsuario("La primera cuenta debe ser de administrador.")
        try:
            nuevo = con.execute(
                "INSERT INTO usuarios (usuario, nombre, rol, clave_hash, creado) VALUES (?,?,?,?,?)",
                (usuario, nombre, rol, hash_clave(clave), ahora())).lastrowid
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"Ya existe el usuario '{usuario}'.") from None
        registrar(con, por, "alta de usuario", f"{usuario} ({ROLES[rol]})")
    assert nuevo is not None
    return nuevo


def editar_usuario(con: sqlite3.Connection, por: Sesion, usuario_id: int, nombre: str, rol: str) -> None:
    requiere_admin(por)
    nombre, rol = _validar_nombre(nombre), _validar_rol(rol)
    with transaccion(con):
        fila = _obtener(con, usuario_id)
        if fila["rol"] == "admin" and rol != "admin" and fila["activo"] and _admins_activos(con) == 1:
            raise ErrorUsuario("Debe quedar al menos un administrador activo.")
        con.execute("UPDATE usuarios SET nombre=?, rol=? WHERE id=?", (nombre, rol, usuario_id))
        if fila["rol"] != rol:
            registrar(con, por, "cambio de rol", f"{fila['usuario']}: {ROLES[fila['rol']]} → {ROLES[rol]}")


def cambiar_activo(con: sqlite3.Connection, por: Sesion, usuario_id: int, activo: bool) -> None:
    requiere_admin(por)
    with transaccion(con):
        fila = _obtener(con, usuario_id)
        if not activo:
            if usuario_id == por.id:
                raise ErrorUsuario("No puedes desactivar tu propio usuario.")
            if fila["rol"] == "admin" and fila["activo"] and _admins_activos(con) == 1:
                raise ErrorUsuario("Debe quedar al menos un administrador activo.")
        con.execute("UPDATE usuarios SET activo=? WHERE id=?", (int(activo), usuario_id))
        registrar(con, por, "usuario activado" if activo else "usuario desactivado", fila["usuario"])


def cambiar_clave(con: sqlite3.Connection, por: Sesion, usuario_id: int, nueva: str,
                  actual: str | None = None) -> None:
    """Cada quien cambia la suya con su contraseña actual; un administrador puede poner otra a cualquiera."""
    _validar_clave(nueva)
    with transaccion(con):
        fila = _obtener(con, usuario_id)
        if usuario_id == por.id:
            if actual is None or not verificar_clave(actual, fila["clave_hash"]):
                raise ErrorUsuario("La contraseña actual no es correcta.")
        else:
            requiere_admin(por)
        con.execute("UPDATE usuarios SET clave_hash=? WHERE id=?", (hash_clave(nueva), usuario_id))
        registrar(con, por, "cambio de contraseña", fila["usuario"])


# --- Código de recuperación --------------------------------------------------------------

def nuevo_codigo() -> str:
    """16 símbolos al azar en grupos de 4: 'K7QM-3XWD-RT9B-HZ4P'."""
    simbolos = "".join(secrets.choice(_ALFABETO_CODIGO) for _ in range(16))
    return "-".join(simbolos[i:i + 4] for i in range(0, 16, 4))


def _normalizar_codigo(codigo: str) -> str:
    """Acepta minúsculas, espacios y guiones como se hayan escrito."""
    return re.sub(r"[\s-]", "", codigo).upper()


def tiene_codigo(con: sqlite3.Connection, usuario_id: int) -> bool:
    return _obtener(con, usuario_id)["recuperacion_hash"] is not None


def generar_codigo_recuperacion(con: sqlite3.Connection, por: Sesion | None) -> str:
    """Código nuevo para el usuario de la sesión; el anterior deja de servir. Se muestra una sola vez."""
    if por is None:
        raise ErrorUsuario("Inicia sesión para crear tu código de recuperación.")
    codigo = nuevo_codigo()
    with transaccion(con):
        _obtener(con, por.id)
        con.execute("UPDATE usuarios SET recuperacion_hash=? WHERE id=?",
                    (hash_clave(_normalizar_codigo(codigo)), por.id))
        registrar(con, por, "código de recuperación nuevo", por.usuario)
    return codigo


def recuperar_clave(con: sqlite3.Connection, usuario: str, codigo: str, nueva: str) -> str:
    """Pone una contraseña nueva con el código de recuperación. El código usado deja de servir y se
    regresa uno nuevo, que hay que guardar."""
    _validar_clave(nueva)
    fila = con.execute("SELECT * FROM usuarios WHERE usuario=?", (usuario.strip(),)).fetchone()
    guardado = fila["recuperacion_hash"] if fila is not None else None
    if not verificar_clave(_normalizar_codigo(codigo), guardado or _HASH_RELLENO) or guardado is None:
        raise ErrorUsuario(_MENSAJE_RECUPERAR)
    assert fila is not None
    if not fila["activo"]:
        raise ErrorUsuario("Este usuario está desactivado. Pide ayuda a un administrador.")
    otro = nuevo_codigo()
    sesion = Sesion(fila["id"], fila["usuario"], fila["nombre"], fila["rol"])
    with transaccion(con):
        cambio = con.execute("UPDATE usuarios SET clave_hash=?, recuperacion_hash=? WHERE id=? AND recuperacion_hash=?",
                             (hash_clave(nueva), hash_clave(_normalizar_codigo(otro)), fila["id"], guardado))
        if cambio.rowcount != 1:                  # alguien lo usó al mismo tiempo
            raise ErrorUsuario(_MENSAJE_RECUPERAR)
        registrar(con, sesion, "contraseña recuperada con código", fila["usuario"])
    return otro
