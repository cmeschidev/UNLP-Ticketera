# tiketeAR — Modelo de datos del microservicio Sales

**Etapa:** I (Core)
**Base de datos:** PostgreSQL, schema `sales`. Las tablas, los campos y los valores de estado se nombran en español.
**Alcance:** inventario, reservas atómicas, órdenes, integración con Payments, tickets, sincronización con Catalog, monitoreo de intentos y eventos de dominio.

## 1. Responsabilidades y límites

Sales administra la disponibilidad de entradas por evento, las reservas temporales, las órdenes comerciales, los tickets y la auditoría de los intentos de reserva.

- **Catalog** es dueño de los eventos, sectores, asientos y la configuración comercial.
- **Identity** es dueño de los usuarios y emite los tokens de usuarios y de servicios.
- **Payments** es dueño de los intentos de pago, el cobro en los gateways y el ledger.

No existen claves foráneas entre bases de datos de distintos microservicios: los ids de otros servicios son **referencias lógicas**.

**Tablas (9):** `estado_venta_evento`, `inventario_sector`, `inventario_asiento`, `reserva`, `item_reserva`, `orden`, `ticket`, `intento_reserva` y `outbox`. Además existe `log_entry`, la bitácora de solicitudes HTTP del paquete `ticketera-logging`, que ya está creada y no forma parte de este modelo.

| Tabla | Tipo |
|---|---|
| `estado_venta_evento`, `inventario_sector`, `inventario_asiento`, `reserva`, `item_reserva`, `orden`, `ticket` | Negocio |
| `intento_reserva` | Monitoreo |
| `outbox` | Integración |

**Principio rector:** no hay venta parcial ni sobreventa. El inventario se modifica en transacciones PostgreSQL y se protege frente a la concurrencia (Redis para fallar rápido, `FOR UPDATE` y constraints como garantía), los vencimientos y los reintentos (K1 y K2). El resultado del pago lo decide Payments, y Sales lo aplica una sola vez.

### Reglas generales

- **Comunicación entre servicios por HTTP en la Etapa I.** Sales se comunica con Catalog y con Payments solo por sus APIs HTTP. La comunicación por eventos (Redis Streams) corresponde a la **Etapa III**.
- **Autenticación contra Identity.**
  - Los usuarios se autentican con el JWT que emite Identity, validado por `ticketera-auth`, y se autorizan por roles.
  - Los servicios (Catalog → Sales, Sales → Payments) usan tokens de servicio que Identity emite con `client_credentials`. Sales llama a Payments con su cliente de servicio `sales`, que tiene el rol `payments:client`.
- **Sincronización desde el listado de Catalog (Etapa I).** Sales lee periódicamente el listado público `GET /api/v1/events` de Catalog y aplica cada evento publicado; `PUT /api/v1/events/{event_id}/inventory` fuerza la sincronización de un evento. Los datos que el listado no trae se completan de forma **provisoria** (ver §8). No se usan `configuration_version`, `catalog_updated_at` ni `revision`.
  > El patrón general del proyecto (`openspec/config.yaml`) es comunicar por Redis Streams con outbox lo que no necesita respuesta inmediata. En la Etapa I la comunicación es HTTP. El design del change lo registra como **desvío deliberado**, con la migración a eventos en la Etapa III.
- **Sincronización serializada por evento.** Las sincronizaciones del mismo evento se serializan, desde la lectura remota hasta la aplicación local, para que una consulta vieja no pise una nueva. Catalog reintenta las notificaciones que fallan. La recuperación ante pérdidas permanentes requeriría una reconciliación, que no está definida.
- **Configuración inmutable.** La configuración de sectores, capacidades, asientos y precios de un evento publicado no cambia durante la Etapa I. Las reprogramaciones y cancelaciones sí se sincronizan. Sales rechaza nuevas reservas de eventos no habilitados, cancelados o fuera de la ventana de ventas (409 `EVENT_NOT_ON_SALE`).
- **Una reserva, un evento.** Cada reserva corresponde a un solo evento, pero puede incluir varios sectores, asientos numerados y cantidades de entradas generales.
- **Reserva atómica.** Se reservan todos los ítems o ninguno, con una transacción PostgreSQL y `ROLLBACK` si falta disponibilidad. No se confirman reservas parciales ni se ejecutan desreservas compensatorias por fallos previos al `COMMIT`.
- **Concurrencia en dos niveles.**
  - **Redis:** locks de **corta duración** (segundos) sobre los asientos y los sectores generales pedidos, tomados **antes** de abrir la transacción. Es una optimización: un Redis único con `SET NX PX` no equivale al algoritmo Redlock completo.
    - **Asiento numerado:** si el lock está tomado, la solicitud **falla rápido** (409) en lugar de quedar esperando el lock de la base.
    - **Sector general:** un lock tomado no significa que falte cupo, así que el rechazo se decide por la cantidad disponible: primero un pre-chequeo sin lock (sin cupo → 409), después el lock con una espera acotada (`RESERVA_LOCK_ESPERA_MS`, 1 s). Si la espera se agota, la solicitud **sigue sin el lock de Redis** y la decide PostgreSQL; la espera nunca produce un error.
  - **PostgreSQL:** `SELECT ... FOR UPDATE`, las restricciones y las actualizaciones transaccionales son **la garantía final** de que no se vende dos veces.
  - Si Redis no responde, la reserva continúa solo con PostgreSQL. Una falla de Redis no rompe el request.
  - El único error por contención es **503** `RESERVATION_BUSY` (con `Retry-After`), cuando PostgreSQL no da un lock en 5 s (`lock_timeout`) o detecta un deadlock.
- **Estados del asiento:** `DISPONIBLE`, `RESERVADO`, `VENDIDO`.
- **Idempotencia con dos claves, ambas generadas por el frontend.**
  - **K1:** un UUID por intento lógico de crear una reserva, enviado en el header `Idempotency-Key` de `POST /api/v1/reservations` y reutilizado en los reintentos HTTP. No es la clave de Redis ni reemplaza `reserva.id`.
  - **K2:** un UUID por checkout, enviado en el header `Idempotency-Key` de `POST /api/v1/reservations/{reservation_id}/checkout`. La orden guarda la K2 con la que se creó y **esa misma clave es la que Sales envía a Payments**, así que ningún reintento crea un segundo intento de pago.
- **Vigencia de la reserva.** Las reservas duran **10 minutos** (configurable): es el plazo para iniciar el pago. Es independiente del lock de Redis. **Solo el job periódico** (cada 5 segundos) libera las reservas `PENDIENTE` vencidas: hasta que corre, sus asientos siguen `RESERVADO` y su cupo general sigue descontado, sin poder reservarse ni comprarse. La consulta de la reserva la informa `VENCIDA` desde `vence_en`, pero no libera inventario.
- **Máximo de entradas.** Una reserva, y por lo tanto una compra, tiene como máximo **10 entradas** (`RESERVA_MAX_ENTRADAS`). No hay límite por usuario: un usuario puede tener varias reservas y compras del mismo evento.
- **Orden y pago.**
  - La orden comercial pertenece a Sales. Una reserva genera como máximo **una orden**, creada cuando el cliente inicia el pago.
  - Cada orden tiene **un único intento de pago** en Payments. Los reintentos después de un rechazo o de un abandono ocurren dentro de ese intento, en el checkout de Payments.
  - Sales obtiene el resultado **consultando el intento por HTTP** (`GET /api/v1/intentos-de-pago/{intento_id}`): cuando el cliente vuelve del checkout y con una consulta periódica de las órdenes en curso. Consumir los eventos `payments.pago` que publica Payments corresponde a la Etapa III.
  - Una reserva en `PROCESANDO_PAGO` **no la vence Sales**: espera el resultado final de Payments (`aprobado` o `vencido`), que garantiza que cada intento termina en un solo estado final.
- **Tickets.**
  - Se emiten solo después de confirmar la compra: un ticket por entrada, también para las generales.
  - Estados: `VALIDO`, `CANCELADO`, `DEVUELTO`. `DEVUELTO` queda definido desde la Etapa I, pero el flujo de devolución corresponde a la Etapa III.
  - Se usa `creado_en` (no `emitido_en`). `precio_pagado` conserva el precio histórico de cada entrada.
- **Monitoreo.** `intento_reserva` conserva los intentos **sin límite de tiempo**: sin TTL, limpieza ni archivado automático en la Etapa I.
- **Eventos de dominio.** Se registran en `outbox` en la misma transacción que el cambio de estado. Se publican a partir de la Etapa III (sección 9).

## 2. Diccionario de tablas y campos

### 2.1 `estado_venta_evento`

Estado comercial local del evento, sincronizado desde Catalog. También guarda los datos del evento que Payments necesita al crear el intento de pago.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `evento_id` | VARCHAR(36) | PK. Referencia lógica al evento de Catalog (id de texto, ver §11 punto 1) |
| `nombre` | VARCHAR(200) | Nombre del evento (se envía a Payments como `evento_nombre`) |
| `owner_id` | VARCHAR(64) | Referencia lógica al event owner, tal como lo informa Catalog (se envía a Payments) |
| `estado` | VARCHAR(20) | `PENDIENTE`, `HABILITADO`, `SUSPENDIDO`, `CANCELADO` |
| `inicia_en` | TIMESTAMPTZ | Inicio del evento |
| `finaliza_en` | TIMESTAMPTZ | Fin del evento (se envía a Payments como `fin_evento`, para la retención del dinero) |
| `ventas_desde` | TIMESTAMPTZ | Inicio de ventas (inclusive) |
| `ventas_hasta` | TIMESTAMPTZ | Fin de la ventana persistida (exclusivo); el cierre efectivo de la venta es una hora antes del inicio |
| `lugar` | VARCHAR(200) NULL | Lugar del evento, para "Mis entradas"; nulo hasta que Catalog lo informe |
| `imagen_hero` | VARCHAR(200) NULL | Ruta de la imagen horizontal en los assets de Catalog, o nula |
| `imagen_tile` | VARCHAR(200) NULL | Ruta del póster 4:5 en los assets de Catalog, o nula |
| `creado_en` | TIMESTAMPTZ | Creación local |
| `actualizado_en` | TIMESTAMPTZ | Última actualización local |

`actualizado_en` es local y **no** se usa para decidir si una notificación de Catalog es más reciente: siempre se consulta la configuración vigente, serializando por evento.

### 2.2 `inventario_sector`

Inventario por sector de un evento. Los sectores generales y los numerados mantienen contadores; en los numerados también se actualiza `inventario_asiento` en la misma transacción.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | BIGINT | PK identity |
| `evento_id` | VARCHAR(36) | FK a `estado_venta_evento.evento_id` |
| `sector_evento_id` | VARCHAR(36) | UNIQUE. Referencia lógica al sector de Catalog |
| `nombre` | VARCHAR(100) | Nombre del sector (por ejemplo "Platea", "Campo") |
| `tipo_sector` | VARCHAR(20) | `NUMERADO` o `GENERAL` |
| `capacidad` | INTEGER | Mayor o igual a 0 |
| `cantidad_reservada` | INTEGER | Mayor o igual a 0 |
| `cantidad_vendida` | INTEGER | Mayor o igual a 0 |
| `precio` | NUMERIC(12,2) | Precio unitario vigente del sector, mayor o igual a 0 |
| `creado_en` | TIMESTAMPTZ | Creación |
| `actualizado_en` | TIMESTAMPTZ | Última actualización |

**Invariante:** `cantidad_reservada + cantidad_vendida <= capacidad`. Disponible = `capacidad - cantidad_reservada - cantidad_vendida`.

### 2.3 `inventario_asiento`

Una fila por asiento numerado del evento.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | BIGINT | PK identity |
| `inventario_sector_id` | BIGINT | FK al sector numerado |
| `asiento_evento_id` | VARCHAR(36) | UNIQUE. Referencia lógica al asiento de Catalog |
| `fila` | VARCHAR(10) | Fila del asiento, para mostrar |
| `numero` | INTEGER | Número del asiento, para mostrar |
| `estado` | VARCHAR(20) | `DISPONIBLE`, `RESERVADO`, `VENDIDO` |
| `reserva_id` | BIGINT NULL | FK a `reserva.id`; es la reserva activa si el asiento está `RESERVADO` |
| `retencion_vence_en` | TIMESTAMPTZ NULL | Vencimiento de la reserva activa |
| `creado_en` | TIMESTAMPTZ | Creación |
| `actualizado_en` | TIMESTAMPTZ | Última actualización |

`reserva_id` y `retencion_vence_en` están presentes solo mientras el asiento está `RESERVADO`, y se limpian al pasar a `DISPONIBLE` o `VENDIDO`. Que el asiento pertenezca a un sector `NUMERADO` se valida en la capa de servicio. No se usan triggers.

### 2.4 `reserva`

Cabecera de la reserva de un único evento. Tiene el vencimiento de la reserva comercial (el plazo para iniciar el pago), no el TTL del lock de Redis.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | BIGINT | PK identity |
| `evento_id` | VARCHAR(36) | FK a `estado_venta_evento` |
| `usuario_id` | UUID | Referencia lógica al usuario de Identity |
| `estado` | VARCHAR(25) | `PENDIENTE`, `PROCESANDO_PAGO`, `CONFIRMADA`, `VENCIDA`, `CANCELADA` |
| `vence_en` | TIMESTAMPTZ | Fecha límite de la reserva (creación + 10 minutos, configurable) |
| `clave_idempotencia` | UUID | K1, enviada por el frontend |
| `hash_solicitud` | VARCHAR(64) | SHA-256 canónico de la solicitud, para detectar la reutilización de K1 con otro contenido |
| `confirmada_en` | TIMESTAMPTZ NULL | Confirmación de la compra |
| `creado_en` | TIMESTAMPTZ | Creación |
| `actualizado_en` | TIMESTAMPTZ | Última actualización |

**Ciclo de vida:**

```
              checkout                      intento aprobado
 PENDIENTE -------------> PROCESANDO_PAGO ------------------> CONFIRMADA
     |                          |
     | vence sin checkout       | intento vencido
     v                          v
  VENCIDA <---------------------+
```

`CANCELADA` queda definido para la cancelación de reservas, que no tiene flujo en la Etapa I.

**Unicidad:** `(usuario_id, clave_idempotencia)`.

- La misma K1 con el mismo contenido devuelve la reserva original.
- La misma K1 con otro contenido produce un conflicto (409).
- La clave se conserva después del vencimiento, para evitar duplicados.
- Una solicitud rechazada por falta de disponibilidad hace `ROLLBACK` y no deja ninguna reserva, así que **no consume la clave**: un reintento con la misma K1 se vuelve a evaluar. La regla "la misma clave devuelve el resultado original" se aplica a los efectos que quedaron confirmados. El rechazo queda registrado en `intento_reserva`.

### 2.5 `item_reserva`

Detalle inmutable de las entradas pedidas. Para los asientos numerados hay una fila por asiento (`cantidad = 1`); para los sectores generales, una fila puede agrupar varias entradas (`cantidad > 0`).

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | BIGINT | PK identity |
| `reserva_id` | BIGINT | FK a `reserva.id` |
| `inventario_sector_id` | BIGINT | FK a `inventario_sector.id` |
| `inventario_asiento_id` | BIGINT NULL | FK al asiento, si es numerado |
| `cantidad` | INTEGER | Mayor que 0; si hay asiento, igual a 1 |
| `precio_unitario` | NUMERIC(12,2) | Precio unitario fijado al reservar, mayor o igual a 0 |
| `creado_en` | TIMESTAMPTZ | Creación |

**Reglas cruzadas:**

- El sector del ítem pertenece al mismo evento que la reserva.
- Un ítem numerado tiene un asiento de ese sector y cantidad 1.
- Un ítem general no tiene asiento.

Estas validaciones se hacen en la capa de servicio, dentro de la transacción y con las filas bloqueadas, además de los CHECK simples. No se usan triggers.

### 2.6 `orden`

Orden comercial de una reserva completa, creada cuando el cliente inicia el pago. Se vincula con su único intento de pago en Payments.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | BIGINT | PK identity. Se envía a Payments como `orden_id` (string) |
| `reserva_id` | BIGINT | FK UNIQUE a `reserva.id` (como máximo una orden por reserva) |
| `usuario_id` | UUID | Referencia lógica al usuario de Identity; alcance de la clave |
| `estado` | VARCHAR(20) | `PENDIENTE`, `PAGADA`, `VENCIDA`, `CANCELADA` |
| `monto_total` | NUMERIC(12,2) | `SUM(cantidad * precio_unitario)` de los ítems, mayor que 0 |
| `moneda` | CHAR(3) | Moneda ISO 4217: `ARS` |
| `clave_idempotencia` | UUID | K2 con la que se creó la orden; es la clave que se envía a Payments |
| `hash_solicitud` | VARCHAR(64) | SHA-256 canónico del checkout (incluye `reserva_id`), para detectar la reutilización de K2 con otra reserva |
| `intento_pago_id` | VARCHAR(64) NULL | UNIQUE. `intento_id` que devuelve Payments; NULL hasta que Payments crea el intento |
| `checkout_url` | VARCHAR(500) NULL | URL del checkout de Payments a la que se redirige al cliente |
| `creado_en` | TIMESTAMPTZ | Creación |
| `actualizado_en` | TIMESTAMPTZ | Última actualización |
| `pagada_en` | TIMESTAMPTZ NULL | Momento en que Payments aprobó el pago |

**Unicidad:**

- `UNIQUE(reserva_id)`: un checkout repetido sobre la misma reserva devuelve la misma orden, con cualquier K2.
- `UNIQUE(usuario_id, clave_idempotencia)`: la misma K2 usada para otra reserva produce un conflicto (409).
- `UNIQUE(intento_pago_id)`: un intento de Payments corresponde a una sola orden.

**Estados:** `PENDIENTE` hasta que Payments informa un resultado final; `PAGADA` cuando el intento está `aprobado`; `VENCIDA` cuando el intento está `vencido`. Un pago rechazado **no** cambia la orden: el intento vuelve a `pendiente` en Payments y el cliente reintenta allí. `CANCELADA` queda definido para la cancelación de un evento (sección 11).

### 2.7 `ticket`

Entrada emitida después del pago confirmado. Una fila por entrada, aunque el ítem general tenga `cantidad > 1`.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | BIGINT | PK identity |
| `orden_id` | BIGINT | FK a `orden.id` |
| `item_reserva_id` | BIGINT | FK a `item_reserva.id` |
| `evento_id` | VARCHAR(36) | Referencia lógica al evento de Catalog (redundancia útil para consultas) |
| `sector_evento_id` | VARCHAR(36) | Referencia lógica al sector de Catalog |
| `asiento_evento_id` | VARCHAR(36) NULL | Referencia lógica al asiento numerado |
| `usuario_id` | UUID | Dueño del ticket (redundancia útil para "mis entradas") |
| `codigo_ticket` | UUID | UNIQUE. Código público no secuencial |
| `estado` | VARCHAR(20) | `VALIDO`, `CANCELADO`, `DEVUELTO` |
| `precio_pagado` | NUMERIC(12,2) | Precio histórico de esa entrada, mayor o igual a 0 |
| `creado_en` | TIMESTAMPTZ | Creación y emisión |
| `actualizado_en` | TIMESTAMPTZ | Última actualización |

**Reglas:**

- El ticket corresponde al ítem y a la orden de la misma reserva.
- No se emiten más de `cantidad` tickets por ítem.
- Un asiento numerado no puede generar dos tickets de venta, incluidos los cancelados o devueltos: en la Etapa I no hay reventa después de una devolución. Se verifica en la transacción y con un índice único sobre `asiento_evento_id` cuando no es NULL.

**Generación de `codigo_ticket`.** Se genera con **UUID v4** (`uuid.uuid4()`, aleatorio). No se usan v1 (expone la MAC y la hora) ni v7 (ordenado por tiempo y en parte predecible). Es el identificador público del ticket y va a ser el contenido del QR de la Etapa III (sección 11, punto 10). Por eso tiene que ser imposible de adivinar desde el primer ticket emitido en la Etapa I. El `id` interno (BIGINT) nunca se expone.

### 2.8 `intento_reserva`

Registro de cada ejecución de una solicitud de reserva, incluidos los reintentos con la misma K1. No es una reserva comercial ni modifica el inventario.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | BIGINT | PK identity |
| `clave_idempotencia` | UUID | K1 enviada por el frontend; **no** es UNIQUE en esta tabla |
| `evento_id` | VARCHAR(36) | Referencia lógica al evento pedido |
| `usuario_id` | UUID | Referencia lógica al cliente |
| `reserva_id` | BIGINT NULL | FK a la reserva, si existe |
| `resultado` | VARCHAR(20) | `EXITO`, `REPETIDA`, `RECHAZADO`, `ERROR` |
| `codigo_error` | VARCHAR(50) NULL | Código técnico del rechazo o del error |
| `detalle_error` | JSONB NULL | Detalle técnico mínimo, sin información sensible |
| `duracion_ms` | INTEGER NULL | Duración, mayor o igual a 0 |
| `creado_en` | TIMESTAMPTZ | Fecha del intento |

- `REPETIDA` marca la respuesta idempotente a una reserva que ya existía, para distinguirla de una reserva nueva (`EXITO`).
- **Retención indefinida.** Se registra en una transacción separada de la reserva, para que el `ROLLBACK` del inventario no borre la evidencia del fallo. Si falla el registro de monitoreo, no se revierte una reserva comercial ya confirmada.

### 2.9 `outbox`

Eventos de dominio de Sales, registrados en la misma transacción que el cambio de estado que los origina. Sigue el mismo patrón que el `outbox` de Identity y de Payments. En la Etapa I solo se registran; la publicación corresponde a la Etapa III.

| Campo | Tipo | Restricción / significado |
|---|---|---|
| `id` | UUID | PK. Es el identificador único del evento de dominio; los consumidores deduplican por este id |
| `tipo` | VARCHAR(80) | Tipo de evento (sección 9) |
| `version` | INTEGER | Versión del esquema del payload |
| `ocurrido_en` | TIMESTAMPTZ | Momento del hecho |
| `request_id` | VARCHAR(64) NULL | `X-Request-ID` de la solicitud que lo originó |
| `datos` | JSONB | Payload del evento, sin datos sensibles |
| `publicado_en` | TIMESTAMPTZ NULL | NULL mientras no se publica (hasta la Etapa III queda siempre NULL) |
| `creado_en` | TIMESTAMPTZ | Creación |

## 3. Relaciones y cardinalidades

```mermaid
erDiagram
    estado_venta_evento ||--o{ inventario_sector : contiene
    estado_venta_evento ||--o{ reserva : recibe
    inventario_sector ||--o{ inventario_asiento : contiene
    reserva ||--|{ item_reserva : incluye
    inventario_sector ||--o{ item_reserva : seleccionado_en
    inventario_asiento o|--o{ item_reserva : seleccionado_en
    reserva ||--o| orden : genera
    orden ||--o{ ticket : emite
    item_reserva ||--o{ ticket : emite
    reserva o|--o{ intento_reserva : trazada_por
    reserva o|--o{ inventario_asiento : retiene_temporalmente
```

`evento_id`, `sector_evento_id` y `asiento_evento_id` apuntan lógicamente a Catalog; `usuario_id` y `owner_id` a Identity; `intento_pago_id` a Payments. No son FKs físicas entre microservicios. `outbox` no se relaciona con las demás tablas.

## 4. Restricciones e índices

Lo que la base tiene que garantizar además de los tipos, los valores de estado y las FKs del diccionario (sección 2).

### Restricciones

| Tabla | Restricciones |
|---|---|
| `estado_venta_evento` | `estado` dentro de sus valores; `inicia_en < finaliza_en`; `ventas_desde < ventas_hasta`; `ventas_hasta <= inicia_en` |
| `inventario_sector` | `UNIQUE(sector_evento_id)`; `tipo_sector` dentro de sus valores; `capacidad`, `cantidad_reservada`, `cantidad_vendida` y `precio` mayores o iguales a 0; `cantidad_reservada + cantidad_vendida <= capacidad` |
| `inventario_asiento` | `UNIQUE(asiento_evento_id)`; `estado` dentro de sus valores; `reserva_id` y `retencion_vence_en` presentes si y solo si `estado = 'RESERVADO'` |
| `reserva` | `estado` dentro de sus valores; `UNIQUE(usuario_id, clave_idempotencia)`; `vence_en > creado_en` |
| `item_reserva` | `cantidad > 0`; `precio_unitario >= 0`; `inventario_asiento_id IS NULL OR cantidad = 1`; `UNIQUE(reserva_id, inventario_asiento_id)` |
| `orden` | `UNIQUE(reserva_id)`; `UNIQUE(usuario_id, clave_idempotencia)`; `UNIQUE(intento_pago_id)`; `estado` dentro de sus valores; `monto_total > 0`; `moneda = 'ARS'`; `pagada_en` presente si y solo si `estado = 'PAGADA'` |
| `ticket` | `UNIQUE(codigo_ticket)`; `estado` dentro de sus valores; `precio_pagado >= 0`; índice único parcial sobre `asiento_evento_id` (ver abajo) |
| `intento_reserva` | `resultado` dentro de sus valores; `duracion_ms >= 0` cuando no es NULL |

### Índices

```sql
-- En la Etapa I no se revende un asiento después de cancelar o devolver.
CREATE UNIQUE INDEX uq_sales_ticket_asiento_evento
    ON sales.ticket(asiento_evento_id) WHERE asiento_evento_id IS NOT NULL;

CREATE INDEX ix_sales_inventario_sector_evento ON sales.inventario_sector(evento_id);
CREATE INDEX ix_sales_inventario_asiento_sector ON sales.inventario_asiento(inventario_sector_id);
CREATE INDEX ix_sales_inventario_asiento_reserva ON sales.inventario_asiento(reserva_id)
    WHERE reserva_id IS NOT NULL;
CREATE INDEX ix_sales_reserva_vencimiento ON sales.reserva(vence_en)
    WHERE estado = 'PENDIENTE';
CREATE INDEX ix_sales_reserva_procesando_pago ON sales.reserva(vence_en)
    WHERE estado = 'PROCESANDO_PAGO';
CREATE INDEX ix_sales_reserva_usuario ON sales.reserva(usuario_id, creado_en DESC);
CREATE INDEX ix_sales_item_reserva_reserva ON sales.item_reserva(reserva_id);
CREATE INDEX ix_sales_item_reserva_sector ON sales.item_reserva(inventario_sector_id);
CREATE INDEX ix_sales_orden_usuario ON sales.orden(usuario_id, creado_en DESC);
CREATE INDEX ix_sales_ticket_orden ON sales.ticket(orden_id);
CREATE INDEX ix_sales_ticket_item_reserva ON sales.ticket(item_reserva_id);
CREATE INDEX ix_sales_ticket_usuario ON sales.ticket(usuario_id, creado_en DESC);
CREATE INDEX ix_sales_intento_evento_fecha ON sales.intento_reserva(evento_id, creado_en DESC);
CREATE INDEX ix_sales_intento_clave ON sales.intento_reserva(clave_idempotencia);
CREATE INDEX ix_sales_intento_resultado_fecha ON sales.intento_reserva(resultado, creado_en DESC);
CREATE INDEX ix_sales_outbox_pendientes ON sales.outbox(creado_en)
    WHERE publicado_en IS NULL;
```

### Notas

1. PostgreSQL no actualiza `actualizado_en` por su cuenta: lo hace el backend en cada operación.
2. `codigo_ticket` y `outbox.id` se generan en el backend (`uuid4`); no se asume ninguna extensión de PostgreSQL.
3. `UNIQUE(reserva_id, inventario_asiento_id)` evita repetir el mismo asiento dentro de una reserva. PostgreSQL permite varios `NULL`, que son los ítems generales. Lo mismo vale para `orden.intento_pago_id`, que es NULL hasta que Payments crea el intento.
4. No hay una FK física de `ticket.asiento_evento_id` a `inventario_asiento.asiento_evento_id`, porque se guarda el id de Catalog como referencia histórica. La correspondencia se valida al emitir.
5. Las restricciones simples no reemplazan las validaciones de pertenencia entre evento, sector, asiento, reserva, orden y ticket.

## 5. Reserva atómica: algoritmo

### Entrada

`POST /api/v1/reservations`, con el header `Idempotency-Key` (K1, un UUID), `evento_id` e `items` (asientos numerados, o sector y cantidad para los generales). Los ítems duplicados y las solicitudes inconsistentes se rechazan **antes** de tomar locks.

### Secuencia

1. Autenticar al usuario: `ticketera-auth` valida el JWT emitido por Identity y exige el rol `customer`. Después, normalizar la solicitud y calcular el `hash_solicitud` canónico.
2. **Pre-chequeo sin lock:** leer el inventario del evento y rechazar antes de tomar locks si el evento no existe (**404** `EVENT_NOT_FOUND`), no está a la venta (**409** `EVENT_NOT_ON_SALE`: no `HABILITADO`, fuera de `[ventas_desde, ventas_hasta)` o dentro de la hora previa al inicio, con el cierre fijo de venta), los ítems son inválidos (**422** `INVALID_ITEMS`), superan las 10 entradas (**422** `TOO_MANY_TICKETS`) o un sector general no tiene cupo (**409** `INSUFFICIENT_CAPACITY`).
3. **Locks de Redis, antes de la transacción** (para no retener una conexión de la base mientras se espera). Tomar en orden determinístico `sales:lock:asiento:{asiento_evento_id}` y después `sales:lock:sector:{sector_evento_id}` de los sectores generales, con `SET NX PX` (TTL de 5 s, mayor que la duración esperada de la transacción). El token es `sha256(usuario_id:K1)`: un reintento simultáneo con la misma K1 reconoce el lock como propio y no se rechaza a sí mismo.
   - Asiento tomado por otra solicitud: soltar los locks tomados y responder **409** `SEATS_NOT_AVAILABLE` en el acto.
   - Sector general tomado: reintentar cada 25 ms hasta 1 s. Si se agota la espera, seguir sin ese lock.
   - Si Redis no responde, seguir sin lock: la garantía la dan los pasos 7 y 8.
4. Abrir una transacción PostgreSQL (`lock_timeout` de 5 s; si se supera o hay un deadlock → **503** `RESERVATION_BUSY`).
5. **Serializar por clave:**
   ```sql
   SELECT pg_advisory_xact_lock(hashtextextended('sales:reserva:' || :usuario_id || ':' || :clave_idempotencia, 0));
   ```
   Después, buscar `reserva` por `(usuario_id, clave_idempotencia)`:
   - si existe y el hash coincide, devolver esa reserva (200) y registrar el intento como `REPETIDA`;
   - si existe y el hash es distinto, devolver **409** `IDEMPOTENCY_KEY_REUSED`;
   - si no existe, seguir.

   El advisory lock se libera solo con el `COMMIT` o el `ROLLBACK`. Sin este paso, dos solicitudes simultáneas con la misma K1 harían que la segunda espere el `FOR UPDATE` del asiento y responda 409 `SEATS_NOT_AVAILABLE` **por la reserva del propio usuario**. El prefijo `sales:reserva:` evita colisiones con el lock de sincronización (`sales:inventario:`).
6. Revalidar el evento bajo lock: `SELECT ... FROM estado_venta_evento ... FOR SHARE`. Una sincronización que cancela el evento espera a las reservas en curso y viceversa.
7. **Locks de la base.** Bloquear los asientos pedidos en orden de id (`SELECT ... FOR UPDATE`). Si alguno no está `DISPONIBLE` → `ROLLBACK` y **409** `SEATS_NOT_AVAILABLE`. Un asiento `RESERVADO` sigue ocupado aunque su reserva haya vencido: **solo el job lo libera** (sección 6).
8. Actualizar los sectores pedidos (numerados y generales) en una sola pasada en orden de id, con el `UPDATE` condicional de abajo. Sin cupo en un general → `ROLLBACK` y **409** `INSUFFICIENT_CAPACITY`. **No** se crea una reserva parcial.
9. Si todo está disponible:
   - crear `reserva` en `PENDIENTE`, con `vence_en = NOW() + RESERVA_TTL_MINUTOS`;
   - crear una fila en `item_reserva` por asiento numerado y una por grupo de entradas generales, con `precio_unitario` igual al `precio` vigente del sector;
   - pasar los asientos a `inventario_asiento.estado = RESERVADO`, con `reserva_id` y `retencion_vence_en`;
   - registrar `ReservaCreada` en `outbox`.
10. `COMMIT` y devolver la reserva completa (**201**). Liberar los locks de Redis en cualquier caso (solo si el token coincide, con un script Lua).
11. Registrar el intento en `intento_reserva` **fuera de la transacción comercial**, incluso si hubo rollback, sin datos sensibles en `detalle_error`.

**Orden global de locks** (en todo Sales): `reserva` → `estado_venta_evento` → `inventario_asiento` (por id) → `inventario_sector` (por id).

**Cupo con `UPDATE` condicional.** El cupo se descuenta sin leerlo antes; el lock de fila dura solo hasta el `COMMIT`:

```sql
UPDATE sales.inventario_sector
   SET cantidad_reservada = cantidad_reservada + :n, actualizado_en = NOW()
 WHERE id = :id AND cantidad_reservada + cantidad_vendida + :n <= capacidad;
-- 0 filas actualizadas = sin cupo -> ROLLBACK y 409
```

El `UNIQUE(usuario_id, clave_idempotencia)` queda como red de seguridad: si igual hay un conflicto, se recupera la reserva existente y se compara `hash_solicitud`.

### Ejemplo: 2 VIP + 3 generales

- Reserva `500`, evento `101`.
- Ítem `1`: VIP A12, cantidad 1. Ítem `2`: VIP A13, cantidad 1. Ítem `3`: Campo general, cantidad 3.
- Inventario: `cantidad_reservada` VIP +2 y Campo +3; los asientos A12 y A13 quedan `RESERVADO`.
- Si A13 está ocupado, **no** se crea la reserva ni se descuenta Campo: todo se revierte.
- Al iniciar el pago se crea **una** orden y **un** intento de pago para la reserva completa. Cuando Payments lo aprueba, se emiten **cinco** tickets.

## 6. Job de vencimiento de reservas

### Objetivo

Liberar las entradas de las reservas `PENDIENTE` cuyo plazo para iniciar el pago venció. **No** borra filas de `reserva` ni de `item_reserva`: cambia el estado y libera el inventario.

Las reservas en `PROCESANDO_PAGO` **no** las vence este job: se resuelven con el resultado de Payments (sección 7).

### Configuración

- `RESERVA_TTL_MINUTOS=10`.
- `RESERVA_JOB_INTERVALO_SEGUNDOS=5`.
- Procesamiento por lotes, para evitar transacciones largas.
- El job corre como tarea de fondo del servicio, lanzada en el `lifespan` de la API, igual que las tareas de Identity y de Payments.

### Selección y actualización

Buscar las reservas con `estado = 'PENDIENTE'` y `vence_en <= NOW()`, con `FOR UPDATE SKIP LOCKED` para que varias instancias del job no tomen la misma. Para cada una, en **una transacción**:

1. Bloquear la reserva y volver a comprobar que sigue `PENDIENTE` y vencida (un checkout pudo haberla pasado a `PROCESANDO_PAGO`).
2. Bloquear los sectores y asientos afectados, en orden consistente.
3. Restar las cantidades de `inventario_sector.cantidad_reservada` (sin permitir valores negativos), pasar a `DISPONIBLE` los asientos `RESERVADO` de esa reserva y limpiar `reserva_id` y `retencion_vence_en`.
4. Pasar `reserva.estado` a `VENCIDA`, actualizar `actualizado_en`, registrar `ReservaVencida` en `outbox` y `COMMIT`.

La **liberación del inventario** (pasos 2 y 3) es una sola operación que reutilizan el job y el resultado `vencido` de un intento de pago.

**Regla esencial:** un checkout y un vencimiento no pueden ganar a la vez. Los dos bloquean la misma reserva y verifican su estado antes de cambiarlo: la reserva pasa a `PROCESANDO_PAGO` o a `VENCIDA`, nunca a las dos.

**Solo el job libera inventario vencido.** Crear una reserva no libera holds vencidos: hasta que el job procese una reserva vencida (como máximo un intervalo, 5 s, después de `vence_en`), sus asientos y su cupo siguen apartados y la disponibilidad los muestra así. Se descartaron las notificaciones de expiración de Redis (se pierden si el servicio está caído) y una cola con retardo por reserva.

## 7. Checkout, pago y emisión de tickets

El cobro lo hace Payments con su contrato `payments/payment-intents`: Sales crea **un intento de pago por orden**, el cliente paga en el **checkout hospedado** de Payments y Sales obtiene el resultado **consultando el intento por HTTP**. Payments también publica el resultado en el stream `payments.pago`, pero Sales lo consume recién en la Etapa III.

### Configuración

| Variable | Uso |
|---|---|
| `PAYMENTS_API_URL` | API de Payments (por defecto `http://payments:8004`) |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | Cliente de servicio `sales` en Identity (rol `payments:client`) |
| `SALES_UI_URL` | Base de la `return_url` (por defecto `http://localhost:3003`); su origen tiene que estar en `PAYMENTS_RETURN_URL_ORIGINS` de Payments |
| `PAGOS_CONSULTA_INTERVALO_SEGUNDOS` | Cada cuánto se consultan los intentos de las órdenes en curso (por defecto 15) |

### Flujo

```
 cliente/frontend               sales                                  payments
   | POST .../checkout             |                                       |
   | Idempotency-Key: K2 --------> | lock reserva; crea orden (K2)         |
   |                               | reserva -> PROCESANDO_PAGO; COMMIT    |
   |                               | POST /api/v1/intentos-de-pago         |
   |                               | token de servicio "sales"             |
   |                               | Idempotency-Key: orden.clave -------> | intento "pendiente"
   |                               | <---- 201 {intento_id, checkout_url}  |
   | <--- orden + checkout_url --- | guarda intento_pago_id, checkout_url  |
   | --- redirige a checkout_url ----------------------------------------> | elige MP / MODO
   |                               |                                       | (rechazo: reintenta)
   | <--------------------------------------- vuelve a return_url -------- |
   | GET /compra/{orden_id} -----> | GET /api/v1/intentos-de-pago/{id} --> |
   |                               | <-- estado: aprobado / vencido / ...  |
   | <--- estado de la compra ---- | aplica el resultado si es final       |
   |                               |                                       |
   |                               | (tarea periódica: mismo GET para las  |
   |                               |  órdenes en curso) -----------------> |
```

### Checkout

`POST /api/v1/reservations/{reservation_id}/checkout`, con el header `Idempotency-Key` (K2). Lo puede llamar solo el dueño de la reserva, con el rol `customer`.

1. Calcular `hash_solicitud` (incluye `reservation_id`). Si existe una `orden` con `(usuario_id, K2)` y otro hash, responder **409** `IDEMPOTENCY_KEY_REUSED`.
2. **Transacción A:**
   - bloquear la reserva (`FOR UPDATE`);
   - si ya tiene una orden, recuperarla y saltar al paso 3 (un checkout repetido, con cualquier K2, devuelve la misma orden);
   - verificar que la reserva está `PENDIENTE` y no vencida; si no, **409** `RESERVATION_NOT_PAYABLE`;
   - crear la `orden` en `PENDIENTE`, con `monto_total = SUM(cantidad * precio_unitario)`, `moneda = 'ARS'`, la K2 y el hash;
   - pasar la reserva a `PROCESANDO_PAGO`;
   - registrar `OrdenCreada` en `outbox`;
   - `COMMIT`.

   Dos checkouts simultáneos de la misma reserva se serializan en el `FOR UPDATE`: el segundo encuentra la orden creada por el primero.
3. **Fuera de la transacción**, si la orden todavía no tiene `intento_pago_id`, crear el intento en Payments:
   - `POST {PAYMENTS_API_URL}/api/v1/intentos-de-pago` con el token de servicio de `sales` (cliente de tokens de `ticketera-auth`) y `Idempotency-Key = orden.clave_idempotencia`;
   - cuerpo:

     | Campo | Valor |
     |---|---|
     | `orden_id` | `str(orden.id)` |
     | `cliente_id` | `str(orden.usuario_id)` |
     | `monto` | `orden.monto_total` como string con 2 decimales (`"15000.00"`) |
     | `moneda` | `"ARS"` |
     | `evento_id` | `str(estado_venta_evento.evento_id)` |
     | `owner_id` | `str(estado_venta_evento.owner_id)` |
     | `evento_nombre` | `estado_venta_evento.nombre` |
     | `fin_evento` | `estado_venta_evento.finaliza_en` |
     | `descripcion` | Resumen de los ítems (por ejemplo `"2 Platea, 3 Campo"`) |
     | `return_url` | `{SALES_UI_URL}/compra/{orden.id}` |
     | `vence_en` | `reserva.vence_en`: el intento vence junto con la reserva |

   - timeout explícito, reintentos con backoff (la creación es idempotente por la clave) y circuit breaker.
4. **Transacción B:** guardar `intento_pago_id` y `checkout_url` en la orden (solo si siguen en NULL).
5. Responder **201** (orden nueva) o **200** (orden recuperada) con la orden y su `checkout_url`. El frontend redirige al cliente.

**Si Payments falla en el paso 3:**

- Timeout, 5xx o circuito abierto: la orden queda sin intento, la reserva sigue `PROCESANDO_PAGO` y se responde **503** `PAYMENTS_UNAVAILABLE`. Un nuevo checkout recupera la orden y reintenta la creación con la misma clave: si Payments ya había creado el intento, lo devuelve sin crear otro.
- 4xx (por ejemplo 422 por un dato inválido): es un error de contrato. Se registra con el `request_id` y se responde **502** `PAYMENTS_REJECTED`.

### Resultado del pago (consulta HTTP)

Sales consulta `GET {PAYMENTS_API_URL}/api/v1/intentos-de-pago/{intento_id}` con su token de servicio. La respuesta trae `intento_id`, `orden_id`, `estado` (`pendiente`, `en_gateway`, `aprobado` o `vencido`), `monto`, `moneda`, `gateway`, `vence_en` y `aprobado_en`. La consulta es una lectura, así que lleva timeout, reintentos con backoff y circuit breaker. Si Payments no responde, la orden queda como estaba y se vuelve a consultar en el próximo ciclo.

La consulta se hace desde dos lugares:

- **Página de regreso** (`/compra/{orden_id}` en la interfaz de Sales, la `return_url`): cuando el cliente vuelve del checkout, si la orden sigue `PENDIENTE`, consulta el intento y aplica el resultado si es final. Así el cliente ve el resultado en el momento.
- **Tarea periódica** (cada `PAGOS_CONSULTA_INTERVALO_SEGUNDOS`, lanzada en el `lifespan`): recorre las reservas en `PROCESANDO_PAGO`.
  - Si la orden tiene intento, lo consulta y aplica el resultado si es final. Cubre a los clientes que no vuelven a la `return_url`.
  - Si la orden no tiene intento (falló la creación), reintenta la creación con la misma clave para recuperarlo.

Si el estado es `pendiente` o `en_gateway`, no se hace nada. Si es final, se aplica **en una transacción**:

1. Bloquear, en orden consistente, la reserva, la orden y el inventario afectado.
2. Aplicar el resultado:
   - **`aprobado`:**
     - si la orden ya está `PAGADA`, no hacer nada;
     - si la reserva está `PROCESANDO_PAGO` y `monto` coincide con `orden.monto_total`:
       - `cantidad_reservada -= cantidad`, `cantidad_vendida += cantidad`;
       - asientos `RESERVADO -> VENDIDO`;
       - `reserva -> CONFIRMADA` (`confirmada_en`), `orden -> PAGADA` (`pagada_en = aprobado_en`);
       - emitir los tickets: uno por asiento numerado y `cantidad` tickets por cada ítem general, con `precio_pagado` igual al precio unitario histórico y `codigo_ticket` UUID v4;
       - registrar `CompraConfirmada` en `outbox`;
     - en cualquier otro caso (reserva no vigente o monto distinto), **no** se emiten tickets: se registra el caso como anomalía en el log, con `orden_id` e `intento_id`. Su resolución (reembolso) corresponde a la Etapa III.
   - **`vencido`:**
     - si la reserva está `PROCESANDO_PAGO`: liberar el inventario (la misma operación de la sección 6), `reserva -> VENCIDA`, `orden -> VENCIDA` y registrar `ReservaVencida` en `outbox`;
     - si ya está `VENCIDA`, no hacer nada.
3. `COMMIT`.

Aplicar el resultado es **un único caso de uso** que usan la página de regreso y la tarea periódica. Es **idempotente por el estado** de la orden y de la reserva, verificado bajo lock: si los dos caminos consultan el mismo intento a la vez, el segundo encuentra la orden ya resuelta y no hace nada, así que no se emiten tickets dos veces. Payments garantiza que un intento termina en **un solo** estado final, así que una reserva nunca recibe a la vez un `aprobado` y un `vencido`.

En la Etapa III, el consumo del stream `payments.pago` (`payments.pago.aprobado` y `payments.pago.vencido`) reemplaza a la tarea periódica como camino principal y reutiliza este mismo caso de uso.

## 8. Sincronización con Catalog

> Desde `etapa1-sales-eventos-catalog`. El contrato que Sales suponía (`sales-configuration` con asientos paginados) no existe; Sales usa el listado público de Catalog y completa lo que falta con datos provisorios hasta el contrato definitivo (`etapa1-sales-contrato-catalog`, ver los issues de `.scratch/sales-integracion-catalog/`).

**Ciclo periódico.** Al arrancar y cada `CATALOG_SYNC_INTERVALO_SEGUNDOS` (60), Sales lee todas las páginas de `GET /api/v1/events?page=N&size=100`, sin token (es público), con httpx, timeout, reintentos con backoff y circuit breaker. Cada evento se sincroniza por separado, todo o nada: uno inválido o con un cambio comercial se saltea con un aviso en el log y no frena a los demás. Si Catalog no responde, el ciclo no cambia nada y se reintenta con espera creciente.

**Datos provisorios.** El listado trae id, nombre, `fecha_inicio` + `hora_inicio` (sin zona), `inicio_venta` y los sectores con id, nombre, `es_numerado`, capacidad y precio. Los eventos nuevos agregan `fecha_fin` + `hora_fin` opcionales; los anteriores y los del dataset no las traen. Sales completa:

| Dato | Provisorio | Se reemplaza cuando Catalog publique |
|---|---|---|
| Inicio | `fecha_inicio` + `hora_inicio` en hora de Argentina (UTC−3 fijo) | fechas con zona horaria |
| Fin del evento | `fecha_fin` + `hora_fin` reales si vienen; si no, inicio + `SALES_DURACION_EVENTO_HORAS` (3) | resuelto para los eventos nuevos; el resto mantiene la duración provisoria |
| Ventana de venta | desde `inicio_venta`; cierre fijo de sales una hora antes del inicio (sin campo en catalog) | resuelto como regla fija (issue 05) |
| Estado | `HABILITADO` mientras esté en el listado | los estados de Catalog (issue 07) |
| Owner | `owner_id` del listado desde `etapa1-sales-owner-catalog`; `SALES_OWNER_PROVISORIO_ID` solo si falta | resuelto (issue 02) |
| Asientos de un sector numerado | generados desde la capacidad en filas de 10 (A1..A10, B1..B10, …), con id `uuid5(sector, fila, número)` | los asientos reales (issue 06; requiere migrar los ids de los vendidos) |

**Evento que deja de publicarse.** Si el listado se leyó completo y un evento `HABILITADO` no está, pasa a `SUSPENDIDO` sin borrar reservas, órdenes ni tickets; si vuelve, vuelve a `HABILITADO`. Un evento `CANCELADO` en Sales no se reactiva. El evento demo `900001` de una base anterior queda `SUSPENDIDO` por esta regla.

**Notificación ("sincronizá ya").** `PUT /api/v1/events/{event_id}/inventory`, sin body, autenticado con un **token de servicio emitido por Identity** con el rol `sales:inventario`, busca el evento en el listado y lo aplica igual que el ciclo. Es **idempotente**. Si el evento no está en el listado completo responde 404; si Catalog no responde, 503 con `Retry-After`.

**Inmutabilidad comercial.** Para un evento ya sincronizado no se aplican cambios de sectores, capacidad, precio ni asientos: la notificación responde 409 y el ciclo lo deja como estaba con un aviso. Sí se aplican el nombre y las fechas (reprogramación).

**Concurrencia.** Cada evento se serializa con `pg_advisory_xact_lock(hashtextextended('sales:inventario:<evento_id>', 0))` desde antes de leer el inventario hasta completar la escritura; el ciclo, una notificación y otra réplica se serializan por evento. La suspensión relee el estado bajo el mismo lock y espera a las reservas que tienen el evento `FOR SHARE`.

> **Desvío del patrón general.** La sincronización es por consulta HTTP periódica, en lugar del patrón de eventos por Redis Streams con outbox. El contrato por eventos pasó a la Etapa III: entonces Catalog publicará `catalog.evento` y Sales lo consumiría deduplicando por el id del evento; la lógica de "aplicar la configuración vigente bajo el lock del evento" no cambia.

## 9. Eventos

### Eventos que Sales registra

La comunicación por eventos corresponde a la Etapa III. En la Etapa I los eventos de dominio de Sales **se registran en `outbox` pero no se publican**:

```
 caso de uso (una transacción)
   cambio de estado  +  fila en sales.outbox      <-- Etapa I: se registra siempre
                              |
                              +--> relay a Redis Streams   <-- Etapa III
```

| Evento (`tipo`) | Cuándo | Datos mínimos |
|---|---|---|
| `ReservaCreada` | Commit de la reserva | `reserva_id`, `evento_id`, `usuario_id`, ítems, `vence_en` |
| `ReservaVencida` | Job o intento de pago vencido | `reserva_id`, `evento_id` |
| `OrdenCreada` | Checkout | `orden_id`, `reserva_id`, `monto_total`, `moneda` |
| `CompraConfirmada` | Intento de pago aprobado | `orden_id`, `usuario_id`, `evento_id`, `codigos_ticket` |

Registrarlos desde la Etapa I deja trazabilidad, y las recomendaciones de la Etapa II necesitan el historial de compras (`CompraConfirmada`). Habilitar la publicación más adelante no obliga a tocar el dominio. El formato sigue al de Identity y Payments: `id` (UUID), `tipo`, `version`, `ocurrido_en`, `request_id` y `datos`.

### Eventos que Sales va a consumir (Etapa III)

En la Etapa I Sales no consume eventos: obtiene el resultado del pago consultando el intento por HTTP (sección 7). En la Etapa III va a consumir:

| Stream | Evento | Efecto en Sales |
|---|---|---|
| `payments.pago` | `payments.pago.aprobado` | Confirma la reserva, marca la orden `PAGADA` y emite los tickets |
| `payments.pago` | `payments.pago.vencido` | Libera el inventario y marca la reserva y la orden como `VENCIDA` |

Como la entrega de Redis Streams es at-least-once, en esa etapa se agrega una tabla de eventos procesados (`event_id` como PK, insertada en la misma transacción que los efectos) para aplicar cada evento una sola vez.

## 10. API de Sales

| Método y path | Rol | Qué hace | Respuestas principales |
|---|---|---|---|
| `PUT /api/v1/events/{event_id}/inventory` | Servicio `catalog` (token de servicio de Identity) | Notificación de sincronización | 200 o 202, 401, 403, 503 si Catalog no responde |
| `GET /api/v1/events/{event_id}/availability` | Ver sección 11 | Disponibilidad por sector y, en los numerados, los asientos con su estado. Solo consulta, no reserva | 200, 404 |
| `POST /api/v1/reservations` | `customer` | Reserva atómica e idempotente (K1) | 201, 200 (repetida), 400 (`IDEMPOTENCY_KEY_REQUIRED`, `IDEMPOTENCY_KEY_INVALID`), 404 (`EVENT_NOT_FOUND`), 409 (`SEATS_NOT_AVAILABLE`, `INSUFFICIENT_CAPACITY`, `IDEMPOTENCY_KEY_REUSED`, `EVENT_NOT_ON_SALE`), 422 (`INVALID_ITEMS`, `TOO_MANY_TICKETS`), 503 (`RESERVATION_BUSY`) |
| `GET /api/v1/reservations/{reservation_id}` | Dueño de la reserva o `admin` | Estado, ítems y vencimiento | 200, 401, 404 (`RESERVATION_NOT_FOUND`: inexistente o de otro usuario, sin revelar si existe) |
| `POST /api/v1/reservations/{reservation_id}/checkout` | Dueño de la reserva (`customer`) | Crea o recupera la orden y su intento de pago (K2); devuelve `checkout_url` | 201, 200 (recuperada), 409 (`RESERVATION_NOT_PAYABLE`, `IDEMPOTENCY_KEY_REUSED`), 502 (`PAYMENTS_REJECTED`), 503 (`PAYMENTS_UNAVAILABLE`) |
| `GET /api/v1/orders/{order_id}` | Dueño de la orden o `admin` | Estado comercial de la compra | 200, 403, 404 |
| `GET /api/v1/orders/{order_id}/tickets` | Dueño de la orden o `admin` | Tickets emitidos después del pago confirmado | 200, 403, 404 |
| `GET /api/v1/tickets` | `customer` | Tickets del usuario ("mis entradas") | 200 |

**Páginas de la interfaz de Sales (`:3003`):**

| Ruta | Qué muestra |
|---|---|
| `/eventos/{evento_id}` | Disponibilidad y selección de asientos o cantidades, y la reserva |
| `/compra/{orden_id}` | `return_url` de Payments: el estado de la compra y, si está pagada, los tickets |
| `/mis-entradas` | Los tickets del usuario |

Los nombres y códigos definitivos se formalizan en las specs y el OpenAPI de Sales (cada endpoint con summary, tags, `response_model` y respuestas de error).

## 11. Puntos abiertos

1. **Tipos de los ids de Catalog (resuelto del lado de Sales, `etapa1-sales-ids-catalog`).** Sales guarda `evento_id`, `sector_evento_id` y `asiento_evento_id` como VARCHAR(36), el mismo tipo que Catalog, y el `owner_id` como VARCHAR(64), como Catalog y Payments. Un id de Catalog SHALL tener de 1 a 36 letras, dígitos, `-` o `_` (cubre UUIDs y los ids actuales `e-1`, `s-1`); la API los envía y recibe como strings JSON. Sigue pendiente del lado de Catalog que los ids sean UUID y que el `owner_id` sea el id de usuario de Identity (`.scratch/sales-integracion-catalog/issues/01` y `02`). Ver `docs/modelo-de-datos/05-decisiones-pendientes.md`, decisiones 4 y 12.
2. **Contrato de Catalog (desalineado, a decidir con Catalog; el contrato por eventos, `etapa2-catalog-contrato-eventos`, pasó a la Etapa II).** Sales supone `PUT /api/v1/events/{event_id}/inventory` (notificación) y `GET /api/v1/events/{event_id}/sales-configuration` con asientos paginados. Catalog no implementa ninguno de los dos. Lo que Catalog sí expone (spec `catalog/event-catalog`) es el listado público `GET /api/v1/events`, paginado y sin autenticación: cada evento trae `id`, `nombre`, `fecha_inicio`, `hora_inicio`, `fecha_fin`, `hora_fin`, `lugar`, `inicio_venta`, `precio_desde` y `sectores` con `id`, `nombre`, `es_numerado`, `capacidad` y `precio`. Es decir, los sectores con su tipo, capacidad y precio ya existen, pero solo en el listado: no hay consulta de un evento por id. Su change `etapa1-catalog-contrato-eventos` propone además el stream `catalog.evento` (publicado, reprogramado, cancelado) y `GET /api/v1/eventos/{evento_id}` con el rol `catalog:reader` (owner, nombre, estado, inicio, fin y `version_evento`, sin sectores); esa ruta en español no coincide con la del listado (`/events`). Sigue faltando en Catalog: los estados suspendido o cancelado (el fin del evento ya está disponible para los eventos nuevos; el fin de la venta se resolvió como regla fija de sales, una hora antes del inicio, sin campo en catalog). Hay que acordar con Catalog cómo obtiene Sales la configuración de venta completa de un evento (sectores, asientos y ventana de ventas) y por qué ruta. Hasta entonces Sales sincroniza el listado público con datos provisorios (§8, `etapa1-sales-eventos-catalog`).
3. **Cliente de servicio de Catalog.** Sales exige el rol `sales:inventario` en la notificación y declara el cliente `catalog` en `docker-compose.yml` (con `sales:inventario`). Sales tiene `catalog:reader`, el rol que pide el endpoint de consulta del contrato de Catalog. Si se adopta el contrato por eventos, `sales:inventario` deja de hacer falta.
4. **Respuesta de la notificación.** 202 (la sincronización sigue en segundo plano) o 200 (cuando terminó).
5. **Acceso a la disponibilidad.** Si `GET /api/v1/events/{event_id}/availability` es público o requiere el rol `customer`.
6. **Cancelación de un evento.** Qué pasa con las reservas, las órdenes pagadas y los tickets existentes (sin reembolsos en la Etapa I).
7. **Reprogramación.** Cómo se comunica al comprador y si cambia alguna regla de las reservas en curso.
8. **Moneda y precios.** Cargos adicionales, descuentos o impuestos. Por ahora, `monto_total = SUM(cantidad * precio_unitario)` en `ARS`.
9. **Pago aprobado sobre una reserva no vigente.** Hoy se registra como anomalía sin emitir tickets. La devolución del dinero corresponde a la Etapa III, junto con las devoluciones.
10. **Notificación y documento con QR (Etapa III).** Después de confirmada la compra, el cliente recibe una notificación con un documento por ticket que tiene un QR asociado a `codigo_ticket`. En la Etapa I solo se garantiza el identificador (UUID v4, sección 2.7). Queda por definir en la Etapa III:
    - **Quién envía la notificación.** Notificar no es parte del contexto de Sales. Lo natural es un servicio de notificaciones que consuma `CompraConfirmada` (sección 9, que trae los códigos de los tickets), sin cambiar el dominio de Sales.
    - **Contenido del QR:** solo `codigo_ticket` (validación en línea), una URL al ticket, o el código con una firma (HMAC o JWT) para validar sin conexión.
    - **El documento:** si se genera a pedido a partir del ticket (por ejemplo, `GET /api/v1/tickets/{codigo_ticket}/document`, sin almacenamiento) o se guarda inmutable tal como se envió.
    - **Control de ingreso:** el QR funciona como un portador, así que una copia (captura o foto) da acceso. Si se usa para entrar al evento, hace falta validar en línea y un estado `USADO` (o un registro de ingresos) que marque el primer uso.
