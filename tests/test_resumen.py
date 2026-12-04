"""Inicio (cobrado, pendiente, avance, adeudos y vencimientos) y buscador general."""
from datetime import date

import pytest

from nido_aguila.servicios import ajustes, buscador, cobros, resumen
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j

HOY = date(2026, 12, 4)
ALTA = date(2026, 11, 1)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)


def pagar(con, por, tutor_id, cargo: cg.Cargo, monto: int, cuando: str, monkeypatch) -> int:
    monkeypatch.setattr(cobros, "ahora", lambda: cuando)
    return cobros.cobrar(con, por, tutor_id, {cargo.id: monto}, "efectivo")


def cargo(con, jugador_id: int, periodo: str) -> cg.Cargo:
    return next(c for c in cg.cargos_de_jugador(con, jugador_id) if c.periodo == periodo)


@pytest.fixture
def club(con, admin, monkeypatch) -> dict[str, int]:
    """Ana (Sofía $600, Luis $540 con 10%) y José (Mateo $600); noviembre vencido y diciembre por vencer el 10."""
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    ids = {"ana": ana, "jose": jose,
           "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=ALTA),
           "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=ALTA),
           "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2015, 1, 2), fecha_alta=ALTA)}
    for periodo in ("2026-11", "2026-12"):
        cg.generar(con, admin, "mensualidad", periodo)
    pagar(con, admin, ana, cargo(con, ids["sofia"], "2026-11"), 60000, "2026-11-20 12:00:00", monkeypatch)
    pagar(con, admin, ana, cargo(con, ids["luis"], "2026-11"), 54000, "2026-12-04 10:00:00", monkeypatch)
    pagar(con, admin, jose, cargo(con, ids["mateo"], "2026-12"), 20000, "2026-12-04 11:00:00", monkeypatch)
    ids["cancelado"] = pagar(con, admin, ana, cargo(con, ids["sofia"], "2026-12"), 1000, "2026-12-04 12:00:00",
                             monkeypatch)
    cobros.cancelar_recibo(con, admin, ids["cancelado"], "Error")
    return ids


def test_tarjetas(con, club):
    t = resumen.tarjetas(con, HOY)
    assert (t.cobrado_hoy, t.recibos_hoy) == (74000, 2)            # el recibo cancelado no cuenta
    assert (t.cobrado_mes, t.recibos_mes) == (74000, 2)            # el de noviembre tampoco
    assert (t.esperado_mes, t.abonado_mes, t.pendiente_mes, t.avance_mes) == (174000, 20000, 154000, 11)
    assert (t.vencido, t.familias_vencidas) == (60000, 1)          # la mensualidad de noviembre de Mateo
    assert (t.jugadores_activos, t.faltan_generar) == (3, 0)


def test_faltan_mensualidades_por_generar(con, admin, club):
    j.inscribir_jugador(con, admin, club["jose"], "Mía Peña", date(2016, 1, 1), fecha_alta=HOY)
    assert resumen.tarjetas(con, HOY).faltan_generar == 1


def test_saldo_inicial_cuenta_como_abonado_pero_no_como_cobrado(con, admin, club):
    mia = j.inscribir_jugador(con, admin, club["jose"], "Mía Peña", date(2016, 1, 1), fecha_alta=date(2026, 12, 1))
    cg.capturar_saldos(con, admin, mia, [cg.SaldoInicial("mensualidad", "2026-12", 30000)])
    t = resumen.tarjetas(con, HOY)
    assert t.cobrado_mes == 74000 and t.abonado_mes == 50000


def test_sin_datos(con):
    t = resumen.tarjetas(con, HOY)
    assert (t.cobrado_mes, t.esperado_mes, t.avance_mes, t.vencido) == (0, 0, 0, 0)
    assert resumen.avance_por_categoria(con, "2026-12") == []
    assert resumen.adeudos_vencidos(con, HOY) == [] and resumen.proximos_vencimientos(con, HOY) == []


def test_avance_por_categoria(con, admin, club):
    cobros.cobrar(con, admin, club["ana"], {cargo(con, club["luis"], "2026-12").id: 54000}, "efectivo")
    avance = {a.categoria: (a.jugadores, a.pagados, a.neto, a.abonado, a.avance)
              for a in resumen.avance_por_categoria(con, "2026-12")}
    assert avance == {"2013": (1, 0, 60000, 0, 0), "2015": (2, 1, 114000, 74000, 65)}


def test_adeudos_vencidos_y_proximos(con, club):
    vencidos = resumen.adeudos_vencidos(con, HOY)
    assert [(a.tutor, a.hijos, a.saldo, a.desde) for a in vencidos] == [
        ("José Peña", ["Mateo Peña"], 60000, date(2026, 11, 10))]
    assert resumen.proximos_vencimientos(con, HOY) == []            # 3 días de aviso: el 10 todavía no
    proximos = resumen.proximos_vencimientos(con, HOY, dias=7)
    assert [(a.tutor, a.saldo, a.cargos) for a in proximos] == [("Ana López", 114000, 2), ("José Peña", 40000, 1)]
    despues = resumen.adeudos_vencidos(con, date(2026, 12, 11))          # ya venció diciembre
    assert [(a.tutor, a.saldo) for a in despues] == [("Ana López", 114000), ("José Peña", 100000)]


# --- Buscador ----------------------------------------------------------------------

def tipos(resultados) -> list[tuple[str, str]]:
    return [(r.tipo, r.titulo) for r in resultados]


def test_buscar_por_nombre_sin_acentos(con, club):
    assert tipos(buscador.buscar(con, "sofia")) == [("jugador", "Sofía López"), ("tutor", "Ana López")]
    assert buscador.buscar(con, "s") == [] and buscador.buscar(con, "  ") == []


def test_buscar_por_numero_telefono_y_folio(con, admin, club):
    assert tipos(buscador.buscar(con, "2")) == [("jugador", "Luis López"), ("recibo", "Folio 0002/26")]
    por_telefono = buscador.buscar(con, "818 000")
    assert tipos(por_telefono) == [("jugador", "Mateo Peña"), ("tutor", "José Peña")]
    assert por_telefono[1].telefono == "818 000 1234"
    folio = buscador.buscar(con, "4/26")
    assert tipos(folio) == [("recibo", "Folio 0004/26")] and "CANCELADO" in folio[0].detalle
    assert folio[0].tutor_id == club["ana"]


def test_buscar_jugador_dado_de_baja(con, admin, club):
    j.dar_de_baja(con, admin, club["mateo"], "Cambio de ciudad", HOY)
    r = buscador.buscar(con, "mateo")[0]
    assert r.tipo == "jugador" and r.detalle.endswith("· baja") and r.tutor_id == club["jose"]
