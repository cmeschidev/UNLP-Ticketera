## MODIFIED Requirements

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

## ADDED Requirements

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
