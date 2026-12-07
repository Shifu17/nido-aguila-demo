"""Reportes: ingresos, morosos, becados, altas y bajas, y corte de caja, para ver, guardar en Excel o en PDF.

Cada reporte es un `Reporte` con cifras de resumen y una o varias tablas. Los valores van sin formato
(dinero en centavos, fechas ISO, porcentajes en centésimas) y cada columna dice su tipo: la pantalla, el
Excel y el PDF los presentan cada uno a su manera. Sin Qt.
"""
from __future__ import annotations

import html
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from nido_aguila.paleta import AMARILLO, MARINO, SUAVE, sin_gato
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import cobros, resumen
from nido_aguila.servicios.ajustes import General
from nido_aguila.servicios.dinero import formato, porcentaje_texto
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario
from nido_aguila.servicios.jugadores import buscar_jugadores, telefono_texto
from nido_aguila.servicios.tiempo import ahora, de_iso, fecha_corta, hoy, iso
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

TIPOS = ("texto", "dinero", "entero", "fecha", "porcentaje")
REPORTES = {
    "ingresos": "Ingresos",
    "morosos": "Morosos",
    "becados": "Becas y descuentos",
    "altas_bajas": "Altas y bajas",
    "corte": "Corte de caja",
}


@dataclass(frozen=True)
class Columna:
    nombre: str
    tipo: str = "texto"


@dataclass
class Tabla:
    titulo: str
    columnas: list[Columna]
    filas: Sequence[Sequence[object]]
    total: Sequence[object] | None = None      # renglón de totales (None en las celdas que no llevan)
    nota: str = ""


@dataclass
class Reporte:
    clave: str
    titulo: str
    periodo: str                            # «Del 01/12/2026 al 04/12/2026», «Al 04/12/2026»…
    tablas: list[Tabla]
    cifras: list[tuple[str, str]] = field(default_factory=list)   # (título, valor ya con formato)
    generado: str = ""
    por: str = ""

    def nombre_archivo(self) -> str:
        """Sin caracteres que Windows no acepta: «Ingresos 2026-12-01 a 2026-12-04»."""
        texto = re.sub(r"(\d{2})/(\d{2})/(\d{4})", r"\3-\2-\1", f"{self.titulo} {self.periodo}")
        texto = re.sub(r"^(.*?) (Del|Al|De) ", r"\1 ", texto)
        texto = texto.replace(" al ", " a ")
        return re.sub(r'[<>:"/\\|?*]', "-", texto).strip()


def celda_texto(valor: object, tipo: str) -> str:
    """El valor como se lee en pantalla y en el PDF."""
    if valor is None or valor == "":
        return ""
    if tipo == "dinero":
        return formato(int(valor))  # type: ignore[arg-type]
    if tipo == "porcentaje":
        return porcentaje_texto(int(valor))  # type: ignore[arg-type]
    if tipo == "fecha" and _es_fecha(valor):
        return fecha_corta(valor)  # type: ignore[arg-type]
    return str(valor)


def _es_fecha(valor: object) -> bool:
    """Las celdas de fecha traen ISO; la de totales trae la palabra «Total»."""
    return isinstance(valor, date) or (isinstance(valor, str) and re.match(r"\d{4}-\d{2}-\d{2}", valor) is not None)


def _periodo(desde: date, hasta: date) -> str:
    if desde > hasta:
        raise ErrorUsuario("La fecha inicial es después de la final.")
    if desde == hasta:
        return f"Del {fecha_corta(desde)}"
    return f"Del {fecha_corta(desde)} al {fecha_corta(hasta)}"


def _nuevo(clave: str, periodo: str, por: Sesion, tablas: list[Tabla], cifras: list[tuple[str, str]]) -> Reporte:
    return Reporte(clave, REPORTES[clave], periodo, tablas, cifras, ahora(), por.nombre)


def _rango(desde: date, hasta: date) -> tuple[str, str]:
    return iso(desde), iso(hasta + timedelta(days=1))


# --- Ingresos ------------------------------------------------------------------------------------

def ingresos(con: sqlite3.Connection, por: Sesion | None, desde: date, hasta: date) -> Reporte:
    """Lo cobrado con recibo (sin los cancelados): por concepto, por forma de pago, por día y cada recibo."""
    sesion = requiere_admin(por)
    periodo = _periodo(desde, hasta)
    inicio, fin = _rango(desde, hasta)
    filtro = "p.cancelado = 0 AND p.fecha >= ? AND p.fecha < ?"
    conceptos = con.execute(
        "SELECT co.nombre, COUNT(DISTINCT p.id), SUM(a.monto) FROM aplicaciones a JOIN pagos p ON p.id = a.pago_id"
        " JOIN cargos c ON c.id = a.cargo_id JOIN conceptos co ON co.id = c.concepto_id WHERE " + filtro +
        " GROUP BY co.id ORDER BY SUM(a.monto) DESC, co.nombre", (inicio, fin)).fetchall()
    metodos = con.execute("SELECT p.metodo, COUNT(*), SUM(p.total) FROM pagos p WHERE " + filtro +
                          " GROUP BY p.metodo ORDER BY SUM(p.total) DESC", (inicio, fin)).fetchall()
    dias = con.execute("SELECT substr(p.fecha, 1, 10), COUNT(*), SUM(p.total) FROM pagos p WHERE " + filtro +
                       " GROUP BY 1 ORDER BY 1", (inicio, fin)).fetchall()
    recibos = sorted(cobros.buscar_recibos(con, desde=desde, hasta=hasta), key=lambda r: (r.fecha, r.folio))
    vigentes = [r for r in recibos if not r.cancelado]
    total = sum(r.total for r in vigentes)
    n = len(vigentes)

    def tabla_suma(titulo: str, primera: Columna, filas: list[list[object]]) -> Tabla:
        return Tabla(titulo, [primera, Columna("Recibos", "entero"), Columna("Importe", "dinero")], filas,
                     ["Total", n, total])

    tablas = [
        tabla_suma("Por concepto", Columna("Concepto"), [[f[0], f[1], f[2]] for f in conceptos]),
        tabla_suma("Por forma de pago", Columna("Forma de pago"), [[cobros.METODOS[f[0]], f[1], f[2]] for f in metodos]),
        tabla_suma("Por día", Columna("Fecha", "fecha"), [[f[0], f[1], f[2]] for f in dias]),
        Tabla("Recibos", [Columna("Folio"), Columna("Fecha", "fecha"), Columna("Tutor"), Columna("Jugadores"),
                          Columna("Forma de pago"), Columna("Cobró"), Columna("Importe", "dinero"), Columna("Estado")],
              [[r.folio, r.fecha, r.tutor, ", ".join(r.jugadores), r.metodo_texto, r.cobro,
                0 if r.cancelado else r.total, "Cancelado" if r.cancelado else "Vigente"] for r in recibos],
              ["Total", None, None, None, None, None, total, None],
              "Los recibos cancelados aparecen con importe $0.00: no suman."),
    ]
    tablas[0].nota = "Un recibo puede pagar varios conceptos: por eso la suma de recibos por concepto puede ser mayor."
    cancelados = len(recibos) - n
    cifras = [("Total cobrado", formato(total)), ("Recibos", str(n))]
    cifras += [(nombre, formato(f[2])) for nombre, f in ((cobros.METODOS[f[0]], f) for f in metodos)]
    if cancelados:
        cifras.append(("Cancelados", str(cancelados)))
    return _nuevo("ingresos", periodo, sesion, tablas, cifras)


# --- Morosos -------------------------------------------------------------------------------------

def morosos(con: sqlite3.Connection, por: Sesion | None, al: date | None = None) -> Reporte:
    """Familias con pagos vencidos y el detalle de cada cargo vencido."""
    sesion = requiere_admin(por)
    al = al or hoy()
    familias = resumen.adeudos_vencidos(con, al)
    tutores = {a.tutor_id: a for a in familias}
    cargos = sorted(resumen.cargos_vencidos(con, al),
                    key=lambda c: (tutores[c.tutor_id].tutor, c.vence or "", c.jugador))
    total = sum(a.saldo for a in familias)
    tablas = [
        Tabla("Por familia", [Columna("Tutor"), Columna("Teléfono"), Columna("Hijos"), Columna("Cargos", "entero"),
                              Columna("Debe", "dinero"), Columna("Vencido desde", "fecha"),
                              Columna("Días de atraso", "entero")],
              [[a.tutor, telefono_texto(a.telefono), ", ".join(a.hijos), a.cargos, a.saldo, iso(a.desde),
                (al - a.desde).days] for a in familias],
              ["Total", None, None, len(cargos), total, None, None]),
        Tabla("Cargos vencidos", [Columna("Tutor"), Columna("Jugador"), Columna("Concepto"), Columna("Vence", "fecha"),
                                  Columna("Importe", "dinero"), Columna("Abonado", "dinero"),
                                  Columna("Saldo", "dinero")],
              [[tutores[c.tutor_id].tutor, c.jugador, c.descripcion, c.vence, c.neto, c.abonado, c.saldo]
               for c in cargos],
              ["Total", None, None, None, sum(c.neto for c in cargos), sum(c.abonado for c in cargos), total]),
    ]
    cifras = [("Total vencido", formato(total)), ("Familias", str(len(familias))), ("Cargos", str(len(cargos)))]
    return _nuevo("morosos", f"Al {fecha_corta(al)}", sesion, tablas, cifras)


# --- Becados -------------------------------------------------------------------------------------

def becados(con: sqlite3.Connection, por: Sesion | None, periodo: str) -> Reporte:
    """Becas vigentes en el mes y los descuentos (becas y hermanos) de sus mensualidades."""
    sesion = requiere_admin(por)
    periodo = cg.validar_mes(periodo)
    filas_j = {f.jugador.id: f for f in buscar_jugadores(con, estatus=None)}
    becas = sorted((b for b in cg.listar_becas(con) if b.vigente_en(periodo)), key=lambda b: b.jugador.casefold())
    mensualidades = sorted((c for c in cg.cargos_vigentes(con)
                            if c.tipo == "mensualidad" and c.periodo == periodo and c.descuento),
                           key=lambda c: c.jugador.casefold())
    tipo_desc = Counter("Beca" if (c.motivo_descuento or "").startswith("Beca") else "Hermanos" for c in mensualidades)
    total_desc = sum(c.descuento for c in mensualidades)

    def categoria(jugador_id: int) -> str:
        f = filas_j.get(jugador_id)
        return (f.categoria + (" (baja)" if f.jugador.estatus == "baja" else "")) if f else ""

    tablas = [
        Tabla("Becas vigentes", [Columna("Jugador"), Columna("Categoría"), Columna("Beca", "porcentaje"),
                                 Columna("Motivo"), Columna("Desde"), Columna("Hasta")],
              [[b.jugador, categoria(b.jugador_id), b.porcentaje, b.motivo, cg.periodo_texto(b.desde),
                cg.periodo_texto(b.hasta) if b.hasta else "Sin fecha de fin"] for b in becas]),
        Tabla(f"Descuentos de {cg.periodo_texto(periodo)}",
              [Columna("Jugador"), Columna("Categoría"), Columna("Descuento"), Columna("Cuota", "dinero"),
               Columna("Descuento", "dinero"), Columna("A pagar", "dinero")],
              [[c.jugador, categoria(c.jugador_id), c.motivo_descuento or "", c.importe, c.descuento, c.neto]
               for c in mensualidades],
              ["Total", None, None, sum(c.importe for c in mensualidades), total_desc,
               sum(c.neto for c in mensualidades)],
              "Solo mensualidades ya generadas. Con beca y hermanos a la vez se aplica solo el descuento mayor."),
    ]
    cifras = [("Becas vigentes", str(len(becas))), ("Descuento del mes", formato(total_desc)),
              ("Con beca", str(tipo_desc["Beca"])), ("Por hermanos", str(tipo_desc["Hermanos"]))]
    return _nuevo("becados", f"De {cg.periodo_texto(periodo)}", sesion, tablas, cifras)


# --- Altas y bajas -------------------------------------------------------------------------------

MOVIMIENTOS = {"alta": "Alta", "baja": "Baja", "reingreso": "Reingreso"}


def altas_bajas(con: sqlite3.Connection, por: Sesion | None, desde: date, hasta: date) -> Reporte:
    sesion = requiere_admin(por)
    periodo = _periodo(desde, hasta)
    filas = con.execute(
        "SELECT m.fecha, m.tipo, j.nombre, c.nombre AS categoria, t.nombre AS tutor, COALESCE(m.motivo, '') AS motivo,"
        " COALESCE(u.nombre, '') AS usuario FROM movimientos_jugador m JOIN jugadores j ON j.id = m.jugador_id"
        " JOIN categorias c ON c.id = j.categoria_id JOIN tutores t ON t.id = j.tutor_id"
        " LEFT JOIN usuarios u ON u.id = m.usuario_id WHERE m.fecha >= ? AND m.fecha <= ?"
        " ORDER BY m.fecha, m.id", (iso(desde), iso(hasta))).fetchall()
    cuenta = Counter(f["tipo"] for f in filas)
    por_categoria: dict[str, Counter[str]] = defaultdict(Counter)
    for f in filas:
        por_categoria[f["categoria"]][f["tipo"]] += 1
    orden = [n for n, in con.execute("SELECT nombre FROM categorias ORDER BY orden, nombre")]
    activos = con.execute("SELECT COUNT(*) FROM jugadores WHERE estatus='activo'").fetchone()[0]
    tablas = [
        Tabla("Movimientos", [Columna("Fecha", "fecha"), Columna("Movimiento"), Columna("Jugador"),
                              Columna("Categoría"), Columna("Tutor"), Columna("Motivo"), Columna("Registró")],
              [[f["fecha"], MOVIMIENTOS[f["tipo"]], f["nombre"], f["categoria"], f["tutor"], f["motivo"], f["usuario"]]
               for f in filas],
              nota="La categoría es la actual del jugador."),
        Tabla("Por categoría", [Columna("Categoría"), Columna("Altas", "entero"), Columna("Reingresos", "entero"),
                                Columna("Bajas", "entero")],
              [[n, por_categoria[n]["alta"], por_categoria[n]["reingreso"], por_categoria[n]["baja"]]
               for n in orden if n in por_categoria],
              ["Total", cuenta["alta"], cuenta["reingreso"], cuenta["baja"]]),
    ]
    cifras = [("Altas", str(cuenta["alta"])), ("Reingresos", str(cuenta["reingreso"])),
              ("Bajas", str(cuenta["baja"])), ("Activos hoy", str(activos))]
    return _nuevo("altas_bajas", periodo, sesion, tablas, cifras)


# --- Corte de caja -------------------------------------------------------------------------------

def corte_de_caja(con: sqlite3.Connection, por: Sesion | None, dia: date,
                  usuario_id: int | None = None) -> Reporte:
    """Lo cobrado en el día por forma de pago y por quién cobró, con cada folio (también los cancelados).

    Un cajero solo ve su propio corte; un administrador, el de todos o el de uno.
    """
    if por is None:
        raise ErrorUsuario("Inicia sesión para ver el corte de caja.")
    if not por.es_admin:
        if usuario_id not in (None, por.id):
            raise ErrorPermiso("Solo puedes ver tu propio corte de caja.")
        usuario_id = por.id
    inicio, fin = _rango(dia, dia)
    ids = [f[0] for f in con.execute(
        "SELECT id FROM pagos WHERE fecha >= ? AND fecha < ?" + (" AND usuario_id = ?" if usuario_id else "")
        + " ORDER BY anio_folio, consecutivo", (inicio, fin, usuario_id) if usuario_id else (inicio, fin))]
    recibos = [cobros.obtener_recibo(con, i) for i in ids]
    vigentes = [r for r in recibos if not r.cancelado]
    por_usuario: dict[str, Counter[str]] = defaultdict(Counter)
    for r in vigentes:
        por_usuario[r.cobro][r.metodo] += r.total
    metodos = list(cobros.METODOS)
    totales = Counter({m: sum(r.total for r in vigentes if r.metodo == m) for m in metodos})
    total = sum(totales.values())
    tablas = [
        Tabla("Por quién cobró", [Columna("Cobró")] + [Columna(cobros.METODOS[m], "dinero") for m in metodos]
              + [Columna("Total", "dinero")],
              [[quien] + [c[m] for m in metodos] + [sum(c.values())] for quien, c in sorted(por_usuario.items())],
              ["Total"] + [totales[m] for m in metodos] + [total]),
        Tabla("Recibos", [Columna("Folio"), Columna("Hora"), Columna("Tutor"), Columna("Conceptos"),
                          Columna("Forma de pago"), Columna("Referencia"), Columna("Cobró"),
                          Columna("Importe", "dinero"), Columna("Estado")],
              [[r.folio, r.fecha[11:16], r.tutor, "; ".join(f"{x.descripcion} ({x.jugador.split()[0]})" for x in r.lineas),
                r.metodo_texto, r.referencia or "", r.cobro, 0 if r.cancelado else r.total,
                f"Cancelado: {r.motivo_cancelacion}" if r.cancelado else "Vigente"] for r in recibos],
              ["Total", None, None, None, None, None, None, total, None],
              "Los recibos cancelados aparecen con importe $0.00: el folio se conserva y no suma."),
    ]
    cifras = [("Efectivo a entregar", formato(totales["efectivo"])), ("Total del día", formato(total)),
              ("Recibos", str(len(vigentes)))]
    if recibos:
        cifras.append(("Folios", f"{recibos[0].folio} a {recibos[-1].folio}" if len(recibos) > 1
                       else recibos[0].folio))
    if len(recibos) > len(vigentes):
        cifras.append(("Cancelados", str(len(recibos) - len(vigentes))))
    quien = ""
    if usuario_id:
        f = con.execute("SELECT nombre FROM usuarios WHERE id=?", (usuario_id,)).fetchone()
        quien = f" · {f[0]}" if f else ""
    return _nuevo("corte", f"Del {fecha_corta(dia)}{quien}", por, tablas, cifras)


# --- Excel ---------------------------------------------------------------------------------------

def _nombre_hoja(titulo: str, usados: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", "-", titulo)[:31] or "Hoja"
    nombre, n = base, 2
    while nombre in usados:
        sufijo = f" ({n})"
        nombre, n = base[:31 - len(sufijo)] + sufijo, n + 1
    usados.add(nombre)
    return nombre


def exportar_excel(r: Reporte, club: str, ruta: Path) -> Path:
    """Libro de Excel: una hoja de resumen y una por tabla, con números de verdad (se pueden sumar)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    marino, gris = sin_gato(MARINO), sin_gato(SUAVE)
    encabezado_relleno = PatternFill("solid", fgColor=marino)
    linea = Side(style="thin", color=marino)
    formatos = {"dinero": '"$"#,##0.00', "entero": "0", "fecha": "dd/mm/yyyy", "porcentaje": "0.##%"}

    def valor_excel(valor: object, tipo: str) -> object:
        if valor is None or valor == "":
            return None
        if tipo == "dinero":
            return int(valor) / 100  # type: ignore[arg-type]
        if tipo == "porcentaje":
            return int(valor) / 10000  # type: ignore[arg-type]
        if tipo == "fecha" and isinstance(valor, str) and _es_fecha(valor):
            return de_iso(valor[:10])
        return valor

    libro = Workbook()
    hoja = libro.active
    assert hoja is not None
    usados: set[str] = set()
    hoja.title = _nombre_hoja("Resumen", usados)
    hoja["A1"] = club
    hoja["A1"].font = Font(bold=True, size=14, color=marino)
    hoja["A2"] = f"{r.titulo} — {r.periodo}"
    hoja["A2"].font = Font(bold=True, size=12)
    hoja["A3"] = f"Generado el {fecha_corta(r.generado)} {r.generado[11:16]} por {r.por}"
    hoja["A3"].font = Font(italic=True, color=gris)
    for i, (titulo, valor) in enumerate(r.cifras, start=5):
        hoja.cell(i, 1, titulo).font = Font(bold=True)
        hoja.cell(i, 2, valor).alignment = Alignment(horizontal="right")
    hoja.column_dimensions["A"].width = 28
    hoja.column_dimensions["B"].width = 22

    for t in r.tablas:
        h = libro.create_sheet(_nombre_hoja(t.titulo, usados))
        h["A1"] = f"{r.titulo}: {t.titulo}"
        h["A1"].font = Font(bold=True, size=12, color=marino)
        h["A2"] = f"{club} · {r.periodo}"
        h["A2"].font = Font(color=gris)
        fila0 = 4
        anchos = [len(c.nombre) for c in t.columnas]
        for j, c in enumerate(t.columnas, start=1):
            celda = h.cell(fila0, j, c.nombre)
            celda.font = Font(bold=True, color="FFFFFF")
            celda.fill = encabezado_relleno
            celda.alignment = Alignment(horizontal="right" if c.tipo in ("dinero", "entero", "porcentaje")
                                        else "left")
        for i, fila in enumerate(t.filas, start=fila0 + 1):
            for j, (c, valor) in enumerate(zip(t.columnas, fila), start=1):
                celda = h.cell(i, j, valor_excel(valor, c.tipo))  # type: ignore[arg-type]
                if c.tipo in formatos:
                    celda.number_format = formatos[c.tipo]
                anchos[j - 1] = max(anchos[j - 1], len(celda_texto(valor, c.tipo)))
        ultima = fila0 + len(t.filas)
        if t.filas:
            h.auto_filter.ref = f"A{fila0}:{get_column_letter(len(t.columnas))}{ultima}"
        if t.total is not None:
            ultima += 1
            for j, (c, valor) in enumerate(zip(t.columnas, t.total), start=1):
                celda = h.cell(ultima, j, valor_excel(valor, c.tipo))  # type: ignore[arg-type]
                celda.font = Font(bold=True)
                celda.border = Border(top=linea)
                if c.tipo in formatos:
                    celda.number_format = formatos[c.tipo]
        if t.nota:
            h.cell(ultima + 2, 1, t.nota).font = Font(italic=True, color=gris)
        h.freeze_panes = f"A{fila0 + 1}"
        for j, ancho in enumerate(anchos, start=1):
            h.column_dimensions[get_column_letter(j)].width = min(max(ancho + 3, 10), 60)
        h.sheet_properties.tabColor = sin_gato(AMARILLO)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)
    return ruta


# --- PDF (HTML que la pantalla convierte en hoja carta) -------------------------------------------

def html_reporte(r: Reporte, club: General, logos: Sequence[Path] = ()) -> str:
    e = html.escape
    derecha = {"dinero", "entero", "porcentaje"}
    partes = ["<html><body style=\"font-family:'Segoe UI'; font-size:8.5pt; color:#1b2533;\">",
              "<table width='100%' cellspacing='0' cellpadding='0'><tr>"]
    hay = [x for x in logos if x.exists()]
    if hay:
        imagenes = "&nbsp;".join(f"<img src='{e(x.resolve().as_uri())}' width='50' height='50'>" for x in hay)
        partes.append(f"<td width='{58 * len(hay)}' valign='middle'>{imagenes}</td>")
    partes.append(f"<td valign='middle'><span style='font-size:13pt; font-weight:700; color:{MARINO};'>{e(club.club_nombre)}"
                  f"</span><br><span style='color:{SUAVE};'>{e(club.domicilio)}"
                  f"{' · Tel. ' + e(club.telefono) if club.telefono else ''}</span></td>")
    partes.append(f"<td align='right' valign='middle'><span style='font-size:13pt; font-weight:700;'>{e(r.titulo)}</span>"
                  f"<br>{e(r.periodo)}<br><span style='color:{SUAVE};'>Generado el {fecha_corta(r.generado)} "
                  f"{r.generado[11:16]} por {e(r.por)}</span></td></tr></table>")
    if r.cifras:
        partes.append("<table width='100%' cellspacing='6' cellpadding='6' style='margin-top:8px;'><tr>")
        for titulo, valor in r.cifras:
            partes.append(f"<td style='background-color:#f4f6f9; border:1px solid #dde2ea;'>"
                          f"<span style='color:{SUAVE};'>{e(titulo)}</span><br>"
                          f"<span style='font-size:11pt; font-weight:700; color:{MARINO};'>{e(valor)}</span></td>")
        partes.append("</tr></table>")
    for t in r.tablas:
        partes.append(f"<p style='font-size:10pt; font-weight:700; color:{MARINO}; margin-top:12px; margin-bottom:4px;'>"
                      f"{e(t.titulo)}</p>")
        if not t.filas:
            partes.append(f"<p style='color:{SUAVE};'>Sin datos en este periodo.</p>")
            continue
        ancho = "60%" if len(t.columnas) <= 3 else "100%"
        partes.append(f"<table width='{ancho}' cellspacing='0' cellpadding='4' style='border-collapse:collapse;'><tr>")
        for c in t.columnas:
            alinear = "right" if c.tipo in derecha else "left"
            partes.append(f"<th align='{alinear}' style='background-color:{MARINO}; color:white;'>{e(c.nombre)}</th>")
        partes.append("</tr>")
        for i, fila in enumerate(t.filas):
            fondo = " style='background-color:#f7f9fc;'" if i % 2 else ""
            partes.append(f"<tr{fondo}>" + "".join(
                f"<td align='{'right' if c.tipo in derecha else 'left'}'>{e(celda_texto(v, c.tipo))}</td>"
                for c, v in zip(t.columnas, fila)) + "</tr>")
        if t.total is not None:
            partes.append("<tr>" + "".join(
                f"<td align='{'right' if c.tipo in derecha else 'left'}' style='font-weight:700; "
                f"border-top:1px solid {MARINO};'>{e(celda_texto(v, c.tipo))}</td>"
                for c, v in zip(t.columnas, t.total)) + "</tr>")
        partes.append("</table>")
        if t.nota:
            partes.append(f"<p style='color:{SUAVE}; font-size:7.5pt;'>{e(t.nota)}</p>")
    partes.append("</body></html>")
    return "".join(partes)
