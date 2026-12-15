## ADDED Requirements

### Requirement: Tope del stream de pagos
Payments SHALL publicar en el stream `payments.pago` con un tope aproximado de 10.000 mensajes
(`MAXLEN ~`). La fuente durable de cada evento SHALL seguir siendo el outbox de la base.

#### Scenario: Publicación con tope
- **WHEN** el relay del outbox publica un evento
- **THEN** lo agrega a `payments.pago` con un tope aproximado de 10.000 mensajes

#### Scenario: Eventos viejos recortados
- **GIVEN** el stream ya tiene más de 10.000 mensajes
- **WHEN** se publican más eventos
- **THEN** Redis descarta los más viejos y el outbox de la base los conserva
