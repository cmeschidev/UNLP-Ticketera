# Proposal

## Why

tiketeAR no tiene forma de avisarle nada a una persona: un invitado no se entera de que tiene una
cortesía y quien obtiene una entrada con solo su email no puede recibir el link para completar su
registro. Si cada servicio mandara sus propios mails, todos tendrían que conocer plantillas,
canales y emails de los usuarios, y los secretos de los links de seguridad quedarían dispersos. Se
adelanta a la Etapa I para que las funcionalidades que dependen de avisos (usuarios provisionales,
cortesías) encuentren el servicio listo. Parte de la spec `.scratch/servicio-de-notificaciones/spec.md`.

**Etapa:** I (Core), como quinto microservicio (N = 5). Es alcance adicional: no figura entre los
desafíos de `docs/requerimientos.pdf`, pero se apoya en los requisitos técnicos de la Etapa I que sí
figuran (arquitectura de microservicios con comunicación sync/async, manejo de fallos parciales y
consistencia eventual, bitácora de solicitudes HTTP) y deja la base para avisos de la compra de
tickets.

## What Changes

- **Microservicio nuevo `notifications`** (`services/notifications/`): interfaz en `:3005`, API en
  `:8005`, schema `notifications` en PostgreSQL, el esqueleto común de los servicios (health,
  OpenAPI, sesión de identity, assets compartidos, bitácora HTTP) y su contenedor en el
  `docker-compose.yml`.
- **Notificaciones por eventos de dominio:** consume Redis Streams con grupos de consumidores, de a
  una vez por `event_id` aunque el mensaje se entregue varias veces. Primera regla: el evento
  `sales.cortesia.emitida` genera el aviso "tenés una entrada de cortesía" con el enlace para
  completar el registro. El contrato del evento se define acá; lo publicará sales en un change de la
  Etapa II.
- **Envío directo para mensajes con secretos:** `POST /api/v1/envios`, solo para tokens de servicio
  con el rol `notifications:send` y con `Idempotency-Key`. Envía en el momento y responde si se
  envió; el contenido secreto (el link de un solo uso) no se guarda en claro. Primer cliente:
  identity, para el link de completar el registro (lo conecta un change de identity aparte).
- **Entrega por email:** detrás de un puerto de envío; en el compose, un servidor de mail simulado
  (Mailpit) con bandeja web. Para las notificaciones por eventos, el email vigente se le pide a
  identity por `user_id` con un token de servicio. Reintentos con backoff y, después de N intentos,
  estado "fallida" sin bloquear las demás. Timeouts y circuit breaker hacia identity y el servidor
  de mail.
- **Registro de envíos y consulta para el admin:** cada notificación queda registrada (origen,
  destinatario, plantilla, intentos, estado y fechas); el admin consulta envíos y fallidos por la API
  y en la página `/envios`.
- **Plantillas** en español con la marca tiketeAR, sin contraseñas, tokens de acceso ni datos de
  pago.
- **Compose:** contenedores `notifications` y `mailpit` (bandeja en `:8025`), `notifications` en
  `SERVICES` de `db-init`, y en identity el cliente de servicio `notifications` (para pedir
  contactos) y el cliente `identity` con el rol `notifications:send` (lo usará identity).
- **Sin preferencias de notificación** en esta versión: todo es transaccional.

## Capabilities

### New Capabilities

- `notifications/service-base`: el esqueleto común del microservicio (contenedor, puertos, schema,
  health, OpenAPI, sesión de identity y assets compartidos), igual que los demás servicios.
- `notifications/event-notifications`: el consumo de eventos de dominio (grupos de consumidores,
  idempotencia por `event_id`, retomar lo pendiente) y las reglas que convierten eventos en
  notificaciones, empezando por `sales.cortesia.emitida`.
- `notifications/direct-send`: el envío directo pedido por otro servicio con un token de servicio,
  para mensajes con secretos.
- `notifications/delivery`: cómo se entrega una notificación (resolución del destinatario,
  plantillas, canal email, reintentos, estado fallido, resiliencia) y el registro y la consulta de
  envíos.

### Modified Capabilities

(ninguna: los cambios de identity, el endpoint `user_id` → email y la llamada a `POST /api/v1/envios`,
van en un change propio de identity).

## Impact

- **Código nuevo:** `services/notifications/` (proyecto uv del workspace, capas DDD, tests unitarios y
  de integración, Dockerfile y `entrypoint.sh`). Reutiliza `ticketera-auth` (validación de JWT y
  `ServiceTokenProvider`), `ticketera-logging` y `ticketera-assets`. Usa `tenacity` y `pybreaker`
  como payments; el envío SMTP usa la biblioteca estándar.
- **Archivos compartidos:** `docker-compose.yml`, `.env.example`, `README.md` (servicio, puertos y
  verificación), `uv.lock`.
- **Otros servicios:** sin cambios de código. Dependencias para el funcionamiento completo, en changes
  aparte: identity (endpoint `user_id` → email y llamada a `POST /api/v1/envios`) y sales (publicar
  `sales.cortesia.emitida`, Etapa II). Hasta entonces, el envío directo funciona y el consumo de
  eventos queda probado con fakes; en Docker, un evento de cortesía no puede resolver el destinatario y
  termina en "fallida".
- **Etapa I:** suma un servicio antes del tag `etapa-1`; el cierre de la etapa tiene que incluirlo en
  la verificación desde un clon limpio.
- **Rollback:** revertir el merge del change en `service/notifications` (o en `dev`). Como ningún
  servicio depende todavía de notifications, quitarlo no rompe nada: se borran sus contenedores
  (`notifications` y `mailpit`), su schema (o se deja sin uso) y las variables del compose. Los
  clientes de servicio agregados a identity quedan sin uso y se pueden quitar de `SERVICE_CLIENTS`.
