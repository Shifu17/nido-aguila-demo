"""Aviso de privacidad para que el tutor lo firme (LFPDPPP).

Genera el HTML del aviso con los datos del club, del tutor y de sus hijos. La pantalla lo
convierte en PDF para imprimirlo. Es un texto modelo: el club puede pedir que lo revise un abogado.
"""
from __future__ import annotations

from collections.abc import Sequence
from html import escape
from pathlib import Path

from nido_aguila import paleta
from nido_aguila.servicios.ajustes import General
from nido_aguila.servicios.jugadores import Jugador, Tutor
from nido_aguila.servicios.tiempo import fecha_corta, fecha_larga, hoy


LADO_LOGO = 60


def _encabezado(nombre_club: str, logos: Sequence[Path]) -> str:
    """Título del aviso con los logos del club (los que existan) a la izquierda."""
    titulo = (f'<span style="font-size: 15pt; font-weight: bold; color: {paleta.MARINO};">Aviso de privacidad</span>'
              f'<br><span style="color: {paleta.SUAVE};">{nombre_club}</span>')
    hay = [x for x in logos if x.exists()]
    imagenes = "&nbsp;".join(
        f'<img src="{escape(x.resolve().as_uri())}" width="{LADO_LOGO}" height="{LADO_LOGO}">' for x in hay)
    celda_logos = f'<td width="{(LADO_LOGO + 8) * len(hay) + 6}" valign="middle">{imagenes}</td>' if hay else ""
    return (f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom: 6px;"><tr>'
            f'{celda_logos}<td valign="middle">{titulo}</td></tr></table>')


def html_aviso(club: General, tutor: Tutor, hijos: list[Jugador], logos: Sequence[Path] = ()) -> str:
    nombre_club = escape(club.club_nombre)
    domicilio = escape(club.domicilio) or "el domicilio del club"
    contacto = escape(club.telefono) or "los teléfonos del club"
    lista_hijos = "".join(
        f"<li>{escape(j.nombre)} (nacimiento: {fecha_corta(j.fecha_nac)})</li>" for j in hijos
    ) or "<li>&nbsp;</li>"
    return f"""
<html><body style="font-family: 'Segoe UI', Arial; font-size: 10pt; color: {paleta.TEXTO};">
{_encabezado(nombre_club, logos)}

<p><b>Responsable.</b> {nombre_club}, con domicilio en {domicilio}, es responsable de los datos personales que
nos proporciona y de su protección, conforme a la Ley Federal de Protección de Datos Personales en Posesión
de los Particulares.</p>

<p><b>Datos que recabamos.</b> Del padre, madre o tutor: nombre, teléfonos, correo electrónico y un contacto
de emergencia. Del jugador: nombre, fecha de nacimiento y categoría. <b>Datos sensibles:</b> información de
salud del jugador (tipo de sangre, alergias, padecimientos, medicamentos, servicio médico y certificado
médico).</p>

<p><b>Para qué los usamos.</b> (1) Inscribir al jugador y asignarle su categoría; (2) llevar el control de
mensualidades, cargos y recibos; (3) enviarle recordatorios de pago y avisos del club por teléfono o
WhatsApp; (4) atender al jugador y avisarle a usted en caso de una emergencia durante entrenamientos,
partidos o viajes. No usamos sus datos para otros fines.</p>

<p><b>Con quién los compartimos.</b> No vendemos ni compartimos sus datos. Solo se darían a servicios médicos
en una emergencia o a una autoridad que los pida conforme a la ley.</p>

<p><b>Cómo los protegemos.</b> Se guardan en la computadora del club, en un programa con usuario y
contraseña. La información de salud solo la consultan los administradores del club y cada consulta queda
registrada.</p>

<p><b>Sus derechos.</b> Usted puede acceder a sus datos, pedir que se corrijan, que se cancelen u oponerse a
su uso (derechos ARCO), y retirar su consentimiento, con una solicitud por escrito en {domicilio} o al
{contacto}. Le responderemos en los plazos que marca la ley. Cualquier cambio a este aviso se dará a conocer
en las instalaciones del club.</p>

<p><b>Consentimiento.</b> He leído este aviso de privacidad y otorgo mi consentimiento expreso para que
{nombre_club} trate los datos personales, incluidos los datos de salud, de mis hijos:</p>
<ul>{lista_hijos}</ul>

<br>
<table width="100%" cellspacing="0" cellpadding="4">
<tr>
<td width="55%">Nombre del padre, madre o tutor:<br><b>{escape(tutor.nombre)}</b></td>
<td width="45%">Fecha: {fecha_larga(hoy())}</td>
</tr>
<tr><td colspan="2"><br><br><br>_______________________________________<br>Firma</td></tr>
</table>
</body></html>
"""
