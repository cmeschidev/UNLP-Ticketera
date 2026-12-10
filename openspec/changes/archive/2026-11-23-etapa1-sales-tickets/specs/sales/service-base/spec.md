# Spec Delta

## MODIFIED Requirements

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

#### Scenario: Detalle de un ticket documentado
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `POST /api/v1/tickets/consulta` (200 con `TicketDetalleOut`, 401, 403, 404 y
  422), con el cuerpo `ConsultaTicketIn` y el código como UUID
