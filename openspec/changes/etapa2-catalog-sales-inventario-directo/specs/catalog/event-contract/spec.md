## MODIFIED Requirements

### Requirement: Consulta de un evento por otros servicios
Catalog SHALL exponer `GET /api/v1/events/{evento_id}`, documentado en OpenAPI, que devuelve
`evento_id`, `owner_id`, `nombre`, `estado`, `inicio`, `fin`, `version_evento`, `inicio_venta`,
`moneda` y `sectores` de un evento publicado. Responde 404 si el evento no existe o está en
borrador.

#### Scenario: Evento publicado
- **GIVEN** el evento 7 publicado y un token con el rol `catalog:reader`
- **WHEN** se consulta `GET /api/v1/events/7`
- **THEN** responde 200 con los datos actuales del evento

#### Scenario: Evento inexistente o en borrador
- **GIVEN** un token con el rol `catalog:reader`
- **WHEN** se consulta un `evento_id` que no existe o que está en borrador
- **THEN** responde 404

#### Scenario: Consultas repetidas
- **GIVEN** el evento 7 publicado
- **WHEN** se consulta dos veces seguidas sin cambios en el evento
- **THEN** las dos respuestas son iguales y tienen el mismo `version_evento`

#### Scenario: Configuración de inventario incluida
- **GIVEN** el evento 7 publicado con un sector numerado de 100 lugares a 10 por fila
- **WHEN** sales consulta `GET /api/v1/events/7` con su token de servicio
- **THEN** la respuesta incluye `inicio_venta`, `moneda` `ARS` y el sector con su capacidad,
  precio y `asientos_por_fila`
