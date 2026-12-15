# Spec: servicio de notificaciones

Status: done

Etapa II, alcance adicional: no figura en `docs/requerimientos.pdf`. El servicio base se adelantó a la
Etapa I (`etapa1-notifications-service`). El 2026-12-09 lo amplió el change
`etapa2-notifications-cola-plantillas`, con la cola durable, las plantillas en la base, el canal SMS y el
envío directo con respuesta 202. Faltan las integraciones del lado de los otros servicios: el
endpoint de contacto y la llamada desde identity, y el evento de cortesías de sales.

Surge de una entrevista con `/grill-me` del 2026-11-22, actualizada el 2026-12-09. La necesita la spec
`.scratch/entradas-de-cortesia/spec.md`.

## Problem Statement

La plataforma no tiene forma de avisarle nada a una persona:

- un invitado no se entera de que el owner le regaló una entrada;
- quien obtuvo una entrada dando solo su email no recibe el link para completar su registro;
- nadie recibe confirmación de lo que pasó con sus entradas.

Si cada servicio mandara sus propios mensajes, cada uno tendría que conocer plantillas, canales y
contactos de los usuarios, y los secretos de los links de seguridad quedarían repartidos entre todos.
Además, cambiar el texto de un aviso no debería obligar a desplegar código, y un servidor de mail
caído no debería hacer perder ni demorar los pedidos de los demás servicios.

## Solution

Un microservicio, notificaciones, es el único que se comunica con las personas, por **email** y por
**SMS**. Recibe dos tipos de pedidos:

- los **eventos de dominio** que ya publican los demás servicios. Notificaciones decide qué avisar, a
  quién y con qué plantilla, sin que esos servicios sepan que existe;
- los **envíos directos** de servicios autorizados, para mensajes con secretos, como el link de un
  solo uso que pide identity.

Todo pedido se guarda primero en una **cola durable** y se entrega después: quien pide recibe enseguida
la confirmación de que quedó aceptado, y una caída del mail o del gateway SMS solo demora la entrega,
que se reintenta sola. Los secretos de un pedido se guardan cifrados mientras esperan y se borran al
terminar.

Los textos son **plantillas** que el admin edita desde un editor web, con vista previa, sin desplegar
código. Cada plantilla tiene una variante por canal y recibe sus variables desde el pedido. Los mails
llevan el logo de tiketeAR.

En el entorno local, los mails llegan a una bandeja simulada (Mailpit) y los SMS a un gateway simulado
del propio servicio, los dos visibles en el navegador. Cada envío queda registrado con su canal,
destinatario, plantilla y resultado.

## User Stories

1. Como invitado, quiero recibir un aviso cuando un owner me regala una entrada, para saber que tengo una invitación.
2. Como invitado sin registro completo, quiero que el aviso de cortesía me lleve a la página donde completo mi registro, para poder ver mi entrada.
3. Como persona con registro pendiente, quiero recibir el link para completar mi registro cuando lo pido, para verificar que el email es mío.
4. Como persona con registro pendiente, quiero que ese link me llegue en segundos, para completar el registro en el momento.
5. Como persona que pidió el link, quiero un mensaje claro si el pedido no se pudo aceptar, para saber que tengo que reintentar.
6. Como usuario, quiero que los avisos por evento lleguen al email que tengo hoy en mi cuenta, para no depender de un email viejo.
7. Como usuario, quiero recibir cada aviso una sola vez, para no llenarme de mensajes repetidos.
8. Como usuario, quiero que los mails tengan un texto claro y el logo de tiketeAR, para reconocerlos y no confundirlos con spam.
9. Como usuario, quiero que un aviso nunca incluya contraseñas, tokens de acceso ni datos de pago, para que mi cuenta no corra riesgo si alguien lee mi correo.
10. Como usuario, quiero poder recibir un aviso por SMS cuando el servicio que lo pide tiene mi teléfono, para enterarme aunque no mire el correo.
11. Como usuario, quiero que los SMS se identifiquen como de tiketeAR y sean cortos, para reconocerlos.
12. Como desarrollador, quiero ver en el entorno local los mails en una bandeja web y los SMS en otra, para probar los flujos sin mandar mensajes reales.
13. Como desarrollador, quiero inyectar fallas en el gateway SMS simulado, para probar los reintentos y el circuit breaker.
14. Como administrador, quiero un registro de cada notificación (qué, a quién, por qué canal, con qué plantilla y versión, cuándo y con qué resultado), para atender reclamos de "no me llegó".
15. Como administrador, quiero filtrar ese registro por estado y por canal, para encontrar rápido los envíos fallidos.
16. Como administrador, quiero que un envío fallido se reintente solo, para que una caída momentánea del servidor de mail o del gateway SMS no haga perder avisos.
17. Como administrador, quiero que un envío que falla repetidamente quede marcado como fallido para revisión, para que no se reintente para siempre.
18. Como administrador, quiero que un canal caído no frene al otro ni al resto de la cola, para que un problema puntual no trabe todos los avisos.
19. Como administrador, quiero que el servicio siga entregando los avisos pendientes después de reiniciarse, para no perder lo que llegó mientras estaba caído.
20. Como administrador, quiero que el servicio de notificaciones pueda caerse sin afectar ventas, pagos ni catálogo, para que un problema de mensajes no frene la plataforma.
21. Como administrador, quiero ver la lista de plantillas con sus canales, su estado y su versión, para saber qué mensajes manda la plataforma.
22. Como administrador, quiero llegar a las plantillas desde la página de envíos, para pasar del registro a editar un texto sin buscar la dirección.
23. Como administrador, quiero crear y editar plantillas desde un editor web, con variables declaradas y una variante por canal, para cambiar los textos sin desplegar código.
24. Como administrador, quiero una vista previa con datos de ejemplo y el logo, para ver cómo queda el mensaje antes de guardarlo.
25. Como administrador, quiero que el editor me muestre cada error junto a su campo (sintaxis, variable no declarada, SMS demasiado largo), para corregirlo enseguida.
26. Como administrador, quiero que, si otro admin guardó la misma plantilla mientras yo la editaba, el editor me avise y me deje elegir entre ver su versión o mantener la mía, para no pisar cambios sin darme cuenta.
27. Como administrador, quiero no perder lo que estaba escribiendo si la sesión vence, para retomarlo después de volver a entrar.
28. Como administrador, quiero desactivar y reactivar una plantilla, para dejar de usarla sin borrarla.
29. Como administrador, quiero que las plantillas que usan las reglas de eventos no se puedan desactivar ni perder las variables que esas reglas necesitan, para no romper los avisos automáticos.
30. Como administrador, quiero que cada envío guarde la versión de la plantilla con la que salió, para saber qué texto recibió cada persona aunque después se haya editado.
31. Como servicio de identity, quiero pedir el envío de un link de seguridad con una llamada autenticada, para que el token secreto no quede guardado en los eventos.
32. Como servicio de identity, quiero que el pedido se acepte enseguida aunque el servidor de mail esté caído, para no demorar a la persona que lo pidió.
33. Como servicio cliente, quiero reintentar un pedido con la misma clave de idempotencia sin generar un envío duplicado, para poder reintentar con seguridad ante un corte de red.
34. Como servicio cliente, quiero indicar el canal, el destinatario y un diccionario de variables para la plantilla, para que notificaciones arme el mensaje sin que yo conozca el texto.
35. Como servicio cliente, quiero que un pedido con una plantilla inexistente, un canal sin variante o variables inválidas se rechace al pedirlo, para enterarme del error en ese momento y no después.
36. Como servicio productor de eventos (sales, payments, catalog), quiero publicar mis eventos sin saber quién los consume, para no acoplarme a las notificaciones.
37. Como servicio de notificaciones, quiero obtener el email de un usuario a partir de su `user_id`, para que los eventos no tengan que transportar datos personales.
38. Como equipo, quiero sumar una notificación nueva con una regla y una plantilla, para no tocar los servicios que publican los eventos.
39. Como equipo, quiero que solo los servicios autorizados puedan pedir envíos directos, para que nadie use la plataforma para mandar mensajes arbitrarios.
40. Como equipo, quiero que el servicio corra en su propio contenedor con su schema, igual que los demás, para desplegarlo y reiniciarlo de forma independiente.

## Implementation Decisions

- **Servicio:** notificaciones, con su contenedor, su schema en PostgreSQL y su usuario de base. Tiene
  interfaz Reflex en el puerto 3005 y API en el 8005 bajo `/api/v1`, con `/health` y `/health/ready`.
- **Dueño de las notificaciones:** decide qué notificar, a quién, con qué plantilla y por qué canal a
  partir de los eventos que consume. Los productores no lo conocen y no cambian para sumar una
  notificación.
- **Cola durable:** la tabla de notificaciones es la cola, tanto para los eventos como para los envíos
  directos.
  - Después del commit se publica un aviso en un stream de Redis, recortado a unos mil avisos, que
    despierta al worker de entrega enseguida.
  - Sin Redis, el worker revisa la cola cada pocos segundos.
  - Las filas se toman con `FOR UPDATE SKIP LOCKED`, así que varios workers no entregan dos veces lo
    mismo.
  - La cola vive en PostgreSQL y no en Redis para que un pedido aceptado no se pierda si Redis se cae.
- **Consumo de eventos:** grupos de consumidores de Redis Streams, con entrega al menos una vez.
  Registra los `event_id` procesados y descarta los duplicados. Al reiniciar, retoma lo pendiente del
  grupo. Las reglas indexan por tipo y versión de evento. La primera es `sales.cortesia.emitida` v1,
  que genera el aviso `cortesia-emitida`.
- **Envío directo:** `POST /api/v1/envios`, solo para tokens de servicio con `notifications:send` y con
  un header `Idempotency-Key`.
  - **Cuerpo:** `plantilla`, `canal` (`email` o `sms`), `destinatario` (`user_id`, `email` o `telefono`
    en E.164) y un diccionario de `parametros`.
  - **Validación:** el pedido se valida renderizando la plantilla una vez. Responde **202** con el id del
    envío y su estado `pendiente`, sin esperar la entrega.
  - **Idempotencia:** la misma clave del mismo cliente con el mismo cuerpo devuelve la respuesta
    original; con otro cuerpo, 409.
  - **Errores de datos:** responden 422, con un error por campo.
  - **Primer cliente:** identity, con el link de un solo uso para completar el registro.
- **Secretos:** los parámetros que la plantilla declara secretos se guardan cifrados con Fernet mientras
  el envío está pendiente y se borran cuando queda `enviada` o `fallida`.
  - En el registro figuran como `[redactado]`.
  - La clave se configura por variable y admite varias claves para rotarla.
  - Un secreto que no se puede descifrar termina el envío como `secreto_ilegible`, sin reintentos.
  - Los secretos nunca pasan por los streams.
- **Destinatario:** en los envíos directos, el email o el teléfono llegan en el pedido. Los eventos
  traen solo el `user_id`, y notificaciones obtiene el email vigente de identity con un endpoint solo
  para tokens de servicio (`GET /api/v1/usuarios/{user_id}/contacto`, rol `identity:contact_reader`).
  Funciona igual para los usuarios provisionales. El email no viaja por los streams.
- **Contrato con identity:** el endpoint de contacto, que vive en identity, y la llamada de identity al
  envío directo. Los dos están pendientes del lado de identity: notificaciones ya tiene el cliente del
  endpoint y el endpoint de envío.
- **Canales:** email y SMS, cada uno detrás de su puerto y con su propio circuit breaker.
  - **Email:** SMTP con HTML y texto plano. El logo va embebido en el mensaje (CID), así que se ve sin
    descargar imágenes externas.
  - **SMS:** gateway HTTP. Los mensajes llevan el prefijo `tiketeAR: ` y tienen como máximo 480
    caracteres. Un 4xx del gateway es un rechazo definitivo; un 5xx o un timeout se reintenta.
  - **Entorno local:** Mailpit para el email y un gateway SMS simulado dentro del propio servicio, con
    bandeja web, fallas inyectables y números que no existen. El simulador se apaga por variable.
- **Plantillas en la base:**
  - **Estructura:** nombre en kebab-case, descripción, variables declaradas (requeridas o no, secretas o
    no), una variante de email (asunto, HTML y texto) o de SMS (texto), estado activa o inactiva,
    marca de sistema y versión.
  - **Renderizado:** con Jinja2 en sandbox, con escape de HTML y solo las variables declaradas.
  - **Administración:** el admin las gestiona por API (`/api/v1/plantillas`, con alta, modificación,
    baja lógica y vista previa) y desde un editor web en `/plantillas`, al que se llega con un botón
    desde `/envios`.
  - **Versión optimista:** guardar con una versión vieja responde 409. El editor ofrece ver la versión
    vigente o mantener lo escrito.
  - **Sesión vencida:** si la sesión vence, el borrador se recupera según la ADR-0001.
  - **Plantillas del sistema:** las siembra la migración sin pisar lo editado. No se pueden desactivar
    ni perder lo que usan las reglas.
  - **Contenido:** en español y con la marca tiketeAR. Nunca incluyen contraseñas, tokens de acceso ni
    datos de pago; el único secreto permitido es el link de un solo uso.
- **Registro de envíos:** cada notificación guarda su origen (evento o pedido directo), canal,
  destinatario (`user_id` y destino del canal), plantilla y versión, intentos, estado, último error y
  fechas. Se consulta por API y en `/envios`, con filtros por estado y canal.
- **Reintentos:** con backoff exponencial (30 s de base, 6 intentos por defecto, configurables) ante
  fallas del canal o de identity. Al agotarlos, el envío queda `fallido` para revisión, sin bloquear
  los demás.
- **Resiliencia:** timeouts y circuit breaker en las llamadas a identity, al SMTP y al gateway SMS.
  - Si notificaciones se cae, los demás servicios no se ven afectados: solo publican eventos o reciben
    un 503 de readiness y reintentan con la misma clave.
  - Lo pendiente se entrega al volver.
- **Sin preferencias:** no hay baja voluntaria ni preferencias en esta versión, porque todo es
  transaccional. Se suman cuando haya mensajes promocionales, por ejemplo de las recomendaciones.

## Testing Decisions

- **Qué es un buen test:** se prueba el comportamiento en los bordes del servicio, no los detalles
  internos.
  - Lo que entra: eventos en el stream, pedidos a la API y acciones en las páginas.
  - Lo que sale: mensajes en los puertos de canal, el registro de envíos y las respuestas de la API.
- **Seam 1, borde de notificaciones (principal).** Tests de integración con PostgreSQL y Redis en
  contenedores: publican eventos reales o llaman a la API, y verifican lo que capturan fakes de los
  puertos de canal. Identity se reemplaza por un fake HTTP. Cubren:
  - el aviso de cortesía;
  - el envío directo aceptado con 202 y entregado en segundos gracias al aviso, también sin Redis
    (sondeo);
  - que el secreto no queda en claro y se borra al terminar;
  - la idempotencia con la misma clave y con otro cuerpo;
  - que un evento duplicado produce un solo mensaje;
  - los reintentos con backoff y el estado fallido;
  - que se retoma lo pendiente después de reiniciar;
  - que un canal caído no frena al otro;
  - los rechazos sin token o sin rol;
  - el usuario inexistente en identity.
- **Seam 2, API de plantillas:** alta, modificación con versión, conflicto, baja lógica, protección de
  las plantillas del sistema, vista previa con el logo y errores por campo.
- **Seam 3, gateway SMS simulado:** bandeja, fallas inyectables, números inexistentes y apagado por
  variable, contra el canal SMS real del servicio.
- **Seam 4, páginas:** estados y handlers de `/envios`, `/plantillas` y el editor, sobre un objeto que
  imita el State de Reflex. Incluye el botón a plantillas, el conflicto de versión y el borrador tras
  la sesión vencida.
- **Seam 5, API de identity (pendiente):** el endpoint de contacto, con usuario completo, provisional,
  inexistente y sin el rol de servicio.
- **Verificación con Docker:** desde una copia limpia, crear una plantilla, enviar un email y un SMS,
  verlos en las bandejas, detener Mailpit y ver el reintento hasta que vuelve.
- **Prior art:**
  - los tests de integración de payments con la app servida y los gateways simulados por HTTP;
  - los helpers de `ticketera-auth` para tokens de servicio;
  - el circuit breaker de payments;
  - los tests de la página `/envios` de notifications, sobre un State imitado.

## Out of Scope

- Avisos dentro de la app y notificaciones push.
- Preferencias de notificación, baja voluntaria y mensajes promocionales.
- Envío de mails o SMS reales a internet: solo los simuladores del compose.
- Notificaciones de otros eventos que no sean las cortesías y el link de registro. Se suman después
  como reglas nuevas, por ejemplo la confirmación de compra o de transferencia.
- Reenvío manual de fallidos desde la interfaz: en esta versión solo se consultan.
- Historial de versiones de plantillas: se guarda la versión vigente y cada envío anota con cuál salió.

## Further Notes

- **Hecho:**
  - `etapa1-notifications-service`: servicio base, consumo de eventos, registro y página `/envios`.
  - `etapa2-notifications-cola-plantillas` (PRs #143, #144 y #146): cola durable, envío directo 202 con
    secretos cifrados, plantillas en la base con editor, canal SMS con simulador y logo en los mails.
- **Pendiente,** con changes `etapa2-` en los servicios dueños:
  - identity: el endpoint de contacto y la llamada al envío directo para el link de registro;
  - sales: la publicación de `sales.cortesia.emitida`, según la spec de cortesías.

  Hasta que exista el endpoint de contacto, los envíos por evento quedan pendientes y se reintentan.
  Los envíos directos que traen el email o el teléfono no lo necesitan.
- Cambia el diseño de la spec de cortesías, que ya está actualizada: identity no manda mails por su
  cuenta, sino que se los pide a notificaciones.

## Comments

- 2026-12-09: actualizada con lo que decidió e implementó `etapa2-notifications-cola-plantillas`.
  - Cola durable también para los envíos directos, que pasan a responder 202.
  - Secretos cifrados que se borran al terminar.
  - Plantillas en la base con API y editor.
  - Canal SMS con simulador y logo en los mails.

  Sigue `ready-for-agent` por las integraciones pendientes de identity y sales.

- 2026-12-13: sales ya usa el servicio por envío directo: el código de verificación del comprador
  invitado (`verificacion-email`) y la compra confirmada por mail y SMS (`compra-confirmada`). La
  publicación de `sales.cortesia.emitida` pasó a la Etapa III con las cortesías. Lo de identity (los
  endpoints de contacto, los avisos por sus eventos y la recuperación de contraseña) queda en
  `.scratch/notificaciones-identity/spec.md`.
- 2026-12-15 (cierre de la Etapa II): las integraciones de identity están hechas
  (`.scratch/notificaciones-identity/spec.md`). El aviso de cortesías va en la Etapa III, con
  `.scratch/entradas-de-cortesia/spec.md`.
