# Plan — Sistema de Gestión Club Nido Águila (versión nueva, desde cero)

Basado en la cotización del 24 de noviembre de 2026: 12 partes, **$4,500 MXN**, entrega en **3 semanas**, pagos 40% / 30% / 30%.
La demo anterior quedó guardada en la etiqueta de git `demo-final` (se puede consultar con `git show demo-final:app/db.py`).

## Decisiones tomadas

| Tema | Decisión |
| --- | --- |
| Tecnología | Python 3.12 + PySide6 (Qt Widgets) + SQLite local |
| Repositorio | **Público**: [`Shifu17/nido-aguila`](https://github.com/Shifu17/nido-aguila) (se llamaba `nido-aguila-demo`; renombrado el 9 dic 2026). Los instaladores y las actualizaciones salen de sus Releases; el actualizador consulta el repo por su número (1472405512) y acepta descargas con los dos nombres |
| Alcance | Las 12 partes ($4,500) |
| Usuarios | Usuario y contraseña con roles **Administrador** y **Cajero**. El recibo y el corte muestran quién cobró |
| Vencimiento | Día fijo de cada mes, configurable en Ajustes. Recordatorio X días antes (configurable) |
| Abonos | Sí. Un cargo puede pagarse en partes y el recibo muestra el saldo pendiente |
| Descuento por hermanos | Tabla configurable por número de hermanos activos (2 → X%, 3 → Y%, 4+ → Z%…). Se aplica **del 2.º hijo en adelante**; el que paga completo es el de **cuota más alta** (empate: el mayor de edad) |
| Becas | Porcentaje por jugador (50%, 100%…), con motivo y vigencia |
| Beca + hermanos | Se aplica **solo el descuento mayor**, nunca se suman |
| Recibo | Hoja carta con **dos recibos iguales**: "Original — Tutor" y "Copia — Administración". El PDF es igual |
| Conceptos de cobro | Mensualidad, inscripción anual, uniforme y cargos extra, y otros conceptos configurables (torneos, viajes…) |
| Ficha médica | Básica (tipo de sangre, alergias, padecimientos, medicamentos, seguro/servicio médico, notas) + **certificado médico** con fecha de vencimiento y aviso. Solo la ven los administradores |
| Parte 11 | El club no lleva Excel: se cambia por **captura de saldos iniciales** (qué meses de 2026 ya pagó cada jugador). Mismo precio |
| Respaldo | Diario automático en carpeta local (se guardan 30) + copia a USB cuando está conectada; aviso si lleva varios días sin USB |
| Actualizaciones | Se actualiza **solo, sin preguntar** (cambio del 8 dic 2026; antes preguntaba): al abrir revisa GitHub Releases y descarga en segundo plano; al cerrar el programa respalda e instala. Desde Ajustes se puede instalar en el momento |

**Supuestos (se pueden cambiar):** número de jugador automático y editable; el respaldo y el aviso de privacidad se generan en PDF; la credencial con QR, la asistencia y el resto de opcionales quedan fuera.

## Paso 0 — Preparar la PC

En esta computadora **no están instalados** Python, `gh` ni Inno Setup.

1. Instalar **Python 3.12** (python.org, marcando "Add to PATH").
2. Instalar **GitHub CLI** (`winget install GitHub.cli`) y hacer `gh auth login`.
3. Instalar **Inno Setup 6** (para el instalador de la parte 12).
4. Configurar git: `git config --global user.name` y `user.email`.
5. ~~Crear repos nuevos~~: se usa el repo de la demo (decisión del 2 dic 2026).
6. Pedir al club (cotización, condiciones): categorías, cuotas, día de vencimiento, tabla de descuentos por hermanos, conceptos y precios, y logo. Si llegan tarde, la entrega se recorre.

## Arquitectura

```
nido_aguila/
  main.py                 arranque, login, revisión de actualizaciones
  datos/
    conexion.py           SQLite, PRAGMA foreign_keys, transacciones
    migraciones.py        lista ordenada de migraciones (versión en PRAGMA user_version)
  servicios/              toda la lógica, sin Qt (se prueba con pytest)
    usuarios.py           contraseñas con hashlib.scrypt, roles, bitácora
    jugadores.py          tutores, hijos, categorías por año, bajas/reingresos, ficha médica
    cargos.py             genera mensualidades, aplica becas y descuento por hermanos
    cobros.py             cobro con abonos, folio consecutivo, cancelación
    reportes.py           ingresos, morosos, becados, altas/bajas, corte de caja
    uniformes.py, inventario.py, avisos.py, respaldo.py, actualizador.py
  ui/                     pantallas PySide6 (solo llaman a servicios)
  recibos/                HTML del recibo doble → impresión y PDF
  recursos/               logo, íconos, aviso de privacidad
tests/                    pytest: servicios + pruebas de interfaz sin ventana
instalador/               NidoAguila.spec (PyInstaller) + nido_aguila.iss (Inno Setup)
```

Reglas de diseño (cambios respecto a la demo):

- **Dinero en centavos (INTEGER)**, nunca `REAL`, para que el corte cuadre al centavo.
- **Cargos y pagos separados**: `cargos` (lo que se debe: mensualidad de un mes, inscripción, uniforme…) y `pagos` + `aplicaciones` (cuánto de cada pago se aplicó a cada cargo). Así funcionan los abonos, el saldo pendiente, los morosos y el dashboard.
- El descuento se guarda **en el cargo** al generarlo (monto original, % aplicado y motivo), para que cambiar la tabla no altere lo ya cobrado.
- **Folio** `0001/26` consecutivo por año, asignado dentro de una transacción `BEGIN IMMEDIATE`, único, nunca se borra. Cancelar solo lo marca con motivo, usuario y fecha.
- **Migraciones versionadas** desde el inicio: las actualizaciones desde GitHub no pueden romper la base del club.
- Datos en `%LOCALAPPDATA%\NidoAguila` (la variable `NIDO_CARPETA` cambia la ruta para pruebas, como en la demo).
- **PyInstaller en modo carpeta** (`onedir`) + Inno Setup: abre más rápido y lo marcan menos los antivirus que un solo `.exe`.
- **Bitácora** de acciones sensibles: cancelaciones, cambios de cuotas, consultas de la ficha médica.

## Etapas

El trabajo va por etapas: cada una se entrega completa (con pruebas y capturas revisadas) antes de empezar la siguiente.

| Etapa | Partes | Qué incluye | Estado |
| --- | --- | --- | :-: |
| 1. Base y Ajustes | 1 | Esquema de la base con candados, migraciones, usuarios con contraseña (administrador y cajero), Ajustes: datos del club, logo, vencimiento, categorías y cuotas, descuento por hermanos, conceptos | ✅ |
| 2. Jugadores y tutores | 2 | Tutor con varios hijos, teléfonos y contacto de emergencia, número automático, categoría por año, bajas y reingresos con historial, ficha médica y certificado con alerta (solo administradores), aviso de privacidad en PDF y registro de la firma | ✅ |
| 3. Cargos y saldos iniciales | 3 y 11 | Genera mensualidades e inscripción con becas y descuento por hermanos (gana el mayor), cargos de otros conceptos, **captura de saldos iniciales** de 2026 | ✅ |
| 4. Cobro y recibos | 3 y 4 | Cobro por tutor con los adeudos de todos sus hijos, abonos, método de pago, folio `0001/26`, cancelación con motivo, recibo doble en hoja carta, PDF y reimpresión | ✅ |
| 5. Buscador e inicio | 5 y 6 | Buscador global (nombre, número, teléfono, folio) y dashboard: cobrado vs pendiente, avance por categoría, vencimientos, adeudos y certificados por vencer. **Revisión con el club → cobro del 30%** | ✅ (falta la revisión) |
| 6. Avisos por WhatsApp | 7 | Recordatorio antes del vencimiento y aviso de adeudo (abre `wa.me` con el mensaje listo), plantillas editables | ✅ |
| 7. Uniformes e inventario | 8 y 9 | Pedidos de uniforme con talla, abonos y entrega; utilería con existencias, préstamos y alerta de mínimos | ✅ |
| 8. Reportes | 10 | Ingresos, morosos, becados, altas y bajas y corte de caja por usuario, en Excel y PDF | ✅ |
| 9. Entrega | 12 | Respaldo diario a carpeta y USB, instalador (Inno Setup), actualizaciones desde GitHub, instalación en la PC del club y capacitación. **Cobro del 30% final** | 🔨 (falta instalar en el club y capacitar) |

Si el club decide cortar después de la etapa 6, lo hecho ya funciona solo: padrón, cobranza con recibos, inicio y avisos.

## Avance

- **Paso 0 (2 dic 2026):** instalados Python 3.12.10, GitHub CLI e Inno Setup 6; `.venv` con PySide6 6.12, openpyxl, pytest y PyInstaller. Pendiente: `gh auth login` (para publicar Releases).
- **Etapa 1 — Base y Ajustes (2 y 3 dic 2026):** esquema completo de la base (migración 1) con candados (triggers) para que pagos, cargos y aplicaciones no se borren ni se editen; migraciones con transacción; dinero en centavos y porcentajes en centésimas. Usuarios con contraseña (scrypt), roles administrador y cajero, primer administrador al abrir por primera vez, login, cerrar sesión y cambiar contraseña; siempre queda al menos un administrador activo. Ajustes (solo administradores): nombre, domicilio y teléfono del club, día de vencimiento, días de aviso, logo, categorías y cuotas (sin años encimados), tabla de descuento por hermanos ("N o más") y conceptos de cobro. Todo cambio queda en la bitácora.
- **Etapa 2 — Jugadores y tutores (4 dic 2026):** migración 2 (segundo teléfono del tutor). Tutores con dos teléfonos (se guardan los 10 dígitos aunque se escriban con espacios o +52), correo, contacto de emergencia y aviso de privacidad firmado; aviso si el teléfono ya es de otro tutor. Inscripción con número automático (editable, no se repite) y categoría según el año de nacimiento o elegida a mano (Femenil); botón para inscribir al siguiente hermano sin cerrar; fecha de alta anterior para quienes ya estaban en el club; no deja registrar dos veces al mismo niño. Bajas con motivo, reingresos (recalcula la categoría de la temporada) e historial. Búsqueda sin acentos por nombre, número, tutor o teléfono. Ficha médica y certificado (solo administradores, cada consulta en bitácora, bloqueada sin aviso firmado) con alerta de vencido / por vencer en la lista. Aviso de privacidad en PDF tamaño carta con los datos del club y los hijos, listo para firmar. El programa abre maximizado. 238 pruebas pasan y Pyright sin errores.
- **Etapa 3 — Cargos y saldos iniciales (4 dic 2026):** migración 3 (un cargo ya no se puede modificar en la base; la cancelación guarda quién y cuándo). Generación de mensualidades por mes e inscripciones por año con vista previa: solo crea los que faltan, desde el mes de alta, con el vencimiento configurado. Descuento por hermanos (paga completo el de cuota más alta; empate, el mayor) y becas por porcentaje con vigencia en meses: se aplica solo el mayor y queda guardado en el cargo. Cargos extra (uniforme, torneos, inscripción a mano), estado de cuenta por tutor con saldo y estado (pagado, pendiente, con abono, vencido, cancelado), cancelación con motivo solo para administradores (no si ya tiene recibo). Saldos iniciales: por jugador, cada mes del año como pagado, abonado, debido o no cobrado, con resumen antes de guardar. 285 pruebas pasan y Pyright sin errores.
- **Etapa 4 — Cobro y recibos (4 dic 2026):** nueva sección «Cobrar» en el menú. Se elige al tutor y aparecen los adeudos de todos sus hijos (también de los dados de baja), del más antiguo al más nuevo; se marca lo que se paga y, para un abono, se cambia el importe o se reparte lo que entrega el tutor. Forma de pago (efectivo con cálculo de cambio, transferencia o depósito con referencia). Folio `0001/26` consecutivo por año, asignado dentro de la transacción; nunca se reutiliza. Recibo en hoja carta con dos copias iguales (original para el tutor y copia para el club), cantidad con letra, quién cobró y el saldo que queda de cada concepto; si no cabe, se reduce para que quepa en media hoja. Vista previa, impresión y PDF. Recibos: búsqueda por folio, tutor o jugador y por fechas, total cobrado, reimpresión (queda en la bitácora) y cancelación con motivo solo para administradores: los cargos vuelven a deberse y el folio queda marcado. 317 pruebas pasan y Pyright sin errores.
- **Etapa 5 — Buscador e inicio (4 dic 2026):** caja «Buscar» en la barra lateral (Ctrl+B o Ctrl+F) que encuentra jugadores (también dados de baja), tutores y recibos por nombre sin acentos, número de jugador, teléfono o folio (`12`, `0012`, `12/26`); desde el resultado se va a cobrar a la familia, a su estado de cuenta, a la lista de jugadores o al recibo. Inicio: cobrado hoy y en el mes (solo recibos vigentes), lo que falta cobrar de lo que vence en el mes con su avance, lo vencido y cuántas familias, jugadores activos; aviso cuando faltan mensualidades del mes por generar; mensualidades del mes por categoría con barra de avance; adeudos vencidos y lo que vence en los próximos días (los días de aviso de Ajustes) por familia, con botón para cobrar; certificados médicos vencidos o por vencer (solo administradores). 331 pruebas pasan y Pyright sin errores. Pendiente: la revisión con el club.
- **Etapa 6 — Avisos por WhatsApp (4 dic 2026):** migración 4 (tabla `avisos`). Nueva sección «Avisos» en el menú. Por enviar: recordatorio de lo que vence en los próximos días (los de Ajustes, se pueden cambiar) y aviso de lo que ya venció, por familia, con total, vencimiento y cuándo se le avisó por última vez. El mensaje se arma con la plantilla (un renglón por concepto con su saldo y el total), se puede cambiar antes de enviarlo y «Abrir WhatsApp» abre `wa.me` con el texto escrito al número del tutor (se envía a mano: WhatsApp no deja mandar mensajes automáticos sin un servicio de pago); también se puede copiar. Cada aviso abierto queda anotado y la lista pasa sola a la siguiente familia; se puede ocultar a los ya avisados (recordatorio: de ese vencimiento; adeudo: en los últimos 7 días). Enviados: historial por fechas con el mensaje y quién lo envió. Plantillas: recordatorio y adeudo editables (solo administradores) con variables ({tutor}, {nombre}, {club}, {hijos}, {detalle}, {total}, {vence}, {telefono_club}) y vista previa con una familia de ejemplo. En el inicio, botón «WhatsApp» en adeudos vencidos y próximos vencimientos. La fila elegida de las tablas ya no muestra la raya azul de Windows 11. 356 pruebas pasan y Pyright sin errores.
- **Etapa 7 — Uniformes e inventario (4 dic 2026):** migración 5 (pedidos de uniforme, artículos, préstamos y movimientos de utilería, con candados para que los movimientos no se borren ni se editen y una entrega o devolución no se deshaga). Uniformes: las prendas son los conceptos de tipo Uniforme de Ajustes, con su precio; cada pedido (jugador, prenda, talla, piezas, número en la playera y notas) crea su cargo, que se cobra en Cobrar completo o en abonos, y al registrarlo ofrece cobrarlo de una vez. Lista por estado (por entregar, entregados, cancelados) con lo que debe cada uno; entrega con aviso si todavía debe; cancelación solo para administradores y si no tiene pagos (cancela su cargo). «Por talla»: piezas por entregar por prenda y talla, cuántas ya están pagadas, y la lista lista para copiar y mandarle al proveedor. Los uniformes ya no se agregan como cargo suelto. Utilería: artículos con mínimo y notas, existencia por movimientos (entrada, baja, ajuste por conteo), préstamos a entrenadores o categorías con fecha de devolución y aviso si ya debió devolverse, devolución incompleta (lo que falta se da de baja) e historial por artículo. Cualquier usuario registra entradas, préstamos y devoluciones; altas, bajas y ajustes, solo administradores. Aviso en Utilería y en el inicio cuando un artículo queda por debajo del mínimo. 395 pruebas pasan y Pyright sin errores.
- **Recuperar contraseña (4 dic 2026, pedido aparte):** migración 6. Cada usuario puede tener un código de recuperación (16 letras y números, guardado con scrypt como la contraseña). El primer administrador lo recibe al crear su cuenta; un administrador que no tiene recibe uno al entrar; se renueva desde «Código de recuperación» en la barra lateral. En el login, «¿Olvidaste tu contraseña?» pide usuario, código y contraseña nueva; el código sirve una vez y al usarlo se muestra otro. Los cajeros los sigue recuperando un administrador (Ajustes → Usuarios). Las contraseñas no se pueden consultar: solo se guarda su huella.
- **Etapa 8 — Reportes (4 dic 2026):** nueva sección «Reportes» en el menú (sin cambios en la base). Ingresos por fechas: total, por concepto, por forma de pago, por día y cada recibo (los cancelados aparecen con $0.00). Morosos a una fecha: por familia (lo que debe, desde cuándo y días de atraso, el que más debe primero) y cada cargo vencido. Becas y descuentos de un mes: becas vigentes y las mensualidades con descuento (beca o hermanos) con cuota, descuento y lo que se paga. Altas y bajas por fechas: cada movimiento con motivo y quién lo registró, y conteo por categoría. Corte de caja del día: efectivo a entregar, por forma de pago y por quién cobró, y cada folio con sus conceptos (también los cancelados, con motivo). Los administradores ven todos y el corte de cualquier usuario o de todos; un cajero solo ve su propio corte. Cada reporte se guarda en Excel (una hoja por tabla, con números, fechas y porcentajes de verdad para sumar y filtrar) o en PDF carta con el logo (horizontal si la tabla es ancha), en la carpeta de datos del club, subcarpeta `reportes`. El programa ya incluye openpyxl. 419 pruebas pasan y Pyright sin errores.
- **Etapa 9 — Entrega (4 dic 2026), parte de programa:** versión 1.0.0. Respaldos (`servicios/respaldo.py`): copia completa con la API de respaldo de SQLite revisada con `integrity_check` antes de darle nombre; automático al abrir (si no hay del día) y al cerrar (queda uno por día, 30 días), manual, antes de restaurar y antes de actualizar el esquema (10 de cada uno). USB: un administrador marca la USB del club en Ajustes → Respaldos (archivo con un identificador, para no copiar datos a una USB cualquiera); cada respaldo se copia ahí si está conectada y cada 2 minutos se revisa si la conectaron; el inicio avisa a los administradores si no hay USB o si pasan 7 días sin copiar. Restaurar desde la lista o desde un archivo (primero respalda lo actual y luego pide volver a iniciar sesión), también en la primera pantalla de una instalación nueva para pasar los datos a otra PC; rechaza archivos dañados, ajenos o de una versión más nueva y actualiza los viejos. Actualizaciones (`servicios/actualizador.py`): al abrir el programa instalado se consulta en segundo plano el último Release de GitHub; si hay versión nueva pregunta, respalda, descarga el instalador solo del repositorio del club, revisa su SHA-256 y lo ejecuta en silencio; el programa se cierra, se actualiza y se vuelve a abrir. Instalador (Inno Setup, `instalador/nido_aguila.iss`, PyInstaller en carpeta): por usuario y sin permisos de administrador, español, accesos directos, espera a que el programa se cierre antes de reemplazarlo, y ni actualizar ni desinstalar tocan los datos. Probado en esta PC con datos de prueba: instalar, actualizar con el programa abierto (se reabre solo) y desinstalar. `herramientas/construir.py` arma el instalador y su huella; `herramientas/publicar.py` lo sube a Releases. Guía rápida para la capacitación en `docs/GUIA.md`. 461 pruebas pasan y Pyright sin errores. La 1.0.0 ya está publicada en Releases (5 dic 2026). Pendiente: instalar en la PC del club con sus datos, capacitación y revisión legal del aviso de privacidad.

- **8 dic 2026:** el programa no abría porque `club.db` era de la demo anterior (misma carpeta, sin versión de esquema): se apartó como `club-demo-vieja.db` y ahora el programa la reconoce y explica qué hacer, sin tocarla. Logos en el aviso de privacidad. `herramientas/datos_prueba.py` crea 10 jugadores de ejemplo en `%LOCALAPPDATA%\NidoAguila-pruebas`. **Actualización sola**: descarga en segundo plano y se instala al cerrar el programa sin reabrirlo (`/ABRIR=no` en el instalador); si quedó descargada sin instalar, se instala al abrir y se reabre (una sola vez por instalador, para no ciclarse). La 1.0.0 todavía pregunta una vez; desde la versión que traiga este cambio ya no. 475 pruebas pasan y Pyright sin errores.

## Pruebas y criterios de aceptación

- **Pruebas automáticas (pytest)** de las reglas de dinero: descuentos por hermanos (cuota más alta paga completo), beca vs hermanos (gana el mayor), abonos y saldos, folios sin huecos ni duplicados, la cancelación no borra nada y el corte cuadra con los folios.
- Pruebas de interfaz sin abrir ventanas (`QT_QPA_PLATFORM=offscreen`), como en la demo.
- Cada pantalla se prueba con datos de ejemplo antes de enseñarla al club.
- Antes de entregar: instalar en una PC limpia, actualizar de una versión a otra con datos reales de prueba, restaurar un respaldo.

## Plugins: cuál usar en cada momento

| Momento | Plugin / comando | Para qué |
| --- | --- | --- |
| Siempre | `pyright-lsp` | Detecta errores de tipos al editar. Necesita la `.venv` del proyecto y un `pyrightconfig.json` que la apunte |
| Siempre | `cc-safety-net` | Bloquea borrados y comandos de git destructivos, sobre todo cerca de `%LOCALAPPDATA%\NidoAguila` |
| Siempre | `security-guidance` | Revisa los cambios: contraseñas, ficha médica, rutas de archivos, actualizador |
| Etapa 1, después de la estructura | `/init` + `claude-code-setup` | Crea el `CLAUDE.md` con estas reglas y sugiere hooks (por ejemplo, correr pytest al cambiar `servicios/`) |
| Etapas 1, 3 y 4 | `feature-dev` | Diseño y revisión de lo más delicado: esquema de cargos/pagos, descuentos y cobro con abonos |
| Al usar librerías | `context7` | Documentación actual de PySide6, openpyxl, PyInstaller e Inno Setup |
| Antes de la etapa 3 | `engineering:testing-strategy` | Plan de pruebas de cobranza antes de programarla |
| Al terminar cada parte | `/code-review` | Revisión de los cambios antes del commit |
| Etapa 9, antes de instalar | `/security-review` + `engineering:deploy-checklist` | Revisión final y lista de entrega (instalador, respaldo, actualización, aviso de privacidad) |
| Al cerrar cada sesión | `/revise-claude-md` (`claude-md-management`) | Guarda en `CLAUDE.md` lo aprendido para la siguiente sesión |
| No usar | `data` | No sirve para una app de escritorio y llena el contexto; conviene desactivarlo mientras se trabaja aquí |
- **9 dic 2026 — versión 1.0.2:** el repositorio pasa a llamarse `nido-aguila` (sin «demo»). Antes de renombrarlo se publicó la 1.0.2, que busca actualizaciones por el número del repositorio y acepta descargas con el nombre viejo y el nuevo; las copias 1.0.0/1.0.1 solo conocen el nombre viejo. README para el cliente con capturas nuevas (escudos de los dos clubes), estado al día y novedades.

## Pendientes del club

- Categorías de la temporada y cuota de cada una.
- Día de vencimiento y con cuántos días de anticipación se avisa.
- Tabla de descuento por hermanos (2, 3, 4+).
- Precio de inscripción, uniformes (tallas) y otros conceptos.
- Logo en buena resolución.
- Lista de quién va a cobrar (usuarios).
- Lista inicial de utilería.
