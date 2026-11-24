# Spec Delta

## ADDED Requirements

### Requirement: Ids de catalog como texto
Los ids que vienen de catalog (evento, sector y asiento) SHALL ser texto opaco de 1 a 36 caracteres
entre letras, dígitos, `-` y `_`, y la API de sales SHALL enviarlos y recibirlos como strings JSON.
Un id con otro formato, o enviado como número JSON, SHALL responder 422. El `owner_id` del evento
SHALL ser texto de 1 a 64 caracteres.

#### Scenario: Id con formato de catalog
- **GIVEN** el evento `e-1` de catalog con el sector `s-1`
- **WHEN** se sincroniza y se consulta su disponibilidad
- **THEN** sales guarda `e-1` y `s-1` tal cual y la respuesta los devuelve como `"e-1"` y `"s-1"`

#### Scenario: Id UUID
- **WHEN** catalog informa el evento `3f2b8c1e-9a4d-4e7b-8c2f-1d5e6a7b8c9d`
- **THEN** sales lo acepta como id del evento

#### Scenario: Id demasiado largo o con caracteres inválidos
- **WHEN** se consulta un evento con un id de 37 caracteres o con un espacio o una `/`
- **THEN** responde 422

#### Scenario: Id enviado como número
- **WHEN** un cliente envía `"evento_id": 900001` (número JSON) en lugar de `"900001"`
- **THEN** responde 422

#### Scenario: Owner de texto
- **WHEN** catalog informa un evento con `owner_id` `o-1`
- **THEN** sales lo guarda y lo envía a payments como `o-1`

#### Scenario: Datos existentes migrados
- **GIVEN** una base con el evento demo `900001`, sus reservas, órdenes y tickets
- **WHEN** se aplica la migración
- **THEN** los ids quedan como `"900001"`, el owner como su UUID en texto, y las reservas, órdenes
  y tickets siguen asociados al evento

## MODIFIED Requirements

### Requirement: Inventario local por evento
Sales SHALL guardar, por evento, su estado de venta (nombre, owner, estado, fechas del evento y
de la ventana de ventas), sus sectores (`NUMERADO` o `GENERAL`, capacidad, cantidades reservada
y vendida, precio) y, en los numerados, un asiento por lugar con su estado (`DISPONIBLE`,
`RESERVADO`, `VENDIDO`). Los ids de catalog SHALL guardarse como texto de hasta 36 caracteres y el
owner como texto de hasta 64.

#### Scenario: Evento sincronizado
- **GIVEN** un evento con un sector numerado de 50 asientos y un sector general de capacidad 200
- **WHEN** se sincroniza
- **THEN** sales tiene el evento, los dos sectores con cantidades reservada y vendida en 0 y 50
  asientos `DISPONIBLE`

### Requirement: Notificación de sincronización
`PUT /api/v1/events/{event_id}/inventory`, sin cuerpo, SHALL sincronizar ese evento desde catalog
y responder 200 con el id del evento, su estado local, la cantidad de sectores y de asientos y el
resultado (`creado`, `actualizado` o `sin_cambios`). Solo SHALL aceptar tokens de servicio con el
rol `sales:inventario`.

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
