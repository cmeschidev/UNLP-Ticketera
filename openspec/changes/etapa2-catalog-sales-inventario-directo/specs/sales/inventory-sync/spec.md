## MODIFIED Requirements

### Requirement: Notificación de sincronización
`PUT /api/v1/events/{event_id}/inventory`, sin cuerpo, SHALL sincronizar ese evento desde catalog
y responder 200 con el id del evento, su estado local, la cantidad de sectores y de asientos y el
resultado (`creado`, `actualizado` o `sin_cambios`). Solo SHALL aceptar tokens de servicio con el
rol `sales:inventario`. La sincronización individual SHALL consultar el evento directamente por id
(`GET /api/v1/events/{evento_id}` de catalog, con el rol `catalog:reader`), sin recorrer el listado
paginado; la reconciliación periódica sigue siendo desde el listado completo.

#### Scenario: Primera notificación de un evento
- **GIVEN** catalog publica el evento 101 con un sector numerado y uno general
- **WHEN** catalog envía `PUT /api/v1/events/101/inventory` con su token de servicio
- **THEN** responde 200 con `resultado` `creado` y estado `HABILITADO`

#### Scenario: Sin token
- **WHEN** llega la notificación sin token
- **THEN** responde 401 y no consulta a catalog

#### Scenario: Token de usuario
- **WHEN** llega la notificación con el token de un usuario `admin`
- **THEN** responde 403 y no consulta a catalog

#### Scenario: Servicio sin el rol
- **WHEN** llega la notificación con un token de servicio sin el rol `sales:inventario`
- **THEN** responde 403 y no consulta a catalog

#### Scenario: Id de evento no numérico
- **GIVEN** catalog publica el evento `e-1`
- **WHEN** llega `PUT /api/v1/events/e-1/inventory` con un token válido
- **THEN** sincroniza el evento `e-1` y responde 200 con `"evento_id": "e-1"`

#### Scenario: Id de evento con formato inválido
- **WHEN** llega la notificación con un `event_id` de más de 36 caracteres con un token válido
- **THEN** responde 422 y no consulta a catalog

#### Scenario: Consulta directa por id
- **GIVEN** el listado de catalog tiene cientos de eventos y se notifica el último
- **WHEN** sales sincroniza ese evento por la notificación
- **THEN** hace una única consulta individual por id, sin pedir ninguna página del listado
