"""Cobro con abonos, folios por año, cancelación de recibos, búsqueda y cantidad con letra."""
from datetime import date

import pytest

from nido_aguila.servicios import ajustes, cobros, recibos
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.dinero import con_letra
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

HOY = date(2026, 12, 4)
ALTA = date(2026, 11, 1)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    reloj = iter(f"2026-12-04 10:{m:02d}:00" for m in range(60))
    monkeypatch.setattr(cobros, "ahora", lambda: next(reloj))


@pytest.fixture
def familia(con, admin) -> dict[str, int]:
    """Ana con dos hijos (Luis con 10% por hermanos) y José con uno; mensualidades de nov y dic generadas."""
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    ids = {"ana": ana, "jose": jose,
           "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=ALTA),
           "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=ALTA),
           "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2015, 1, 2), fecha_alta=ALTA)}
    for periodo in ("2026-11", "2026-12"):
        cg.generar(con, admin, "mensualidad", periodo)
    return ids


def cargo(con, jugador_id: int, periodo: str) -> cg.Cargo:
    return next(c for c in cg.cargos_de_jugador(con, jugador_id) if c.periodo == periodo)


def test_adeudos_del_tutor_del_mas_antiguo(con, familia):
    adeudos = cobros.adeudos_de_tutor(con, familia["ana"])
    assert [(c.jugador, c.periodo, c.saldo) for c in adeudos] == [
        ("Luis López", "2026-11", 54000), ("Sofía López", "2026-11", 60000),
        ("Luis López", "2026-12", 54000), ("Sofía López", "2026-12", 60000)]


def test_cobro_completo_de_dos_hijos(con, cajero, familia):
    adeudos = cobros.adeudos_de_tutor(con, familia["ana"])
    pago = cobros.cobrar(con, cajero, familia["ana"], {c.id: c.saldo for c in adeudos[:2]}, "efectivo")
    r = cobros.obtener_recibo(con, pago)
    assert (r.folio, r.total, r.cobro, r.metodo_texto, r.saldo) == ("0001/26", 114000, "María Caja", "Efectivo", 0)
    assert r.jugadores == ["Luis López", "Sofía López"]
    assert cargo(con, familia["luis"], "2026-11").estado() == "pagado"
    assert len(cobros.adeudos_de_tutor(con, familia["ana"])) == 2
    bitacora = con.execute("SELECT accion, detalle FROM bitacora WHERE accion='cobro'").fetchone()
    assert tuple(bitacora) == ("cobro", "Folio 0001/26: Ana López, $1,140.00, efectivo")


def test_abonos_y_saldo_en_cada_recibo(con, cajero, familia):
    c = cargo(con, familia["sofia"], "2026-11")
    primero = cobros.cobrar(con, cajero, familia["ana"], {c.id: 20000}, "efectivo")
    assert cargo(con, familia["sofia"], "2026-11").saldo == 40000
    assert cargo(con, familia["sofia"], "2026-11").estado(HOY) == "vencido"
    segundo = cobros.cobrar(con, cajero, familia["ana"], {c.id: 15000}, "transferencia", "  BBVA   778 ")
    assert cobros.obtener_recibo(con, primero).lineas[0].saldo == 40000     # la reimpresión no cambia
    r2 = cobros.obtener_recibo(con, segundo)
    assert (r2.folio, r2.lineas[0].saldo, r2.referencia) == ("0002/26", 25000, "BBVA 778")
    with pytest.raises(ErrorUsuario, match=r"debe \$250.00"):
        cobros.cobrar(con, cajero, familia["ana"], {c.id: 25001}, "efectivo")
    cobros.cobrar(con, cajero, familia["ana"], {c.id: 25000}, "deposito")
    assert cargo(con, familia["sofia"], "2026-11").estado() == "pagado"


def test_saldo_inicial_y_cobro_del_resto(con, admin, familia):
    mia = j.inscribir_jugador(con, admin, familia["jose"], "Mía Peña", date(2016, 1, 1), fecha_alta=date(2026, 12, 1))
    cg.capturar_saldos(con, admin, mia, [cg.SaldoInicial("mensualidad", "2026-12", 30000)])
    c = cargo(con, mia, "2026-12")
    assert c.saldo == c.neto - 30000
    cobros.cobrar(con, admin, familia["jose"], {c.id: c.saldo}, "efectivo")
    assert cargo(con, mia, "2026-12").saldo == 0


def test_no_se_cobra_de_mas_ni_cargos_ajenos(con, cajero, admin, familia):
    de_mateo = cargo(con, familia["mateo"], "2026-11")
    with pytest.raises(ErrorUsuario, match="no es de los hijos"):
        cobros.cobrar(con, cajero, familia["ana"], {de_mateo.id: 1000}, "efectivo")
    luis = cargo(con, familia["luis"], "2026-11")
    with pytest.raises(ErrorUsuario, match="Elige qué"):
        cobros.cobrar(con, cajero, familia["ana"], {luis.id: 0}, "efectivo")
    with pytest.raises(ErrorUsuario, match="forma de pago"):
        cobros.cobrar(con, cajero, familia["ana"], {luis.id: 1000}, "cheque")
    with pytest.raises(ErrorUsuario, match="negativo"):
        cobros.cobrar(con, cajero, familia["ana"], {luis.id: -5}, "efectivo")
    with pytest.raises(ErrorUsuario, match="Inicia sesión"):
        cobros.cobrar(con, None, familia["ana"], {luis.id: 1000}, "efectivo")
    cg.cancelar_cargo(con, admin, luis.id, "Se lesionó")
    with pytest.raises(ErrorUsuario, match="cancelado"):
        cobros.cobrar(con, cajero, familia["ana"], {luis.id: 1000}, "efectivo")
    # Nada de lo fallido dejó folio
    assert con.execute("SELECT COUNT(*) FROM pagos").fetchone()[0] == 0


def test_cobro_de_un_hijo_dado_de_baja(con, admin, familia):
    j.dar_de_baja(con, admin, familia["luis"], "Cambio de ciudad", HOY)
    adeudos = cobros.adeudos_de_tutor(con, familia["ana"])
    assert any(c.jugador == "Luis López" for c in adeudos)
    luis = cargo(con, familia["luis"], "2026-11")
    cobros.cobrar(con, admin, familia["ana"], {luis.id: luis.saldo}, "efectivo")


def test_folio_consecutivo_por_anio(con, cajero, familia, monkeypatch):
    adeudos = cobros.adeudos_de_tutor(con, familia["ana"])
    cobros.cobrar(con, cajero, familia["ana"], {adeudos[0].id: 100}, "efectivo")
    cobros.cobrar(con, cajero, familia["ana"], {adeudos[0].id: 100}, "efectivo")
    monkeypatch.setattr(cobros, "ahora", lambda: "2027-01-02 09:00:00")
    nuevo = cobros.cobrar(con, cajero, familia["ana"], {adeudos[0].id: 100}, "efectivo")
    assert cobros.obtener_recibo(con, nuevo).folio == "0001/27"
    assert cobros.folio_texto(2026, 12345) == "12345/26"


def test_cancelar_recibo(con, admin, cajero, familia):
    luis = cargo(con, familia["luis"], "2026-11")
    pago = cobros.cobrar(con, cajero, familia["ana"], {luis.id: luis.saldo}, "efectivo")
    with pytest.raises(ErrorPermiso):
        cobros.cancelar_recibo(con, cajero, pago, "Error")
    with pytest.raises(ErrorUsuario, match="motivo"):
        cobros.cancelar_recibo(con, admin, pago, "   ")
    with pytest.raises(ErrorUsuario, match="Primero cancela esos recibos"):
        cg.cancelar_cargo(con, admin, luis.id, "No vino")
    cobros.cancelar_recibo(con, admin, pago, "Se cobró dos veces")
    r = cobros.obtener_recibo(con, pago)
    assert r.cancelado and r.motivo_cancelacion == "Se cobró dos veces" and r.cancelado_por == "Oscar Elías"
    assert r.lineas[0].saldo == 0                       # el recibo cancelado sigue diciendo lo que pagó
    assert cargo(con, familia["luis"], "2026-11").saldo == luis.saldo
    with pytest.raises(ErrorUsuario, match="ya estaba cancelado"):
        cobros.cancelar_recibo(con, admin, pago, "Otra vez")
    # El folio no se reutiliza
    otro = cobros.cobrar(con, cajero, familia["ana"], {luis.id: 1000}, "efectivo")
    assert cobros.obtener_recibo(con, otro).folio == "0002/26"
    assert con.execute("SELECT COUNT(*) FROM bitacora WHERE accion='cancelación de recibo'").fetchone()[0] == 1
    # Sin pagos vigentes, el cargo ya se puede cancelar... después de cancelar también el segundo recibo
    cobros.cancelar_recibo(con, admin, otro, "Prueba")
    cg.cancelar_cargo(con, admin, luis.id, "No vino")


def test_repartir_del_mas_antiguo(con, familia):
    adeudos = cobros.adeudos_de_tutor(con, familia["ana"])
    reparto = cobros.repartir(adeudos, 120000)
    assert list(reparto.values()) == [54000, 60000, 6000]
    assert cobros.repartir(adeudos, 10**9) == {c.id: c.saldo for c in adeudos}
    assert cobros.repartir(adeudos, 0) == {}


def test_buscar_recibos(con, cajero, admin, familia, monkeypatch):
    ana = cobros.adeudos_de_tutor(con, familia["ana"])
    jose = cobros.adeudos_de_tutor(con, familia["jose"])
    p1 = cobros.cobrar(con, cajero, familia["ana"], {ana[0].id: 54000}, "efectivo")
    p2 = cobros.cobrar(con, cajero, familia["jose"], {jose[0].id: 60000}, "transferencia")
    monkeypatch.setattr(cobros, "ahora", lambda: "2026-12-20 18:00:00")
    p3 = cobros.cobrar(con, cajero, familia["ana"], {ana[1].id: 60000}, "efectivo")
    cobros.cancelar_recibo(con, admin, p2, "Error")
    ids = lambda lista: [r.id for r in lista]  # noqa: E731
    assert ids(cobros.buscar_recibos(con)) == [p3, p2, p1]
    assert ids(cobros.buscar_recibos(con, "jose pena")) == [p2]          # sin acentos
    assert ids(cobros.buscar_recibos(con, "luis")) == [p1]                # por jugador
    assert ids(cobros.buscar_recibos(con, "3")) == [p3]                   # por folio
    assert ids(cobros.buscar_recibos(con, "0001/26")) == [p1]
    assert ids(cobros.buscar_recibos(con, "1/27")) == []
    assert ids(cobros.buscar_recibos(con, desde=date(2026, 12, 5))) == [p3]
    assert ids(cobros.buscar_recibos(con, hasta=date(2026, 12, 4))) == [p2, p1]
    assert ids(cobros.buscar_recibos(con, tutor_id=familia["ana"])) == [p3, p1]
    todos = cobros.buscar_recibos(con)
    assert cobros.total_cobrado(todos) == 114000
    assert ids(cobros.buscar_recibos(con, incluir_cancelados=False)) == [p3, p1]


def test_reimpresion_en_bitacora(con, cajero, familia):
    a = cobros.adeudos_de_tutor(con, familia["ana"])[0]
    pago = cobros.cobrar(con, cajero, familia["ana"], {a.id: 100}, "efectivo")
    cobros.registrar_reimpresion(con, cajero, pago)
    assert con.execute("SELECT detalle FROM bitacora WHERE accion='reimpresión de recibo'").fetchone()[0] == \
        "Folio 0001/26: Ana López, $1.00"


def test_html_del_recibo(con, admin, cajero, familia):
    a = cobros.adeudos_de_tutor(con, familia["ana"])
    pago = cobros.cobrar(con, cajero, familia["ana"], {a[0].id: 54000, a[1].id: 10000}, "transferencia", "SPEI 99")
    hojas = recibos.htmls_recibo(ajustes.leer_general(con), cobros.obtener_recibo(con, pago))
    assert len(hojas) == 2 and "Original — Tutor" in hojas[0] and "Copia — Administración" in hojas[1]
    h = hojas[0]
    assert "Folio 0001/26" in h and "Ana López" in h and "SEISCIENTOS CUARENTA PESOS 00/100 M.N." in h
    assert "Ref. SPEI 99" in h and "María Caja" in h and "Queda pendiente de estos conceptos: $500.00" in h
    assert "CANCELADO" not in h
    cobros.cancelar_recibo(con, admin, pago, "Error <de> captura")
    h = recibos.html_recibo(ajustes.leer_general(con), cobros.obtener_recibo(con, pago), "Copia")
    assert "RECIBO CANCELADO" in h and "Error &lt;de&gt; captura" in h
    assert "<img" not in h


def test_recibo_con_los_dos_logos(con, cajero, familia, tmp_path):
    a = cobros.adeudos_de_tutor(con, familia["ana"])
    pago = cobros.cobrar(con, cajero, familia["ana"], {a[0].id: 100}, "efectivo")
    logos = ajustes.logos(con) + [tmp_path / "no-existe.png"]  # uno que falte no rompe el recibo
    h = recibos.html_recibo(ajustes.leer_general(con), cobros.obtener_recibo(con, pago), "Copia", logos)
    assert h.count("<img") == 2 and "escudo.png" in h and "nazario.png" in h


@pytest.mark.parametrize("centavos, texto", [
    (0, "CERO PESOS 00/100 M.N."),
    (100, "UN PESO 00/100 M.N."),
    (2100, "VEINTIÚN PESOS 00/100 M.N."),
    (10000, "CIEN PESOS 00/100 M.N."),
    (10150, "CIENTO UN PESOS 50/100 M.N."),
    (60000, "SEISCIENTOS PESOS 00/100 M.N."),
    (114000, "MIL CIENTO CUARENTA PESOS 00/100 M.N."),
    (455000, "CUATRO MIL QUINIENTOS CINCUENTA PESOS 00/100 M.N."),
    (2100000, "VEINTIÚN MIL PESOS 00/100 M.N."),
    (3100000, "TREINTA Y UN MIL PESOS 00/100 M.N."),
    (100000000, "UN MILLÓN DE PESOS 00/100 M.N."),
    (250000099, "DOS MILLONES QUINIENTOS MIL PESOS 99/100 M.N."),
])
def test_cantidad_con_letra(centavos, texto):
    assert con_letra(centavos) == texto
