# Design

## Context

Ver proposal.md (Why). Estado actual en `services/sales/`:

- **Base (schema `sales`):** los ids de catalog son `BIGINT` en 7 tablas y el owner es `UUID`:

  | Tabla | Columnas |
  |---|---|
  | `estado_venta_evento` | `evento_id` (PK), `owner_id` (UUID) |
  | `inventario_sector` | `evento_id` (FK a `estado_venta_evento`), `sector_evento_id` (UNIQUE) |
  | `inventario_asiento` | `asiento_evento_id` (UNIQUE) |
  | `reserva` | `evento_id` (FK a `estado_venta_evento`) |
  | `intento_reserva` | `evento_id` (índice `ix_sales_intento_evento_fecha`) |
  | `ticket` | `evento_id`, `sector_evento_id`, `asiento_evento_id` (índice único parcial `uq_sales_ticket_asiento_evento`) |
  | `outbox` | ids dentro de `datos` (JSONB) |

  Los ids propios de sales (`reserva.id`, `orden.id`, `ticket.id`, `inventario_sector.id`,
  `inventario_asiento.id`, `item_reserva.id`) siguen siendo `BIGINT`: no vienen de catalog.
- **Dominio:** `int` en `configuracion.py` (validado por `_id` como entero positivo), `inventario.py`,
  `reservas.py` (incluido el hash de idempotencia), `compras.py` y `puertos.py`; `owner_id: uuid.UUID`
  en configuración, inventario y compras (que ya lo envía a payments como `str`).
- **API:** `EventId = Annotated[int, Path(ge=1, ...)]`, y los schemas `int` en `schemas.py`.
- **Páginas:** `/eventos/{id}` y `/mis-entradas` parsean el id con `isdigit()`/`int()` y guardan
  `evento_id: int` en el State.
- **Locks:** el advisory lock del inventario ya usa `hashtextextended('sales:inventario:<id>')`, que
  funciona igual con texto.

Bounded context afectado: solo sales. Agregados: `InventarioDeEvento` (estado de venta, sectores,
asientos), `Reserva`, `Orden` y `Ticket`, que guardan referencias a ids de catalog. Eventos de
dominio con ids de catalog en el payload: `ReservaCreada`, `ReservaVencida` y los de órdenes.

## Goals / Non-Goals

**Goals:**
- Un solo tipo para los ids de catalog en todas las capas (`str`), con una única validación.
- Migrar bases existentes sin perder reservas, órdenes ni tickets.
- Mismo comportamiento funcional; solo cambia la representación de los ids.

**Non-Goals:**
- Leer eventos reales de catalog o quitar el evento demo (Etapa 2).
- Cambiar los ids propios de sales a texto.
- Validar que los ids sean UUID: catalog todavía usa `e-1` (issue 01 de catalog).

## Decisions

### D1. Se mantiene `/api/v1` (decisión confirmada)
La convención del proyecto pide `/api/v2` ante un cambio incompatible. Se hace la excepción porque
la Etapa I no está entregada (no hay tag `etapa-1`), ningún otro servicio consume estos endpoints
(solo las páginas de sales, que cambian en el mismo commit) y un `/api/v1` con ids numéricos no
podría representar los ids de catalog. Alternativa descartada: `/api/v2` con `/api/v1` en paralelo,
que duplica routers y schemas para un contrato sin consumidores. El commit lleva `!`.

### D2. Formato del id: `^[A-Za-z0-9_-]{1,36}$`
Cubre los UUID que propone el contrato de catalog y los ids actuales (`e-1`, `s-1`), con el mismo
largo máximo que la columna de catalog (`VARCHAR(36)`). Restringir los caracteres evita ids con `/`,
espacios o `%` que romperían las rutas (`/api/v1/events/{event_id}/...`, `/eventos/{id}`) y las
claves de locks. Se define una vez en el dominio (`IdCatalogo`, un `str` validado) y se reutiliza en
la API (`Path(pattern=...)` y `Field(pattern=..., strict=True)` en los schemas, para que un número
JSON responda 422) y en el cliente de catalog. Alternativa descartada: aceptar cualquier texto, que
obliga a escapar los ids en cada URL.

### D3. `owner_id` como texto de hasta 64
Igual que catalog y payments (`VARCHAR(64)`). El owner deja de validarse como UUID en la
configuración; `SALES_DEMO_OWNER_ID` sigue siendo un UUID y se guarda como su texto.

### D4. Migración con FKs recreadas
Una revisión nueva después de `b7d1c4e9a2f0`:
1. Borra las FKs `inventario_sector.evento_id` y `reserva.evento_id` hacia
   `estado_venta_evento.evento_id` (PostgreSQL no cambia el tipo de una columna referenciada con la
   FK activa sin que ambos lados coincidan).
2. `ALTER COLUMN ... TYPE VARCHAR(36) USING <col>::text` en las 9 columnas de ids y
   `owner_id TYPE VARCHAR(64) USING owner_id::text`. PostgreSQL reconstruye los índices y UNIQUE
   (incluido el índice único parcial de tickets) con el tipo nuevo.
3. Recrea las dos FKs con los mismos nombres y `ondelete`.
4. Reescribe `datos` (JSONB) del outbox convirtiendo a string los ids de catalog de los eventos no
   publicados (`jsonb_set`), para que el relay de la Etapa III no mezcle formatos.

**Downgrade:** primero verifica que todos los ids sean numéricos (`~ '^[0-9]+$'`) y los owners UUID;
si alguno no lo es, lanza un error que nombra la tabla, la columna y un ejemplo del valor, sin
cambiar nada (decisión confirmada). Si pasa la verificación, hace los pasos inversos con
`USING <col>::bigint` / `::uuid`.

Alternativa descartada: columnas nuevas con copia y renombre, más pasos sin beneficio para el
volumen actual.

### D5. Hash de idempotencia de la reserva
El hash canónico usa los ids como strings. Los ids de asientos se ordenan como texto, y el orden de
toma de locks (que evita interbloqueos) sigue siendo determinista, aunque distinto del numérico.

### D6. Evento demo con ids de texto
`DEMO_EVENTO_ID = "900001"`, sectores `"900101"` y `"900102"`, asientos `"9001001"`..., para que
las URLs y los `curl` del README no cambien y el downgrade siga siendo posible. La Etapa 2 lo quita.

### D7. Páginas
El State guarda `evento_id: str`. `/eventos/{id}` valida el segmento con el mismo formato de D2 en
lugar de `isdigit()`; los links (`/eventos/` + id) concatenan strings. `/reservas/{id}` y
`/compra/{id}` siguen con ids numéricos de sales.

## Endpoints afectados

Ninguno nuevo; cambian tipos, sin cambios de roles:

| Método y ruta | Rol | Cambio | Errores |
|---|---|---|---|
| `PUT /api/v1/events/{event_id}/inventory` | servicio con `sales:inventario` | `event_id` texto; `SincronizacionOut.evento_id` string | 422 si el formato no cumple D2; resto igual |
| `GET /api/v1/events/{event_id}/availability` | público | `event_id` texto; ids del evento, sectores y asientos como strings en `DisponibilidadOut` | 404 `EVENT_NOT_FOUND` para un id válido desconocido; 422 por formato |
| `POST /api/v1/reservations` | `customer` | `evento_id`, `sector_evento_id`, `asiento_evento_id` strings en `ReservaIn`; strings en `ReservaOut` | 422 si son números JSON o no cumplen D2; resto igual |
| `GET /api/v1/reservations/{id}`, `GET /api/v1/orders/{id}`, `GET /api/v1/orders/{id}/tickets`, `GET /api/v1/tickets`, `POST /api/v1/tickets/consulta` | igual que hoy | ids de catalog como strings en `ReservaOut`, `OrdenOut`, `TicketOut` y `TicketDetalleOut` | sin cambios |

## Contratos con otros servicios

- **Catalog (sync, HTTP):** el cliente actual (`sales-configuration`) lee los ids como texto en lugar
  de convertirlos con `int()`, y el `owner_id` como texto. Fallas de catalog: sin cambios (503/502
  como hoy, con reintentos y circuit breaker).
- **Payments (sync, HTTP):** sin cambios; `evento_id` y `owner_id` ya viajan como strings.
- **Eventos de dominio (outbox, async):** los payloads llevan los ids de catalog como strings. No
  se publican hasta la Etapa III, así que no hay consumidores que adaptar.

## Concurrencia e idempotencia

Sin cambios de estrategia: `SELECT ... FOR UPDATE` y UPDATE condicional sobre sectores y asientos,
advisory lock por evento en la sincronización y por (usuario, clave) en la reserva, y
`Idempotency-Key` en reservas y checkout. Los tests de concurrencia existentes se corren con ids de
texto.

## Cache

Sin cambios: el change no agrega cache.

## docker-compose

Sin contenedores, puertos ni variables nuevas. La migración corre en el arranque de sales como las
demás. El evento demo se sigue sembrando de forma idempotente, ahora con ids de texto.

## Risks / Trade-offs

- [Un cliente que reintenta una reserva hecha antes del despliegue con la misma clave recibe 422/409
  por el hash distinto] → Las reservas duran 10 minutos; se despliega en desarrollo, sin clientes
  externos. Se documenta en la bitácora.
- [Algún lugar sigue esperando un `int` (por ejemplo, ordenar asientos o sumar ids)] → `mypy` no se
  usa, así que se cubre con los tests: unit, integración con la base y una compra de punta a punta
  en el stack.
- [El downgrade queda bloqueado cuando la Etapa 2 guarde ids como `e-1`] → Es el comportamiento
  decidido; el mensaje de error lo explica y el proposal (Rollback) da la salida.
- [Un número JSON era válido antes y ahora es 422] → Es el cambio de contrato buscado (D1); solo
  afecta a las páginas de sales, que se actualizan en el mismo change.

## Migration Plan

1. Merge en `service/sales`; al arrancar, sales aplica la revisión nueva sobre la base existente.
2. Verificar en el stack: la disponibilidad del evento demo devuelve ids como strings, una reserva y
   una compra completas funcionan, y las compras y tickets anteriores siguen visibles.
3. Rollback: ver proposal.md (Rollback) y D4 (downgrade).
