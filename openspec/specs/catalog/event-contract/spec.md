# catalog/event-contract Specification

## Purpose

Define el contrato que catalog ofrece a los demás servicios sobre un evento publicado: el endpoint
`GET /api/v1/events/{evento_id}`. Permite que sales, y en el futuro payments, conozcan las fechas, el
owner, el estado y la configuración de venta de un evento sin leer la base de catalog. En la Etapa II
la integración es síncrona: catalog avisa a sales por HTTP al publicar (ver `catalog/event-management`)
y sales consulta este endpoint. El contrato asíncrono pasa a la Etapa III, junto con la reprogramación
y la cancelación: el stream `catalog.evento`, el outbox transaccional y el `version_evento` persistido.

## Requirements

### Requirement: Consulta de un evento por otros servicios
Catalog SHALL exponer `GET /api/v1/events/{evento_id}`, documentado en OpenAPI, que devuelve
`evento_id`, `owner_id`, `nombre`, `estado`, `inicio`, `fin`, `version_evento`, `inicio_venta`,
`moneda` y `sectores` de un evento publicado. Responde 404 si el evento no existe o está en
borrador.

#### Scenario: Evento publicado
- **GIVEN** el evento 7 publicado y un token con el rol `catalog:reader`
- **WHEN** se consulta `GET /api/v1/events/7`
- **THEN** responde 200 con los datos actuales del evento y `version_evento` `1`

#### Scenario: Evento inexistente o en borrador
- **GIVEN** un token con el rol `catalog:reader`
- **WHEN** se consulta un `evento_id` que no existe o que está en borrador
- **THEN** responde 404

#### Scenario: Consultas repetidas
- **GIVEN** el evento 7 publicado
- **WHEN** se consulta dos veces seguidas sin cambios en el evento
- **THEN** las dos respuestas son iguales y tienen el mismo `version_evento`

#### Scenario: Consultas concurrentes
- **GIVEN** el evento 7 publicado
- **WHEN** sales y un `admin` lo consultan al mismo tiempo
- **THEN** las dos respuestas son 200 con los mismos datos y `version_evento` `1`

#### Scenario: Configuración de inventario incluida
- **GIVEN** el evento 7 publicado con un sector numerado de 100 lugares a 10 por fila
- **WHEN** sales consulta `GET /api/v1/events/7` con su token de servicio
- **THEN** la respuesta incluye `inicio_venta`, `moneda` `ARS` y el sector con su capacidad,
  precio y `asientos_por_fila`

### Requirement: Versión del evento publicado
`version_evento` SHALL valer `1` en la consulta de todo evento publicado, porque un evento publicado
no se edita ni se reprograma. El campo se conserva en la respuesta para que el contrato no cambie
cuando existan cambios posteriores a la publicación.

#### Scenario: Versión de un evento recién publicado
- **GIVEN** un evento que su owner acaba de publicar
- **WHEN** un servicio con `catalog:reader` lo consulta
- **THEN** la respuesta tiene `version_evento` `1`

### Requirement: Autorización de la consulta
La consulta de un evento SHALL requerir un token válido de identity con el rol `catalog:reader`
(tokens de servicio) o `admin`. Sin token SHALL responder 401 y con un token sin esos roles, 403.

#### Scenario: Sin token
- **WHEN** se consulta `GET /api/v1/events/7` sin token
- **THEN** responde 401

#### Scenario: Rol insuficiente
- **GIVEN** un token de un usuario con el rol `customer`
- **WHEN** se consulta `GET /api/v1/events/7`
- **THEN** responde 403

#### Scenario: Administrador
- **GIVEN** un token de un usuario con el rol `admin`
- **WHEN** se consulta `GET /api/v1/events/7` de un evento publicado
- **THEN** responde 200

### Requirement: Lugar e imágenes en la consulta individual
La respuesta de `GET /api/v1/events/{evento_id}` SHALL incluir el `lugar` del evento y las rutas
`imagen_hero` e `imagen_tile`, relativas a los assets de catalog, o `null` si el evento no tiene esa
imagen. El cambio es aditivo: los demás campos no cambian.

#### Scenario: Evento con imágenes
- **GIVEN** el evento 7 publicado en "Teatro Argentino" con `imagen_tile` `eventos/e7.webp` y sin `imagen_hero`
- **WHEN** un servicio con `catalog:reader` consulta `GET /api/v1/events/7`
- **THEN** la respuesta tiene `lugar` "Teatro Argentino", `imagen_tile` `eventos/e7.webp` e `imagen_hero` `null`
