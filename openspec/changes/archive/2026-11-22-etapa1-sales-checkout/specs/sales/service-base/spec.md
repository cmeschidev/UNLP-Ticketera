# Spec Delta

## MODIFIED Requirements

### Requirement: Datos en un schema propio
El servicio SHALL guardar sus tablas, incluida `alembic_version`, en el schema `sales`, con un
usuario de base de datos que solo tiene permisos sobre ese schema. `db-init` SHALL aprovisionarlo
por defecto.

#### Scenario: Migración inicial
- **WHEN** se aplican las migraciones sobre una base aprovisionada
- **THEN** el schema `sales` contiene `log_entry`, `alembic_version`, `estado_venta_evento`,
  `inventario_sector`, `inventario_asiento`, `reserva`, `item_reserva`, `intento_reserva`,
  `outbox`, `orden` y `ticket`, y el schema `public` no tiene tablas

#### Scenario: Migraciones repetidas
- **GIVEN** la base ya migrada
- **WHEN** se vuelven a aplicar las migraciones
- **THEN** el comando termina bien sin cambios

#### Scenario: Bajar la migración de órdenes y tickets
- **GIVEN** la base migrada hasta la última versión
- **WHEN** se baja una versión
- **THEN** el schema `sales` vuelve a tener solo `log_entry`, `alembic_version`,
  `estado_venta_evento`, `inventario_sector`, `inventario_asiento`, `reserva`, `item_reserva`,
  `intento_reserva` y `outbox`

#### Scenario: Bajar la migración de reservas
- **GIVEN** la base migrada hasta la versión de reservas
- **WHEN** se baja una versión
- **THEN** el schema `sales` vuelve a tener solo `log_entry`, `alembic_version`,
  `estado_venta_evento`, `inventario_sector` e `inventario_asiento`

#### Scenario: Bajar la migración de inventario
- **GIVEN** la base migrada hasta la versión de inventario
- **WHEN** se baja una versión
- **THEN** el schema `sales` vuelve a tener solo `log_entry` y `alembic_version`

### Requirement: API documentada
El servicio SHALL servir su especificación OpenAPI en `/openapi.json` y Swagger UI en `/docs`, con
el resumen, los tags, el modelo de respuesta y las respuestas de error de cada endpoint.

#### Scenario: Endpoints documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `GET /health`, `GET /health/ready` (200 y 503) y `GET /api/v1/sesion`
  (200 con `SesionOut`, 401, 403 y 503)

#### Scenario: Endpoints de inventario documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `PUT /api/v1/events/{event_id}/inventory` (200, 401, 403, 404, 409, 422,
  502 y 503) y `GET /api/v1/events/{event_id}/availability` (200, 404 y 422), cada uno con su
  modelo de respuesta

#### Scenario: Endpoints de reservas documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `POST /api/v1/reservations` (201, 200, 400, 401, 403, 404, 409, 422 y 503),
  con el header `Idempotency-Key`, y `GET /api/v1/reservations/{reservation_id}` (200, 401, 403,
  404 y 422), cada uno con su modelo de respuesta

#### Scenario: Endpoints de checkout, órdenes y tickets documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `POST /api/v1/reservations/{reservation_id}/checkout` (201, 200, 400, 401,
  403, 404, 409, 422, 502 y 503) con el header `Idempotency-Key`,
  `GET /api/v1/orders/{order_id}` y `GET /api/v1/orders/{order_id}/tickets` (200, 401, 403, 404 y
  422) y `GET /api/v1/tickets` (200, 401 y 403), cada uno con su modelo de respuesta
