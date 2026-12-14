## MODIFIED Requirements

### Requirement: Eventos de solicitudes
Identity SHALL publicar por outbox `SolicitudRolCreada`, `SolicitudRolAprobada`, `SolicitudRolRechazada` y
`SolicitudRolCancelada` (versión 1) en el stream `identity.solicitud_rol`, con un tope aproximado de 10.000
mensajes, con id, usuario, rol, servicio, referencia y, si la hubo, quién decidió. MUST NOT incluir
resumen, link, email ni nombre.

#### Scenario: Contenido
- **WHEN** un admin aprueba una solicitud con referencia `tramite-7`
- **THEN** el evento tiene `solicitud_id`, `user_id`, `rol`, `servicio`, `referencia` y `decidida_por`, y no tiene resumen, link, email ni nombre

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** un admin rechaza una solicitud
- **THEN** se responde 200 y el evento se publica cuando Redis vuelve

#### Scenario: Stream de solicitudes
- **WHEN** un usuario crea una solicitud de rol
- **THEN** `SolicitudRolCreada` se publica en `identity.solicitud_rol`
