# Proposal

## Why

La compra de tickets de la Etapa I necesita que sales conozca, por evento, qué se puede vender:
el estado comercial del evento, la capacidad y el precio de cada sector y los asientos numerados.
Hoy sales solo tiene su base (salud, sesión y `log_entry`), así que no puede mostrar ni, más
adelante, reservar entradas. Este change crea el inventario, su sincronización con catalog y la
consulta de disponibilidad, que son la base de las reservas, órdenes y tickets de los próximos
changes de sales.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre la parte de "compra de tickets" que
corresponde a conocer y mostrar la disponibilidad de entradas numeradas (por asiento) y no
numeradas (por zona/sector), con sus reglas distintas, y las APIs y el mockup de esa pantalla.

## What Changes

- Tablas `estado_venta_evento`, `inventario_sector` e `inventario_asiento` en el schema `sales`,
  con nombres en español, y su migración Alembic con los `CHECK`, unique e índices de la
  sección 4 de `docs/sales/modelo-de-datos.md` que corresponden a esas tablas.
- Endpoint de servicio `PUT /api/v1/events/{event_id}/inventory`: notificación idempotente de
  catalog, autenticada con un token de servicio de identity (rol `sales:inventario`). Sales vuelve
  a consultar `GET /api/v1/events/{event_id}/sales-configuration` de catalog con httpx (timeout,
  reintentos con backoff y circuit breaker) y aplica la configuración vigente en una sola
  transacción, serializada por evento con `pg_advisory_xact_lock`.
- Endpoint `GET /api/v1/events/{event_id}/availability`: disponibilidad por sector y, en los
  numerados, cada asiento con su estado. Solo consulta.
- Página `/eventos/{evento_id}` en la interfaz de sales (`:3003`) que muestra esa disponibilidad,
  todavía sin reservar, y su mockup en `docs/mockups/sales/`.
- Seed demo idempotente al arrancar: un evento habilitado con un sector numerado y uno general.
- `docker-compose.yml`: cliente de servicio `catalog` (rol `sales:inventario`) y rol
  `catalog:reader` para el cliente `sales` en identity; credenciales del cliente `sales` y
  `CATALOG_API_URL` en el contenedor `sales`. README actualizado.
- **Desvío deliberado** del `openspec/config.yaml`: la sincronización con catalog es un push
  HTTP y no un evento por Redis Streams con outbox. Se migra a eventos en la Etapa III.

Fuera de alcance: reservas, órdenes, pagos, tickets, `intento_reserva`, `outbox` y cualquier
comunicación por eventos. La implementación del lado de catalog (`sales-configuration` y el
envío de la notificación) es otro change, del servicio catalog.

## Capabilities

### New Capabilities
- `sales/inventory-sync`: inventario local de cada evento (estado de venta, sectores y asientos),
  su sincronización desde catalog por la notificación HTTP y los datos demo.
- `sales/availability`: consulta pública de la disponibilidad de un evento por API y en la
  página `/eventos/{evento_id}`.

### Modified Capabilities
- `sales/service-base`: el schema `sales` pasa a contener las tablas de inventario además de
  `log_entry` y `alembic_version`, y el OpenAPI documenta los endpoints nuevos.

## Impact

- **Código:** `services/sales/` en sus cuatro capas (dominio de inventario, casos de uso de
  sincronización y consulta, modelos SQLModel, repositorio, cliente httpx de catalog, router API
  y página Reflex) y una migración Alembic nueva.
- **Dependencias de sales:** `httpx`, `tenacity` y `pybreaker` (las mismas que usa payments).
- **Contratos:** sales expone dos endpoints nuevos y depende de un contrato de catalog que
  todavía no existe (`sales-configuration` y asientos paginados), registrado como supuesto en el
  design. Mientras no exista, el sistema funciona con el seed demo.
- **Infraestructura:** `docker-compose.yml` (variables de identity y de sales), README
  ("Cómo levantar y verificar") y `docs/mockups/sales/`.

## Rollback

- El change no modifica datos de otros servicios. Para revertirlo se revierte el merge de la
  rama `feature/sales/etapa1-sales-inventario` y se baja la migración nueva con
  `reflex db downgrade` (o `alembic downgrade -1`), cuyo `downgrade` borra las tres tablas e
  índices; `log_entry` no se toca.
- Las variables nuevas del compose (cliente `catalog`, rol `catalog:reader`) se quitan con el
  mismo revert; identity desactiva al arrancar el cliente que ya no figura en `SERVICE_CLIENTS`.
- En local alcanza con `docker compose down -v` y volver a levantar desde el commit anterior.
