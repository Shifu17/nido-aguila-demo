import pytest

from nido_aguila.servicios.dinero import (a_centavos, a_centesimas, formato, porcentaje_de,
                                          porcentaje_texto)


@pytest.mark.parametrize("texto, centavos", [
    ("600", 60000), ("$1,250.50", 125050), (" 99.9 ", 9990), ("0", 0), ("0.01", 1), (600, 60000),
])
def test_a_centavos(texto, centavos):
    assert a_centavos(texto) == centavos


@pytest.mark.parametrize("texto", ["", "abc", "-5", "10.005", "1e400", "NaN", "inf", "1.2.3", ".5",
                                   "999999999999", -1])
def test_a_centavos_invalidos(texto):
    with pytest.raises(ValueError):
        a_centavos(texto)


@pytest.mark.parametrize("centavos, texto", [
    (125050, "$1,250.50"), (0, "$0.00"), (5, "$0.05"), (-9000, "-$90.00"), (123456789, "$1,234,567.89"),
])
def test_formato(centavos, texto):
    assert formato(centavos) == texto


@pytest.mark.parametrize("monto, pct, resultado", [
    (60000, 1500, 9000),    # 15% de $600
    (60000, 10000, 60000),  # beca completa
    (60000, 0, 0),
    (33333, 5000, 16667),   # $333.33 al 50%: $166.665 -> $166.67
    (55000, 1250, 6875),    # 12.5% de $550
])
def test_porcentaje_de(monto, pct, resultado):
    assert porcentaje_de(monto, pct) == resultado


def test_porcentaje_fuera_de_rango():
    with pytest.raises(ValueError):
        porcentaje_de(100, 10001)


@pytest.mark.parametrize("texto, centesimas", [("15", 1500), ("15%", 1500), ("12.5", 1250), ("100", 10000)])
def test_a_centesimas(texto, centesimas):
    assert a_centesimas(texto) == centesimas


@pytest.mark.parametrize("texto", ["101", "-1", "abc", "12.345"])
def test_a_centesimas_invalidos(texto):
    with pytest.raises(ValueError):
        a_centesimas(texto)


@pytest.mark.parametrize("centesimas, texto", [(1500, "15%"), (1250, "12.5%"), (1255, "12.55%"), (0, "0%")])
def test_porcentaje_texto(centesimas, texto):
    assert porcentaje_texto(centesimas) == texto
