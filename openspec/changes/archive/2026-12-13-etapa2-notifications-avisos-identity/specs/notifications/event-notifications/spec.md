## MODIFIED Requirements

### Requirement: Una notificación por evento
Cada `event_id` SHALL generar a lo sumo una notificación por destinatario, aunque el mensaje se
entregue varias veces o lo procesen dos consumidores del grupo. Las notificaciones de un mismo evento
MUST registrarse en una sola transacción: quedan todas o ninguna.

#### Scenario: Mensaje duplicado
- **GIVEN** un evento `sales.cortesia.emitida` ya procesado
- **WHEN** llega otro mensaje con el mismo `event_id`
- **THEN** no se crea otra notificación y el mensaje se confirma igual

#### Scenario: Dos consumidores con el mismo evento
- **GIVEN** dos procesos del servicio en el grupo `notifications`
- **WHEN** ambos procesan a la vez mensajes con el mismo `event_id` (por ejemplo, uno reclamado por inactividad)
- **THEN** queda una sola notificación registrada y se envía un solo mail

#### Scenario: Caída antes de confirmar
- **GIVEN** un consumidor que registró la notificación pero se cayó antes de confirmar el mensaje
- **WHEN** el mensaje se vuelve a entregar
- **THEN** se detecta el `event_id` ya procesado, no se duplica la notificación y el mensaje se confirma

#### Scenario: Evento con varios destinatarios
- **GIVEN** un `SolicitudRolCreada` con dos admins activos
- **WHEN** se procesa
- **THEN** se registran dos notificaciones, una por admin, con el mismo `event_id`

#### Scenario: Evento con varios destinatarios repetido a la vez
- **GIVEN** dos consumidores que procesan a la vez el mismo `SolicitudRolCreada` con dos admins
- **WHEN** terminan los dos
- **THEN** quedan exactamente dos notificaciones y cada admin recibe un solo mail

## ADDED Requirements

### Requirement: Consumo de los streams de identity
El servicio SHALL leer siempre, sin depender de `NOTIFICATIONS_CONSUMIR_ETAPA_III`, los streams
`identity.usuario` e `identity.solicitud_rol` con el grupo `notifications`. Si el grupo no existe, SHALL
crearlo desde el final del stream, sin generar avisos por eventos publicados antes.

#### Scenario: Primer arranque con eventos viejos
- **GIVEN** `identity.usuario` con eventos publicados y sin el grupo `notifications`
- **WHEN** arranca el servicio
- **THEN** crea el grupo, no genera avisos por esos eventos y procesa los que llegan después

#### Scenario: Evento de identity con regla
- **GIVEN** el servicio corriendo
- **WHEN** identity publica un `UsuarioRegistrado` de una persona que se registra
- **THEN** se registra la notificación de bienvenida y el mensaje queda confirmado en el grupo

#### Scenario: Evento de identity sin aviso
- **WHEN** llega un `SolicitudRolCancelada`
- **THEN** se confirma sin notificación
