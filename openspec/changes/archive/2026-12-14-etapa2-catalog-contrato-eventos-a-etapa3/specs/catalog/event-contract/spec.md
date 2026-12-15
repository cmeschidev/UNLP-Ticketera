## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Versión del evento publicado
`version_evento` SHALL valer `1` en la consulta de todo evento publicado, porque un evento publicado
no se edita ni se reprograma. El campo se conserva en la respuesta para que el contrato no cambie
cuando existan cambios posteriores a la publicación.

#### Scenario: Versión de un evento recién publicado
- **GIVEN** un evento que su owner acaba de publicar
- **WHEN** un servicio con `catalog:reader` lo consulta
- **THEN** la respuesta tiene `version_evento` `1`

## REMOVED Requirements

### Requirement: Stream de eventos de publicación
**Reason**: El contrato asíncrono de catalog pasa a la Etapa III (cierre de la Etapa II, 2026-12-14).
Lo entregado en la II es la sincronización HTTP con sales.
**Migration**: Sales se entera de una publicación por el aviso `PUT /api/v1/events/{evento_id}/inventory`
(`catalog/event-management` y `sales/inventory-sync`) y por la reconciliación periódica del listado.
El stream `catalog.evento` volverá en un change de la Etapa III.

### Requirement: Envoltorio de los mensajes
**Reason**: Sin stream de catalog en la Etapa II no hay mensajes que envolver; pasa a la Etapa III.
**Migration**: Ninguna: ningún servicio consume mensajes de catalog. El formato de referencia es el
de los streams de identity y payments.

### Requirement: Datos comunes del evento en el payload
**Reason**: El payload pertenece al stream, que pasa a la Etapa III.
**Migration**: Los mismos datos (`evento_id`, `owner_id`, `nombre`, `estado`, `inicio`, `fin` en UTC
y `version_evento`) se obtienen con `GET /api/v1/events/{evento_id}`.

### Requirement: Publicación transaccional
**Reason**: El outbox transaccional de catalog pasa a la Etapa III junto con el stream.
**Migration**: El aviso HTTP a sales es de mejor esfuerzo; si falla, la reconciliación periódica de
sales sincroniza el evento al leer el listado.

### Requirement: Orden y entrega al menos una vez
**Reason**: Son garantías del stream, que pasa a la Etapa III.
**Migration**: La sincronización de sales es idempotente y serializada por evento
(`sales/inventory-sync`); un aviso repetido no duplica inventario.

### Requirement: Compatibilidad del contrato
**Reason**: Las reglas de versionado del payload pasan a la Etapa III con el stream.
**Migration**: La compatibilidad de la consulta individual sigue la regla general de las APIs: los
campos nuevos son aditivos, como en "Lugar e imágenes en la consulta individual".
