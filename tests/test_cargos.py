"""Cargos: mensualidades con becas y descuento por hermanos, inscripciones, cargos extra y saldos iniciales."""
from datetime import date

import pytest

from nido_aguila.servicios import ajustes
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

HOY = date(2026, 12, 4)
ALTA = date(2026, 1, 15)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)


def cat(con, nombre: str) -> ajustes.Categoria:
    return next(c for c in ajustes.listar_categorias(con) if c.nombre == nombre)


def cambiar_cuota(con, admin, nombre: str, cuota: int) -> None:
    c = cat(con, nombre)
    ajustes.guardar_categoria(con, admin, ajustes.Categoria(c.id, c.nombre, c.anio_desde, c.anio_hasta, cuota,
                                                            c.orden, c.activa))


@pytest.fixture
def familia(con, admin) -> dict[str, int]:
    """Ana con tres hijos (cuotas 2013: $700, 2015 y 2016: $600) y José con un hijo."""
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000), (3, 1500)])
    cambiar_cuota(con, admin, "2013", 70000)
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    return {
        "ana": ana, "jose": jose,
        "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=ALTA),
        "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=ALTA),
        "mia": j.inscribir_jugador(con, admin, ana, "Mía López", date(2016, 5, 5), fecha_alta=ALTA),
        "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2015, 1, 2), fecha_alta=ALTA),
    }


def por_jugador(propuestas) -> dict[str, tuple[int, int, str | None]]:
    return {p.jugador: (p.importe, p.descuento, p.motivo) for p in propuestas}


# --- Periodos ------------------------------------------------------------------------

def test_periodos():
    assert cg.periodo_de(date(2026, 1, 31)) == "2026-01"
    assert cg.sumar_meses("2026-12", 1) == "2027-01" and cg.sumar_meses("2026-01", -1) == "2025-12"
    assert cg.meses("2026-11", "2027-02") == ["2026-11", "2026-12", "2027-01", "2027-02"]
    assert cg.periodo_texto("2026-12") == "diciembre 2026" and cg.periodo_texto("2026") == "2026"
    with pytest.raises(ErrorUsuario):
        cg.validar_mes("2026-13")


# --- Descuento por hermanos y becas ----------------------------------------------------

def test_hermanos_paga_completo_el_de_cuota_mas_alta(con, familia):
    p = por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    assert p["Sofía López"] == (70000, 0, None)                                # cuota más alta: completo
    assert p["Luis López"] == (60000, 9000, "Hermanos 15% (3 hermanos)")
    assert p["Mía López"] == (60000, 9000, "Hermanos 15% (3 hermanos)")
    assert p["Mateo Peña"] == (60000, 0, None)                                 # hijo único


def test_empate_de_cuota_paga_completo_el_mayor(con, admin, familia):
    cambiar_cuota(con, admin, "2013", 60000)
    p = por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    assert p["Sofía López"][1] == 0 and p["Luis López"][1] == p["Mía López"][1] == 9000


def test_la_ultima_fila_vale_para_mas_hermanos(con, admin, familia):
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    p = por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    assert p["Luis López"][2] == "Hermanos 10% (3 hermanos)"


def test_hermano_de_baja_no_cuenta(con, admin, familia):
    j.dar_de_baja(con, admin, familia["mia"], "Lesión")
    p = por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    assert "Mía López" not in p
    assert p["Luis López"] == (60000, 6000, "Hermanos 10% (2 hermanos)")


def test_beca_mayor_gana_a_hermanos(con, admin, familia):
    cg.asignar_beca(con, admin, familia["luis"], 5000, "Buen promedio", "2026-01")
    cg.asignar_beca(con, admin, familia["mia"], 500, "Apoyo", "2026-01")
    p = por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    assert p["Luis López"] == (60000, 30000, "Beca 50%: Buen promedio")
    assert p["Mía López"] == (60000, 9000, "Hermanos 15% (3 hermanos)")      # 15% > 5%: no se suman


def test_beca_al_que_paga_completo(con, admin, familia):
    cg.asignar_beca(con, admin, familia["sofia"], 10000, "Talento", "2026-12")
    p = por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    assert p["Sofía López"] == (70000, 70000, "Beca 100%: Talento")
    assert p["Luis López"][1] == 9000          # sus hermanos siguen con el 15%


def test_beca_solo_en_sus_meses(con, admin, familia):
    cg.asignar_beca(con, admin, familia["mateo"], 2500, "Apoyo", "2026-03", "2026-05")
    assert por_jugador(cg.proponer(con, "mensualidad", "2026-02"))["Mateo Peña"][1] == 0
    assert por_jugador(cg.proponer(con, "mensualidad", "2026-03"))["Mateo Peña"][1] == 15000
    assert por_jugador(cg.proponer(con, "mensualidad", "2026-05"))["Mateo Peña"][1] == 15000
    assert por_jugador(cg.proponer(con, "mensualidad", "2026-06"))["Mateo Peña"][1] == 0


def test_concepto_sin_descuentos(con, admin, familia):
    m = cg.concepto_de_tipo(con, "mensualidad")
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(m.id, m.nombre, m.tipo, 0, False))
    assert all(p.descuento == 0 for p in cg.proponer(con, "mensualidad", "2026-12"))


def test_redondeo_al_centavo(con, admin, familia):
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1250)])
    cambiar_cuota(con, admin, "2015", 55555)
    p = por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    assert p["Luis López"][1] == 6944     # 12.5% de $555.55 = $69.44375 → $69.44


# --- Becas ---------------------------------------------------------------------------

def test_becas_solo_admin_y_validaciones(con, admin, cajero, familia):
    with pytest.raises(ErrorPermiso):
        cg.asignar_beca(con, cajero, familia["luis"], 5000, "x", "2026-12")
    with pytest.raises(ErrorUsuario, match="1% a 100%"):
        cg.asignar_beca(con, admin, familia["luis"], 0, "x", "2026-12")
    with pytest.raises(ErrorUsuario, match="motivo"):
        cg.asignar_beca(con, admin, familia["luis"], 5000, " ", "2026-12")
    with pytest.raises(ErrorUsuario, match="antes de empezar"):
        cg.asignar_beca(con, admin, familia["luis"], 5000, "x", "2026-12", "2026-11")


def test_no_se_enciman_becas_y_terminar(con, admin, familia):
    b = cg.asignar_beca(con, admin, familia["luis"], 5000, "Promedio", "2026-01")
    with pytest.raises(ErrorUsuario, match="ya tiene una beca"):
        cg.asignar_beca(con, admin, familia["luis"], 3000, "Otra", "2026-06")
    with pytest.raises(ErrorUsuario, match="no puede ser antes"):
        cg.terminar_beca(con, admin, b, "2025-12")
    cg.terminar_beca(con, admin, b, "2026-05")
    beca = cg.listar_becas(con)[0]
    assert beca.hasta == "2026-05" and beca.estado("2026-12") == "Terminada" and beca.estado("2026-03") == "Vigente"
    with pytest.raises(ErrorUsuario, match="ya termina"):
        cg.terminar_beca(con, admin, b, "2026-08")
    cg.asignar_beca(con, admin, familia["luis"], 3000, "Otra", "2026-06")
    acciones = [f[0] for f in con.execute("SELECT accion FROM bitacora WHERE accion LIKE 'beca%' ORDER BY id")]
    assert acciones == ["beca asignada", "beca terminada", "beca asignada"]


# --- Generación ----------------------------------------------------------------------

def test_generar_mensualidades_una_sola_vez(con, cajero, familia):
    assert cg.generar(con, cajero, "mensualidad", "2026-12") == 4
    assert cg.generar(con, cajero, "mensualidad", "2026-12") == 0
    assert all(p.existente for p in cg.proponer(con, "mensualidad", "2026-12"))
    luis = cg.cargos_de_jugador(con, familia["luis"])[0]
    assert (luis.descripcion, luis.neto, luis.vence, luis.periodo) == (
        "Mensualidad diciembre 2026", 51000, "2026-12-10", "2026-12")
    accion, detalle = con.execute("SELECT accion, detalle FROM bitacora ORDER BY id DESC").fetchone()
    assert accion == "generación de mensualidades"
    assert detalle == "diciembre 2026: 4 cargos por $2,320.00"     # 700 + 510 + 510 + 600


def test_generar_respeta_vencimiento_configurado(con, admin, familia):
    ajustes.guardar_general(con, admin, "Club", 5, 3)
    cg.generar(con, admin, "mensualidad", "2026-12")
    assert {c.vence for c in cg.cargos_de_tutor(con, familia["ana"])} == {"2026-12-05"}


def test_no_genera_antes_del_alta_ni_meses_lejanos(con, admin, familia):
    t = j.guardar_tutor(con, admin, j.Tutor(None, "Nuevo", "8440000000"))
    j.inscribir_jugador(con, admin, t, "Recién", date(2015, 1, 1), fecha_alta=date(2026, 12, 1))
    assert "Recién" not in por_jugador(cg.proponer(con, "mensualidad", "2026-11"))
    assert "Recién" in por_jugador(cg.proponer(con, "mensualidad", "2026-12"))
    with pytest.raises(ErrorUsuario, match="hasta enero 2027"):
        cg.generar(con, admin, "mensualidad", "2027-02")
    assert cg.generar(con, admin, "mensualidad", "2027-01") == 5


def test_jugador_nuevo_despues_de_generar(con, admin, familia):
    cg.generar(con, admin, "mensualidad", "2026-12")
    j.inscribir_jugador(con, admin, familia["jose"], "Diego Peña", date(2017, 6, 1))
    assert cg.generar(con, admin, "mensualidad", "2026-12") == 1
    diego = next(c for c in cg.cargos_de_tutor(con, familia["jose"]) if c.jugador == "Diego Peña")
    assert diego.motivo_descuento == "Hermanos 10% (2 hermanos)"


def test_cuota_en_cero_no_genera(con, admin, familia):
    cambiar_cuota(con, admin, "2016", 0)
    assert "Mía López" not in por_jugador(cg.proponer(con, "mensualidad", "2026-12"))


def test_inscripcion(con, admin, familia):
    with pytest.raises(ErrorUsuario, match="no tiene precio"):
        cg.proponer(con, "inscripcion", "2026")
    i = cg.concepto_de_tipo(con, "inscripcion")
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(i.id, i.nombre, i.tipo, 50000, False))
    assert cg.generar(con, admin, "inscripcion", "2026") == 4
    c = [x for x in cg.cargos_de_jugador(con, familia["luis"]) if x.tipo == "inscripcion"][0]
    assert (c.descripcion, c.neto, c.periodo) == ("Inscripción 2026", 50000, "2026")
    with pytest.raises(ErrorUsuario, match="hasta 2027"):
        cg.generar(con, admin, "inscripcion", "2028")


def test_cambiar_la_cuota_no_altera_lo_generado(con, admin, familia):
    cg.generar(con, admin, "mensualidad", "2026-12")
    cambiar_cuota(con, admin, "2015", 99900)
    ajustes.guardar_descuentos_hermanos(con, admin, [])
    luis = cg.cargos_de_jugador(con, familia["luis"])[0]
    assert (luis.importe, luis.descuento) == (60000, 9000)


# --- Cargos extra, estado de cuenta y cancelación ------------------------------------------

def test_agregar_cargo_extra(con, cajero, admin, familia):
    torneo = ajustes.guardar_concepto(con, admin, ajustes.Concepto(None, "Torneo Monterrey", "otro", 35000, False))
    c = cg.agregar_cargo(con, cajero, familia["luis"], torneo, 35000, "  autobús ", date(2026, 12, 20))
    x = cg.obtener_cargo(con, c)
    assert (x.descripcion, x.neto, x.vence, x.periodo) == ("Torneo Monterrey — autobús", 35000, "2026-12-20", None)
    assert x.estado(HOY) == "pendiente"


def test_cargo_extra_con_descuentos(con, admin, familia):
    viaje = ajustes.guardar_concepto(con, admin, ajustes.Concepto(None, "Viaje", "otro", 100000, True))
    c = cg.obtener_cargo(con, cg.agregar_cargo(con, admin, familia["mia"], viaje, 100000))
    assert (c.descuento, c.motivo_descuento) == (15000, "Hermanos 15% (3 hermanos)")


def test_agregar_cargo_invalido(con, admin, familia):
    mensualidad = cg.concepto_de_tipo(con, "mensualidad")
    assert mensualidad.id is not None
    with pytest.raises(ErrorUsuario, match="se generan"):
        cg.agregar_cargo(con, admin, familia["luis"], mensualidad.id, 60000)
    uniforme = cg.concepto_de_tipo(con, "uniforme")
    assert uniforme.id is not None
    with pytest.raises(ErrorUsuario, match="importe"):
        cg.agregar_cargo(con, admin, familia["luis"], uniforme.id, 0)


def test_inscripcion_repetida_a_mano(con, admin, familia):
    i = cg.concepto_de_tipo(con, "inscripcion")
    assert i.id is not None
    cg.agregar_cargo(con, admin, familia["luis"], i.id, 50000)
    with pytest.raises(ErrorUsuario, match="ya tiene el cargo de Inscripción 2026"):
        cg.agregar_cargo(con, admin, familia["luis"], i.id, 50000)


def test_estado_de_cuenta_del_tutor(con, admin, familia):
    cg.generar(con, admin, "mensualidad", "2026-11")
    cg.generar(con, admin, "mensualidad", "2026-12")
    cargos = cg.cargos_de_tutor(con, familia["ana"])
    assert len(cargos) == 6 and cg.total_saldo(cargos) == 2 * (70000 + 51000 + 51000)
    estados = {(c.jugador, c.periodo): c.estado(HOY) for c in cargos}
    assert estados[("Luis López", "2026-11")] == "vencido"      # venció el 10 de noviembre
    assert estados[("Luis López", "2026-12")] == "pendiente"    # vence el 10 de diciembre


def test_cancelar_cargo(con, admin, cajero, familia):
    cg.generar(con, admin, "mensualidad", "2026-12")
    c = cg.cargos_de_jugador(con, familia["luis"])[0]
    with pytest.raises(ErrorPermiso):
        cg.cancelar_cargo(con, cajero, c.id, "Error")
    with pytest.raises(ErrorUsuario, match="motivo"):
        cg.cancelar_cargo(con, admin, c.id, " ")
    cg.cancelar_cargo(con, admin, c.id, "Estuvo lesionado todo el mes")
    assert cg.cargos_de_jugador(con, familia["luis"]) == []
    x = cg.cargos_de_jugador(con, familia["luis"], incluir_cancelados=True)[0]
    assert x.cancelado and x.saldo == 0 and x.estado() == "cancelado"
    with pytest.raises(ErrorUsuario, match="ya estaba cancelado"):
        cg.cancelar_cargo(con, admin, c.id, "otra vez")
    # Se puede volver a generar el mes, ya con los datos correctos.
    assert cg.generar(con, admin, "mensualidad", "2026-12") == 1


def test_no_se_cancela_un_cargo_con_recibo(con, admin, familia):
    cg.generar(con, admin, "mensualidad", "2026-12")
    c = cg.cargos_de_jugador(con, familia["luis"])[0]
    pago = con.execute("INSERT INTO pagos (anio_folio, consecutivo, fecha, tutor_id, total, metodo, usuario_id)"
                       " VALUES (2026, 1, '2026-12-04 10:00:00', ?, 20000, 'efectivo', ?)",
                       (familia["ana"], admin.id)).lastrowid
    con.execute("INSERT INTO aplicaciones (pago_id, cargo_id, monto) VALUES (?,?,20000)", (pago, c.id))
    x = cg.obtener_cargo(con, c.id)
    assert (x.pagado, x.saldo, x.estado(HOY)) == (20000, 31000, "abonado")
    with pytest.raises(ErrorUsuario, match="Primero cancela esos recibos"):
        cg.cancelar_cargo(con, admin, c.id, "Error")
    con.execute("UPDATE pagos SET cancelado=1, motivo_cancelacion='x', fecha_cancelacion='2026-12-04' WHERE id=?",
                (pago,))
    assert cg.obtener_cargo(con, c.id).pagado == 0     # el recibo cancelado ya no cuenta


# --- Saldos iniciales ----------------------------------------------------------------

def test_meses_para_capturar(con, admin, familia):
    i = cg.concepto_de_tipo(con, "inscripcion")
    ajustes.guardar_concepto(con, admin, ajustes.Concepto(i.id, i.nombre, i.tipo, 50000, False))
    props = cg.propuestas_saldos(con, familia["luis"])
    assert [p.periodo for p in props] == [f"2026-{m:02d}" for m in range(1, 13)] + ["2026"]
    assert props[0].neto == 51000


def test_capturar_saldos(con, admin, familia):
    filas = [cg.SaldoInicial("mensualidad", f"2026-{m:02d}", 51000) for m in range(1, 11)]
    filas.append(cg.SaldoInicial("mensualidad", "2026-11", 20000))       # abonó $200
    cg.capturar_saldos(con, admin, familia["luis"], filas)               # diciembre: no se capturó
    cargos = cg.cargos_de_jugador(con, familia["luis"])
    assert len(cargos) == 11 and cg.total_saldo(cargos) == 31000
    assert all(c.pagado == 0 for c in cargos)                            # no son recibos con folio
    accion, detalle = con.execute("SELECT accion, detalle FROM bitacora ORDER BY id DESC").fetchone()
    assert accion == "saldos iniciales"
    assert detalle == "#2 Luis López: 11 cargos, ya pagado $5,300.00, debe $310.00"
    assert cg.generar(con, admin, "mensualidad", "2026-12") == 4         # diciembre sí se genera
    assert [p.existente for p in cg.propuestas_saldos(con, familia["luis"])] == [True] * 12


def test_saldos_iniciales_invalidos(con, admin, cajero, familia):
    with pytest.raises(ErrorPermiso):
        cg.capturar_saldos(con, cajero, familia["luis"], [cg.SaldoInicial("mensualidad", "2026-01", 0)])
    with pytest.raises(ErrorUsuario, match="de \\$0.00 a \\$510.00"):
        cg.capturar_saldos(con, admin, familia["luis"], [cg.SaldoInicial("mensualidad", "2026-01", 60000)])
    with pytest.raises(ErrorUsuario, match="no se puede capturar"):
        cg.capturar_saldos(con, admin, familia["luis"], [cg.SaldoInicial("mensualidad", "2025-12", 0)])
    cg.generar(con, admin, "mensualidad", "2026-12")
    with pytest.raises(ErrorUsuario, match="ya tiene el cargo"):
        cg.capturar_saldos(con, admin, familia["luis"], [cg.SaldoInicial("mensualidad", "2026-12", 0)])
    # Todo o nada: el primer mes válido tampoco se guardó.
    with pytest.raises(ErrorUsuario):
        cg.capturar_saldos(con, admin, familia["luis"], [cg.SaldoInicial("mensualidad", "2026-01", 0),
                                                         cg.SaldoInicial("mensualidad", "2026-02", -1)])
    assert len(cg.cargos_de_jugador(con, familia["luis"])) == 1


def test_saldos_desde_el_mes_de_alta(con, admin, familia):
    t = j.guardar_tutor(con, admin, j.Tutor(None, "Nuevo", "8440000000"))
    nuevo = j.inscribir_jugador(con, admin, t, "Recién", date(2015, 1, 1), fecha_alta=date(2026, 10, 3))
    assert [p.periodo for p in cg.propuestas_saldos(con, nuevo)] == ["2026-10", "2026-11", "2026-12"]
