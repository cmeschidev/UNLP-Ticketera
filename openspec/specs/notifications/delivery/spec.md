# notifications/delivery Specification

## Purpose

Define cómo notifications entrega una notificación: a quién (resolviendo el email vigente), con qué
texto (plantillas), por qué canal (email), qué hace cuando algo falla (reintentos, estado fallido,
resiliencia) y cómo queda registrado y se consulta cada envío.

## Requirements

### Requirement: Destinatario resuelto en identity
Para los envíos generados por eventos, el servicio SHALL obtener el email vigente del `user_id` con
`GET /api/v1/users/{user_id}/contact` de identity, autenticado con su token de servicio (cliente
`notifications`), al momento de enviar. Ese email MUST NOT guardarse en el registro del envío más allá
del intento. Los envíos directos usan el email o el teléfono que trae el pedido, sin consultar a
identity.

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

#### Scenario: Envío directo sin consultar a identity
- **GIVEN** identity detenido
- **WHEN** se entrega un envío directo con el email en el pedido
- **THEN** el mail se envía a ese email sin llamar a identity

#### Scenario: Ruta de contacto de identity
- **WHEN** se entrega una notificación generada por un evento para un `user_id`
- **THEN** el servicio pide `GET /api/v1/users/{user_id}/contact` a identity con su token de servicio y usa el `email` de la respuesta

### Requirement: Entrega por email con plantillas
El servicio SHALL entregar los envíos de canal `email` a través de un servidor SMTP configurable. Usa
la variante `email` de la plantilla de la base (asunto, HTML dentro del layout de tiketeAR y texto),
en la versión vigente al entregar, y registra esa versión. Las plantillas MUST NOT incluir contraseñas,
tokens de acceso ni datos de pago, salvo los parámetros que declaran secretos.

#### Scenario: Mail de cortesía
- **WHEN** se entrega una notificación `cortesia-emitida`
- **THEN** el mail tiene remitente tiketeAR, el asunto menciona el evento, y el cuerpo (texto y HTML) incluye el nombre y la fecha del evento y el enlace a completar el registro

#### Scenario: Bandeja simulada en el entorno local
- **GIVEN** el sistema levantado con `docker compose up`
- **WHEN** se envía cualquier notificación por email
- **THEN** el mail aparece en la bandeja web del servidor de mail simulado en `http://localhost:8025`

#### Scenario: Plantilla modificada antes de entregar
- **GIVEN** un envío pendiente de una plantilla en la versión 1
- **WHEN** un admin la pasa a la versión 2 antes de la entrega
- **THEN** el mensaje sale con la versión 2 y el registro guarda `plantilla_version` 2

#### Scenario: Plantilla que ya no se puede renderizar
- **GIVEN** un envío pendiente cuya plantilla se desactivó o ya no acepta sus parámetros
- **WHEN** se intenta entregar
- **THEN** queda `fallida` con el motivo `plantilla_invalida`, sin reintentos

### Requirement: Reintentos y estado fallido
Un envío, directo o por evento y de cualquier canal, que no se pudo entregar por una falla transitoria
SHALL reintentarse con backoff exponencial hasta un máximo configurable de intentos. Son fallas
transitorias que identity, el servidor de mail o el gateway SMS no estén disponibles. Al agotar los
intentos MUST quedar `fallida` con el último error. Un envío que falla MUST NOT demorar a los demás.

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
- **WHEN** ambos corren la entrega a la vez, por ejemplo porque los dos recibieron el mismo aviso de encolado
- **THEN** se envía un solo mensaje

#### Scenario: Envío directo con el canal caído
- **GIVEN** un envío directo por SMS y el gateway caído
- **WHEN** el gateway vuelve antes de agotar los intentos
- **THEN** el SMS se entrega en un reintento y queda `enviada`

### Requirement: Resiliencia ante dependencias
Las llamadas a identity, al servidor de mail y al gateway SMS SHALL tener timeout y un circuit breaker
por dependencia. Con el circuito abierto, las entregas se posponen al siguiente reintento sin llamar a
la dependencia. Si notifications no está disponible, los demás servicios MUST NOT verse afectados.

#### Scenario: identity caído
- **GIVEN** identity no responde
- **WHEN** se acumulan fallas al resolver destinatarios
- **THEN** el circuito hacia identity se abre, las notificaciones quedan pendientes para más tarde y se entregan cuando identity vuelve

#### Scenario: notifications detenido
- **GIVEN** el contenedor `notifications` detenido
- **WHEN** otros servicios publican eventos
- **THEN** los demás servicios siguen funcionando y, al volver notifications, los eventos se procesan

#### Scenario: Un canal caído no frena al otro
- **GIVEN** el gateway SMS caído con el circuito abierto
- **WHEN** hay envíos pendientes por SMS y por email
- **THEN** los de email se entregan y los de SMS quedan pendientes para más tarde

### Requirement: Registro y consulta de envíos
Cada envío SHALL quedar registrado con:
- su origen: evento con su `event_id`, o envío directo con el cliente;
- el canal, el `user_id` y el destinatario del canal;
- la plantilla y su versión;
- los parámetros, con los secretos redactados;
- el estado (`pendiente`, `enviada` o `fallida`), intentos, último error y fechas.

`GET /api/v1/envios` (filtros por estado, canal, plantilla y `user_id`, paginado) y
`GET /api/v1/envios/{envio_id}` SHALL estar disponibles solo para el rol `admin`.

#### Scenario: Consultar fallidos
- **GIVEN** un admin autenticado y notificaciones en distintos estados
- **WHEN** consulta `GET /api/v1/envios?estado=fallida`
- **THEN** recibe solo las fallidas, con su último error, ordenadas de la más reciente a la más antigua

#### Scenario: Filtrar por canal
- **GIVEN** envíos por email y por SMS
- **WHEN** un admin consulta `GET /api/v1/envios?canal=sms`
- **THEN** recibe solo los envíos por SMS, con su teléfono de destino

#### Scenario: Usuario sin rol admin
- **WHEN** un usuario con rol `customer` consulta `GET /api/v1/envios`
- **THEN** responde 403

#### Scenario: Envío inexistente
- **WHEN** un admin consulta `GET /api/v1/envios/{envio_id}` con un id que no existe
- **THEN** responde 404

### Requirement: Página de envíos para el admin
La página `/envios` SHALL mostrar al admin los envíos recientes con su estado, canal, plantilla,
destinatario (`user_id` y destino del canal), intentos y último error, con filtros por estado y canal,
y un botón "Plantillas" que lleva a `/plantillas`. Sin el rol `admin` MUST mostrar "sin permiso".

#### Scenario: Admin revisa los envíos
- **GIVEN** un admin con sesión
- **WHEN** abre `http://localhost:3005/envios` y filtra por `fallida`
- **THEN** ve solo las notificaciones fallidas con su último error y su canal

#### Scenario: Admin va a las plantillas
- **GIVEN** un admin con sesión en `/envios`
- **WHEN** hace clic en "Plantillas"
- **THEN** llega a `/plantillas` con la lista de plantillas disponibles

#### Scenario: Usuario sin permiso
- **WHEN** un `customer` abre `/envios`
- **THEN** la página muestra "sin permiso" y no lista envíos

### Requirement: Cola durable con aviso de encolado
Todo envío, directo o generado por un evento, SHALL quedar en la cola durable de la base como
`pendiente` antes de entregarse. Después de confirmar la transacción, el servicio SHALL publicar un
aviso en el stream interno de Redis `notifications:cola` para que un worker entregue sin esperar el
próximo ciclo. Si Redis falla, el envío MUST quedar encolado igual, y el worker MUST seguir
entregando por sondeo periódico.

#### Scenario: Entrega inmediata
- **GIVEN** el worker esperando, con Redis disponible
- **WHEN** se encola un envío directo
- **THEN** el envío se intenta en menos de 2 segundos, sin esperar el intervalo de sondeo

#### Scenario: Redis caído al encolar
- **GIVEN** Redis detenido
- **WHEN** un servicio pide un envío directo válido
- **THEN** responde 202, el envío queda `pendiente` y se entrega en el siguiente sondeo

#### Scenario: Reinicio con envíos pendientes
- **GIVEN** envíos `pendiente` en la base y el servicio detenido
- **WHEN** el servicio arranca
- **THEN** el worker los entrega sin necesidad de un aviso nuevo

### Requirement: Contactos de los admins en identity
Para los avisos a los admins, el servicio SHALL obtener la lista con
`GET /api/v1/users/contacts?role=admin` de identity, con su token de servicio y con el mismo timeout,
reintentos y circuit breaker que el contacto individual. Una respuesta que no es una lista de
contactos con email SHALL tratarse como falla transitoria.

#### Scenario: Lista de admins
- **GIVEN** identity con dos admins activos
- **WHEN** el servicio pide los contactos de los admins
- **THEN** recibe los dos `user_id` con su email y su nombre

#### Scenario: Identity no responde
- **GIVEN** identity no responde
- **WHEN** el servicio pide los contactos de los admins
- **THEN** reintenta y, si sigue fallando, informa una falla transitoria sin registrar avisos

#### Scenario: Respuesta inválida
- **WHEN** identity responde 200 con un cuerpo que no es una lista
- **THEN** se trata como falla transitoria
