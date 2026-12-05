# notifications/delivery Specification

## Purpose

Define cómo notifications entrega una notificación: a quién (resolviendo el email vigente), con qué
texto (plantillas), por qué canal (email), qué hace cuando algo falla (reintentos, estado fallido,
resiliencia) y cómo queda registrado y se consulta cada envío.

## Requirements

### Requirement: Destinatario resuelto en identity
Para las notificaciones generadas por eventos, el servicio SHALL obtener el email vigente del
`user_id` con `GET /api/v1/usuarios/{user_id}/contacto` de identity, autenticado con su token de
servicio (cliente `notifications`), al momento de enviar. El email MUST NOT guardarse en el registro
del envío más allá del intento.

#### Scenario: Usuario provisional
- **GIVEN** una notificación pendiente para un usuario provisional de identity
- **WHEN** se entrega
- **THEN** el servicio obtiene su email de identity y el mail se envía a esa dirección

#### Scenario: Email cambiado
- **GIVEN** un usuario que cambió su email después del evento
- **WHEN** se entrega la notificación
- **THEN** se usa el email vigente que devuelve identity

#### Scenario: Usuario inexistente
- **WHEN** identity responde 404 para el `user_id`
- **THEN** la notificación queda `fallida` con el motivo `destinatario_inexistente`, sin reintentos

### Requirement: Entrega por email con plantillas
El servicio SHALL entregar las notificaciones por email a través de un servidor SMTP configurable,
con plantillas en español que llevan la marca tiketeAR, asunto y cuerpo en texto y HTML. Las
plantillas MUST NOT incluir contraseñas, tokens de acceso ni datos de pago; el único secreto
permitido es el link de un solo uso de `completar-registro`.

#### Scenario: Mail de cortesía
- **WHEN** se entrega una notificación `cortesia-emitida`
- **THEN** el mail tiene remitente tiketeAR, el asunto menciona el evento, y el cuerpo (texto y HTML) incluye el nombre y la fecha del evento y el enlace a completar el registro

#### Scenario: Bandeja simulada en el entorno local
- **GIVEN** el sistema levantado con `docker compose up`
- **WHEN** se envía cualquier notificación
- **THEN** el mail aparece en la bandeja web del servidor de mail simulado en `http://localhost:8025`

### Requirement: Reintentos y estado fallido
Una notificación por evento que no se pudo entregar por una falla transitoria (identity o el servidor
de mail no disponibles) SHALL reintentarse con backoff exponencial hasta un máximo configurable de
intentos; al agotarlos MUST quedar `fallida` con el último error. Una notificación que falla MUST NOT
demorar la entrega de las demás.

#### Scenario: Servidor de mail caído un rato
- **GIVEN** una notificación pendiente y el servidor de mail caído
- **WHEN** el servidor vuelve antes de agotar los intentos
- **THEN** la notificación se entrega en un reintento y queda `enviada` con la cantidad de intentos

#### Scenario: Falla persistente
- **GIVEN** el servidor de mail caído durante todos los intentos
- **WHEN** se agota el máximo de intentos
- **THEN** la notificación queda `fallida` con el último error y no se vuelve a intentar

#### Scenario: Una falla no frena al resto
- **GIVEN** una notificación cuyo destinatario no se puede resolver y otras pendientes válidas
- **WHEN** corre la entrega
- **THEN** las válidas se envían sin esperar a la que falla

#### Scenario: Dos procesos entregando
- **GIVEN** dos procesos del servicio con la misma notificación pendiente
- **WHEN** ambos corren la entrega a la vez
- **THEN** se envía un solo mail

### Requirement: Resiliencia ante dependencias
Las llamadas a identity y al servidor de mail SHALL tener timeout y un circuit breaker por
dependencia; con el circuito abierto las entregas se posponen al siguiente reintento sin llamar a la
dependencia. Si notifications no está disponible, los demás servicios MUST NOT verse afectados.

#### Scenario: identity caído
- **GIVEN** identity no responde
- **WHEN** se acumulan fallas al resolver destinatarios
- **THEN** el circuito hacia identity se abre, las notificaciones quedan pendientes para más tarde y se entregan cuando identity vuelve

#### Scenario: notifications detenido
- **GIVEN** el contenedor `notifications` detenido
- **WHEN** otros servicios publican eventos
- **THEN** los demás servicios siguen funcionando y, al volver notifications, los eventos se procesan

### Requirement: Registro y consulta de envíos
Cada notificación SHALL quedar registrada con su origen (evento con su `event_id`, o envío directo con
el cliente), el `user_id` destinatario, la plantilla, los parámetros no secretos, el estado
(`pendiente`, `enviada` o `fallida`), los intentos, el último error y las fechas. `GET /api/v1/envios`
(filtros por estado, plantilla y `user_id`, paginado) y `GET /api/v1/envios/{envio_id}` SHALL estar
disponibles solo para el rol `admin`.

#### Scenario: Consultar fallidos
- **GIVEN** un admin autenticado y notificaciones en distintos estados
- **WHEN** consulta `GET /api/v1/envios?estado=fallida`
- **THEN** recibe solo las fallidas, con su último error, ordenadas de la más reciente a la más antigua

#### Scenario: Usuario sin rol admin
- **WHEN** un usuario con rol `customer` consulta `GET /api/v1/envios`
- **THEN** responde 403

#### Scenario: Envío inexistente
- **WHEN** un admin consulta `GET /api/v1/envios/{envio_id}` con un id que no existe
- **THEN** responde 404

### Requirement: Página de envíos para el admin
La página `/envios` SHALL mostrar al admin los envíos recientes con su estado, plantilla, destinatario
(`user_id`), intentos y último error, con filtro por estado. Sin el rol `admin` MUST mostrar
"sin permiso".

#### Scenario: Admin revisa los envíos
- **GIVEN** un admin con sesión
- **WHEN** abre `http://localhost:3005/envios` y filtra por `fallida`
- **THEN** ve solo las notificaciones fallidas con su último error

#### Scenario: Usuario sin permiso
- **WHEN** un `customer` abre `/envios`
- **THEN** la página muestra "sin permiso" y no lista envíos
