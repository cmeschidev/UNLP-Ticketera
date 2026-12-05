# Proposal

## Why

Con `etapa1-sales-reservas` un cliente ya puede apartar entradas por 10 minutos, pero no puede
pagarlas: la reserva vence y la compra de la Etapa I queda incompleta. Payments ya expone su
contrato de intentos de pago y su checkout hospedado (`payments/payment-intents`,
`payments/checkout`). Este change cierra el circuito de compra en sales: iniciar el pago de una
reserva, aplicar una sola vez el resultado que decide payments y emitir los tickets.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre la "compra de tickets" de punta a punta
para entradas numeradas y no numeradas (orden, pago y emisión de un ticket por entrada), la API
autenticada para clientes (`customer`) y los mockups de la compra y de "mis entradas".

## What Changes

- Tablas `orden` y `ticket` en el schema `sales` (según `docs/sales/modelo-de-datos.md` §2.6 y
  2.7), con sus `CHECK`, unique (`orden.reserva_id`, `(usuario_id, clave_idempotencia)`,
  `intento_pago_id`, `ticket.codigo_ticket`) y el índice único parcial que impide dos tickets del
  mismo asiento.
- `POST /api/v1/reservations/{reservation_id}/checkout` (dueño, rol `customer`): crea o recupera
  la única orden de la reserva, idempotente por `Idempotency-Key` (K2, UUID), pasa la reserva a
  `PROCESANDO_PAGO` y crea el único intento de pago en payments (con la misma K2 y el token de
  servicio `sales`). Devuelve la orden con su `checkout_url`.
- Resultado del pago por consulta HTTP a payments (`GET /api/v1/intentos-de-pago/{id}`), desde la
  página de regreso y desde una tarea periódica nueva en el `lifespan`. Un único caso de uso,
  idempotente por estado bajo lock: `aprobado` → reserva `CONFIRMADA`, orden `PAGADA`, asientos
  `VENDIDO`, cupo reservado pasa a vendido y se emiten los tickets (UUID v4); `vencido` → libera el
  inventario y vence reserva y orden.
- Consultas: `GET /api/v1/orders/{order_id}`, `GET /api/v1/orders/{order_id}/tickets` (dueño o
  `admin`) y `GET /api/v1/tickets` ("mis entradas", `customer`). `GET /api/v1/reservations/{id}`
  suma el `orden_id` de la reserva (campo nuevo, no rompe el contrato).
- Eventos de dominio `OrdenCreada` y `CompraConfirmada` (y `ReservaVencida` cuando vence el pago)
  en el `outbox`, sin publicarlos (Etapa III).
- Interfaz de sales: el botón "Pagar" de `/reservas/{reserva_id}` se habilita y redirige al
  checkout de payments; páginas nuevas `/compra/{orden_id}` (la `return_url`: estado de la compra y
  tickets) y `/mis-entradas`. Mockups nuevos en `docs/mockups/sales/`.
- `docker-compose.yml`, `.env.example` y README: variables `PAYMENTS_API_URL`,
  `PAYMENTS_TIMEOUT_SECONDS`, `SALES_UI_URL` y `PAGOS_CONSULTA_INTERVALO_SEGUNDOS`, y el paso a paso
  de una compra completa con el cliente demo y el gateway simulado.

Fuera de alcance: consumo del stream `payments.pago` y relay del outbox (Etapa III), reembolsos y
devoluciones (`DEVUELTO` queda sin flujo), cancelación de órdenes por evento cancelado
(`CANCELADA` sin flujo), QR y notificación de los tickets, cola virtual.

## Capabilities

### New Capabilities
- `sales/checkout`: órdenes de compra de una reserva, inicio idempotente del pago con payments,
  aplicación única del resultado del intento (aprobado o vencido) y consulta de la orden.
- `sales/tickets`: emisión de un ticket por entrada al confirmarse la compra, su integridad
  (sin tickets duplicados ni asientos vendidos dos veces) y la consulta de los tickets de una
  orden y de "mis entradas", por API y en la interfaz.

### Modified Capabilities
- `sales/reservations`: la consulta de una reserva informa su orden; la página de la reserva
  habilita el pago y muestra el estado `PROCESANDO_PAGO` y `CONFIRMADA`.
- `sales/service-base`: el schema `sales` suma `orden` y `ticket` (y la migración nueva se puede
  bajar), y el OpenAPI documenta los endpoints de checkout, órdenes y tickets.

## Impact

- **Código:** `services/sales/` en sus cuatro capas: agregados `Orden` y `Ticket`, transiciones
  nuevas de `Reserva`, casos de uso `IniciarCheckout`, `AplicarResultadoDePago`,
  `ConsultarPagosEnCurso`, `ConsultarOrden` y `ConsultarTickets`, cliente HTTP de payments con
  reintentos y circuit breaker, repositorio SQL, tarea periódica, routers, estado y páginas Reflex,
  y una migración Alembic nueva.
- **API:** cuatro endpoints nuevos en sales; `GET /api/v1/reservations/{id}` suma un campo.
- **Otros servicios:** ninguno se modifica. Sales consume la API ya publicada de payments con el
  cliente de servicio `sales` (rol `payments:client`, ya declarado en `docker-compose.yml`); la
  `return_url` `http://localhost:3003/...` ya está en los orígenes permitidos por defecto de
  payments.
- **Infraestructura:** variables nuevas en el servicio `sales` del `docker-compose.yml`, README
  ("Cómo levantar y verificar") y `docs/mockups/sales/`. Sin contenedores ni puertos nuevos; sales
  sigue arrancando sin depender de payments.

## Rollback

- El change solo toca el servicio sales. Se revierte el merge de
  `feature/sales/etapa1-sales-checkout` y se baja la migración nueva con `alembic downgrade -1`:
  su `downgrade` borra `ticket` y `orden` y deja las tablas de reservas.
- Antes de bajar la migración con datos, las reservas `PROCESANDO_PAGO` se pasan a `VENCIDA`
  liberando su inventario (misma operación que la tarea de vencimiento), porque el código anterior
  no sabe resolverlas. Las reservas `CONFIRMADA` y sus asientos `VENDIDO` quedan como están (el
  inventario sigue coherente), pero sus tickets se pierden: en un entorno con compras reales hay
  que exportar `orden` y `ticket` antes.
- En local alcanza con `docker compose down -v` y volver a levantar desde el commit anterior.
