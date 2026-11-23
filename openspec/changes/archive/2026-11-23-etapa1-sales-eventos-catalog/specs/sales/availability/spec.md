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
- **GIVEN** el evento `e-1` de catalog con el sector numerado `s-1`
- **WHEN** se consulta `GET /api/v1/events/e-1/availability`
- **THEN** la respuesta tiene `"evento_id": "e-1"`, el sector `"s-1"` y los ids de sus asientos,
  todos como strings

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

### Requirement: Página del evento
La página `/eventos/{evento_id}` de la interfaz de sales SHALL ser pública y mostrar el nombre,
las fechas y el estado de venta del evento y, por sector, su tipo, precio y disponibles; en los
numerados, el plano de asientos por fila con su estado. Solo cuando el evento está a la venta
SHALL ofrecer la selección de asientos `DISPONIBLE` y de cantidades generales para reservar.

#### Scenario: Evento a la venta
- **GIVEN** un evento a la venta con "Platea" numerada de 50 asientos y "Campo" general de 200
- **WHEN** se abre `http://localhost:3003/eventos/{evento_id}` sin sesión
- **THEN** la página muestra "Platea" con la grilla de 50 asientos y "Campo" con 200 disponibles,
  sin redirigir al login

#### Scenario: Estados de los asientos
- **GIVEN** un sector numerado con asientos en los tres estados
- **WHEN** se abre la página
- **THEN** cada asiento se distingue por su estado con una leyenda que no depende solo del color

#### Scenario: Evento que no está a la venta
- **GIVEN** un evento `CANCELADO`
- **WHEN** se abre su página
- **THEN** muestra el aviso "Evento cancelado" junto con la disponibilidad

#### Scenario: Evento inexistente
- **WHEN** se abre `/eventos/999999` o `/eventos/abc`
- **THEN** la página muestra "Evento no encontrado"

#### Scenario: Selección solo de lugares disponibles
- **GIVEN** un evento a la venta con asientos `DISPONIBLE`, `RESERVADO` y `VENDIDO`
- **WHEN** se abre la página
- **THEN** solo los asientos `DISPONIBLE` se pueden seleccionar, la cantidad de cada sector
  general no supera sus disponibles, y la página muestra el total de la selección

#### Scenario: Sin acción de reserva
- **GIVEN** un evento cuya venta no empezó, terminó, o que está suspendido o cancelado
- **WHEN** se abre su página
- **THEN** no hay ningún control que seleccione lugares ni cree una reserva
