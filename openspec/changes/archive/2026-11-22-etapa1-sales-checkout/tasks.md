# Tasks

## 1. sales: rama y configuración

- [x] 1.1 Crear la rama `feature/sales/etapa1-sales-checkout` apilada sobre `feature/sales/etapa1-sales-reservas` (las reservas todavía no están en `service/sales`; el PR a `service/sales` se abre después de mergear el de reservas, como se hizo con inventario → reservas) y verificar con `git log` que parte del commit de reservas
- [x] 1.2 Extender `settings.py` con `PAYMENTS_API_URL` (`http://payments:8004`, URL), `PAYMENTS_TIMEOUT_SECONDS` (5, positivo), `SALES_UI_URL` (`http://localhost:3003`, URL) y `PAGOS_CONSULTA_INTERVALO_SEGUNDOS` (15, entero positivo), que fallan nombrando la variable; verificar con tests de defaults y de valores inválidos en `tests/unit/test_settings.py`

## 2. sales: dominio

- [x] 2.1 Implementar `EstadoOrden`, `EstadoTicket`, `ResultadoDePago` y `SolicitudDeCheckout` (hash `"checkout:<reserva_id>"`) y los errores nuevos con su `code` (`RESERVATION_NOT_PAYABLE`, `ORDER_NOT_FOUND`, `PAYMENTS_UNAVAILABLE`, `PAYMENTS_REJECTED`); verificar con tests unitarios de hash igual para la misma reserva y distinto para otra
- [x] 2.2 Agregar a `Reserva` las transiciones `iniciar_pago(ahora)`, `confirmar(ahora)` y `vencer_pago()` (design D1–D3) y comprobar que `vencer(ahora)` y `estado_efectivo` no afectan a `PROCESANDO_PAGO`; verificar con tests unitarios de cada transición válida e inválida (incluida `iniciar_pago` en `vence_en` exacto)
- [x] 2.3 Implementar el agregado `Orden` (`para`, `pagar`, `vencer`, `vincular_intento`, monto = total de la reserva) y la descripción para payments (`"1 Platea, 3 Campo"`, truncada a 300); verificar con tests unitarios de monto `39000.00`, transiciones solo desde `PENDIENTE` y `vincular_intento` que no pisa un intento existente
- [x] 2.4 Implementar `Ticket` y el servicio `EmisorDeTickets` (uno por asiento, `cantidad` por ítem general, `precio_pagado` histórico, `codigo` UUID v4) y los eventos `OrdenCreada` y `CompraConfirmada` (design, tabla de eventos); verificar con tests unitarios de 5 tickets para 2 asientos + 3 generales, versión 4 de cada código y datos de los eventos sin datos sensibles
- [x] 2.5 Definir los puertos `PasarelaDePagos`, `RepositorioOrdenes` y `LecturaDeCompras`; verificar ampliando el test de que `domain/` no importa Reflex, SQLModel, httpx ni Redis

## 3. sales: infraestructura de datos

- [x] 3.1 Crear los modelos `rx.Model` de `orden` y `ticket` con los `CHECK`, unique, FKs e índices de design D12 y generar la migración con `reflex db makemigrations`, ajustando a mano los `CHECK`, el índice único parcial `uq_sales_ticket_asiento_evento` y el `downgrade`; verificar ampliando `tests/integration/test_migrations.py` (tablas creadas, `public` vacío, migración repetida sin cambios, `downgrade -1` que deja las tablas de reservas)
- [x] 3.2 Ampliar `tests/integration/test_restricciones.py` para verificar que la base rechaza una segunda orden de la misma reserva, dos órdenes del mismo usuario con la misma clave (y acepta la misma clave en otro usuario), dos órdenes con el mismo `intento_pago_id`, estado desconocido, `monto_total` 0, moneda `USD`, `PAGADA` sin `pagada_en` y `pagada_en` en `PENDIENTE`; y dos tickets con el mismo código, dos tickets del mismo asiento (aunque uno esté `CANCELADO`), estado desconocido y `precio_pagado` negativo
- [x] 3.3 Implementar el repositorio SQL de órdenes en la unidad de trabajo de reservas: buscar por `(usuario_id, clave)` y por reserva, insertar (traduciendo el `IntegrityError` de la clave a `ClaveIdempotenciaReutilizada`), `bloquear` (`FOR UPDATE`), vincular intento condicionado a `intento_pago_id IS NULL AND estado = 'PENDIENTE'`, guardar estado, y listar las órdenes en curso (reserva `PROCESANDO_PAGO`, lote de 100, más viejas primero); verificar con tests de integración de cada operación
- [x] 3.4 Implementar la confirmación en SQL: asientos de la reserva `FOR UPDATE` → `VENDIDO` (limpiando `reserva_id` y `retencion_vence_en`), `cantidad_reservada -= n` / `cantidad_vendida += n` por sector en orden de id, e inserción de tickets; verificar con tests de integración de que el inventario queda coherente con los `CHECK` y la disponibilidad informa los asientos `VENDIDO` y los mismos disponibles
- [x] 3.5 Implementar `LecturaDeCompras` (orden con dueño, tickets de una orden y tickets de un usuario con nombre y fecha del evento, `creado_en` descendente, hasta 200); verificar con tests de integración que un usuario solo ve sus tickets y en orden

## 4. sales: cliente de payments

- [x] 4.1 Implementar `infrastructure/payments_client.py` con `PagosHttp` (crear y consultar intentos según `payments/payment-intents`, timeout, `X-Request-ID`, mapeo de timeout/red/5xx → `PagosNoDisponible`, 401 → `TokenRechazado`, otro 4xx o cuerpo fuera de contrato → `PagosRechazo`) y `PagosResiliente` (tenacity 3 intentos solo ante `PagosNoDisponible`, `pybreaker` en Redis `sales:breaker:payments` con fallback en memoria), design D9; verificar con tests unitarios con `httpx.MockTransport`: cuerpo y headers enviados, 201, 404, 422, 401, 503 seguido de 201 (reintenta), timeout, respuesta sin `checkout_url`, y circuito abierto tras 5 fallas que no llama a payments
- [x] 4.2 Agregar al `Container` el cliente de payments y `async def pagos()` (token de servicio asíncrono antes del hilo, invalidación y un reintento ante `TokenRechazado`); verificar con un test unitario de que un 401 renueva el token una vez y un segundo 401 termina en `PagosRechazo`

## 5. sales: aplicación

- [x] 5.1 Implementar `IniciarCheckout` según design D1 (transacción A, creación del intento fuera de la transacción con `Idempotency-Key = orden.clave`, transacción B, 201/200, sin llamar a payments con `vence_en` pasado); verificar con tests unitarios con fakes para orden nueva, recuperada con la misma y con otra K2, `IDEMPOTENCY_KEY_REUSED`, reserva ajena, `RESERVATION_NOT_PAYABLE` (vencida sin tarea, `VENCIDA`, orden sin intento vencida), `EVENT_NOT_ON_SALE`, `PAYMENTS_UNAVAILABLE` que deja la orden sin intento y un segundo checkout que la completa, `PAYMENTS_REJECTED`, y transacción B que no vincula si la orden ya venció
- [x] 5.2 Implementar `AplicarResultadoDePago` según design D3 y D10 (aprobado, vencido, en curso, ya aplicado y anomalía de monto con log `pago_anomalo`); verificar con tests unitarios de cada rama, incluido que una orden ya `PAGADA` no emite tickets otra vez
- [x] 5.3 Implementar `ConsultarPagosEnCurso` (design D4 y D5: consulta y aplica, reintenta la creación con la reserva vigente, vence localmente la orden sin intento con `vence_en` pasado, corta el ciclo con el circuito abierto) y `ActualizarCompra` para la página; verificar con tests unitarios con fakes de cada caso y de que una falla en una orden no impide procesar la siguiente
- [x] 5.4 Implementar `ConsultarOrden` y `ConsultarTickets` (dueño o `admin`, `ORDER_NOT_FOUND` para ajenas, sin llamar a payments) y sumar `orden_id` a `ConsultarReserva`; verificar con tests unitarios de dueño, admin, otro cliente e inexistente
- [x] 5.5 Agregar tests de integración de concurrencia contra PostgreSQL (hilos y un payments falso que cuenta llamadas por clave): 5 checkouts simultáneos de la misma reserva (una orden, un intento), checkout y tarea de vencimiento simultáneos sobre una reserva que vence (termina `PROCESANDO_PAGO` con orden o `VENCIDA` sin orden), la misma K2 en dos reservas a la vez (una 201 y una 409), y `AplicarResultadoDePago` aprobado desde dos hilos (una sola `PAGADA`, un ticket por entrada, un `CompraConfirmada`)
- [x] 5.6 Agregar tests de integración del outbox: `OrdenCreada` al crear la orden y no en el checkout repetido, un solo `CompraConfirmada` con todos los códigos al aprobar y un solo `ReservaVencida` al vencer el pago, todos sin `publicado_en`

## 6. sales: tarea de consulta de pagos

- [x] 6.1 Extender `TareaPeriodica` para aceptar trabajos `async` y lanzar `ConsultarPagosEnCurso` en el `lifespan` con `PAGOS_CONSULTA_INTERVALO_SEGUNDOS`, junto a la de vencimiento; verificar con tests de que la tarea aprueba una orden con su intento aprobado, sobrevive a payments caído y a la base caída y vuelve a correr, se detiene con `stop`, y que la tarea de vencimiento de reservas no toca una reserva `PROCESANDO_PAGO` vencida

## 7. sales: presentación API

- [x] 7.1 Implementar `POST /api/v1/reservations/{reservation_id}/checkout` con `require_roles("customer")`, header `Idempotency-Key`, `OrdenOut`, mapeo de errores a 400/404/409/422/502/503 (`Retry-After`) y `Cache-Control: no-store`, con summary, tags y respuestas de error (design D8); verificar con tests de integración (payments falso) de 201, 200 repetida, 400 sin clave y no UUID, 401, 403 sin `customer` y con token de servicio, 404 ajena, cada 409, 422 con id no numérico, 502 y 503
- [x] 7.2 Implementar `GET /api/v1/orders/{order_id}` y `GET /api/v1/orders/{order_id}/tickets` (dueño o `admin`) y `GET /api/v1/tickets` (`customer`), y sumar `orden_id` a `ReservaOut`; verificar con tests de integración de 200 al dueño y a un `admin`, 404 `ORDER_NOT_FOUND` a otro `customer` idéntico al de una inexistente, 401, 403 con token de servicio, lista vacía de una orden pendiente, ausencia del id interno del ticket y `Cache-Control: no-store`
- [x] 7.3 Incluir los routers en `create_app` y ampliar el test de OpenAPI con los cuatro endpoints, sus códigos y el header `Idempotency-Key` del checkout (spec `sales/service-base`); verificar con `uv run pytest` en `services/sales`

## 8. sales: presentación UI y mockups

- [x] 8.1 Crear los mockups `docs/mockups/sales/compra.svg` y `docs/mockups/sales/mis-entradas.svg`, actualizar `reserva.svg` con "Pagar" habilitado y "Pago en curso", y agregar `/compra/{orden_id}` y `/mis-entradas` a `docs/mockups/sales/README.md`, con el formato de los existentes; verificar que los SVG abren en el navegador
- [x] 8.2 Actualizar `/reservas/[reserva_id]` según design D11 ("Pagar" con K2 reutilizada y botón deshabilitado durante la solicitud, redirección externa a la `checkout_url`, aviso de payments no disponible, "Pago en curso" con "Continuar el pago", "Compra confirmada" con link, "Vencida" sin "Pagar"); verificar con tests de página para cada escenario de "Página de la reserva" del delta de `sales/reservations`
- [x] 8.3 Implementar la página `/compra/[orden_id]` (sesión, consulta a payments al abrir y cada 5 s hasta 2 minutos con la orden `PENDIENTE`, botón "Actualizar", estados procesando/confirmada/vencida, tickets con código y link a "Mis entradas", "Compra no encontrada"); verificar con tests de página para cada escenario de "Página de la compra" (spec `sales/checkout`) y "Tickets en la página de la compra" (spec `sales/tickets`), incluido que `?estado=aprobado` no confirma nada por sí solo
- [x] 8.4 Implementar la página `/mis-entradas` (sesión, tickets agrupados por evento, "Todavía no tenés entradas") y su link en el encabezado de la interfaz de sales; verificar con tests de página para cada escenario de "Página de mis entradas"

## 9. platform/compose y documentación del servicio

- [x] 9.1 Agregar `PAYMENTS_API_URL`, `PAYMENTS_TIMEOUT_SECONDS`, `SALES_UI_URL` y `PAGOS_CONSULTA_INTERVALO_SEGUNDOS` al servicio `sales` de `docker-compose.yml` con `${VAR:-default}` (sin `depends_on` a payments) y documentarlas en `.env.example`; verificar con `docker compose config` sin `.env`
- [x] 9.2 Actualizar el README ("Cómo levantar y verificar": compra completa desde `/eventos/900001` con `cliente@ticketera.local`, "Pagar", aprobar con "Mercado Pago (simulado)" en `:3004`, regreso a `/compra/{id}` con los tickets, `/mis-entradas`, asientos `VENDIDO` en la disponibilidad, `curl` del checkout con `Idempotency-Key` repetido, y pago vencido con `RESERVA_TTL_MINUTOS=1`) y `services/sales/README.md` (endpoints, variables, tarea de consulta de pagos, orden sin intento, outbox sin publicar); verificar ejecutando los comandos tal como están escritos

## 10. Verificación integral

- [x] 10.1 Desde un clon limpio de la rama, solo con Docker y sin `.env`, ejecutar `docker compose up --build --wait` y verificar que todos los contenedores quedan `healthy`; que con `cliente@ticketera.local` / `demo1234` se reservan A1 y 3 entradas de "Campo", "Pagar" lleva al checkout de payments, aprobar con Mercado Pago (simulado) vuelve a `/compra/{id}` con "Compra confirmada" y 4 tickets, `/mis-entradas` los muestra y la disponibilidad informa A1 `VENDIDO`; que el `curl` del checkout repetido con la misma clave responde 200 con la misma orden; que con `docker compose stop payments` el checkout responde 503 `PAYMENTS_UNAVAILABLE` y la reserva se libera al vencer; que con `RESERVA_TTL_MINUTOS=1` un pago iniciado y no completado deja la reserva `VENCIDA` y A1 `DISPONIBLE`; que `/docs` muestra los endpoints nuevos; terminar con `docker compose down -v`
- [x] 10.2 Ejecutar `uv run pytest` en `services/sales` (unit e integration) y `openspec validate --specs --strict`, y verificar que todo pasa

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` (fecha, nombre, Etapa I, resumen, decisiones D1, D3, D5 y D6, con los desvíos del modelo de datos de D6 y D7, problemas encontrados).
- Archivar el change en la rama `feature/sales/etapa1-sales-checkout` y abrir el PR contra `service/sales`.
- Etapa III: consumir `payments.pago` reutilizando `AplicarResultadoDePago`, relay del outbox y reembolso de las anomalías (D10).
