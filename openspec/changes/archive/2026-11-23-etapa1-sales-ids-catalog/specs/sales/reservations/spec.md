# Spec Delta

## MODIFIED Requirements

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
- **WHEN** un `customer` pide en el evento demo un asiento que pertenece a otro evento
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
- **GIVEN** el evento demo `900001`
- **WHEN** un `customer` reserva con `"evento_id": "900001"` y los ítems
  `{"sector_evento_id": "900101", "asiento_evento_id": "9001001"}` y
  `{"sector_evento_id": "900102", "cantidad": 3}`
- **THEN** responde 201 y la reserva devuelve esos ids como strings

#### Scenario: Ids enviados como números
- **WHEN** un `customer` envía `"evento_id": 900001` o un `sector_evento_id` numérico
- **THEN** responde 422 sin tocar el inventario

#### Scenario: Reintento idéntico con ids de texto
- **GIVEN** una reserva creada con la clave K1 y los ids como strings
- **WHEN** el mismo `customer` repite la solicitud con K1 y el mismo cuerpo
- **THEN** responde 200 con la misma reserva, sin reservar de nuevo
