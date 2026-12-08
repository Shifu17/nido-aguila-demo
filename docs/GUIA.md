# Guía rápida — Nido Águila

Para el personal del club. Cada sección es lo que se hace en el día a día.

## 1. Instalar

1. Descarga **`NidoAguila-Setup-<versión>.exe`** de la [página de descargas](https://github.com/Shifu17/nido-aguila-demo/releases/latest).
2. Ábrelo. Si Windows dice «Windows protegió su PC», pulsa **Más información → Ejecutar de todas formas** (el instalador no está firmado, pero es el del club).
3. Queda un acceso directo «Nido Águila» en el menú Inicio (y en el escritorio si lo marcaste).

No pide permisos de administrador. Los datos del club se guardan aparte (`%LOCALAPPDATA%\NidoAguila`): **desinstalar o actualizar el programa nunca los borra.**

## 2. La primera vez

- El programa pide crear la cuenta del **administrador**. Al crearla muestra un **código de recuperación**: anótalo en papel y guárdalo. Sirve para poner una contraseña nueva si se olvida.
- Si el club ya tenía datos en otra computadora, en esa misma pantalla pulsa **«¿Ya tenías datos? Restaurar un respaldo»** y elige el respaldo (en la USB: carpeta `NidoAguila respaldos`).
- En **Ajustes** el administrador captura los datos del club, el logo, las categorías y cuotas, el descuento por hermanos, los conceptos de cobro (inscripción, uniformes con su precio…) y los usuarios de quienes cobran.
- En **Ajustes → Respaldos** conecta la USB del club y pulsa **Elegir USB…**.

## 3. Cada mes

1. **Cargos → Generar cargos**: genera las mensualidades del mes (el inicio avisa si faltan). Aplica solas las becas y el descuento por hermanos.
2. **Avisos**: unos días antes del vencimiento, «Recordatorio»; después, «Adeudo». Cada familia tiene su mensaje listo; **Abrir WhatsApp** lo abre con el texto escrito y solo falta enviarlo.

## 4. Cobrar

1. **Cobrar** → escribe el nombre del tutor, de un hijo o el teléfono.
2. Marca lo que paga (puede ser de varios hijos y meses). Para un abono, cambia el importe.
3. Elige la forma de pago (en efectivo calcula el cambio) y pulsa **Cobrar**.
4. Se abre el recibo con dos copias en una hoja: **Imprimir** y corta por la mitad (original para el tutor, copia para el club).

Un recibo equivocado no se borra: un administrador lo **cancela con motivo** en Cobrar → Recibos y el folio queda marcado.

## 5. Al cerrar el día

**Reportes → Corte de caja**: el efectivo a entregar, lo cobrado por forma de pago y cada folio. Cada cajero ve el suyo. Se puede guardar en PDF o Excel.

## 6. Uniformes y utilería

- **Uniformes → Nuevo pedido**: jugador, prenda, talla y número. Se cobra en Cobrar como cualquier cargo, completo o en abonos; al entregarlo, **Entregar**. «Por talla» da la lista para el proveedor.
- **Utilería**: entradas, préstamos a entrenadores y devoluciones. El inicio avisa cuando algo queda por debajo del mínimo.

## 7. Respaldos

- El programa **se respalda solo** al abrirlo y al cerrarlo (se guardan 30 días).
- Si la **USB del club** está conectada, el respaldo se copia ahí también. Conéctala por lo menos una vez a la semana: el inicio avisa si pasan 7 días sin copiar.
- **Guarda la USB en un lugar seguro**: lleva datos personales y médicos de los jugadores.
- Para regresar a un respaldo: **Ajustes → Respaldos → Restaurar…** (antes guarda cómo estaban los datos, por si hay que deshacerlo).

## 8. Actualizaciones

El programa se actualiza solo, sin preguntar: cuando hay internet, descarga la versión nueva mientras se trabaja y la instala **al cerrar el programa** (antes hace un respaldo). Si la computadora se apagó sin cerrarlo, la instala la siguiente vez que se abre y se vuelve a abrir solo. Para no esperar, en **Ajustes → Respaldos → Buscar actualizaciones** se instala en ese momento.

## 9. Si algo pasa

| Problema | Qué hacer |
| --- | --- |
| Olvidé mi contraseña (administrador) | En la entrada: **¿Olvidaste tu contraseña?** con tu código de recuperación |
| Olvidé mi contraseña (cajero) | Un administrador pone una nueva en **Ajustes → Usuarios** |
| Se descompuso la computadora | Instala el programa en otra, y en la primera pantalla **Restaurar un respaldo** desde la USB |
| Al abrir dice «El archivo de datos no es de este programa» | Es la base de la demo anterior. Desinstala la demo, y en `%LOCALAPPDATA%\NidoAguila` cámbiale el nombre a `club.db` (y a `club.db-wal` / `club.db-shm` si están) por `club-demo-vieja.db`. Al abrir, el programa empieza con datos nuevos |
| Se cobró algo mal | Un administrador cancela el recibo con motivo y se vuelve a cobrar bien |
| Un padre pide su aviso de privacidad | **Jugadores → Tutores y familias → Imprimir aviso de privacidad** (PDF para firmar) |
