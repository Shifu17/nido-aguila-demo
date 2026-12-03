"""Dinero en centavos y porcentajes en centésimas: nunca se usan decimales flotantes.

$1,250.50 -> 125050 centavos.   15% -> 1500 centésimas.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


MAXIMO_CENTAVOS = 100_000_000_00  # $100 millones: ningún importe del club se acerca


def a_centavos(texto: str | int) -> int:
    """Convierte lo que escribe el usuario ('$1,250.50', '600', '99.9') a centavos.

    Lanza ValueError si no es un importe válido, es negativo, tiene más de 2 decimales
    o es absurdamente grande.
    """
    if isinstance(texto, int):
        centavos = texto * 100
    else:
        limpio = str(texto).strip().replace("$", "").replace(",", "").replace(" ", "")
        if not limpio:
            raise ValueError("Escribe un importe.")
        if limpio.startswith("-"):
            raise ValueError("El importe no puede ser negativo.")
        m = re.fullmatch(r"(\d+)(?:\.(\d*))?", limpio)
        if not m:
            raise ValueError(f"'{texto}' no es un importe válido.")
        decimales = (m.group(2) or "").rstrip("0")
        if len(decimales) > 2:
            raise ValueError("El importe solo puede tener 2 decimales.")
        centavos = int(m.group(1)) * 100 + int(decimales.ljust(2, "0"))
    if centavos < 0:
        raise ValueError("El importe no puede ser negativo.")
    if centavos > MAXIMO_CENTAVOS:
        raise ValueError("El importe es demasiado grande.")
    return centavos


def formato(centavos: int) -> str:
    """125050 -> '$1,250.50'."""
    signo = "-" if centavos < 0 else ""
    pesos, cent = divmod(abs(centavos), 100)
    return f"{signo}${pesos:,}.{cent:02d}"


def porcentaje_de(monto: int, centesimas: int) -> int:
    """Parte de un monto (centavos) según un porcentaje en centésimas, redondeo al centavo.

    porcentaje_de(60000, 1500) -> 9000   (15% de $600.00 = $90.00)
    """
    if not 0 <= centesimas <= 10000:
        raise ValueError("El porcentaje debe estar entre 0% y 100%.")
    resultado = (Decimal(monto) * centesimas / 10000).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return int(resultado)


def a_centesimas(texto: str | int) -> int:
    """'15' o '15%' -> 1500;  '12.5' -> 1250."""
    limpio = str(texto).strip().replace("%", "").replace(" ", "")
    try:
        valor = Decimal(limpio)
    except InvalidOperation:
        raise ValueError(f"'{texto}' no es un porcentaje válido.") from None
    if not valor.is_finite() or not 0 <= valor <= 100:
        raise ValueError("El porcentaje debe estar entre 0 y 100.")
    centesimas = valor * 100
    if centesimas != centesimas.to_integral_value():
        raise ValueError("El porcentaje solo puede tener 2 decimales.")
    return int(centesimas)


def porcentaje_texto(centesimas: int) -> str:
    """1500 -> '15%';  1250 -> '12.5%'."""
    enteros, resto = divmod(centesimas, 100)
    if resto == 0:
        return f"{enteros}%"
    return f"{enteros}.{resto:02d}".rstrip("0") + "%"
