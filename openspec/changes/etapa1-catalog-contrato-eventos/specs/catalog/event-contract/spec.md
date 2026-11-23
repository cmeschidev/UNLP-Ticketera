# Spec Delta

## Purpose

Define el contrato que catalog ofrece a los demás servicios sobre el ciclo de vida de un evento
publicado: los eventos de dominio que publica (publicado, reprogramado y cancelado) y el endpoint
para consultar un evento, de modo que payments y sales conozcan fechas, owner y estado sin leer la
base de catalog.

## ADDED Requirements

### Requirement: Stream de eventos del ciclo de vida
Catalog SHALL publicar los eventos de dominio sobre el ciclo de vida de un evento en el stream de
Redis `catalog.evento`, con los tipos `catalog.evento.publicado`, `catalog.evento.reprogramado` y
`catalog.evento.cancelado`. Un evento que nunca se publicó (borrador) SHALL NOT generar mensajes.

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
- **GIVEN** dos cambios distintos sobre el mismo evento
- **WHEN** se leen sus dos mensajes
- **THEN** tienen `event_id` distintos

### Requirement: Datos comunes del evento en el payload
El `data` de todo mensaje SHALL incluir `evento_id`, `owner_id`, `nombre`, `estado`, `inicio` y
`fin` (ISO 8601 en UTC) con los valores del evento después del cambio, y `version_evento`, un
entero que aumenta en cada cambio del evento.

#### Scenario: Payload de publicación
- **GIVEN** el evento 7 del owner 42, "Recital X", del 2026-12-01T21:00Z al 2026-12-02T01:00Z
- **WHEN** se publica
- **THEN** el `data` tiene `evento_id` 7, `owner_id` 42, `nombre` "Recital X", `estado`
  `publicado`, esas `inicio` y `fin`, y un `version_evento`

#### Scenario: Versión creciente
- **GIVEN** un evento publicado con `version_evento` 3
- **WHEN** se reprograma
- **THEN** el mensaje de reprogramación tiene `version_evento` mayor que 3

### Requirement: Reprogramación de un evento publicado
Cuando cambian el inicio o el fin de un evento publicado, catalog SHALL publicar
`catalog.evento.reprogramado`, con las fechas nuevas en `inicio` y `fin` y las anteriores en
`inicio_anterior` y `fin_anterior`. Un cambio que no altera las fechas SHALL NOT publicar este tipo.

#### Scenario: Cambio de fecha
- **GIVEN** un evento publicado que termina el 2026-12-02T01:00Z
- **WHEN** su owner lo mueve para que termine el 2026-12-09T01:00Z
- **THEN** se publica `catalog.evento.reprogramado` con `fin` 2026-12-09T01:00Z y `fin_anterior`
  2026-12-02T01:00Z

#### Scenario: Guardar sin cambiar fechas
- **GIVEN** un evento publicado
- **WHEN** se guarda con las mismas fechas de inicio y fin
- **THEN** no se publica `catalog.evento.reprogramado`

### Requirement: Cancelación de un evento publicado
Cuando se cancela un evento publicado, catalog SHALL publicar `catalog.evento.cancelado` con
`estado` `cancelado` y un `motivo` opcional. La cancelación SHALL ser definitiva: después de ella
no se publican más mensajes de ese evento.

#### Scenario: Cancelación
- **GIVEN** un evento publicado
- **WHEN** un admin o su owner lo cancela con motivo "Suspendido por lluvia"
- **THEN** se publica `catalog.evento.cancelado` con `estado` `cancelado` y ese `motivo`

#### Scenario: Cambios después de cancelar
- **GIVEN** un evento cancelado
- **WHEN** se intenta reprogramarlo o cancelarlo otra vez
- **THEN** la operación se rechaza y no se publica ningún mensaje

#### Scenario: Cancelaciones simultáneas
- **GIVEN** un evento publicado
- **WHEN** llegan a la vez dos pedidos de cancelarlo
- **THEN** uno se acepta, el otro se rechaza y el stream recibe un solo
  `catalog.evento.cancelado`

### Requirement: Publicación transaccional
Un mensaje SHALL publicarse si y solo si el cambio del evento que lo origina quedó confirmado en la
base de catalog. Si Redis no está disponible, el mensaje SHALL publicarse cuando vuelva, sin
perderse.

#### Scenario: Cambio revertido
- **GIVEN** un pedido de reprogramar un evento
- **WHEN** la transacción falla y se revierte
- **THEN** el stream no recibe ningún mensaje de ese cambio

#### Scenario: Redis caído durante el cambio
- **GIVEN** Redis no responde
- **WHEN** se cancela un evento publicado
- **THEN** la cancelación se confirma y, cuando Redis vuelve, el stream recibe el
  `catalog.evento.cancelado`

### Requirement: Orden y entrega al menos una vez
Los mensajes de un mismo evento SHALL aparecer en el stream en el orden de su `version_evento`. La
entrega SHALL ser al menos una vez: un mensaje puede repetirse con el mismo `event_id`, y los
consumidores lo deduplican por ese campo.

#### Scenario: Orden de los cambios
- **GIVEN** un evento que se publica, se reprograma y se cancela
- **WHEN** se lee el stream
- **THEN** sus mensajes aparecen en ese orden con `version_evento` creciente

#### Scenario: Reenvío de un mensaje
- **GIVEN** un mensaje que el relay reenvía tras un error
- **WHEN** se lee el stream
- **THEN** las dos copias tienen el mismo `event_id`

### Requirement: Compatibilidad del contrato
Agregar campos a `data` SHALL considerarse compatible y no cambia `version`; los consumidores
SHALL ignorar los campos que no conocen. Quitar o renombrar un campo, o cambiar su tipo o
significado, SHALL publicarse con un `version` nuevo.

#### Scenario: Campo agregado
- **GIVEN** consumidores de `version` 1
- **WHEN** catalog agrega el campo `lugar` al payload
- **THEN** los mensajes siguen con `version` 1 y los consumidores existentes los procesan igual

#### Scenario: Campo renombrado
- **GIVEN** consumidores de `version` 1
- **WHEN** catalog necesita renombrar `fin` a `finaliza_en`
- **THEN** los mensajes con el campo nuevo se publican con `version` 2

### Requirement: Consulta de un evento por otros servicios
Catalog SHALL exponer `GET /api/v1/eventos/{evento_id}`, documentado en OpenAPI, que devuelve
`evento_id`, `owner_id`, `nombre`, `estado`, `inicio`, `fin` y `version_evento` de un evento
publicado o cancelado. Responde 404 si el evento no existe o está en borrador.

#### Scenario: Evento publicado
- **GIVEN** el evento 7 publicado y un token con el rol `catalog:reader`
- **WHEN** se consulta `GET /api/v1/eventos/7`
- **THEN** responde 200 con los datos actuales del evento

#### Scenario: Evento cancelado
- **GIVEN** el evento 7 cancelado y un token con el rol `catalog:reader`
- **WHEN** se consulta `GET /api/v1/eventos/7`
- **THEN** responde 200 con `estado` `cancelado`

#### Scenario: Evento inexistente o en borrador
- **GIVEN** un token con el rol `catalog:reader`
- **WHEN** se consulta un `evento_id` que no existe o que está en borrador
- **THEN** responde 404

#### Scenario: Consultas repetidas
- **GIVEN** el evento 7 publicado
- **WHEN** se consulta dos veces seguidas sin cambios en el evento
- **THEN** las dos respuestas son iguales y tienen el mismo `version_evento`

### Requirement: Autorización de la consulta
La consulta de un evento SHALL requerir un token válido de identity con el rol `catalog:reader`
(tokens de servicio) o `admin`. Sin token SHALL responder 401 y con un token sin esos roles, 403.

#### Scenario: Sin token
- **WHEN** se consulta `GET /api/v1/eventos/7` sin token
- **THEN** responde 401

#### Scenario: Rol insuficiente
- **GIVEN** un token de un usuario con el rol `customer`
- **WHEN** se consulta `GET /api/v1/eventos/7`
- **THEN** responde 403

#### Scenario: Administrador
- **GIVEN** un token de un usuario con el rol `admin`
- **WHEN** se consulta `GET /api/v1/eventos/7` de un evento publicado
- **THEN** responde 200
