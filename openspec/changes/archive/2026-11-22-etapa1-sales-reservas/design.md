# Design

## Context

- Sales ya tiene el inventario por evento (`sales/inventory-sync`, `sales/availability`):
  `estado_venta_evento`, `inventario_sector` (contadores `cantidad_reservada` / `cantidad_vendida`
  con `CHECK` de no sobreventa) e `inventario_asiento` (estado y `reserva_id` / `retencion_vence_en`
  coherentes por `CHECK`, `reserva_id` todavía sin FK). La sincronización con catalog se serializa
  con `pg_advisory_xact_lock('sales:inventario:<evento_id>')`.
- Infraestructura disponible: `UnidadDeTrabajoSql` / `LecturaSql`, `Container` perezoso con
  engine, Redis (`crear_cliente_redis`) y validación del JWT de identity; `ticketera-auth` trae
  `require_roles(...)`, `current_user` y `resolve_page_session` para las páginas.
- payments ya resolvió tareas periódicas en el `lifespan` (`TareaPeriodica` con backoff) y el
  outbox transaccional; se replica el patrón en sales (sin compartir código de dominio).
- Fuente del modelo: `docs/sales/modelo-de-datos.md` §1, 2.4, 2.5, 2.8, 2.9, 4, 5, 6, 9 y 10. Este
  design registra dónde se aparta de ese documento y por qué (D3, D4 y D6).

## Goals / Non-Goals

**Goals:**
- Ningún asiento ni cupo general se aparta dos veces: la garantía la da PostgreSQL; Redis solo
  acelera el rechazo.
- Una única operación de "liberar inventario de una reserva", reutilizable por la tarea de
  vencimiento y (en el change siguiente) el pago vencido.
- Un orden de locks único en todo el servicio para no introducir deadlocks.
- Dejar `reserva` lista para que el change de checkout agregue `orden` y `PROCESANDO_PAGO` sin
  migrar datos.

**Non-Goals:**
- Checkout, `orden`, `ticket`, llamadas a payments y el estado `PROCESANDO_PAGO` en uso (el valor
  existe en el `CHECK`, pero ningún caso de uso de este change lo asigna).
- Relay del outbox, tabla de eventos procesados y consumo de streams (Etapa III).
- Cancelación de reservas por el cliente (`CANCELADA` queda definido sin flujo).
- Caché: no se agrega ninguna (ver D13).

## Microservicios, bounded contexts y agregados

| Servicio | Rol en este change |
|---|---|
| **sales** (Ventas) | Único servicio que se modifica: reservas, vencimiento, monitoreo y outbox. |
| **identity** | Emite el JWT del cliente; sales lo valida con el JWKS (sin cambios). |
| **catalog** / **payments** | No intervienen. |

**Agregado `Reserva`** (raíz), con la entidad `ItemReserva`. Value objects: `ClaveIdempotencia`
(UUID), `SolicitudDeReserva` (evento + ítems normalizados, con su `hash_solicitud` canónico),
`EstadoReserva` (`PENDIENTE`, `PROCESANDO_PAGO`, `CONFIRMADA`, `VENCIDA`, `CANCELADA`),
`Vigencia` (`vence_en`). Reglas del agregado: `estado_efectivo(ahora)` (una `PENDIENTE` con
`ahora >= vence_en` se informa `VENCIDA`), `total` (`Σ cantidad × precio_unitario`) y la transición
`vencer(ahora)` (solo desde `PENDIENTE` vencida).

El agregado **`InventarioDeEvento`** existente se usa para validar la solicitud (pertenencia de
sectores y asientos, tipo) y como fuente de precios; sus filas son las que se bloquean.

**Servicio de dominio `ValidadorDeSolicitud`**: dado el inventario y la solicitud, lanza
`SolicitudInvalida` (`INVALID_ITEMS`), `DemasiadasEntradas` (`TOO_MANY_TICKETS`) o
`EventoNoALaVenta`, antes de tomar locks.

**Eventos de dominio** (se registran en `outbox`, no se publican):

| `tipo` | `version` | `datos` |
|---|---|---|
| `ReservaCreada` | 1 | `reserva_id`, `evento_id`, `usuario_id`, `items` (`sector_evento_id`, `asiento_evento_id`, `cantidad`, `precio_unitario`), `vence_en` |
| `ReservaVencida` | 1 | `reserva_id`, `evento_id` |

Puertos nuevos: `RepositorioReservas` (dentro de la unidad de trabajo), `LocksRapidos` (Redis),
`RegistroDeIntentos`, `Outbox`. `Reloj` se reutiliza.

## Decisions

### D1. Algoritmo de `ReservarEntradas`

1. **Fuera de transacción:** validar la clave (400), normalizar la solicitud (ordenar ítems,
   agrupar), calcular `hash_solicitud` = SHA-256 del JSON canónico `{evento_id, asientos:
   [ids ordenados], generales: [[sector_id, cantidad] ordenados]}`.
2. **Sin liberación previa (D4):** los holds vencidos que la tarea todavía no procesó siguen
   ocupando su lugar.
3. **Pre-chequeo y locks rápidos de Redis (D3), antes de abrir la transacción**, para que la
   espera por un sector no retenga una conexión de PostgreSQL. El pre-chequeo es una lectura sin
   lock del `InventarioDeEvento` que corre el `ValidadorDeSolicitud` (404 / 409
   `EVENT_NOT_ON_SALE` / 422) y compara el cupo de los generales; la transacción lo revalida bajo
   lock. Asiento tomado → 409
   `SEATS_NOT_AVAILABLE`; sector general sin cupo en el pre-chequeo → 409
   `INSUFFICIENT_CAPACITY`; espera del lock de sector agotada o Redis caído → se sigue sin ese lock.
4. **Transacción principal** (`READ COMMITTED`, `SET LOCAL lock_timeout = '5s'`):
   1. `pg_advisory_xact_lock(hashtextextended('sales:reserva:' || usuario_id || ':' || K1, 0))`.
   2. Buscar `reserva` por `(usuario_id, K1)`: mismo hash → devolver 200 (`REPETIDA`); otro hash
      → 409 `IDEMPOTENCY_KEY_REUSED`.
   3. `SELECT ... FROM estado_venta_evento WHERE evento_id = :id FOR SHARE` y validar con el
      `InventarioDeEvento` (404 / 409 `EVENT_NOT_ON_SALE` / 422).
   4. `SELECT ... FROM inventario_asiento WHERE asiento_evento_id IN (...) ORDER BY id FOR
      UPDATE`; si alguno no está `DISPONIBLE` → `ROLLBACK`, 409 con sus ids.
   5. Sectores pedidos (numerados y generales) en **una sola pasada en orden de
      `inventario_sector.id`**: `UPDATE ... SET cantidad_reservada = cantidad_reservada + :n WHERE
      id = :id AND cantidad_reservada + cantidad_vendida + :n <= capacidad RETURNING id`; 0 filas
      en un general → `ROLLBACK`, 409 `INSUFFICIENT_CAPACITY` (en un numerado no puede pasar si los
      asientos estaban `DISPONIBLE`; si pasa, el `CHECK` lo frena y es un error interno).
   6. `INSERT reserva` (`PENDIENTE`, `vence_en = ahora + RESERVA_TTL_MINUTOS`), `INSERT
      item_reserva` (uno por asiento, uno por sector general, `precio_unitario` = precio vigente
      del sector), `UPDATE inventario_asiento SET estado='RESERVADO', reserva_id,
      retencion_vence_en = vence_en`, `INSERT outbox (ReservaCreada)`.
   7. `COMMIT`. Si el `INSERT reserva` choca con `UNIQUE(usuario_id, clave_idempotencia)` (solo
      posible si se saltea el advisory lock), se hace `ROLLBACK` y se vuelve al paso 4.2.
5. Liberar los locks de Redis (script Lua que compara el token) en un `finally`.
6. Registrar el intento (D8) en su propia transacción y responder 201 / 200.

- **Por qué el advisory lock por clave primero en la transacción:** dos reintentos simultáneos con
  la misma K1 se serializan antes de tocar asientos; sin él, el segundo esperaría el `FOR UPDATE`
  y respondería 409 por la reserva del propio usuario. En Redis, el token derivado de la K1 (D3)
  cumple el mismo papel.
- **Prefijo `sales:reserva:`** distinto de `sales:inventario:`, para que las claves no colisionen.
- **Rechazo sin consumir la clave:** un 409/422/404 hace `ROLLBACK` y no deja `reserva`, así que
  el reintento con la misma K1 se vuelve a evaluar (como fija §2.4 del modelo).

### D2. Locking: pesimista, con un orden global
Se elige **bloqueo pesimista** (`FOR UPDATE` y `UPDATE` condicional) y no optimista con columna
`version`.
- **Por qué:** el recurso disputado (asiento, último cupo) tiene alta contención en un evento
  masivo; con locking optimista, la mayoría de los perdedores reintentarían toda la transacción.
  Con `FOR UPDATE` el perdedor espera milisegundos y recibe un 409 definitivo. El `UPDATE`
  condicional de los generales toma el lock de fila solo durante la sentencia y no necesita leer
  antes.
- **Orden global de locks en todo sales:** `reserva` → `estado_venta_evento` (`FOR SHARE`) →
  `inventario_asiento` (por id) → `inventario_sector` (por id). La reserva nueva no existe todavía
  al bloquear el inventario, así que no rompe el orden. La tarea de vencimiento y el change de
  checkout siguen el mismo orden. Un deadlock residual lo detecta PostgreSQL y se informa como
  503 `RESERVATION_BUSY`.
- **`FOR SHARE` sobre el evento:** una sincronización que cancela el evento (`UPDATE` de esa
  fila) espera a las reservas en curso y viceversa, así una reserva nunca se confirma sobre un
  evento ya cancelado (spec "Cancelación durante una reserva"). Las reservas entre sí no se
  bloquean por `FOR SHARE`.
- **`lock_timeout = 5s`**: superarlo responde 503 `RESERVATION_BUSY` con `Retry-After: 2`.

### D3. Locks rápidos de Redis para asientos y sectores generales
Se toman en un orden determinístico (primero asientos por `asiento_evento_id`, después sectores
generales por `sector_evento_id`), con `SET <clave> <token> NX PX 5000`, **antes** de abrir la
transacción. Se sueltan en un `finally` con un script Lua que borra solo si el token coincide.

- **Token = `sha256(usuario_id:K1)`**: un reintento simultáneo con la misma K1 encuentra el lock con
  su propio token y lo considera suyo (no responde 409 por su propia reserva); el advisory lock
  por clave de la transacción lo serializa y termina en 200. Una solicitud con otra clave nunca
  coincide con ese token.

- **Asientos numerados** (`sales:lock:asiento:{asiento_evento_id}`): un asiento admite una sola
  reserva, así que un lock tomado significa que otro lo está reservando. Se sueltan los tomados y
  se responde 409 `SEATS_NOT_AVAILABLE` en el acto, sin esperar a la base.
- **Sectores generales** (`sales:lock:sector:{sector_evento_id}`): un lock tomado **no** significa
  que falte cupo (dos compradores de "Campo" pueden entrar los dos), por eso el rechazo se decide
  por la cantidad disponible y no por el lock:
  1. **Pre-chequeo sin lock:** se lee `capacidad - cantidad_reservada - cantidad_vendida`; si es
     menor que lo pedido → 409 `INSUFFICIENT_CAPACITY` sin tomar locks (falla rápido).
  2. **Lock con espera acotada:** si el lock está tomado, se reintenta cada 25 ms hasta
     `RESERVA_LOCK_ESPERA_MS` (1000). Así las reservas del mismo sector se encolan en Redis y no
     en conexiones de PostgreSQL bloqueadas.
  3. **Con el lock:** el `UPDATE` condicional de D1 valida la cantidad disponible en la base; 0
     filas → 409 `INSUFFICIENT_CAPACITY`.
  4. **Espera agotada:** la solicitud **sigue sin el lock de Redis**, igual que con Redis caído, y
     la decide PostgreSQL (`UPDATE` condicional con su lock de fila). No se responde error por la
     espera: el resultado es 201 o 409 `INSUFFICIENT_CAPACITY` según el cupo real. Se registra
     `redis_lock_espera_agotada`.
- Redis caído o con timeout (`socket_timeout` 0,2 s): se registra `redis_lock_no_disponible` y se
  sigue solo con PostgreSQL (spec "Redis caído"). Un `SET NX PX` en un único Redis no es Redlock: es
  una optimización, nunca la garantía; la garantía son el `FOR UPDATE`, el `UPDATE` condicional y
  los `CHECK`.
- El TTL de 5 s es mayor que la duración esperada de la transacción (decenas de ms) y acota el
  efecto de un proceso que muere con el lock tomado.

### D4. Liberación de reservas vencidas: solo la tarea periódica
**La tarea periódica es el único mecanismo que libera inventario** (D11): cada
`RESERVA_JOB_INTERVALO_SEGUNDOS` (60) vence en lotes todas las `PENDIENTE` vencidas. Hasta que la
tarea procese una reserva, sus asientos siguen `RESERVADO` y su cupo general sigue descontado:
no se pueden reservar ni comprar, y la disponibilidad los muestra así.

- Reservar **no** libera holds vencidos: un asiento `RESERVADO` es un 409 `SEATS_NOT_AVAILABLE`
  aunque su `retencion_vence_en` haya pasado. Así hay un solo camino de escritura del vencimiento
  y un único orden de locks.
- La consulta de la reserva informa `VENCIDA` desde `vence_en` sin escribir (D5): es solo el
  estado que ve el dueño, no libera nada.

- **Alternativas descartadas:** notificaciones de expiración de claves de Redis (no garantizan la
  entrega: si el proceso está caído se pierden, y la fuente de verdad es PostgreSQL) y una cola
  con retardo por reserva (agrega infraestructura sin mejorar la correctitud). La tarea es simple,
  idempotente y resiste reinicios y varias réplicas.
- **Atraso máximo** de la liberación: un intervalo de la tarea (60 s) después de `vence_en`, más
  la duración del lote.
- **Desvío del modelo (§1 y §5 paso 7):** el modelo libera además los holds vencidos al reservar.
  Se descarta para simplificar: el costo es que un lugar vencido queda bloqueado hasta 60 s.

**Operación `LiberarInventarioDeReserva`**:
dentro de una transacción que ya tiene la reserva bloqueada y verificó que sigue `PENDIENTE` y
vencida, bloquea sus asientos y sectores en el orden global, pasa sus asientos `RESERVADO` con ese
`reserva_id` a `DISPONIBLE` (limpiando `reserva_id` y `retencion_vence_en`), resta las cantidades
de `cantidad_reservada` por sector (sin `GREATEST(0, ...)`: el `CHECK` rechaza un negativo, que
sería un bug y debe fallar), pasa la reserva a `VENCIDA` y registra `ReservaVencida`.

- **Tarea:** selecciona hasta 100 ids con `estado = 'PENDIENTE' AND vence_en <= now()`, `ORDER BY
  vence_en FOR UPDATE SKIP LOCKED`, y procesa cada una en su propia transacción
  (`SELECT ... FOR UPDATE` de la reserva + recheck + liberar).
- La misma operación la reutilizará el change de checkout para el pago vencido.

### D5. Vigencia y estado efectivo
- `vence_en = creado_en + RESERVA_TTL_MINUTOS` (default 10), calculado con el `Reloj` del servicio
  (UTC). Vigente mientras `ahora < vence_en`.
- `GET /api/v1/reservations/{id}` y la página informan `estado_efectivo(ahora)`; no escriben (es
  una lectura). La persistencia del `VENCIDA` y la liberación del inventario las hace solo la tarea.

### D6. Códigos de error (desvíos del §10 del modelo)
- Evento existente pero no a la venta: **409 `EVENT_NOT_ON_SALE`** en lugar de 404, para
  distinguirlo de un evento desconocido (404 `EVENT_NOT_FOUND`) y para que la UI muestre el motivo.
- Solicitud mal formada a nivel de negocio: 422 `INVALID_ITEMS` / `TOO_MANY_TICKETS`; la
  validación de esquema de FastAPI también responde 422.
- `RESERVA_MAX_ENTRADAS` (10): límite de entradas por reserva y, como una compra (orden) sale de
  una única reserva completa, también por compra. Acota el tamaño de la transacción y el
  acaparamiento por solicitud. No es un límite por usuario ni por evento: un usuario puede tener
  varias reservas (y después varias compras) del mismo evento al mismo tiempo, cada una de hasta
  10 entradas.

### D7. Outbox
- Tabla `outbox` según §2.9 del modelo, con nombres en español: `id` UUID (PK, `uuid4` en el
  backend), `tipo`, `version`, `ocurrido_en`, `request_id`, `datos` JSONB, `publicado_en` NULL,
  `creado_en`; índice parcial `ix_sales_outbox_pendientes`.
- **Tipos `ReservaCreada` / `ReservaVencida`** tal como el modelo (y no `sales.reserva.*`): el
  nombre del stream y el mapeo a `event_type` se definen en la Etapa III al agregar el relay; el
  payload publicado tendrá `event_id`, `event_type`, `version`, `occurred_at`, `request_id` y `data`
  derivados de estas columnas.

### D8. Registro de intentos
- `intento_reserva` según §2.8: se inserta en una transacción **separada**, después del `COMMIT`
  o del `ROLLBACK`, con `resultado` (`EXITO`, `REPETIDA`, `RECHAZADO` para 404/409/422 de negocio,
  `ERROR` para fallas inesperadas y 503), `codigo_error`, `detalle_error` (solo ids de asientos y
  sectores y el motivo; nunca el token) y `duracion_ms`.
- Solo se registra cuando hay usuario autenticado con rol `customer` y K1 válida (la columna
  `clave_idempotencia` es NOT NULL); los 400/401/403 quedan en la bitácora de solicitudes.
- Si el insert falla, se loguea `intento_reserva_no_registrado` y la respuesta no cambia.

### D9. API

**`POST /api/v1/reservations`** — tag `reservas`, `require_roles("customer")`, header
`Idempotency-Key` (UUID). Cuerpo `ReservaIn`:
```json
{"evento_id": 900001,
 "items": [{"sector_evento_id": 900101, "asiento_evento_id": 9001001},
           {"sector_evento_id": 900102, "cantidad": 3}]}
```
`ItemIn`: `sector_evento_id: int`, `asiento_evento_id: int | None`, `cantidad: int | None (>=1)`;
`items` con 1 a 50 elementos (el límite de negocio lo aplica `TOO_MANY_TICKETS`).

| Código | Cuerpo | Cuándo |
|---|---|---|
| 201 | `ReservaOut` | Reserva nueva |
| 200 | `ReservaOut` | Reintento con la misma K1 y el mismo contenido |
| 400 | `ErrorOut {code: IDEMPOTENCY_KEY_REQUIRED \| IDEMPOTENCY_KEY_INVALID}` | Header ausente o no UUID |
| 401 / 403 | `AuthErrorDetail` | Sin token / sin `customer`, token de servicio u origen no permitido |
| 404 | `ErrorOut {code: EVENT_NOT_FOUND}` | Evento desconocido |
| 409 | `ConflictoReservaOut {code: SEATS_NOT_AVAILABLE \| INSUFFICIENT_CAPACITY \| IDEMPOTENCY_KEY_REUSED \| EVENT_NOT_ON_SALE, detail, asientos_evento_id: [int], sectores_evento_id: [int]}` | Ver spec |
| 422 | `ErrorOut {code: INVALID_ITEMS \| TOO_MANY_TICKETS}` o validación de FastAPI | Ver spec |
| 503 | `ErrorOut {code: RESERVATION_BUSY}` + `Retry-After: 2` | `lock_timeout` de PostgreSQL (5 s) o deadlock; nunca por los locks de Redis |

`ReservaOut`: `reserva_id: int`, `evento_id: int`, `estado` (efectivo), `creada_en`, `vence_en`,
`total: "54000.00"`, `moneda: "ARS"`, `items: [ItemReservaOut {sector_evento_id, sector_nombre,
tipo_sector, asiento_evento_id | null, fila | null, numero | null, cantidad, precio_unitario:
"15000.00", subtotal}]`. Respuesta con `Cache-Control: no-store`.

**`GET /api/v1/reservations/{reservation_id}`** — tag `reservas`, `current_user`; dueño
(`usuario_id == principal.user_id`) o rol `admin`.

| Código | Cuerpo |
|---|---|
| 200 | `ReservaOut` + `Cache-Control: no-store` |
| 401 / 403 | `AuthErrorDetail` (sin token / token de servicio u origen no permitido) |
| 404 | `ErrorOut {code: RESERVATION_NOT_FOUND}`: inexistente **o de otro usuario** (no revela si existe; mismo criterio que la página) |
| 422 | id no entero |

**Roles:** crear → `customer`; consultar → dueño o `admin`; la tarea de vencimiento no es un
endpoint (corre en el proceso).

### D10. Interfaz Reflex
- `EventoDisponibilidadState` suma la selección: `seleccion_asientos: list[int]`,
  `cantidades: dict[int, int]`, `total` calculado y `clave_intento: str`. La K1 (`uuid4`) se
  genera al primer "Reservar" de una selección y **se reutiliza** mientras la selección no cambie
  (doble clic o reintento tras un error de red = misma K1); cualquier cambio de selección la
  descarta. El botón se deshabilita mientras la solicitud está en curso.
- "Reservar" resuelve la sesión con `resolve_page_session`; sin sesión redirige al login con
  `next` = la página del evento; sin rol `customer`, muestra "Tu usuario no puede comprar
  entradas". Con sesión llama al caso de uso `ReservarEntradas` en el mismo proceso (sin HTTP),
  con el `user_id` del token.
- 409 `SEATS_NOT_AVAILABLE`: aviso con los asientos, recarga la disponibilidad y quita de la
  selección solo esos asientos. `INSUFFICIENT_CAPACITY`: ajusta la cantidad máxima del sector.
  503 `RESERVATION_BUSY` o error de red: "No pudimos completar la reserva, intentá de nuevo",
  conservando la selección y la K1 (el reintento no duplica).
- Página nueva `/reservas/[reserva_id]` (`ReservaState.on_load` con `resolve_page_session` →
  `ConsultarReserva`): ítems, total, estado, cuenta regresiva hasta `vence_en` (actualizada cada
  segundo en el cliente con `rx.moment`/intervalo, sin consultar al backend) y botón "Pagar"
  deshabilitado con "Pago disponible próximamente". Al llegar a 0 muestra "Vencida" y el link al
  evento. Ajena o inexistente → "Reserva no encontrada" (no revela si existe).
- Mockups: `docs/mockups/sales/evento-seleccion.svg` (asientos seleccionados, cantidad general,
  resumen y botón) y `docs/mockups/sales/reserva.svg` (detalle con cuenta regresiva), más las
  rutas nuevas en `docs/mockups/sales/README.md`.

### D11. Tarea de vencimiento en el `lifespan`
- `infrastructure/tareas.py` con `TareaPeriodica` (mismo patrón que payments: corre el trabajo en
  un hilo, backoff exponencial ante error hasta 60 s, se detiene con el `stop` del `lifespan`).
- Intervalo `RESERVA_JOB_INTERVALO_SEGUNDOS` (60). Lotes de 100 por ciclo, repitiendo mientras el
  lote venga lleno. Con varias réplicas, `SKIP LOCKED` + recheck bajo lock garantizan que cada
  reserva se vence una vez.

### D12. Modelo de datos y migración
Según `docs/sales/modelo-de-datos.md` §2.4, 2.5, 2.8, 2.9 y §4, en el schema `sales`:

| Tabla | Restricciones e índices |
|---|---|
| `reserva` | FK `evento_id`; `ck_reserva_estado IN (PENDIENTE, PROCESANDO_PAGO, CONFIRMADA, VENCIDA, CANCELADA)`; `UNIQUE(usuario_id, clave_idempotencia)`; `vence_en > creado_en`; `confirmada_en` NULL salvo `CONFIRMADA`; índices `ix_sales_reserva_vencimiento` (parcial `PENDIENTE`), `ix_sales_reserva_procesando_pago` (parcial), `ix_sales_reserva_usuario` |
| `item_reserva` | FK `reserva_id`, `inventario_sector_id`, `inventario_asiento_id` (NULL); `cantidad > 0`; `precio_unitario >= 0`; `inventario_asiento_id IS NULL OR cantidad = 1`; `UNIQUE(reserva_id, inventario_asiento_id)`; índices `ix_sales_item_reserva_reserva`, `ix_sales_item_reserva_sector` |
| `intento_reserva` | FK `reserva_id` NULL; `resultado IN (EXITO, REPETIDA, RECHAZADO, ERROR)`; `duracion_ms >= 0`; índices `ix_sales_intento_evento_fecha`, `ix_sales_intento_clave`, `ix_sales_intento_resultado_fecha` |
| `outbox` | PK `id` UUID; índice parcial `ix_sales_outbox_pendientes` |
| `inventario_asiento` | **nueva** FK `reserva_id → reserva.id` (`ON DELETE RESTRICT`) |

- **Sin triggers:** las reglas cruzadas (sector del ítem del mismo evento, asiento del mismo
  sector, asiento solo en sectores `NUMERADO`) se validan en el caso de uso, dentro de la
  transacción y con las filas bloqueadas; los tests de integración cubren que se respetan. La
  base garantiza lo que expresan los `CHECK`, unique y FKs.
- Una revisión Alembic nueva (`reflex db makemigrations`, ajustada a mano para los `CHECK`, los
  índices parciales, la FK nueva y el `downgrade` que quita la FK y borra las cuatro tablas).

### D13. Caché
Ninguna. Reserva y disponibilidad deciden la venta: se leen siempre de PostgreSQL y las respuestas
llevan `Cache-Control: no-store`. Redis se usa solo para los locks de D3, nunca como fuente de
verdad.

### D14. Interacciones con otros servicios

| Interacción | Tipo | Si falla |
|---|---|---|
| sales → identity (JWKS, para validar el JWT del cliente) | Sync HTTP, caché de `ticketera-auth` | Claves en caché; sin claves → 503 en la API y "Servicio no disponible" en la página |
| sales → Redis (locks rápidos) | Sync, timeout 0,2 s | Se sigue solo con PostgreSQL (degradado sin pérdida de correctitud) |

No hay contratos nuevos entre microservicios. Los eventos `ReservaCreada` / `ReservaVencida` son
parte del contrato futuro de sales (Etapa III) y quedan definidos en D7.

### D15. Concurrencia e idempotencia (resumen)

| Situación | Mecanismo |
|---|---|
| Reintentos con la misma K1 (secuenciales o simultáneos) | Advisory lock `sales:reserva:<usuario>:<K1>` + `UNIQUE(usuario_id, clave_idempotencia)` + `hash_solicitud` |
| Mismo asiento, distintos usuarios | Redis `SET NX` (falla rápido) + `FOR UPDATE` + `CHECK` de coherencia del asiento |
| Último cupo general | Pre-chequeo de disponibles + lock de Redis del sector con espera acotada + `UPDATE` condicional + `CHECK` de no sobreventa |
| Reserva vs. vencimiento de la misma reserva | `FOR UPDATE` de la reserva + recheck de estado y vencimiento |
| Varias réplicas de la tarea | `FOR UPDATE SKIP LOCKED` |
| Reserva vs. sincronización que cancela | `FOR SHARE` sobre `estado_venta_evento` |

Todos con tests de solicitudes concurrentes (hilos contra PostgreSQL real).

### Diagrama de secuencia: reserva

```mermaid
sequenceDiagram
    participant U as cliente (página o API)
    participant S as sales
    participant R as Redis
    participant DB as PostgreSQL (sales)
    U->>S: POST /api/v1/reservations (JWT customer, Idempotency-Key K1)
    S->>S: validar clave, normalizar, hash_solicitud
    S->>DB: pre-chequeo sin lock: evento a la venta, ítems válidos y cupo general
    alt evento desconocido, no a la venta, ítems inválidos o sin cupo general
        S-->>U: 404 / 409 / 422
    else
        S->>R: SET NX PX lock:asiento:* y lock:sector:* (token = hash U:K1)
        alt asiento tomado por otra solicitud
            S->>R: soltar los locks tomados
            S-->>U: 409 SEATS_NOT_AVAILABLE
        else locks obtenidos, o espera de sector agotada / Redis caído (sigue sin ese lock)
            S->>DB: BEGIN; advisory lock sales:reserva:U:K1; SELECT reserva (U, K1)
            alt existe con el mismo hash
                S->>DB: COMMIT
                S-->>U: 200 reserva original
            else existe con otro hash
                S->>DB: ROLLBACK
                S-->>U: 409 IDEMPOTENCY_KEY_REUSED
            else no existe
                S->>DB: evento FOR SHARE; validar a la venta e ítems
                S->>DB: asientos FOR UPDATE; UPDATE condicional de sectores (orden de id)
                alt falta disponibilidad
                    S->>DB: ROLLBACK
                    S-->>U: 409 SEATS_NOT_AVAILABLE / INSUFFICIENT_CAPACITY
                else
                    S->>DB: INSERT reserva, item_reserva; asientos RESERVADO; outbox ReservaCreada; COMMIT
                    S-->>U: 201 reserva
                end
            end
            S->>R: liberar locks (Lua, por token)
        end
    end
    S->>DB: INSERT intento_reserva (tx separada)
```

### Diagrama de secuencia: vencimiento

```mermaid
sequenceDiagram
    participant T as tarea (lifespan)
    participant DB as PostgreSQL (sales)
    loop cada RESERVA_JOB_INTERVALO_SEGUNDOS
        T->>DB: SELECT id FROM reserva WHERE PENDIENTE AND vence_en <= now() FOR UPDATE SKIP LOCKED LIMIT 100
        loop por reserva
            T->>DB: BEGIN; reserva FOR UPDATE; ¿sigue PENDIENTE y vencida?
            T->>DB: asientos y sectores FOR UPDATE (orden global)
            T->>DB: asientos -> DISPONIBLE; cantidad_reservada -= n; reserva -> VENCIDA; outbox ReservaVencida; COMMIT
        end
    end
```

### D16. Docker compose, configuración y README
- Sin contenedores ni puertos nuevos (sales sigue en `3003`/`8003`). Healthcheck sin cambios.
- Servicio `sales`: `RESERVA_TTL_MINUTOS` (10), `RESERVA_JOB_INTERVALO_SEGUNDOS` (60),
  `RESERVA_MAX_ENTRADAS` (10) y `RESERVA_LOCK_ESPERA_MS` (1000), con `${VAR:-default}`; `settings.py` las valida (enteros positivos)
  y falla nombrando la variable. `.env.example` las documenta.
- Datos demo: se reutilizan el evento `900001` y el usuario `cliente@ticketera.local` (rol
  `customer`) de identity; no hace falta seed nuevo.
- README "Cómo levantar y verificar": paso a paso para reservar desde
  `http://localhost:3003/eventos/900001` con `cliente@ticketera.local` / `demo1234`, ver la
  reserva en `/reservas/{id}`, comprobar en la disponibilidad que los asientos quedan
  `RESERVADO`, y el `curl` de `POST /api/v1/reservations` con `Idempotency-Key`. Para ver el
  vencimiento rápido: `RESERVA_TTL_MINUTOS=1 docker compose up`.

## Risks / Trade-offs

- [Un lock de Redis huérfano (proceso muerto) da 409 por hasta 5 s aunque el asiento esté libre;
  en un sector general solo agrega hasta 1 s de espera] → TTL corto; el cliente puede reintentar
  y la UI recarga la disponibilidad.
- [En un sector general muy demandado, las solicitudes que agotan la espera llegan juntas a
  PostgreSQL y compiten por el lock de fila del sector] → el `UPDATE` condicional es una sola
  sentencia y retiene la fila hasta el `COMMIT` (milisegundos); el `lock_timeout` de 5 s acota el
  peor caso (503). La cola virtual de la Etapa III regula la demanda de eventos masivos.
- [Acaparamiento: un usuario crea muchas reservas de 10 entradas] → TTL de 10 min y límite por
  reserva; límite por usuario y cola virtual en la Etapa III.
- [`FOR SHARE` del evento hace esperar a una sincronización que cancela mientras hay reservas en
  curso] → las transacciones de reserva duran milisegundos; la sincronización tiene `lock_timeout`
  de 15 s.
- [Un lugar vencido queda bloqueado hasta 60 s después de `vence_en`] → aceptado; el intervalo
  es configurable (`RESERVA_JOB_INTERVALO_SEGUNDOS`) si hiciera falta acortarlo.
- [`intento_reserva` sin retención crece sin límite] → definido así en el modelo §2.8 para la
  Etapa I; índices por fecha para consultarlo y archivado en etapas posteriores.
- [La cuenta regresiva de la página usa el reloj del navegador] → se calcula desde `vence_en` del
  servidor; el estado real lo decide siempre el backend.

## Migration Plan

1. Merge en `service/sales`: la imagen nueva aplica la migración al arrancar; la FK nueva sobre
   `inventario_asiento.reserva_id` es válida porque hasta ahora ningún asiento está `RESERVADO`
   (el `CHECK` de coherencia lo garantiza: sin reserva no hay `reserva_id`).
2. El `lifespan` lanza la tarea de vencimiento; no hay datos que migrar.
3. Rollback: liberar los asientos reservados (ver proposal), `alembic downgrade -1` y revertir el
   merge.
