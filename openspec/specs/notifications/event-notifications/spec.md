# notifications/event-notifications Specification

## Purpose

Define cómo notifications convierte los eventos de dominio que publican los demás servicios en
notificaciones para las personas: qué streams consume, cómo garantiza que cada evento genere su
aviso una sola vez aunque se entregue varias veces, y qué regla aplica a cada tipo de evento.

## Requirements

### Requirement: Consumo con grupo de consumidores
El servicio SHALL leer los streams de Redis de los eventos que tienen una regla con el grupo de
consumidores `notifications`, crear el grupo si no existe y confirmar cada mensaje recién después de
registrar su resultado. Los productores MUST NOT necesitar cambios para que se consuman sus eventos.

#### Scenario: Evento con regla
- **GIVEN** el servicio corriendo con `NOTIFICATIONS_CONSUMIR_ETAPA_III=true` y un mensaje `sales.cortesia.emitida` válido publicado en el stream `sales.cortesia`
- **WHEN** el consumidor lo lee
- **THEN** se registra una notificación pendiente para el destinatario del evento y el mensaje queda confirmado en el grupo

#### Scenario: Stream o grupo inexistentes al arrancar
- **GIVEN** Redis sin el stream `sales.cortesia` ni el grupo `notifications`, con `NOTIFICATIONS_CONSUMIR_ETAPA_III=true`
- **WHEN** arranca el servicio
- **THEN** crea el grupo (y el stream vacío) sin error y queda esperando mensajes

#### Scenario: Redis no disponible
- **GIVEN** Redis deja de responder
- **WHEN** el consumidor intenta leer
- **THEN** reintenta con backoff sin terminar el proceso, `/health/ready` informa `"redis": false`, y al volver Redis sigue leyendo desde lo pendiente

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

### Requirement: Retomar lo pendiente
Al arrancar, y periódicamente, el servicio SHALL reclamar los mensajes del grupo que quedaron sin
confirmar por más de un tiempo configurable y procesarlos, para que un evento leído por un consumidor
que se cayó no se pierda.

#### Scenario: Reinicio con mensajes sin confirmar
- **GIVEN** mensajes leídos y no confirmados por un consumidor que se detuvo
- **WHEN** el servicio vuelve a arrancar
- **THEN** procesa esos mensajes y cada uno genera su notificación una sola vez

### Requirement: Mensajes inválidos o sin regla
Un mensaje cuyo envoltorio no es válido (falta `event_id`, `event_type`, `version` o `data`, o su
`version` no es soportada) o cuyo `event_type` no tiene regla SHALL confirmarse sin generar una
notificación, registrando en el log el motivo, para que no bloquee al resto.

#### Scenario: Envoltorio inválido
- **WHEN** llega un mensaje sin `event_id`
- **THEN** se confirma, no se crea notificación y el log registra `evento_invalido` con el stream y el id del mensaje

#### Scenario: Versión no soportada
- **WHEN** llega un `sales.cortesia.emitida` con `version` 2
- **THEN** se confirma sin notificación y el log registra `version_no_soportada`

### Requirement: Aviso de cortesía emitida
El evento `sales.cortesia.emitida` (versión 1) SHALL generar una notificación con la plantilla
`cortesia-emitida` para el `user_id` destinatario del evento, con el nombre y la fecha del evento y
un enlace a la página de identity donde la persona completa su registro. El aviso MUST NOT incluir
tokens ni otros secretos.

#### Scenario: Cortesía para un invitado
- **GIVEN** un `sales.cortesia.emitida` con `data` que incluye `entrada_id`, `evento_id`, `evento_nombre`, `inicio_evento` y `user_id` del invitado
- **WHEN** se procesa
- **THEN** se registra una notificación `cortesia-emitida` para ese `user_id`, y el mail entregado menciona el evento y su fecha y enlaza a la página de completar registro de identity

#### Scenario: Datos incompletos
- **WHEN** llega un `sales.cortesia.emitida` sin `user_id` en `data`
- **THEN** se confirma sin notificación y el log registra `evento_invalido` con el motivo

### Requirement: Streams de una etapa posterior
Los streams cuyo productor llega en la Etapa III (hoy, `sales.cortesia`) MUST NOT crearse ni leerse
salvo con `NOTIFICATIONS_CONSUMIR_ETAPA_III=true`, apagada por defecto.

#### Scenario: Streams de la Etapa III apagados
- **GIVEN** `NOTIFICATIONS_CONSUMIR_ETAPA_III` sin definir
- **WHEN** arranca el servicio
- **THEN** no crea el stream `sales.cortesia` ni su grupo, y el consumidor espera sin consultar Redis

#### Scenario: Prueba manual de la Etapa III
- **GIVEN** `NOTIFICATIONS_CONSUMIR_ETAPA_III=true`
- **WHEN** arranca el servicio
- **THEN** crea el grupo en `sales.cortesia` y procesa sus eventos

### Requirement: Limpieza de consumidores
Al crear los grupos, el servicio SHALL borrar los consumidores de otros procesos que no tienen
mensajes pendientes y no leen hace al menos `NOTIFICATIONS_RECLAMO_SEGUNDOS`. Un consumidor con
pendientes MUST conservarse.

#### Scenario: Consumidores de reinicios anteriores
- **GIVEN** en el grupo un consumidor `host-1` sin pendientes, inactivo desde hace más de `NOTIFICATIONS_RECLAMO_SEGUNDOS`, y otro `host-2` con un mensaje pendiente
- **WHEN** arranca un proceso nuevo del servicio
- **THEN** `host-1` se borra del grupo y `host-2` se conserva para que su mensaje se reclame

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
