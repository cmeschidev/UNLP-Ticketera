# Spec Delta

## MODIFIED Requirements

### Requirement: Crear una reserva
`POST /api/v1/reservations` SHALL exigir un usuario con el rol `customer` y recibir el
`evento_id` y sus ítems: asientos numerados (sector y asiento) y cantidades de sectores generales.
Si todo está disponible SHALL responder 201 con la reserva en estado `PENDIENTE`, sus ítems con
el precio unitario vigente, el total y `vence_en`.

#### Scenario: Asientos numerados y entradas generales
- **GIVEN** un evento a la venta, con "Platea" numerada a 15000.00 y "Campo" general a 8000.00
  con 200 disponibles
- **WHEN** un `customer` reserva los asientos A1 y A2 de "Platea" y 3 entradas de "Campo"
- **THEN** responde 201 con la reserva `PENDIENTE`, 3 ítems (A1, A2 y "Campo" × 3), el total
  `"54000.00"` (2 × 15000 + 3 × 8000) y `vence_en` 10 minutos después de su creación

#### Scenario: Inventario apartado
- **GIVEN** la reserva anterior confirmada en la base
- **WHEN** se consulta la disponibilidad del evento
- **THEN** A1 y A2 están `RESERVADO` y "Campo" informa 197 disponibles

#### Scenario: Sin sesión
- **WHEN** se llama sin token
- **THEN** responde 401 y no se reserva nada

#### Scenario: Usuario sin rol customer
- **GIVEN** un usuario autenticado sin el rol `customer`, o un token de servicio
- **WHEN** intenta reservar
- **THEN** responde 403 y no se reserva nada

### Requirement: Validación de la solicitud
Sales SHALL rechazar con 422 `INVALID_ITEMS`, antes de tocar el inventario, una solicitud sin
ítems, con ítems repetidos, con un sector o asiento que no pertenece al evento, con un asiento de
un sector general o una cantidad en un sector numerado, o con cantidades menores que 1. Más de
`RESERVA_MAX_ENTRADAS` entradas (10 por defecto) por reserva, y por lo tanto por compra, SHALL
responder 422 `TOO_MANY_TICKETS`.

#### Scenario: Asiento repetido
- **WHEN** un `customer` pide dos veces el asiento A1 en la misma solicitud
- **THEN** responde 422 `INVALID_ITEMS`

#### Scenario: Asiento de otro evento
- **WHEN** un `customer` pide en un evento un asiento que pertenece a otro evento
- **THEN** responde 422 `INVALID_ITEMS`

#### Scenario: Cantidad en un sector numerado
- **WHEN** un `customer` pide 2 entradas de "Platea" sin indicar asientos
- **THEN** responde 422 `INVALID_ITEMS`

#### Scenario: Demasiadas entradas
- **WHEN** un `customer` pide 11 entradas en total
- **THEN** responde 422 `TOO_MANY_TICKETS`

#### Scenario: Cuerpo inválido
- **WHEN** un `customer` envía un `evento_id` con formato inválido o sin `items`
- **THEN** responde 422

#### Scenario: Ids de catalog como strings
- **GIVEN** el evento `e-1` de catalog, con el sector numerado `s-1` y el general `s-2`
- **WHEN** un `customer` reserva con `"evento_id": "e-1"` y los ítems
  `{"sector_evento_id": "s-1", "asiento_evento_id": "<id de un asiento de s-1>"}` y
  `{"sector_evento_id": "s-2", "cantidad": 3}`
- **THEN** responde 201 y la reserva devuelve esos ids como strings

#### Scenario: Ids enviados como números
- **WHEN** un `customer` envía `"evento_id": 900001` o un `sector_evento_id` numérico
- **THEN** responde 422 sin tocar el inventario

#### Scenario: Reintento idéntico con ids de texto
- **GIVEN** una reserva creada con la clave K1 y los ids como strings
- **WHEN** el mismo `customer` repite la solicitud con K1 y el mismo cuerpo
- **THEN** responde 200 con la misma reserva, sin reservar de nuevo

### Requirement: Reserva desde la página del evento
Con sesión de `customer`, la página `/eventos/{evento_id}` SHALL permitir elegir asientos
`DISPONIBLE` y cantidades de sectores generales y reservarlos; al lograrlo SHALL ir a
`/reservas/{reserva_id}`. Sin sesión, reservar SHALL llevar al login y volver al evento. Un
rechazo SHALL mostrarse sin perder el resto de la selección.

#### Scenario: Reserva exitosa
- **GIVEN** un `customer` con sesión en la página de un evento a la venta
- **WHEN** elige A1 y 2 entradas de "Campo" y presiona "Reservar"
- **THEN** se crea la reserva y la página pasa a `/reservas/{reserva_id}`

#### Scenario: Doble clic
- **WHEN** el `customer` presiona "Reservar" dos veces seguidas con la misma selección
- **THEN** se crea una sola reserva

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión elige asientos y presiona "Reservar"
- **THEN** la página lo lleva al login de identity y, al volver, está en la página del evento

#### Scenario: Asiento tomado por otro
- **GIVEN** A1 fue reservado por otro cliente después de cargar la página
- **WHEN** el `customer` reserva A1 y A2
- **THEN** la página informa que A1 ya no está disponible, actualiza el plano y mantiene A2
  seleccionado
