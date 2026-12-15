## ADDED Requirements

### Requirement: Notificación de inventario tras publicar
Tras persistir la publicación, Catalog SHALL enviar `PUT /api/v1/events/{evento_id}/inventory` a
Sales con un token de servicio. Una falla de Sales o Identity SHALL preservar la publicación; el
ciclo periódico de Sales reconcilia el inventario.

#### Scenario: Notificación a Sales
- **GIVEN** un borrador válido y Sales disponible
- **WHEN** se publica
- **THEN** Catalog envía `PUT /api/v1/events/{evento_id}/inventory` con token de servicio y Sales sincroniza sus butacas

#### Scenario: Sales no disponible
- **GIVEN** un borrador válido y Sales o Identity caídos
- **WHEN** se publica
- **THEN** responde 200 con `estado` `"publicado"` y el evento sigue publicado

## MODIFIED Requirements

### Requirement: Límites del change
Catalog SHALL persistir sectores y asientos de sus borradores. SHALL NOT publicar por Redis Streams
ni escribir en outbox, cargar o editar imágenes del evento, llamar a Payments ni modificar
directamente inventario, reservas o tickets de Sales. La única llamada a Sales SHALL ser la
notificación de inventario posterior a una publicación exitosa.

#### Scenario: Sin sectores ni imágenes
- **GIVEN** un evento creado por un owner sin sectores
- **WHEN** se consulta su detalle
- **THEN** `sectores` es `[]` y no hay campos de imagen

#### Scenario: Sin eventos de dominio
- **GIVEN** un evento publicado desde la gestión
- **WHEN** se inspecciona Redis y la tabla `outbox` de `catalog`
- **THEN** no hay mensajes nuevos ni filas nuevas de outbox

#### Scenario: Sin llamadas cross-service no relacionadas
- **GIVEN** un owner crea, edita y publica un evento
- **WHEN** se observan las comunicaciones de `catalog`
- **THEN** no hay llamadas HTTP a Payments y la única llamada a Sales es `PUT /api/v1/events/{evento_id}/inventory` tras la publicación
