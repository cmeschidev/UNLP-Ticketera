## MODIFIED Requirements

### Requirement: Eventos de cambios de usuarios
Identity SHALL publicar en el stream de Redis `identity.usuario` `UsuarioRegistrado`, `RolAsignado`,
`RolRevocado`, `UsuarioDesactivado`, `UsuarioReactivado` y `ContrasenaRestablecida`, guardados en la misma
transacción que el cambio (outbox), con un tope aproximado de 10.000 mensajes en el stream. El payload
SHALL tener `event_id`, `event_type`, `version`, `occurred_at`, `request_id` y los datos del cambio, sin
email ni datos de credenciales.

#### Scenario: Evento de un rol asignado
- **WHEN** un admin asigna `event_owner` a un usuario sin solicitudes pendientes
- **THEN** se publica `RolAsignado` (versión 1) en `identity.usuario` con `user_id`, `rol`, `asignado_por` y el `request_id` del request, sin `solicitud_id`

#### Scenario: Evento de un registro
- **WHEN** una persona se registra
- **THEN** se publica `UsuarioRegistrado` con `user_id`, `nombre`, `roles` y `origen` `registro`, sin el email ni la contraseña

#### Scenario: Contraseña restablecida
- **WHEN** una persona restablece su contraseña
- **THEN** se publica `ContrasenaRestablecida` (versión 1) en `identity.usuario` con solo el `user_id` en los datos

#### Scenario: Cambio que falla
- **GIVEN** la transacción de una asignación de rol falla al confirmarse
- **WHEN** termina el request
- **THEN** el rol no cambia y no se publica ningún evento

#### Scenario: Redis caído al confirmar
- **GIVEN** Redis no responde
- **WHEN** un admin asigna un rol
- **THEN** la asignación responde 200 y el evento se publica cuando Redis vuelve a estar disponible

#### Scenario: Evento pendiente al desplegar
- **GIVEN** un `RolAsignado` registrado en el outbox con el stream `identity:events:usuario` y todavía sin publicar
- **WHEN** se migra la base y el relay lo publica
- **THEN** sale por `identity.usuario`

## ADDED Requirements

### Requirement: Origen y solicitud en los eventos de usuarios
`UsuarioRegistrado` SHALL llevar `origen`: `registro` cuando la cuenta la crea la persona y `sistema`
cuando la crea identity al arrancar (admin inicial y usuarios demo). `RolAsignado` y `RolRevocado` SHALL
llevar `solicitud_id` cuando el cambio cierra una solicitud de rol (su aprobación, o la asignación
directa del rol pedido), incluido el `customer` que se quita, y SHALL NOT llevarlo en los demás cambios.
Los dos campos son aditivos y los eventos siguen en la versión 1.

#### Scenario: Registro hecho por el sistema
- **WHEN** identity crea el admin inicial o un usuario demo al arrancar
- **THEN** su `UsuarioRegistrado` tiene `origen` `sistema`

#### Scenario: Roles que cierran una solicitud
- **GIVEN** un usuario `customer` con una solicitud pendiente de `event_owner`
- **WHEN** un admin la aprueba, o le asigna `event_owner` directamente
- **THEN** `RolAsignado` de `event_owner` y `RolRevocado` de `customer` llevan el `solicitud_id` de esa solicitud
