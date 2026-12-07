"""HTML del recibo de pago. La hoja carta lleva dos recibos iguales: "Original — Tutor" y "Copia — Administración".

La pantalla acomoda cada copia en media hoja (ui/documentos.py); aquí solo se arma el contenido.
"""
from __future__ import annotations

from collections.abc import Sequence
from html import escape
from pathlib import Path

from nido_aguila import paleta

from nido_aguila.servicios.ajustes import General
from nido_aguila.servicios.cobros import Recibo
from nido_aguila.servicios.dinero import con_letra, formato
from nido_aguila.servicios.jugadores import telefono_texto
from nido_aguila.servicios.tiempo import fecha_corta

COPIAS = ("Original — Tutor", "Copia — Administración")
MARINO, AMARILLO, GRIS, ROJO = paleta.MARINO, paleta.AMARILLO, paleta.SUAVE, paleta.ROJO
LADO_LOGO = 54


def _logos_html(logos: Sequence[Path]) -> tuple[str, int]:
    """Los logos que existan, uno junto al otro, y el ancho que ocupan."""
    hay = [x for x in logos if x.exists()]
    html = "&nbsp;".join(f'<img src="{x.resolve().as_uri()}" width="{LADO_LOGO}" height="{LADO_LOGO}">' for x in hay)
    return html, (LADO_LOGO + 8) * len(hay)


def html_recibo(club: General, r: Recibo, copia: str, logos: Sequence[Path] = ()) -> str:
    datos_club = " · ".join(escape(x) for x in (club.domicilio, f"Tel. {club.telefono}" if club.telefono else "")
                            if x)
    imagen, ancho_logos = _logos_html(logos)
    hora = r.fecha[11:16]
    filas = "".join(
        f"<tr><td>{escape(linea.jugador)} <span style='color:{GRIS}'>#{linea.numero}</span></td>"
        f"<td>{escape(linea.descripcion)}</td>"
        f"<td align='right'>{formato(linea.monto)}</td>"
        f"<td align='right' style='color:{GRIS if linea.saldo == 0 else ROJO}'>{formato(linea.saldo)}</td></tr>"
        for linea in r.lineas)
    referencia = f" · Ref. {escape(r.referencia)}" if r.referencia else ""
    cancelado = ""
    if r.cancelado:
        cancelado = (f"<p style='color:{ROJO}; font-size:11pt; font-weight:bold; margin:4px 0;'>RECIBO CANCELADO"
                     f" el {fecha_corta(r.fecha_cancelacion)} por {escape(r.cancelado_por or '')}: "
                     f"{escape(r.motivo_cancelacion or '')}</p>")
    saldo = (f"<span style='color:{ROJO}'>Queda pendiente de estos conceptos: {formato(r.saldo)}</span>"
             if r.saldo else "Estos conceptos quedan pagados.")
    return f"""
<html><body style="font-family: 'Segoe UI', Arial; font-size: 9pt; color: #1b2533;">
<table width="100%" cellspacing="0" cellpadding="0">
<tr>
<td width="{ancho_logos}" valign="middle">{imagen}</td>
<td valign="middle">
  <span style="font-size: 13pt; font-weight: bold; color: {MARINO};">{escape(club.club_nombre)}</span><br>
  <span style="color: {GRIS};">{datos_club}</span>
</td>
<td align="right" valign="top">
  <span style="font-size: 12pt; font-weight: bold; color: {MARINO};">RECIBO DE PAGO</span><br>
  <span style="font-size: 12pt; font-weight: bold; color: {MARINO}; background-color: {AMARILLO};">&nbsp;Folio {r.folio}&nbsp;</span><br>
  <span>{fecha_corta(r.fecha)} {hora}</span>
</td>
</tr>
</table>
<p style="margin: 6px 0 2px 0;"><span style="color: {GRIS};">{escape(copia)}</span></p>
{cancelado}
<p style="margin: 2px 0 6px 0;">Recibimos de <b>{escape(r.tutor)}</b>
<span style="color: {GRIS};">· Tel. {telefono_texto(r.telefono)}</span></p>
<table width="100%" cellspacing="0" cellpadding="3" style="border-collapse: collapse;">
<tr style="background-color: #eef1f6; color: {MARINO};">
<th align="left">Jugador</th><th align="left">Concepto</th><th align="right">Pagado</th>
<th align="right">Saldo</th></tr>
{filas}
<tr><td colspan="2" align="right" style="border-top: 1px solid #c9d0db;"><b>Total</b></td>
<td align="right" style="border-top: 1px solid #c9d0db;"><b>{formato(r.total)}</b></td>
<td style="border-top: 1px solid #c9d0db;"></td></tr>
</table>
<p style="margin: 4px 0 2px 0;">Son: <b>{con_letra(r.total)}</b></p>
<p style="margin: 2px 0;">Forma de pago: {r.metodo_texto}{referencia} · Cobró: {escape(r.cobro)}</p>
<p style="margin: 2px 0;">{saldo}</p>
<br>
<table width="100%" cellspacing="0" cellpadding="0"><tr>
<td width="55%"></td>
<td align="center" style="border-top: 1px solid #1b2533; color: {GRIS};">Firma y sello de recibido</td>
</tr></table>
</body></html>"""


def htmls_recibo(club: General, r: Recibo, logos: Sequence[Path] = ()) -> list[str]:
    """Las dos copias de la hoja carta."""
    return [html_recibo(club, r, copia, logos) for copia in COPIAS]
