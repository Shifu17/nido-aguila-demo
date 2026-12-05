<div align="center">

<img src="nido_aguila/recursos/icono.png" alt="Club Nido Águila" width="120">

# Club Nido Águila

**Sistema de gestión para el club de fútbol**

Jugadores y tutores · Mensualidades y recibos · Avisos por WhatsApp · Uniformes y utilería · Reportes

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0f2a44?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-0f2a44?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/PySide6-Qt%206-0f2a44?logo=qt&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-local-0f2a44?logo=sqlite&logoColor=white)
![Versión](https://img.shields.io/github/v/release/Shifu17/nido-aguila-demo?label=versi%C3%B3n&color=e8a823)

</div>

---

Programa de escritorio para Windows que lleva el control del club en una sola computadora, sin internet y sin servidores: quién está inscrito, quién debe, qué se cobró y con qué folio. Cada cobro genera su recibo, y los padres reciben recordatorios por WhatsApp antes de que venza su pago.

## Descargar e instalar

**[⬇ Descargar la última versión](https://github.com/Shifu17/nido-aguila-demo/releases/latest)** → baja `NidoAguila-Setup-<versión>.exe` y ábrelo.

- Windows 10 u 11 (64 bits). No pide permisos de administrador.
- Si aparece «Windows protegió su PC»: **Más información → Ejecutar de todas formas** (el instalador no está firmado).
- Las versiones nuevas llegan solas: al abrir, el programa avisa y se actualiza con un clic (antes hace un respaldo).
- Los datos se quedan en `%LOCALAPPDATA%\NidoAguila`; desinstalar o actualizar no los borra.

Uso del día a día para el personal del club: **[Guía rápida](docs/GUIA.md)**. Alcance, decisiones y avance: **[PLAN.md](PLAN.md)**.

<p align="center"><img src="docs/capturas/inicio.png" alt="Inicio" width="90%"></p>
<p align="center"><sub>Inicio: cobrado y pendiente del mes, avance por categoría, adeudos vencidos y certificados médicos</sub></p>

<table>
<tr>
<td width="50%"><img src="docs/capturas/recibo.png" alt="Recibo de pago"></td>
<td><img src="docs/capturas/recibos.png" alt="Recibos"></td>
</tr>
<tr>
<td align="center"><sub>Recibo en hoja carta: original para el tutor y copia para el club</sub></td>
<td align="center"><sub>Recibos con folio, reimpresión y cancelación con motivo</sub></td>
</tr>
<tr>
<td><img src="docs/capturas/cobrar.png" alt="Cobrar a una familia"></td>
<td><img src="docs/capturas/jugadores.png" alt="Lista de jugadores"></td>
</tr>
<tr>
<td align="center"><sub>Cobro por familia: varios hijos y meses en un recibo, con abonos y cambio</sub></td>
<td align="center"><sub>Jugadores: búsqueda, categoría por año y alerta del certificado médico</sub></td>
</tr>
<tr>
<td><img src="docs/capturas/avisos.png" alt="Avisos por WhatsApp"></td>
<td><img src="docs/capturas/avisos_plantillas.png" alt="Plantillas de los avisos"></td>
</tr>
<tr>
<td align="center"><sub>Avisos por WhatsApp: a quién le toca y el mensaje listo para enviar</sub></td>
<td align="center"><sub>Plantillas editables con vista previa</sub></td>
</tr>
<tr>
<td><img src="docs/capturas/uniformes.png" alt="Pedidos de uniforme"></td>
<td><img src="docs/capturas/utileria.png" alt="Utilería"></td>
</tr>
<tr>
<td align="center"><sub>Uniformes: pedido con talla, cobro en abonos y entrega</sub></td>
<td align="center"><sub>Utilería: existencias, préstamos y aviso de mínimos</sub></td>
</tr>
<tr>
<td><img src="docs/capturas/reportes.png" alt="Reportes"></td>
<td><img src="docs/capturas/corte_pdf.png" alt="Corte de caja en PDF"></td>
</tr>
<tr>
<td align="center"><sub>Reportes: ingresos, morosos, becas, altas y bajas y corte de caja</sub></td>
<td align="center"><sub>Corte de caja en PDF (también se guarda en Excel)</sub></td>
</tr>
<tr>
<td><img src="docs/capturas/respaldos.png" alt="Respaldos"></td>
<td><img src="docs/capturas/actualizacion.png" alt="Actualización"></td>
</tr>
<tr>
<td align="center"><sub>Respaldo diario automático, copia a la USB del club y restauración</sub></td>
<td align="center"><sub>Actualizaciones desde GitHub con un clic</sub></td>
</tr>
</table>

## Qué incluye

| | Parte | Qué hace | Estado |
|:-:|---|---|:-:|
| 1 | Diseño y base de datos | Estructura de la información, candados para que el dinero nunca se borre | ✅ |
| 2 | Tutores, jugadores y categorías | Un tutor con varios hijos, ficha médica, categorías por año, altas, bajas y reingresos | ✅ |
| 3 | Pagos y mensualidades | Inscripción, abonos, becas y descuento por hermanos; un cobro cubre varios hijos y meses | ✅ |
| 4 | Recibos de pago | Folio consecutivo `0001/26`, hoja carta con copia para el tutor y la administración, PDF | ✅ |
| 5 | Buscador | Por nombre, número de jugador, teléfono o folio | ✅ |
| 6 | Dashboard de inicio | Cobrado y pendiente del mes, avance por categoría, vencimientos y adeudos | ✅ |
| 7 | Avisos por WhatsApp | Recordatorio antes del vencimiento y aviso de adeudo con el mensaje ya escrito | ✅ |
| 8 | Uniformes y cargos extra | Pedidos con talla, abonos y entrega | ✅ |
| 9 | Inventario de utilería | Existencias, préstamos y alerta de faltantes | ✅ |
| 10 | Reportes | Ingresos, morosos, becados, altas y bajas, corte de caja; en Excel y PDF | ✅ |
| 11 | Saldos iniciales | Captura de lo que cada jugador ya pagó en 2026 antes de usar el sistema | ✅ |
| 12 | Instalador, actualizaciones y respaldos | Instalador para Windows, actualizaciones desde GitHub y respaldo diario a carpeta y USB | ✅ |

✅ terminado · 🔨 en curso · ⏳ pendiente

## Cómo protege el dinero del club

- **Nada se borra.** Un pago o un cargo equivocado se cancela con motivo y queda registrado; la base de datos rechaza borrarlos o editarlos.
- **Folios sin huecos ni repetidos.** Cada cobro toma el siguiente folio del año, aunque dos personas cobren al mismo tiempo.
- **Cuentas exactas.** Todo el dinero se guarda en centavos, así el corte de caja cuadra con los folios.
- **Cada quien con su usuario.** El recibo y el corte dicen quién cobró; solo un administrador cancela recibos.
- **Datos sensibles protegidos.** La ficha médica de los menores solo la ven los administradores y cada consulta queda en bitácora.
- **Los datos se quedan en la computadora del club** (`%LOCALAPPDATA%\NidoAguila`), con respaldo diario automático (30 días) y copia a la USB del club; restaurar un respaldo también sirve para pasar los datos a otra computadora.

## Para desarrollar

Requisitos: Windows, [Python 3.12](https://www.python.org/downloads/) y git.

```bash
git clone https://github.com/Shifu17/nido-aguila-demo.git
cd nido-aguila-demo
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt

.venv\Scripts\python -m nido_aguila   # abrir el programa
.venv\Scripts\python -m pytest        # pruebas, sin abrir ventanas
.venv\Scripts\python herramientas\construir.py    # instalador en dist\ (necesita Inno Setup 6)
.venv\Scripts\python herramientas\publicar.py "qué cambió"   # sube el instalador a Releases (gh auth login)
```

Para publicar una versión: sube `__version__` en `nido_aguila/__init__.py`, haz commit y push, y corre `construir.py` y `publicar.py`. Los programas instalados la ofrecerán al abrirse.

`NIDO_CARPETA=<carpeta>` hace que el programa use otra carpeta de datos; las pruebas la usan para no tocar nunca los datos reales.

<details>
<summary><b>Estructura del proyecto</b></summary>

```
nido_aguila/
├── main.py            arranque del programa
├── datos/             conexión a SQLite y migraciones del esquema
├── servicios/         reglas del club (cobros, descuentos, folios…), sin interfaz
├── ui/                pantallas en PySide6
└── recursos/          logo e íconos
tests/                 pruebas con pytest
herramientas/          capturas, construir el instalador y publicarlo
instalador/            script de Inno Setup
docs/capturas/         imágenes del README
PLAN.md                alcance, decisiones, calendario y avance
```

</details>

<details>
<summary><b>Versión de demostración anterior</b></summary>

La primera demo (alta de jugadores y cobro de mensualidades) sigue disponible en la etiqueta [`v0.2.1`](https://github.com/Shifu17/nido-aguila-demo/tree/v0.2.1) y en sus [Releases](https://github.com/Shifu17/nido-aguila-demo/releases).

</details>

---

<div align="center">
<sub>Hecho para el Club Nido Águila</sub>
</div>
