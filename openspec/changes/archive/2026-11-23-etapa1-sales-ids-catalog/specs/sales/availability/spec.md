# Spec Delta

## MODIFIED Requirements

### Requirement: Consulta de disponibilidad
`GET /api/v1/events/{event_id}/availability` SHALL ser público y responder 200 con el evento
(id, nombre, estado, fechas, ventana de ventas y si está a la venta) y sus sectores (id de
catalog, nombre, tipo, precio, capacidad y disponibles). Los sectores numerados SHALL incluir sus
asientos con id, fila, número y estado. Los ids de catalog SHALL ser strings.

#### Scenario: Evento con sector numerado y general
- **GIVEN** el evento 101 con "Platea" numerado de 50 asientos y "Campo" general de capacidad 200
- **WHEN** se consulta `GET /api/v1/events/101/availability` sin token
- **THEN** responde 200 con los dos sectores, "Platea" con sus 50 asientos `DISPONIBLE` y
  "Campo" sin lista de asientos y con 200 disponibles

#### Scenario: Ids como strings
- **GIVEN** el evento demo `900001` con el sector `900101` y el asiento `9001001`
- **WHEN** se consulta `GET /api/v1/events/900001/availability`
- **THEN** la respuesta tiene `"evento_id": "900001"`, el sector `"900101"` y el asiento
  `"9001001"`, todos como strings

#### Scenario: Asientos ordenados
- **WHEN** se consulta la disponibilidad de un sector numerado
- **THEN** los asientos vienen ordenados por fila y número

#### Scenario: Precio como string decimal
- **WHEN** se consulta un sector de precio 15000
- **THEN** el precio viene como `"15000.00"`

#### Scenario: Evento desconocido
- **WHEN** se consulta un evento que sales no tiene
- **THEN** responde 404 `EVENT_NOT_FOUND`

#### Scenario: Id no numérico
- **GIVEN** sales no tiene el evento `abc`
- **WHEN** se consulta `GET /api/v1/events/abc/availability`
- **THEN** responde 404 `EVENT_NOT_FOUND`, porque `abc` es un id con formato válido

#### Scenario: Id con formato inválido
- **WHEN** se consulta un `event_id` de más de 36 caracteres o con caracteres fuera de letras,
  dígitos, `-` y `_`
- **THEN** responde 422
