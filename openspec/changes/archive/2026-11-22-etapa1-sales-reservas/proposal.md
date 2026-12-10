# Proposal

## Why

Sales ya conoce y muestra la disponibilidad de cada evento (`etapa1-sales-inventario`), pero un
cliente todavía no puede apartar entradas. La compra de la Etapa I necesita un primer paso
seguro: reservar, de forma atómica e idempotente, asientos numerados y entradas generales por un
tiempo limitado, sin vender nunca dos veces el mismo lugar ni dejar reservas a medias. Este change
crea esas reservas y su vencimiento automático; el checkout con payments, las órdenes y los
tickets llegan en el change siguiente de sales.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre la parte de "compra de tickets" que
corresponde a seleccionar y apartar entradas numeradas (un asiento concreto) y no numeradas (por
zona), con sus reglas distintas, la API autenticada para clientes (`customer`) y el mockup de la
selección y de la reserva.

## What Changes

- Tablas `reserva`, `item_reserva`, `intento_reserva` y `outbox` en el schema `sales` (según
  `docs/sales/modelo-de-datos.md` §2.4, 2.5, 2.8 y 2.9), con sus `CHECK`, unique e índices, y la
  FK de `inventario_asiento.reserva_id` a `reserva.id` que el change de inventario dejó pendiente.
- `POST /api/v1/reservations` (rol `customer`): reserva atómica (todo o nada) de un evento, con
  varios asientos numerados y cantidades de sectores generales, idempotente por el header
  `Idempotency-Key` (K1, UUID). Concurrencia en dos niveles: locks cortos en Redis para fallar
  rápido y `SELECT ... FOR UPDATE` + restricciones de la base como garantía final.
- `GET /api/v1/reservations/{reservation_id}` (dueño o `admin`): estado, ítems, total y
  vencimiento, reconociendo el vencimiento aunque el job todavía no haya corrido.
- Vigencia de 10 minutos (configurable) y una tarea periódica en el `lifespan` que pasa a
  `VENCIDA` las reservas `PENDIENTE` vencidas y libera su inventario (hasta entonces, los lugares
  siguen apartados).
- Registro de cada intento de reserva en `intento_reserva` (monitoreo, fuera de la transacción
  comercial) y de los eventos de dominio `ReservaCreada` y `ReservaVencida` en `outbox`, sin
  publicarlos (la publicación es de la Etapa III).
- Interfaz de sales: la página `/eventos/{evento_id}` permite elegir asientos y cantidades y
  reservar (con sesión de `customer`); nueva página `/reservas/{reserva_id}` con el detalle y el
  tiempo restante. Mockups nuevos en `docs/mockups/sales/`.
- `docker-compose.yml`, `.env.example` y README: variables `RESERVA_TTL_MINUTOS`,
  `RESERVA_JOB_INTERVALO_SEGUNDOS`, `RESERVA_MAX_ENTRADAS` y `RESERVA_LOCK_ESPERA_MS`, y el paso a paso para reservar con el
  cliente demo.

Fuera de alcance: checkout, órdenes, integración con payments, tickets, "mis entradas",
cancelación de reservas por el cliente, relay del outbox y consumo de eventos, cola virtual
(Etapa III).

## Capabilities

### New Capabilities
- `sales/reservations`: reservas temporales de entradas de un evento (creación atómica e
  idempotente, consulta, vigencia y vencimiento automático con liberación del inventario,
  registro de intentos y eventos de dominio en el outbox), por API y en la interfaz de sales.

### Modified Capabilities
- `sales/availability`: la página `/eventos/{evento_id}` deja de ser solo de consulta y permite
  seleccionar y reservar; la disponibilidad refleja las reservas vigentes y las liberadas.
- `sales/service-base`: el schema `sales` suma las tablas de reservas, monitoreo y outbox (y la
  migración nueva se puede bajar), y el OpenAPI documenta los endpoints de reservas.

## Impact

- **Código:** `services/sales/` en sus cuatro capas: dominio de reservas (agregado `Reserva`,
  solicitud y hash canónico, eventos de dominio), casos de uso `ReservarEntradas`,
  `ConsultarReserva` y `VencerReservas`, repositorio SQL, locks de Redis, tarea periódica, router
  API, estado y páginas Reflex, y una migración Alembic nueva.
- **API:** dos endpoints nuevos en sales; los existentes no cambian.
- **Otros servicios:** ninguno se modifica. Sales solo valida el JWT de identity (ya existente);
  no llama a catalog ni a payments en este change.
- **Infraestructura:** variables nuevas en el servicio `sales` del `docker-compose.yml`, README
  ("Cómo levantar y verificar") y `docs/mockups/sales/`. Sin contenedores ni puertos nuevos.

## Rollback

- El change solo toca el servicio sales. Se revierte el merge de
  `feature/sales/etapa1-sales-reservas` y se baja la migración nueva con `alembic downgrade -1`
  (o `reflex db downgrade`): su `downgrade` quita la FK de `inventario_asiento.reserva_id`, borra
  `outbox`, `intento_reserva`, `item_reserva` y `reserva`, y deja las tablas de inventario.
- Antes de bajar la migración con datos, se liberan los asientos reservados
  (`UPDATE inventario_asiento SET estado='DISPONIBLE', reserva_id=NULL, retencion_vence_en=NULL
  WHERE estado='RESERVADO'` y `cantidad_reservada = 0` en los sectores) para que el inventario
  quede coherente; en la Etapa I no hay ventas confirmadas que preservar.
- En local alcanza con `docker compose down -v` y volver a levantar desde el commit anterior.
