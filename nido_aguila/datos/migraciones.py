"""Migraciones de la base de datos, en orden.

Cada migración es (número, nombre, sql). Se aplican una sola vez, dentro de una
transacción, y el número queda guardado en PRAGMA user_version. Nunca se edita
una migración ya publicada: los cambios van en una migración nueva al final.

Reglas del esquema:
- Dinero en centavos (INTEGER). $600.00 se guarda como 60000.
- Porcentajes en centésimas (INTEGER). 15% se guarda como 1500; 12.5% como 1250.
- Fechas en texto ISO: 'AAAA-MM-DD' o 'AAAA-MM-DD HH:MM:SS'; periodos 'AAAA-MM'.
- Nada que tenga que ver con dinero se borra: se cancela con motivo.
"""

M001_INICIAL = """
CREATE TABLE ajustes (
  clave TEXT PRIMARY KEY,
  valor TEXT NOT NULL
);

-- Usuarios del programa: el recibo y el corte de caja dicen quién cobró.
CREATE TABLE usuarios (
  id INTEGER PRIMARY KEY,
  usuario TEXT NOT NULL UNIQUE COLLATE NOCASE,
  nombre TEXT NOT NULL,
  rol TEXT NOT NULL CHECK (rol IN ('admin', 'cajero')),
  clave_hash TEXT NOT NULL,
  activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
  creado TEXT NOT NULL
);

-- Acciones sensibles: cancelaciones, cambios de cuotas, consultas de ficha médica.
CREATE TABLE bitacora (
  id INTEGER PRIMARY KEY,
  fecha TEXT NOT NULL,
  usuario_id INTEGER REFERENCES usuarios(id),
  accion TEXT NOT NULL,
  detalle TEXT
);

CREATE TABLE categorias (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE COLLATE NOCASE,
  anio_desde INTEGER,              -- año de nacimiento; NULL = se elige a mano (Femenil)
  anio_hasta INTEGER,
  cuota INTEGER NOT NULL DEFAULT 0 CHECK (cuota >= 0),   -- mensualidad en centavos
  orden INTEGER NOT NULL DEFAULT 0,
  activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
  CHECK ((anio_desde IS NULL AND anio_hasta IS NULL)
         OR (anio_desde IS NOT NULL AND anio_hasta IS NOT NULL AND anio_desde <= anio_hasta))
);

CREATE TABLE tutores (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  telefono TEXT NOT NULL,          -- principal (WhatsApp), solo dígitos
  correo TEXT,
  emergencia_nombre TEXT,
  emergencia_parentesco TEXT,
  emergencia_telefono TEXT,
  consentimiento_fecha TEXT,       -- fecha en que firmó el aviso de privacidad
  notas TEXT,
  creado TEXT NOT NULL
);

CREATE TABLE jugadores (
  id INTEGER PRIMARY KEY,
  tutor_id INTEGER NOT NULL REFERENCES tutores(id),
  numero INTEGER NOT NULL UNIQUE,  -- número de jugador (automático, editable)
  nombre TEXT NOT NULL,
  fecha_nac TEXT NOT NULL,
  categoria_id INTEGER NOT NULL REFERENCES categorias(id),
  estatus TEXT NOT NULL DEFAULT 'activo' CHECK (estatus IN ('activo', 'baja')),
  fecha_alta TEXT NOT NULL,
  creado TEXT NOT NULL
);
CREATE INDEX ix_jugadores_tutor ON jugadores (tutor_id);

-- Historial de altas, bajas y reingresos (reporte de altas y bajas).
CREATE TABLE movimientos_jugador (
  id INTEGER PRIMARY KEY,
  jugador_id INTEGER NOT NULL REFERENCES jugadores(id),
  tipo TEXT NOT NULL CHECK (tipo IN ('alta', 'baja', 'reingreso')),
  fecha TEXT NOT NULL,
  motivo TEXT,
  usuario_id INTEGER REFERENCES usuarios(id),
  CHECK (tipo <> 'baja' OR motivo IS NOT NULL)
);
CREATE INDEX ix_movimientos_jugador ON movimientos_jugador (jugador_id);

-- Dato personal sensible de menores: solo lo ven los administradores.
CREATE TABLE fichas_medicas (
  jugador_id INTEGER PRIMARY KEY REFERENCES jugadores(id),
  tipo_sangre TEXT,
  alergias TEXT,
  padecimientos TEXT,
  medicamentos TEXT,
  servicio_medico TEXT,
  notas TEXT,
  certificado_fecha TEXT,
  certificado_vence TEXT,
  actualizado TEXT NOT NULL,
  actualizado_por INTEGER REFERENCES usuarios(id)
);

-- Qué se cobra. La mensualidad toma el precio de la cuota de la categoría.
CREATE TABLE conceptos (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE COLLATE NOCASE,
  tipo TEXT NOT NULL CHECK (tipo IN ('mensualidad', 'inscripcion', 'uniforme', 'otro')),
  precio INTEGER NOT NULL DEFAULT 0 CHECK (precio >= 0),
  aplica_descuentos INTEGER NOT NULL DEFAULT 0 CHECK (aplica_descuentos IN (0, 1)),
  activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1))
);
CREATE UNIQUE INDEX ux_conceptos_tipo_unico ON conceptos (tipo)
  WHERE tipo IN ('mensualidad', 'inscripcion');

-- Descuento por número de hermanos activos. La fila más alta vale para "N o más".
-- Se aplica del 2.º hijo en adelante; paga completo el de cuota más alta.
CREATE TABLE descuentos_hermanos (
  hermanos INTEGER PRIMARY KEY CHECK (hermanos >= 2),
  porcentaje INTEGER NOT NULL CHECK (porcentaje BETWEEN 0 AND 10000)
);

-- Beca por jugador. Si coincide con el descuento por hermanos, se aplica el mayor.
CREATE TABLE becas (
  id INTEGER PRIMARY KEY,
  jugador_id INTEGER NOT NULL REFERENCES jugadores(id),
  porcentaje INTEGER NOT NULL CHECK (porcentaje BETWEEN 1 AND 10000),
  motivo TEXT NOT NULL,
  desde TEXT NOT NULL,             -- 'AAAA-MM'
  hasta TEXT,                      -- 'AAAA-MM'; NULL = sin fecha de fin
  creado TEXT NOT NULL,
  creado_por INTEGER REFERENCES usuarios(id),
  CHECK (hasta IS NULL OR hasta >= desde)
);
CREATE INDEX ix_becas_jugador ON becas (jugador_id);

-- Lo que se debe. El descuento se guarda aquí al generar el cargo, para que
-- cambiar la tabla de descuentos no altere lo ya cobrado.
CREATE TABLE cargos (
  id INTEGER PRIMARY KEY,
  jugador_id INTEGER NOT NULL REFERENCES jugadores(id),
  concepto_id INTEGER NOT NULL REFERENCES conceptos(id),
  periodo TEXT,                    -- 'AAAA-MM' mensualidad, 'AAAA' inscripción, NULL otros
  descripcion TEXT NOT NULL,
  importe INTEGER NOT NULL CHECK (importe >= 0),
  descuento INTEGER NOT NULL DEFAULT 0 CHECK (descuento >= 0 AND descuento <= importe),
  motivo_descuento TEXT,
  pagado_previo INTEGER NOT NULL DEFAULT 0 CHECK (pagado_previo >= 0),  -- saldos iniciales
  vence TEXT,
  creado TEXT NOT NULL,
  creado_por INTEGER REFERENCES usuarios(id),
  cancelado INTEGER NOT NULL DEFAULT 0 CHECK (cancelado IN (0, 1)),
  motivo_cancelacion TEXT,
  CHECK (pagado_previo <= importe - descuento),
  CHECK (cancelado = 0 OR motivo_cancelacion IS NOT NULL)
);
CREATE UNIQUE INDEX ux_cargos_periodo ON cargos (jugador_id, concepto_id, periodo)
  WHERE periodo IS NOT NULL AND cancelado = 0;
CREATE INDEX ix_cargos_jugador ON cargos (jugador_id);

-- Cada cobro: un folio consecutivo por año (0001/26) que nunca se borra.
CREATE TABLE pagos (
  id INTEGER PRIMARY KEY,
  anio_folio INTEGER NOT NULL,
  consecutivo INTEGER NOT NULL CHECK (consecutivo > 0),
  fecha TEXT NOT NULL,
  tutor_id INTEGER NOT NULL REFERENCES tutores(id),
  total INTEGER NOT NULL CHECK (total > 0),
  metodo TEXT NOT NULL CHECK (metodo IN ('efectivo', 'transferencia', 'deposito')),
  referencia TEXT,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
  cancelado INTEGER NOT NULL DEFAULT 0 CHECK (cancelado IN (0, 1)),
  motivo_cancelacion TEXT,
  fecha_cancelacion TEXT,
  cancelado_por INTEGER REFERENCES usuarios(id),
  UNIQUE (anio_folio, consecutivo),
  CHECK (cancelado = 0 OR (motivo_cancelacion IS NOT NULL AND fecha_cancelacion IS NOT NULL))
);
CREATE INDEX ix_pagos_tutor ON pagos (tutor_id);
CREATE INDEX ix_pagos_fecha ON pagos (fecha);

-- Cuánto de cada pago se aplicó a cada cargo (permite abonos y saldo pendiente).
CREATE TABLE aplicaciones (
  id INTEGER PRIMARY KEY,
  pago_id INTEGER NOT NULL REFERENCES pagos(id),
  cargo_id INTEGER NOT NULL REFERENCES cargos(id),
  monto INTEGER NOT NULL CHECK (monto > 0)
);
CREATE INDEX ix_aplicaciones_pago ON aplicaciones (pago_id);
CREATE INDEX ix_aplicaciones_cargo ON aplicaciones (cargo_id);

-- El dinero no se borra ni se edita: se cancela con motivo.
CREATE TRIGGER pagos_no_se_borran BEFORE DELETE ON pagos
BEGIN SELECT RAISE(ABORT, 'Los pagos no se borran: se cancelan con motivo.'); END;

CREATE TRIGGER pagos_no_se_modifican
BEFORE UPDATE OF anio_folio, consecutivo, fecha, tutor_id, total, metodo, referencia, usuario_id ON pagos
BEGIN SELECT RAISE(ABORT, 'Un pago registrado no se modifica: se cancela y se registra otro.'); END;

CREATE TRIGGER pagos_cancelacion_definitiva
BEFORE UPDATE OF cancelado, motivo_cancelacion, fecha_cancelacion, cancelado_por ON pagos
WHEN OLD.cancelado = 1
BEGIN SELECT RAISE(ABORT, 'Un pago cancelado no se puede reactivar ni cambiar.'); END;

CREATE TRIGGER aplicaciones_no_se_borran BEFORE DELETE ON aplicaciones
BEGIN SELECT RAISE(ABORT, 'Las aplicaciones de pago no se borran.'); END;

CREATE TRIGGER aplicaciones_no_se_modifican BEFORE UPDATE ON aplicaciones
BEGIN SELECT RAISE(ABORT, 'Las aplicaciones de pago no se modifican.'); END;

CREATE TRIGGER cargos_no_se_borran BEFORE DELETE ON cargos
BEGIN SELECT RAISE(ABORT, 'Los cargos no se borran: se cancelan con motivo.'); END;

CREATE TRIGGER cargos_cancelacion_definitiva BEFORE UPDATE OF cancelado ON cargos
WHEN OLD.cancelado = 1
BEGIN SELECT RAISE(ABORT, 'Un cargo cancelado no se puede reactivar.'); END;

-- Valores iniciales. El club los cambia en Ajustes antes de usar el sistema.
INSERT INTO ajustes (clave, valor) VALUES
  ('club_nombre', 'Club Nido Águila'),
  ('dia_vencimiento', '10'),
  ('dias_aviso', '3');

INSERT INTO categorias (nombre, anio_desde, anio_hasta, cuota, orden) VALUES
  ('2009-2010', 2009, 2010, 60000, 1),
  ('2011', 2011, 2011, 60000, 2),
  ('2012', 2012, 2012, 60000, 3),
  ('2013', 2013, 2013, 60000, 4),
  ('2014', 2014, 2014, 60000, 5),
  ('2015', 2015, 2015, 60000, 6),
  ('2016', 2016, 2016, 60000, 7),
  ('2017', 2017, 2017, 60000, 8),
  ('2018', 2018, 2018, 60000, 9);
INSERT INTO categorias (nombre, cuota, orden) VALUES ('Femenil', 60000, 10);

INSERT INTO conceptos (nombre, tipo, precio, aplica_descuentos) VALUES
  ('Mensualidad', 'mensualidad', 0, 1),
  ('Inscripción', 'inscripcion', 0, 0),
  ('Uniforme', 'uniforme', 0, 0);
"""

M002_TUTORES = """
-- Segundo teléfono del tutor (casa, trabajo u otro familiar).
ALTER TABLE tutores ADD COLUMN telefono2 TEXT;
CREATE INDEX ix_jugadores_categoria ON jugadores (categoria_id);
"""

M003_CARGOS = """
-- Quién canceló un cargo y cuándo (como en pagos).
ALTER TABLE cargos ADD COLUMN fecha_cancelacion TEXT;
ALTER TABLE cargos ADD COLUMN cancelado_por INTEGER REFERENCES usuarios(id);

-- Un cargo registrado no se modifica: se cancela con motivo y se registra otro.
CREATE TRIGGER cargos_no_se_modifican
BEFORE UPDATE OF jugador_id, concepto_id, periodo, descripcion, importe, descuento, motivo_descuento,
                 pagado_previo, vence, creado, creado_por ON cargos
BEGIN SELECT RAISE(ABORT, 'Un cargo registrado no se modifica: se cancela y se registra otro.'); END;

DROP TRIGGER cargos_cancelacion_definitiva;
CREATE TRIGGER cargos_cancelacion_definitiva
BEFORE UPDATE OF cancelado, motivo_cancelacion, fecha_cancelacion, cancelado_por ON cargos
WHEN OLD.cancelado = 1
BEGIN SELECT RAISE(ABORT, 'Un cargo cancelado no se puede reactivar ni cambiar.'); END;

CREATE INDEX ix_cargos_periodo ON cargos (periodo);
"""

M004_AVISOS = """
-- Avisos por WhatsApp que se abrieron con el mensaje listo (para saber a quién ya se le avisó).
CREATE TABLE avisos (
  id INTEGER PRIMARY KEY,
  fecha TEXT NOT NULL,
  tutor_id INTEGER NOT NULL REFERENCES tutores(id),
  tipo TEXT NOT NULL CHECK (tipo IN ('recordatorio', 'adeudo')),
  telefono TEXT NOT NULL,
  total INTEGER NOT NULL CHECK (total >= 0),   -- centavos que decía el mensaje
  mensaje TEXT NOT NULL,
  usuario_id INTEGER REFERENCES usuarios(id)
);
CREATE INDEX ix_avisos_tutor ON avisos (tutor_id, tipo);
CREATE INDEX ix_avisos_fecha ON avisos (fecha);
"""

M005_UNIFORMES_UTILERIA = """
-- Uniformes: cada pedido tiene su cargo (se cobra en Cobrar, con abonos) y se marca al entregarlo.
-- Si el cargo se cancela, el pedido queda cancelado.
CREATE TABLE pedidos_uniforme (
  id INTEGER PRIMARY KEY,
  jugador_id INTEGER NOT NULL REFERENCES jugadores(id),
  cargo_id INTEGER NOT NULL UNIQUE REFERENCES cargos(id),
  prenda TEXT NOT NULL,            -- nombre del concepto cuando se pidió
  talla TEXT NOT NULL,
  cantidad INTEGER NOT NULL DEFAULT 1 CHECK (cantidad > 0),
  numero_playera TEXT,
  notas TEXT,
  creado TEXT NOT NULL,
  creado_por INTEGER REFERENCES usuarios(id),
  entregado TEXT,                  -- fecha y hora de la entrega
  entregado_por INTEGER REFERENCES usuarios(id)
);
CREATE INDEX ix_pedidos_jugador ON pedidos_uniforme (jugador_id);

CREATE TRIGGER pedidos_entrega_definitiva BEFORE UPDATE OF entregado, entregado_por ON pedidos_uniforme
WHEN OLD.entregado IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Un uniforme entregado no se puede desmarcar.'); END;

-- Utilería: la existencia es la suma de los movimientos; lo prestado, los préstamos sin devolver.
CREATE TABLE articulos (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE COLLATE NOCASE,
  minimo INTEGER NOT NULL DEFAULT 0 CHECK (minimo >= 0),
  notas TEXT,
  activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
  creado TEXT NOT NULL
);

CREATE TABLE prestamos (
  id INTEGER PRIMARY KEY,
  articulo_id INTEGER NOT NULL REFERENCES articulos(id),
  cantidad INTEGER NOT NULL CHECK (cantidad > 0),
  a_quien TEXT NOT NULL,
  fecha TEXT NOT NULL,
  devolver_el TEXT,                -- fecha en que quedó de devolverlo (opcional)
  notas TEXT,
  usuario_id INTEGER REFERENCES usuarios(id),
  devuelto TEXT,                   -- fecha y hora de la devolución
  devueltos INTEGER,               -- piezas que regresaron; las demás se dan de baja
  recibio_por INTEGER REFERENCES usuarios(id),
  CHECK ((devuelto IS NULL AND devueltos IS NULL)
         OR (devuelto IS NOT NULL AND devueltos BETWEEN 0 AND cantidad))
);
CREATE INDEX ix_prestamos_articulo ON prestamos (articulo_id);

CREATE TABLE movimientos_inventario (
  id INTEGER PRIMARY KEY,
  articulo_id INTEGER NOT NULL REFERENCES articulos(id),
  fecha TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('entrada', 'baja', 'ajuste', 'no_devuelto')),
  cantidad INTEGER NOT NULL CHECK (cantidad <> 0),   -- positivo entra, negativo sale
  motivo TEXT NOT NULL,
  prestamo_id INTEGER REFERENCES prestamos(id),
  usuario_id INTEGER REFERENCES usuarios(id)
);
CREATE INDEX ix_movimientos_articulo ON movimientos_inventario (articulo_id);

CREATE TRIGGER movimientos_inventario_no_se_borran BEFORE DELETE ON movimientos_inventario
BEGIN SELECT RAISE(ABORT, 'Los movimientos de utilería no se borran: se registra otro que lo corrija.'); END;

CREATE TRIGGER movimientos_inventario_no_se_modifican BEFORE UPDATE ON movimientos_inventario
BEGIN SELECT RAISE(ABORT, 'Los movimientos de utilería no se modifican: se registra otro que lo corrija.'); END;

CREATE TRIGGER prestamos_devolucion_definitiva BEFORE UPDATE OF devuelto, devueltos, recibio_por ON prestamos
WHEN OLD.devuelto IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Una devolución registrada no se cambia.'); END;
"""

M006_RECUPERACION = """
-- Código de recuperación de cada usuario (con scrypt, como la contraseña): sirve una sola vez para
-- poner una contraseña nueva si se olvida. NULL = no ha generado uno.
ALTER TABLE usuarios ADD COLUMN recuperacion_hash TEXT;
"""

MIGRACIONES: list[tuple[int, str, str]] = [
    (1, "inicial", M001_INICIAL),
    (2, "segundo teléfono del tutor", M002_TUTORES),
    (3, "candados de cargos", M003_CARGOS),
    (4, "avisos por WhatsApp", M004_AVISOS),
    (5, "uniformes y utilería", M005_UNIFORMES_UTILERIA),
    (6, "código de recuperación", M006_RECUPERACION),
]
