# catalog/event-contract Specification

## Purpose

Define el contrato que catalog ofrece a los demás servicios sobre un evento publicado: el evento de
dominio que publica cuando un evento se publica y el endpoint para consultar un evento, de modo que
payments y sales conozcan fechas, owner y estado sin leer la base de catalog. La reprogramación y la
cancelación quedan fuera del alcance de la entrega final: no habrá Etapa III. Podrán incorporarse en
una evolución futura del sistema, orientada a un entorno productivo o a necesidades reales de negocio,
como tipos de mensaje nuevos y compatibles.

## Requirements

### Requirement: Stream de eventos de publicación
Catalog SHALL publicar en el stream de Redis `catalog.evento` un mensaje
`catalog.evento.publicado` cada vez que un evento se publica. Un evento que nunca se publicó
(borrador) SHALL NOT generar mensajes.

#### Scenario: Publicación de un evento
- **GIVEN** un evento en borrador
- **WHEN** su owner lo publica
- **THEN** el stream `catalog.evento` recibe un mensaje `catalog.evento.publicado` de ese evento

#### Scenario: Cambios en un borrador
- **GIVEN** un evento en borrador
- **WHEN** su owner cambia sus fechas o lo elimina
- **THEN** el stream `catalog.evento` no recibe ningún mensaje de ese evento

### Requirement: Envoltorio de los mensajes
Cada mensaje SHALL contener `event_id` (UUID único), `event_type`, `version` (versión del esquema
del payload, entero, hoy `1`), `occurred_at` (ISO 8601 en UTC), `request_id` del request que
originó el cambio y `data` con el payload del tipo.

#### Scenario: Mensaje completo
- **GIVEN** un evento publicado por un request con `X-Request-ID: abc-123`
- **WHEN** se lee el mensaje del stream
- **THEN** tiene un `event_id` UUID, `event_type` `catalog.evento.publicado`, `version` `1`,
  `occurred_at` en UTC, `request_id` `abc-123` y `data`

#### Scenario: Identificadores únicos
- **GIVEN** dos eventos distintos que se publican
- **WHEN** se leen sus dos mensajes
- **THEN** tienen `event_id` distintos

### Requirement: Datos comunes del evento en el payload
El `data` de todo mensaje SHALL incluir `evento_id` y `owner_id` (strings), `nombre`, `estado`,
`inicio` y `fin` (ISO 8601 en UTC) con los valores del evento después del cambio, y
`version_evento`, un entero que aumenta en cada cambio del evento. `inicio` y `fin` SHALL
convertirse a UTC desde la hora de `America/Argentina/Buenos_Aires` en que se cargan. `fin` SHALL
ser `null` si el evento no tiene fecha de fin, y cada consumidor aplica su propio criterio.

#### Scenario: Payload de publicación
- **GIVEN** el evento `"7"` del owner `"00000000-0000-4000-8000-000000000101"`, "Recital X", del
  2026-12-01 18:00 al 2026-12-01 22:00 en hora de Argentina
- **WHEN** se publica
- **THEN** el `data` tiene `evento_id` `"7"`, ese `owner_id`, `nombre` "Recital X", `estado`
  `publicado`, `inicio` `2026-12-01T21:00:00Z`, `fin` `2026-12-02T01:00:00Z` y un `version_evento`

#### Scenario: Evento sin fecha de fin
- **GIVEN** un evento publicado sin `fecha_fin` ni `hora_fin`
- **WHEN** se lee su mensaje
- **THEN** el `data` tiene `fin` `null` y el resto de los campos completos

#### Scenario: Versión creciente
- **GIVEN** un evento con `version_evento` 3
- **WHEN** el evento cambia y catalog publica un mensaje nuevo de ese evento
- **THEN** el mensaje nuevo tiene `version_evento` mayor que 3

### Requirement: Publicación transaccional
Un mensaje SHALL publicarse si y solo si el cambio del evento que lo origina quedó confirmado en la
base de catalog. Si Redis no está disponible, el mensaje SHALL publicarse cuando vuelva, sin
perderse.

#### Scenario: Cambio revertido
- **GIVEN** un pedido de publicar un evento
- **WHEN** la transacción falla y se revierte
- **THEN** el stream no recibe ningún mensaje de ese cambio

#### Scenario: Redis caído durante el cambio
- **GIVEN** Redis no responde
- **WHEN** se publica un evento
- **THEN** la publicación se confirma y, cuando Redis vuelve, el stream recibe el
  `catalog.evento.publicado`

### Requirement: Orden y entrega al menos una vez
Los mensajes de un mismo evento SHALL aparecer en el stream en el orden de su `version_evento`. La
entrega SHALL ser al menos una vez: un mensaje puede repetirse con el mismo `event_id`, y los
consumidores lo deduplican por ese campo.

#### Scenario: Orden de los cambios
- **GIVEN** dos mensajes del mismo evento con `version_evento` 1 y 2
- **WHEN** se lee el stream
- **THEN** aparecen en ese orden

#### Scenario: Reenvío de un mensaje
- **GIVEN** un mensaje que el relay reenvía tras un error
- **WHEN** se lee el stream
- **THEN** las dos copias tienen el mismo `event_id`

### Requirement: Compatibilidad del contrato
Agregar campos a `data` o tipos de mensaje nuevos al stream SHALL considerarse compatible y no
cambia `version`; los consumidores SHALL ignorar los campos y los tipos que no conocen. Quitar o
renombrar un campo, o cambiar su tipo o significado, SHALL publicarse con un `version` nuevo. Hoy
`estado` siempre es `publicado`; un valor nuevo de `estado` SHALL llegar junto con su tipo de
mensaje nuevo (por ejemplo, en una evolución futura) y es compatible.

#### Scenario: Campo agregado
- **GIVEN** consumidores de `version` 1
- **WHEN** catalog agrega el campo `lugar` al payload
- **THEN** los mensajes siguen con `version` 1 y los consumidores existentes los procesan igual

#### Scenario: Tipo de mensaje nuevo
- **GIVEN** consumidores de `version` 1 que solo conocen `catalog.evento.publicado`
- **WHEN** catalog empieza a publicar otro tipo en el stream (por ejemplo, en una evolución futura)
- **THEN** los consumidores existentes lo ignoran y siguen procesando `catalog.evento.publicado`

#### Scenario: Campo renombrado
- **GIVEN** consumidores de `version` 1
- **WHEN** catalog necesita renombrar `fin` a `finaliza_en`
- **THEN** los mensajes con el campo nuevo se publican con `version` 2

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
