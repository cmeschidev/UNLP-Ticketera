## MODIFIED Requirements

### Requirement: Eventos de cambios de usuarios
Identity SHALL publicar en el stream de Redis `identity.usuario` `UsuarioRegistrado`, `RolAsignado`,
`RolRevocado`, `UsuarioDesactivado` y `UsuarioReactivado`, guardados en la misma transacción que el
cambio (outbox), con un tope aproximado de 10.000 mensajes en el stream. El payload SHALL tener
`event_id`, `event_type`, `version`, `occurred_at`, `request_id` y los datos del cambio, sin email ni
datos de credenciales.

#### Scenario: Evento de un rol asignado
- **WHEN** un admin asigna `event_owner` a un usuario
- **THEN** se publica `RolAsignado` (versión 1) en `identity.usuario` con `user_id`, `rol`, `asignado_por` y el `request_id` del request

#### Scenario: Evento de un registro
- **WHEN** se registra un usuario
- **THEN** se publica `UsuarioRegistrado` con `user_id`, `nombre` y `roles`, sin el email ni la contraseña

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
