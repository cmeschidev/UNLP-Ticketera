# Design

## Context

- Sales ya tiene inventario, reservas y su vencimiento (`sales/inventory-sync`,
  `sales/availability`, `sales/reservations`). La tabla `reserva` admite `PROCESANDO_PAGO` y
  `CONFIRMADA` en su `CHECK`, pero ningún caso de uso los asigna todavía. Existen
  `LiberarInventarioDeReserva` (`RepositorioReservas.liberar_inventario`), el outbox transaccional,
  `TareaPeriodica` en el `lifespan` y el orden global de locks reserva → `estado_venta_evento` →
  `inventario_asiento` → `inventario_sector`.
- Sales ya tiene un cliente de servicio `sales` en identity con el rol `payments:client`
  (`SERVICE_CLIENT_SALES_ROLES` en el compose) y un `ServiceTokenProvider` en el `Container`; el
  patrón de cliente HTTP resiliente (httpx + tenacity + pybreaker con estado en Redis) está en
  `infrastructure/catalog_client.py`.
- Payments publica `POST /api/v1/intentos-de-pago` (idempotente por `Idempotency-Key`, un intento
  por `orden_id`) y `GET /api/v1/intentos-de-pago/{intento_id}` (spec `payments/payment-intents`),
  y su checkout vuelve a la `return_url` con `?intento_id=...&estado=...`
  (`payments/checkout`). Los orígenes `http://localhost:3001..3009` están permitidos por defecto.
- Fuente del modelo: `docs/sales/modelo-de-datos.md` §1, 2.6, 2.7, 4, 7, 9 y 10. Este design
  registra dónde se aparta (D6, D7 y D10).

## Goals / Non-Goals

**Goals:**
- Ningún reintento (del cliente, de la página o de la tarea) crea una segunda orden, un segundo
  intento de pago ni un segundo juego de tickets.
- Un único caso de uso aplica el resultado del pago; la tarea periódica de hoy y el consumidor de
  `payments.pago` de la Etapa III lo reutilizan sin cambios.
- Una caída de payments nunca deja inventario retenido para siempre ni rompe la página.

**Non-Goals:**
- Consumir `payments.pago`, relay del outbox y tabla de eventos procesados (Etapa III).
- Reembolsar un pago aprobado que no se puede aplicar (anomalía, D10): Etapa III.
- Cancelación de órdenes o tickets por evento cancelado (`CANCELADA` sin flujo).
- Caché nueva (D13).

## Microservicios, bounded contexts y agregados

| Servicio | Rol en este change |
|---|---|
| **sales** (Ventas) | Único servicio que se modifica: orden, checkout, resultado del pago y tickets. |
| **payments** (Pagos) | Sin cambios. Sales consume su API publicada con su token de servicio. |
| **identity** | Sin cambios. JWT del cliente (JWKS) y token de servicio `client_credentials` de `sales`. |
| **catalog** | No interviene. |

**Agregado `Orden`** (raíz, nuevo): `id`, `reserva_id`, `usuario_id`, `estado`
(`EstadoOrden`: `PENDIENTE`, `PAGADA`, `VENCIDA`, `CANCELADA`), `monto_total` (`Precio`),
`moneda` (`ARS`), `clave` (K2), `hash_solicitud`, `intento_pago_id`, `checkout_url`,
`creada_en`, `pagada_en`. Reglas: `Orden.para(reserva, clave, hash, ahora)` (monto = total de la
reserva, mayor que 0); `pagar(aprobado_en)` y `vencer()` solo desde `PENDIENTE`;
`vincular_intento(id, url)` solo si no tenía.

**Agregado `Reserva`** (existente), transiciones nuevas: `iniciar_pago(ahora)` (solo `PENDIENTE`
no vencida → `PROCESANDO_PAGO`), `confirmar(ahora)` (`PROCESANDO_PAGO` → `CONFIRMADA`,
`confirmada_en`) y `vencer_pago()` (`PROCESANDO_PAGO` → `VENCIDA`). `vencer(ahora)` sigue
aplicando solo a `PENDIENTE`.

**Entidad `Ticket`** (nueva, dentro del caso de uso de confirmación): `codigo` (UUID v4),
`orden_id`, `item`, `evento_id`, `sector_evento_id`, `asiento_evento_id`, `usuario_id`, `estado`
(`VALIDO`, `CANCELADO`, `DEVUELTO`), `precio_pagado`. Servicio de dominio **`EmisorDeTickets`**:
dada la reserva confirmada y su orden, devuelve un ticket por asiento y `cantidad` por ítem
general.

**Value objects nuevos:** `ResultadoDePago` (`intento_id`, `estado`, `monto`, `aprobado_en`),
`SolicitudDeCheckout` (reserva + K2, con `hash` = SHA-256 de `"checkout:<reserva_id>"`).

**Eventos de dominio** (outbox, no se publican):

| `tipo` | `version` | `datos` |
|---|---|---|
| `OrdenCreada` | 1 | `orden_id`, `reserva_id`, `usuario_id`, `monto_total`, `moneda` |
| `CompraConfirmada` | 1 | `orden_id`, `reserva_id`, `usuario_id`, `evento_id`, `monto_total`, `codigos_ticket` |
| `ReservaVencida` | 1 | `reserva_id`, `evento_id` (ya existente; también al vencer el pago) |

**Puertos nuevos:** `PasarelaDePagos` (crear y consultar intentos), `RepositorioOrdenes` (dentro
de la misma unidad de trabajo que reservas), `LecturaDeCompras` (órdenes y tickets para consultas).

## Decisions

### D1. Checkout: transacción A, llamada a payments fuera de la transacción, transacción B

`IniciarCheckout(usuario, reserva_id, K2)`:

1. **Transacción A** (`lock_timeout` 5 s, como reservas):
   - `reserva FOR UPDATE`; inexistente o ajena → `ReservaNoEncontrada` (404).
   - Buscar orden por `(usuario_id, K2)`: si existe con **otro** `hash` → `IDEMPOTENCY_KEY_REUSED`.
     Se busca después del lock de la reserva para no agregar otro lock al orden global.
   - Si la reserva ya tiene orden → recuperarla (cualquier K2; 200).
   - Si no: la reserva tiene que estar `PENDIENTE` y no vencida (`RESERVATION_NOT_PAYABLE`), y el
     evento `HABILITADO` (`estado_venta_evento FOR SHARE`, `EVENT_NOT_ON_SALE`). No se exige la
     ventana de ventas: la reserva se hizo dentro de ella y tiene 10 minutos para pagarse.
   - Crear la orden, `reserva → PROCESANDO_PAGO`, `OrdenCreada` en outbox, `COMMIT`.
   - Un `IntegrityError` por `UNIQUE(usuario_id, clave_idempotencia)` (misma K2 en simultáneo para
     dos reservas) → `ROLLBACK` y 409 `IDEMPOTENCY_KEY_REUSED`.
2. **Sin intento todavía** y `ahora < reserva.vence_en` → `PasarelaDePagos.crear_intento(orden,
   evento, reserva)` con `Idempotency-Key = orden.clave` (siempre la K2 con la que se creó, aunque el
   reintento traiga otra). Si `ahora >= vence_en` → 409 `RESERVATION_NOT_PAYABLE` sin llamar (D5).
3. **Transacción B**: `UPDATE orden SET intento_pago_id, checkout_url WHERE id = :id AND
   intento_pago_id IS NULL AND estado = 'PENDIENTE'`. Si la orden ya no está `PENDIENTE` (la tarea
   la venció mientras tanto) → 409 `RESERVATION_NOT_PAYABLE`.
4. 201 si la orden se creó en esta solicitud, 200 si se recuperó.

**Por qué fuera de la transacción:** no retener el lock de la reserva ni una conexión durante una
llamada de red de hasta varios segundos. La idempotencia de payments por clave (un intento por
`orden_id`) hace seguro repetir el paso 2 desde cualquier camino.

**Alternativa descartada:** crear el intento dentro de la transacción A. Un timeout de payments
dejaría la reserva bloqueada y, ante un `ROLLBACK`, payments tendría un intento de una orden que
no existe.

**Cuerpo enviado a payments:** `orden_id = str(orden.id)`, `cliente_id = str(usuario_id)`,
`monto` = `"39000.00"`, `moneda = "ARS"`, `evento_id`, `owner_id`, `evento_nombre`,
`fin_evento = finaliza_en`, `descripcion` = cantidades por sector en el orden de los ítems
(`"1 Platea, 3 Campo"`, truncada a 300), `return_url = {SALES_UI_URL}/compra/{orden.id}`,
`vence_en = reserva.vence_en`.

### D2. Locking: pesimista, con el orden global extendido

Orden global de locks de sales: **reserva → orden → `estado_venta_evento` → `inventario_asiento`
(por id) → `inventario_sector` (por id)**. Checkout, aplicación del resultado y vencimiento lo
respetan. Se elige `FOR UPDATE` (pesimista) y no versión optimista porque las tres operaciones
compiten por la misma reserva y la perdedora tiene que observar el estado de la ganadora, no
reintentar a ciegas.

### D3. Aplicar el resultado del pago: un caso de uso idempotente por estado

`AplicarResultadoDePago(orden_id, resultado)` en una transacción:

1. `reserva FOR UPDATE`, `orden FOR UPDATE`.
2. Orden no `PENDIENTE` → no hacer nada (ya aplicado).
3. `pendiente` / `en_gateway` → no hacer nada.
4. `aprobado`:
   - reserva `PROCESANDO_PAGO` y `resultado.monto == orden.monto_total` → asientos de la reserva
     `FOR UPDATE` (`RESERVADO → VENDIDO`, se limpian `reserva_id` y `retencion_vence_en`); por
     sector, `cantidad_reservada -= n, cantidad_vendida += n` (`UPDATE` en orden de id; el `CHECK`
     de no sobreventa sigue valiendo porque la suma no cambia); `reserva → CONFIRMADA`;
     `orden → PAGADA` (`pagada_en = aprobado_en`); insertar los tickets de `EmisorDeTickets`;
     `CompraConfirmada`.
   - otro caso → anomalía (D10), sin cambios.
5. `vencido` y reserva `PROCESANDO_PAGO` → `liberar_inventario` (la operación existente),
   `reserva → VENCIDA`, `orden → VENCIDA`, `ReservaVencida`.
6. `COMMIT`.

La consulta HTTP a payments se hace **antes** y fuera de la transacción; la verificación del estado
bajo lock es lo que hace seguro que la página y la tarea (o dos réplicas) apliquen el mismo
intento a la vez. Red de seguridad en la base: el índice único de `ticket.asiento_evento_id` y
`UNIQUE(codigo_ticket)`.

### D4. Tarea de consulta de pagos

`ConsultarPagosEnCurso` cada `PAGOS_CONSULTA_INTERVALO_SEGUNDOS` (15), en el `lifespan`, con
`TareaPeriodica`:

- Lee (sin lock) hasta 100 órdenes `PENDIENTE` cuya reserva está `PROCESANDO_PAGO`, de la más
  vieja a la más nueva (índice `ix_sales_reserva_procesando_pago`).
- Con intento: `consultar_intento` → `AplicarResultadoDePago`.
- Sin intento: D5.
- Un error de payments en una orden se loguea y sigue con la siguiente; si el circuito está
  abierto se corta el ciclo.

`TareaPeriodica` acepta además trabajos `async`: esta tarea primero pide el token de servicio
(`ServiceTokenProvider.get_token()` es asíncrono) y después corre el trabajo sincrónico en un hilo,
igual que el checkout. **Alternativa descartada:** `asyncio.run` dentro del hilo, que crearía otro
event loop por ciclo y no comparte el caché de tokens.

### D5. Orden sin intento

Una orden puede quedar sin intento si payments no respondió o rechazó la creación.

- Con la reserva vigente, la tarea reintenta la creación con la misma clave (y guarda la
  `checkout_url` con la transacción B).
- Con `ahora >= reserva.vence_en`, la tarea **vence la orden localmente** (misma transacción que
  el pago vencido: libera inventario, reserva y orden `VENCIDA`, `ReservaVencida`) **sin llamar a
  payments**. Es seguro: si payments llegó a crear el intento, su `checkout_url` nunca llegó al
  cliente (no se guardó), así que nadie puede pagarlo, y su `vence_en` es el de la reserva, así que
  payments lo vence solo.
- Sin esta regla, una caída de payments (o un 4xx) retendría los asientos para siempre, porque la
  tarea de vencimiento de reservas no toca `PROCESANDO_PAGO`.

### D6. Códigos de error y desvíos del §10 del modelo

| Código | HTTP | Cuándo |
|---|---|---|
| `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` | 400 | Header ausente o no UUID |
| `RESERVATION_NOT_FOUND` | 404 | Reserva inexistente o ajena (checkout) |
| `ORDER_NOT_FOUND` | 404 | Orden inexistente o ajena |
| `RESERVATION_NOT_PAYABLE` | 409 | Reserva sin orden no `PENDIENTE` o vencida; orden sin intento vencida |
| `EVENT_NOT_ON_SALE` | 409 | Evento no `HABILITADO` al crear la orden |
| `IDEMPOTENCY_KEY_REUSED` | 409 | K2 usada para otra reserva del mismo usuario |
| `PAYMENTS_REJECTED` | 502 | 4xx de payments al crear el intento (tras renovar el token una vez si fue 401) |
| `PAYMENTS_UNAVAILABLE` | 503 + `Retry-After: 5` | Timeout, 5xx tras reintentos, circuito abierto o token de servicio no disponible |

**Desvío:** el modelo indica 403 para una orden ajena; se responde **404 `ORDER_NOT_FOUND`**, el
mismo criterio que las reservas (no revelar qué ids existen). 403 queda para tokens de servicio.
**Agregado:** `EVENT_NOT_ON_SALE` al crear la orden (el modelo no lo menciona; responde el punto
abierto 6 para la Etapa I: con el evento cancelado no se inicia el pago).

### D7. Consultas sin efectos y página que sí consulta a payments

- `GET /api/v1/orders/{id}` y `/tickets` leen solo la base de sales: un GET no llama a otro
  servicio ni cambia estado.
- La página `/compra/{orden_id}` en `on_load`, si la orden está `PENDIENTE` y tiene intento, llama a
  `ActualizarCompra` (consulta + `AplicarResultadoDePago`), y vuelve a hacerlo cada 5 s hasta 2
  minutos o con el botón "Actualizar". Los parámetros `estado` / `intento_id` de la URL **no** se
  usan como verdad (cualquiera puede escribirlos): solo disparan la consulta.
- **Desvío del modelo:** el §10 no detalla los campos; se agrega `orden_id` a `ReservaOut` para que
  la página de la reserva enlace la compra.

### D8. API

**`POST /api/v1/reservations/{reservation_id}/checkout`** — tag `compras`,
`require_roles("customer")`, header `Idempotency-Key` (UUID), sin cuerpo.

| Código | Cuerpo |
|---|---|
| 201 / 200 | `OrdenOut` + `Cache-Control: no-store` |
| 400 | `ErrorOut {code: IDEMPOTENCY_KEY_REQUIRED \| IDEMPOTENCY_KEY_INVALID}` |
| 401 / 403 | `AuthErrorDetail` |
| 404 | `ErrorOut {code: RESERVATION_NOT_FOUND}` |
| 409 | `ErrorOut {code: RESERVATION_NOT_PAYABLE \| EVENT_NOT_ON_SALE \| IDEMPOTENCY_KEY_REUSED}` |
| 422 | id no entero |
| 502 | `ErrorOut {code: PAYMENTS_REJECTED}` |
| 503 | `ErrorOut {code: PAYMENTS_UNAVAILABLE \| RESERVATION_BUSY}` + `Retry-After` |

`OrdenOut`: `orden_id`, `reserva_id`, `evento_id`, `estado`, `monto_total: "39000.00"`,
`moneda: "ARS"`, `checkout_url | null`, `creada_en`, `pagada_en | null`. No expone
`intento_pago_id` ni la clave.

**`GET /api/v1/orders/{order_id}`** — tag `compras`, `current_user`, dueño o `admin`: 200
`OrdenOut`, 401/403, 404 `ORDER_NOT_FOUND`, 422.

**`GET /api/v1/orders/{order_id}/tickets`** — tag `compras`, mismo control: 200
`list[TicketOut]` (vacía si no está pagada), 401/403, 404, 422.

**`GET /api/v1/tickets`** — tag `tickets`, `require_roles("customer")`: 200 `list[TicketOut]` del
usuario, `creado_en` descendente, hasta 200 (sin paginación en la Etapa I), 401/403.

`TicketOut`: `codigo_ticket`, `estado`, `orden_id`, `evento_id`, `evento_nombre`,
`evento_inicia_en`, `sector_evento_id`, `sector_nombre`, `asiento_evento_id | null`,
`fila | null`, `numero | null`, `precio_pagado: "15000.00"`, `creado_en`. Todos con
`Cache-Control: no-store`.

`ReservaOut` suma `orden_id: int | null` (cambio aditivo en `/api/v1`, no requiere v2).

**Roles:** checkout y "mis entradas" → `customer`; órdenes y sus tickets → dueño o `admin`. Las
tareas no son endpoints.

### D9. Cliente de payments

`infrastructure/payments_client.py`, mismo patrón que catalog:

- `PagosHttp` (httpx sincrónico, `PAYMENTS_TIMEOUT_SECONDS` 5 s, connect 2 s): timeout, red o 5xx →
  `PagosNoDisponible`; 401 → `TokenRechazado` (quien llama invalida el token, pide otro y reintenta
  una vez); otro 4xx → `PagosRechazo`; respuesta fuera de contrato → `PagosRechazo`. Envía
  `outgoing_headers()` (`X-Request-ID`).
- `PagosResiliente`: tenacity (3 intentos, backoff exponencial con jitter, solo ante
  `PagosNoDisponible`; crear es idempotente por la clave y consultar es una lectura) dentro de un
  `pybreaker` en Redis `sales:breaker:payments` (5 fallas, 30 s). Redis caído → breaker en memoria.
- El token de servicio se obtiene de forma asíncrona antes de entrar al hilo
  (`Container.pagos()`, igual que `Container.catalogo()`).

### D10. Pago aprobado que no se puede aplicar (anomalía)

Si el intento está `aprobado` pero el monto difiere o la reserva no está `PROCESANDO_PAGO`, no se
emiten tickets ni se cambia el estado: se loguea `pago_anomalo` (nivel `error`, con `orden_id`,
`intento_id`, monto esperado y recibido). Con el diseño de D5 la segunda condición no debería
ocurrir (una reserva con intento solo vence por el `vencido` de payments). La orden queda
`PENDIENTE` y la tarea vuelve a registrar la anomalía en cada ciclo: es intencional, para que no
pase desapercibida; la resolución (reembolso) es de la Etapa III.

### D11. Interfaz Reflex

- **`/reservas/[reserva_id]`**: "Pagar" habilitado para `PENDIENTE` vigente. `ReservaState` genera
  la K2 (`uuid4`) al primer clic y la conserva en el estado de la página (doble clic o reintento
  tras un 503 = misma K2); deshabilita el botón mientras la solicitud está en curso. Llama a
  `IniciarCheckout` en el proceso (sin HTTP) con el `user_id` del token y redirige con
  `rx.redirect(checkout_url, is_external=True)`. `PROCESANDO_PAGO`: "Pago en curso", "Continuar el
  pago" (vuelve a llamar al checkout, que devuelve la misma orden y URL) y link a
  `/compra/{orden_id}`. `CONFIRMADA`: link a la compra.
- **`/compra/[orden_id]`** (nueva): sesión con `resolve_page_session`; estados "Estamos procesando
  tu pago", "Compra confirmada" (tickets) y "El pago venció" (link al evento); D7 para la consulta.
- **`/mis-entradas`** (nueva): tickets agrupados por evento (nombre y fecha), con sector,
  fila/número o "General", estado y código; link desde el encabezado de la interfaz de sales.
- Mockups: `docs/mockups/sales/compra.svg` (procesando, confirmada con tickets, vencida),
  `docs/mockups/sales/mis-entradas.svg` y la actualización de `reserva.svg` con "Pagar" habilitado;
  rutas nuevas en `docs/mockups/sales/README.md`.

### D12. Modelo de datos y migración

Según `docs/sales/modelo-de-datos.md` §2.6, 2.7 y §4:

| Tabla | Restricciones e índices |
|---|---|
| `orden` | FK `reserva_id` (`UNIQUE`); `UNIQUE(usuario_id, clave_idempotencia)`; `UNIQUE(intento_pago_id)`; `estado IN (PENDIENTE, PAGADA, VENCIDA, CANCELADA)`; `monto_total > 0`; `moneda = 'ARS'`; `(estado = 'PAGADA') = (pagada_en IS NOT NULL)`; índice `ix_sales_orden_usuario` |
| `ticket` | FK `orden_id`, `item_reserva_id`; `UNIQUE(codigo_ticket)`; `estado IN (VALIDO, CANCELADO, DEVUELTO)`; `precio_pagado >= 0`; índice único parcial `uq_sales_ticket_asiento_evento` (`asiento_evento_id IS NOT NULL`); índices `ix_sales_ticket_orden`, `ix_sales_ticket_item_reserva`, `ix_sales_ticket_usuario` |

- Sin triggers: "no más de `cantidad` tickets por ítem" y "el ticket pertenece a la orden y al ítem
  de la misma reserva" se garantizan en `AplicarResultadoDePago` bajo lock (la orden se procesa una
  sola vez) y se cubren con tests.
- Una revisión Alembic nueva, ajustada a mano para los `CHECK`, el índice único parcial y un
  `downgrade` que borra `ticket` y `orden`.

### D13. Caché

Ninguna. Órdenes y tickets son datos privados por usuario y deciden la compra: se leen de
PostgreSQL y las respuestas llevan `Cache-Control: no-store`. El resultado de payments no se cachea:
cada consulta va a payments. Redis solo guarda el estado del circuit breaker.

### D14. Interacciones con otros servicios

| Interacción | Tipo | Si falla |
|---|---|---|
| sales → payments `POST /api/v1/intentos-de-pago` | Sync HTTP (el cliente necesita la `checkout_url`), timeout 5 s, 3 intentos con backoff, breaker | 503 `PAYMENTS_UNAVAILABLE`; orden y reserva quedan `PROCESANDO_PAGO`; la tarea reintenta mientras la reserva esté vigente y después la vence (D5) |
| sales → payments `GET /api/v1/intentos-de-pago/{id}` | Sync HTTP (lectura), mismos parámetros | La orden no cambia; se reintenta en el próximo ciclo; la página muestra "procesando" |
| sales → identity `POST /api/v1/oauth/token` | Sync HTTP, caché de `ticketera-auth` | Igual que payments no disponible |
| sales → identity JWKS | Sync HTTP, caché | 503 en la API, aviso en la página (sin cambios) |

**Contratos:** sales consume el contrato existente `payments/payment-intents` sin cambiarlo. Los
eventos `OrdenCreada` y `CompraConfirmada` se agregan al contrato futuro de sales (Etapa III),
con el formato de D7 del change de reservas. **Desvío deliberado** (ya registrado en el modelo
§1): en la Etapa I el resultado se consulta por HTTP en lugar de consumir `payments.pago`.

### D15. Concurrencia e idempotencia (resumen)

| Situación | Mecanismo |
|---|---|
| Reintentos del checkout con la misma K2 o con otra | `reserva FOR UPDATE` + `UNIQUE(orden.reserva_id)` → misma orden |
| Misma K2 en dos reservas | Búsqueda por `(usuario_id, K2)` + `hash_solicitud` + `UNIQUE(usuario_id, clave_idempotencia)` |
| Un solo intento en payments | Siempre `Idempotency-Key = orden.clave`; payments: un intento por `orden_id` |
| Checkout vs. vencimiento de la reserva | Ambos `FOR UPDATE` de la reserva + recheck de estado |
| Página vs. tarea (o réplicas) aplicando el mismo intento | `FOR UPDATE` de reserva y orden + recheck de `orden.estado` |
| Tickets duplicados | Lo anterior + `UNIQUE(codigo_ticket)` + índice único de `asiento_evento_id` |
| Orden sin intento vencida vs. checkout en curso | Transacción B condicionada a `estado = 'PENDIENTE'` |

Todos con tests de solicitudes concurrentes (hilos contra PostgreSQL real y un payments falso).

### Diagrama de secuencia: checkout

```mermaid
sequenceDiagram
    participant U as cliente (página o API)
    participant S as sales
    participant DB as PostgreSQL (sales)
    participant I as identity
    participant P as payments
    U->>S: POST /reservations/{id}/checkout (JWT customer, Idempotency-Key K2)
    S->>DB: BEGIN; reserva FOR UPDATE; orden por (U, K2)
    alt K2 de otra reserva
        S-->>U: 409 IDEMPOTENCY_KEY_REUSED
    else reserva con orden
        S->>DB: COMMIT (recupera la orden)
    else reserva PENDIENTE vigente y evento HABILITADO
        S->>DB: INSERT orden; reserva -> PROCESANDO_PAGO; outbox OrdenCreada; COMMIT
    else no pagable
        S-->>U: 409 RESERVATION_NOT_PAYABLE / EVENT_NOT_ON_SALE
    end
    opt orden sin intento y reserva vigente
        S->>I: token de servicio sales (caché)
        S->>P: POST /intentos-de-pago (Idempotency-Key = orden.clave)
        alt 201
            P-->>S: intento_id, checkout_url
            S->>DB: UPDATE orden SET intento, url WHERE intento IS NULL AND PENDIENTE
        else timeout / 5xx / circuito abierto
            S-->>U: 503 PAYMENTS_UNAVAILABLE
        else 4xx
            S-->>U: 502 PAYMENTS_REJECTED
        end
    end
    S-->>U: 201 / 200 OrdenOut (checkout_url)
    U->>P: checkout hospedado (elige gateway, paga)
    P-->>U: redirige a /compra/{orden_id}?intento_id&estado
```

### Diagrama de secuencia: resultado del pago

```mermaid
sequenceDiagram
    participant C as página /compra o tarea
    participant S as sales
    participant P as payments
    participant DB as PostgreSQL (sales)
    C->>S: ActualizarCompra(orden) / ciclo de ConsultarPagosEnCurso
    S->>P: GET /intentos-de-pago/{intento_id}
    P-->>S: estado, monto, aprobado_en
    alt pendiente / en_gateway / payments caído
        S-->>C: sin cambios
    else aprobado o vencido
        S->>DB: BEGIN; reserva FOR UPDATE; orden FOR UPDATE
        alt orden ya PAGADA / VENCIDA
            S->>DB: COMMIT (nada)
        else aprobado y monto correcto
            S->>DB: asientos RESERVADO->VENDIDO; sectores reservada->vendida
            S->>DB: reserva CONFIRMADA; orden PAGADA; INSERT tickets; outbox CompraConfirmada; COMMIT
        else vencido
            S->>DB: liberar inventario; reserva y orden VENCIDA; outbox ReservaVencida; COMMIT
        end
    end
```

### D16. Docker compose, configuración y README

- Sin contenedores ni puertos nuevos; sales no agrega `depends_on` a payments (arranca y funciona
  degradado sin él). Healthcheck sin cambios: payments no forma parte de `/health/ready`, porque
  su caída no impide reservar.
- Servicio `sales`: `PAYMENTS_API_URL` (`http://payments:8004`), `PAYMENTS_TIMEOUT_SECONDS` (5),
  `SALES_UI_URL` (`http://localhost:${SALES_UI_PORT:-3003}`) y `PAGOS_CONSULTA_INTERVALO_SEGUNDOS`
  (15), con `${VAR:-default}`; `settings.py` las valida y falla nombrando la variable;
  `.env.example` las documenta. El cliente de servicio `sales` ya tiene `payments:client`.
- Datos demo: se reutilizan el evento `900001`, el cliente `cliente@ticketera.local` y los gateways
  simulados de payments; no hace falta seed nuevo.
- README "Cómo levantar y verificar": reservar en `/eventos/900001`, "Pagar" en la reserva,
  aprobar con "Mercado Pago (simulado)" en `:3004`, volver a `/compra/{id}` con los tickets, ver
  `/mis-entradas` y los asientos `VENDIDO` en la disponibilidad; `curl` del checkout con
  `Idempotency-Key` repetido; y el pago vencido con `RESERVA_TTL_MINUTOS=1` sin pagar.

## Risks / Trade-offs

- [El resultado se ve hasta 15 s tarde si el cliente no vuelve a la `return_url`] → la página de
  regreso consulta en el momento; el intervalo es configurable y en la Etapa III el stream lo
  reemplaza.
- [Un intento creado justo antes de `vence_en` le deja al cliente muy poco tiempo para pagar] →
  aceptado: la vigencia de la reserva es el plazo para iniciar el pago (modelo §1); payments
  igual espera hasta 30 min si el pago ya está en el gateway.
- [Una anomalía (D10) retiene el inventario de esa reserva y se loguea en cada ciclo] → no debería
  ocurrir con payments validando el monto; se prefiere hacerla visible antes que liberar asientos de
  un pago cobrado.
- [La tarea consulta a payments una vez por orden en curso cada 15 s] → lotes de 100 y corte del
  ciclo con el circuito abierto; con volumen alto, la Etapa III pasa a eventos.
- [Vencer localmente una orden sin intento (D5) mientras payments tiene un intento huérfano] →
  nadie conoce su `checkout_url` y payments lo vence en su `vence_en`.
- [Muchas réplicas consultando lo mismo] → la verificación bajo lock evita efectos dobles; el costo
  es solo consultas repetidas a payments.

## Migration Plan

1. Merge en `service/sales`: la imagen nueva aplica la migración al arrancar (tablas nuevas, sin
   datos que migrar; ninguna reserva existente está en `PROCESANDO_PAGO`).
2. El `lifespan` lanza la tarea de consulta de pagos junto a la de vencimiento.
3. Rollback: ver proposal (vencer las `PROCESANDO_PAGO` liberando inventario, `alembic downgrade
   -1`, revertir el merge).
