"""Reportes: ingresos, morosos, becados, altas y bajas, corte de caja; Excel y HTML del PDF."""
from datetime import date

import pytest
from openpyxl import load_workbook

from nido_aguila.servicios import ajustes, cobros, reportes
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

HOY = date(2026, 12, 4)
ALTA = date(2026, 11, 1)


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j, reportes):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    monkeypatch.setattr(reportes, "ahora", lambda: "2026-12-04 19:00:00")


def pagar(con, por, tutor_id, abonos, cuando, monkeypatch, metodo="efectivo", referencia="") -> int:
    monkeypatch.setattr(cobros, "ahora", lambda: cuando)
    return cobros.cobrar(con, por, tutor_id, abonos, metodo, referencia)


def cargo(con, jugador_id: int, periodo: str) -> cg.Cargo:
    return next(c for c in cg.cargos_de_jugador(con, jugador_id) if c.periodo == periodo)


@pytest.fixture
def club(con, admin, cajero, monkeypatch) -> dict[str, int]:
    """Ana (Sofía $600, Luis $540 con hermanos) y José (Mateo con beca 50%, $300); noviembre y diciembre."""
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    ids = {"ana": ana, "jose": jose,
           "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=ALTA),
           "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=ALTA),
           "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2015, 1, 2), fecha_alta=ALTA)}
    cg.asignar_beca(con, admin, ids["mateo"], 5000, "Buen promedio", "2026-11")
    for periodo in ("2026-11", "2026-12"):
        cg.generar(con, admin, "mensualidad", periodo)
    # 3 dic: Ana paga noviembre de los dos (admin); 4 dic: José abona por transferencia (cajero),
    # Ana paga diciembre de Sofía (cajero) y un recibo del cajero se cancela.
    ids["r1"] = pagar(con, admin, ana, {cargo(con, ids["sofia"], "2026-11").id: 60000,
                                        cargo(con, ids["luis"], "2026-11").id: 54000},
                      "2026-12-03 10:00:00", monkeypatch)
    ids["r2"] = pagar(con, cajero, jose, {cargo(con, ids["mateo"], "2026-11").id: 10000}, "2026-12-04 09:00:00",
                      monkeypatch, "transferencia", "SPEI 1")
    ids["r3"] = pagar(con, cajero, ana, {cargo(con, ids["sofia"], "2026-12").id: 60000}, "2026-12-04 11:00:00",
                      monkeypatch)
    ids["r4"] = pagar(con, cajero, ana, {cargo(con, ids["luis"], "2026-12").id: 1000}, "2026-12-04 12:00:00",
                      monkeypatch)
    monkeypatch.setattr(cobros, "ahora", lambda: "2026-12-04 12:30:00")
    cobros.cancelar_recibo(con, admin, ids["r4"], "Se equivocó de alumno")
    return ids


def tabla(r: reportes.Reporte, titulo: str) -> reportes.Tabla:
    return next(t for t in r.tablas if t.titulo == titulo)


def test_ingresos(con, admin, club):
    r = reportes.ingresos(con, admin, date(2026, 12, 1), HOY)
    assert r.periodo == "Del 01/12/2026 al 04/12/2026"
    assert dict(r.cifras)["Total cobrado"] == "$1,840.00" and dict(r.cifras)["Recibos"] == "3"
    assert dict(r.cifras)["Cancelados"] == "1" and dict(r.cifras)["Transferencia"] == "$100.00"
    assert tabla(r, "Por concepto").filas == [["Mensualidad", 3, 184000]]
    assert tabla(r, "Por forma de pago").filas == [["Efectivo", 2, 174000], ["Transferencia", 1, 10000]]
    assert tabla(r, "Por día").filas == [["2026-12-03", 1, 114000], ["2026-12-04", 2, 70000]]
    recibos = tabla(r, "Recibos")
    assert [f[0] for f in recibos.filas] == ["0001/26", "0002/26", "0003/26", "0004/26"]
    assert recibos.filas[3][6:] == [0, "Cancelado"] and recibos.total == ["Total"] + [None] * 5 + [184000, None]
    # Solo un día
    r = reportes.ingresos(con, admin, HOY, HOY)
    assert r.periodo == "Del 04/12/2026" and dict(r.cifras)["Total cobrado"] == "$700.00"


def test_ingresos_valida_fechas_y_permiso(con, admin, cajero, club):
    with pytest.raises(ErrorUsuario, match="después"):
        reportes.ingresos(con, admin, HOY, date(2026, 12, 1))
    with pytest.raises(ErrorPermiso):
        reportes.ingresos(con, cajero, HOY, HOY)


def test_morosos(con, admin, club):
    r = reportes.morosos(con, admin, date(2026, 12, 11))         # ya venció diciembre
    familias = tabla(r, "Por familia")
    assert [f[0] for f in familias.filas] == ["Ana López", "José Peña"]          # el que más debe primero
    assert familias.total == ["Total", None, None, 3, 104000, None, None]
    cargos_v = tabla(r, "Cargos vencidos")
    assert [(f[0], f[1], f[6]) for f in cargos_v.filas] == [
        ("Ana López", "Luis López", 54000), ("José Peña", "Mateo Peña", 20000), ("José Peña", "Mateo Peña", 30000)]
    assert dict(r.cifras) == {"Total vencido": "$1,040.00", "Familias": "2", "Cargos": "3"}
    assert r.periodo == "Al 11/12/2026"


def test_becados(con, admin, club):
    r = reportes.becados(con, admin, "2026-12")
    assert tabla(r, "Becas vigentes").filas == [["Mateo Peña", "2015", 5000, "Buen promedio", "noviembre 2026",
                                                 "Sin fecha de fin"]]
    descuentos = tabla(r, "Descuentos de diciembre 2026")
    assert [(f[0], f[4]) for f in descuentos.filas] == [("Luis López", 6000), ("Mateo Peña", 30000)]
    assert descuentos.total == ["Total", None, None, 120000, 36000, 84000]
    assert dict(r.cifras) == {"Becas vigentes": "1", "Descuento del mes": "$360.00", "Con beca": "1",
                              "Por hermanos": "1"}
    assert r.periodo == "De diciembre 2026"
    assert reportes.becados(con, admin, "2026-10").tablas[0].filas == []


def test_altas_y_bajas(con, admin, club):
    j.dar_de_baja(con, admin, club["luis"], "Cambio de ciudad", HOY)
    r = reportes.altas_bajas(con, admin, ALTA, HOY)
    movs = tabla(r, "Movimientos")
    assert [(f[0], f[1], f[2]) for f in movs.filas] == [
        ("2026-11-01", "Alta", "Sofía López"), ("2026-11-01", "Alta", "Luis López"),
        ("2026-11-01", "Alta", "Mateo Peña"), ("2026-12-04", "Baja", "Luis López")]
    assert movs.filas[3][5] == "Cambio de ciudad" and movs.filas[3][6] == "Oscar Elías"
    assert tabla(r, "Por categoría").filas == [["2013", 1, 0, 0], ["2015", 2, 0, 1]]
    assert dict(r.cifras) == {"Altas": "3", "Reingresos": "0", "Bajas": "1", "Activos hoy": "2"}
    assert reportes.altas_bajas(con, admin, HOY, HOY).tablas[0].filas[0][1] == "Baja"


def test_corte_de_caja_de_todos(con, admin, club):
    r = reportes.corte_de_caja(con, admin, HOY)
    assert tabla(r, "Por quién cobró").filas == [["María Caja", 60000, 10000, 0, 70000]]
    assert tabla(r, "Por quién cobró").total == ["Total", 60000, 10000, 0, 70000]
    recibos = tabla(r, "Recibos")
    assert [(f[0], f[1], f[7], f[8]) for f in recibos.filas] == [
        ("0002/26", "09:00", 10000, "Vigente"), ("0003/26", "11:00", 60000, "Vigente"),
        ("0004/26", "12:00", 0, "Cancelado: Se equivocó de alumno")]
    assert recibos.filas[0][3] == "Mensualidad noviembre 2026 (Mateo)" and recibos.filas[0][5] == "SPEI 1"
    assert dict(r.cifras) == {"Efectivo a entregar": "$600.00", "Total del día": "$700.00", "Recibos": "2",
                              "Folios": "0002/26 a 0004/26", "Cancelados": "1"}


def test_corte_del_cajero_solo_es_suyo(con, admin, cajero, club):
    r = reportes.corte_de_caja(con, cajero, date(2026, 12, 3))
    assert tabla(r, "Recibos").filas == [] and r.periodo == "Del 03/12/2026 · María Caja"
    with pytest.raises(ErrorPermiso):
        reportes.corte_de_caja(con, cajero, HOY, admin.id)
    r = reportes.corte_de_caja(con, admin, date(2026, 12, 3), admin.id)
    assert dict(r.cifras)["Efectivo a entregar"] == "$1,140.00" and dict(r.cifras)["Folios"] == "0001/26"


def test_nombre_de_archivo(con, admin, club):
    assert reportes.ingresos(con, admin, date(2026, 12, 1), HOY).nombre_archivo() == \
        "Ingresos 2026-12-01 a 2026-12-04"
    assert reportes.becados(con, admin, "2026-12").nombre_archivo() == "Becas y descuentos diciembre 2026"
    assert reportes.corte_de_caja(con, admin, HOY).nombre_archivo() == "Corte de caja 2026-12-04"
    assert reportes.morosos(con, admin, HOY).nombre_archivo() == "Morosos 2026-12-04"


def test_excel(con, admin, club, tmp_path):
    r = reportes.ingresos(con, admin, date(2026, 12, 1), HOY)
    ruta = reportes.exportar_excel(r, "Club Nido Águila", tmp_path / "x" / "ingresos.xlsx")
    libro = load_workbook(ruta)
    assert libro.sheetnames == ["Resumen", "Por concepto", "Por forma de pago", "Por día", "Recibos"]
    assert libro["Resumen"]["A2"].value == "Ingresos — Del 01/12/2026 al 04/12/2026"
    h = libro["Por forma de pago"]
    assert [c.value for c in h[4]] == ["Forma de pago", "Recibos", "Importe"]
    assert (h["A5"].value, h["B5"].value, h["C5"].value) == ("Efectivo", 2, 1740.0)
    assert h["C5"].number_format == '"$"#,##0.00'
    assert (h["A7"].value, h["C7"].value) == ("Total", 1840.0) and h["C7"].font.bold
    dia = libro["Por día"]["A5"]
    assert dia.value.date() == date(2026, 12, 3) and dia.number_format == "dd/mm/yyyy"
    b = reportes.exportar_excel(reportes.becados(con, admin, "2026-12"), "Club", tmp_path / "b.xlsx")
    assert load_workbook(b)["Becas vigentes"]["C5"].value == 0.5


def test_html_del_pdf(con, admin, club):
    general = ajustes.leer_general(con)
    texto = reportes.html_reporte(reportes.corte_de_caja(con, admin, HOY), general)
    assert "Corte de caja" in texto and "Efectivo a entregar" in texto and "$600.00" in texto
    assert "Cancelado: Se equivocó de alumno" in texto and "<img" not in texto
    vacio = reportes.html_reporte(reportes.morosos(con, admin, date(2026, 11, 1)), general)
    assert "Sin datos en este periodo." in vacio
    con_logos = reportes.html_reporte(reportes.corte_de_caja(con, admin, HOY), general, ajustes.logos(con))
    assert con_logos.count("<img") == 2 and "escudo.png" in con_logos and "nazario.png" in con_logos


def test_nombre_de_hoja_unico():
    usados: set[str] = set()
    assert reportes._nombre_hoja("Descuentos de diciembre 2026: becas/hermanos", usados) == \
        "Descuentos de diciembre 2026- b"
    assert reportes._nombre_hoja("Descuentos de diciembre 2026: becas/hermanos", usados) == \
        "Descuentos de diciembre 202 (2)"
