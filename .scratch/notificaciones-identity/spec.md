# Spec: notificaciones de identity

Status: done

Etapa II, alcance adicional: no figura en `docs/requerimientos.pdf`. Completa la integración de identity
con el servicio de notificaciones (`.scratch/servicio-de-notificaciones/spec.md`), sin los avisos de
sales, que ya están hechos: el código de verificación del comprador invitado y la compra confirmada.

Surge de una entrevista con `/grill-me` del 2026-12-13. El aviso para completar el registro de un usuario
provisional (`completar-registro`) no entra: depende de las cortesías, que pasaron a la Etapa III.

## Problem Statement

Identity cambia cosas importantes de la cuenta de una persona y no le avisa nada:

- quien se registra no recibe ninguna bienvenida;
- quien pidió ser organizador no se entera de si lo aprobaron o lo rechazaron, salvo que vuelva a
  entrar y mire;
- un admin no sabe que tiene solicitudes de rol esperando, salvo que abra la página de solicitudes;
- si un admin le da o le saca un rol a alguien, o le desactiva la cuenta, la persona no lo sabe hasta
  que algo deja de funcionar.

Además, quien se olvida la contraseña no tiene forma de recuperarla: identity no tiene restablecimiento
de contraseña y la única salida es pedirle a un admin que haga algo a mano.

Notificaciones ya sabe mandar mails y ya tiene el cliente del endpoint de contacto de identity, pero
ese endpoint no existe, ningún evento de identity tiene reglas y no hay plantillas para estos avisos.

## Solution

Identity publica lo que pasa con las cuentas, como ya hace, y notificaciones reacciona a esos eventos con
avisos por email. Para eso:

- identity agrega el endpoint de contacto de un usuario y uno nuevo que lista los contactos de los
  admins;
- identity suma dos campos a eventos existentes, `origen` en `UsuarioRegistrado` y `solicitud_id` en
  `RolAsignado` y `RolRevocado`, para que notificaciones no mande avisos de más;
- notificaciones consume los streams de usuarios y de solicitudes de identity, con ocho plantillas del
  sistema.

La persona recibe:

- una bienvenida al registrarse;
- un aviso cuando aprueban o rechazan su solicitud de rol;
- un aviso cuando un admin le asigna o le saca un rol directamente;
- un aviso cuando le desactivan o reactivan la cuenta.

Los admins reciben un aviso por cada solicitud de rol nueva, con un link a la página de solicitudes.

Además, identity suma la recuperación de contraseña. En el login aparece "¿Olvidaste tu contraseña?".
La persona escribe su email y recibe un link de un solo uso que vence en 30 minutos. El link la lleva a
una página donde elige una contraseña nueva. Al guardarla se cierran todas sus sesiones, vuelve al
login y recibe un mail que confirma el cambio. La respuesta al pedido es siempre la misma, exista o no
la cuenta, así que no sirve para averiguar qué emails están registrados.

## User Stories

### Bienvenida

1. Como persona que se registra, quiero recibir un mail de bienvenida con mi nombre, para confirmar que
   la cuenta quedó creada con el email correcto.
2. Como persona que se registra, quiero que la bienvenida traiga un link a la cartelera de eventos,
   para empezar a buscar entradas enseguida.
3. Como persona que entra por primera vez con Google o Microsoft (cuando exista el login externo),
   quiero recibir la misma bienvenida, porque para mí también es un alta.
4. Como operador del entorno, quiero que los usuarios que crea el sistema (admin inicial y usuarios
   demo) no reciban bienvenida, para no llenar Mailpit de avisos que nadie pidió.
5. Como admin, quiero poder desactivar la plantilla de bienvenida, para cortarla durante una carga
   masiva (el cargador del dataset o el simulador, que registran usuarios por la API).

### Solicitudes de rol

6. Como admin, quiero recibir un mail cuando alguien pide un rol, con su nombre, su email, el rol, el
   servicio que lo pide y un link a la página de solicitudes, para resolverla sin estar mirando la
   página.
7. Como admin, quiero que cada admin reciba su propio mail, para que la solicitud no dependa de una
   sola persona.
8. Como admin con el rol `identity:admin` y sin `admin`, quiero recibir también esos mails, porque soy
   quien aprueba las solicitudes.
9. Como admin desactivado, no quiero recibir avisos de solicitudes.
10. Como persona que pidió un rol, quiero un mail cuando me lo aprueban, con el nombre legible del rol
    y la indicación de volver a iniciar sesión, para empezar a usarlo.
11. Como persona que pidió un rol, quiero un mail cuando me lo rechazan, para no quedarme esperando.
12. Como persona que pidió un rol, quiero recibir un solo mail cuando me lo aprueban, y no además uno
    por el rol asignado y otro por el rol `customer` que se me quita.
13. Como persona que crea o cancela su propia solicitud, no necesito un mail por algo que acabo de
    hacer yo.

### Cambios de roles y de cuenta

14. Como usuario, quiero un mail cuando un admin me asigna un rol directamente, para saber qué puedo
    hacer de nuevo.
15. Como usuario, quiero un mail cuando un admin me saca un rol, para entender por qué ya no veo una
    página.
16. Como usuario al que le aprobaron un rol de organizador, no quiero un mail que diga que me sacaron
    el rol `customer`, porque es una consecuencia automática y confunde.
17. Como usuario, quiero un mail cuando me desactivan la cuenta, para saber por qué no puedo entrar.
18. Como usuario, quiero un mail cuando me reactivan la cuenta, para saber que puedo volver a entrar.

### Recuperación de contraseña

19. Como persona que se olvidó la contraseña, quiero un link "¿Olvidaste tu contraseña?" en el login,
    para pedir una nueva sin hablar con nadie.
20. Como persona que se olvidó la contraseña, quiero escribir mi email y recibir un link para elegir
    una contraseña nueva.
21. Como persona que pidió el link, quiero que el mail diga que vence en 30 minutos y que lo ignore si
    no lo pedí, para no asustarme si me llega sin pedirlo.
22. Como persona que pide el link, quiero ver siempre el mismo mensaje, para no saber si un email está
    registrado (y que tampoco lo sepa un atacante).
23. Como persona que pidió el link dos veces, quiero que solo funcione el último, para que un mail
    viejo no sirva.
24. Como persona que usó el link, quiero que no funcione una segunda vez.
25. Como persona que abre un link vencido, usado o inválido, quiero un mensaje claro y la opción de
    pedir uno nuevo.
26. Como persona que elige la contraseña nueva, quiero las mismas reglas de contraseña que al
    registrarme.
27. Como persona que restableció la contraseña, quiero que se cierren todas mis sesiones abiertas, por
    si alguien más tenía acceso.
28. Como persona que restableció la contraseña, quiero volver al login con el mensaje "contraseña
    actualizada, iniciá sesión", sin entrar automáticamente.
29. Como usuario, quiero un mail que me avise que cambiaron mi contraseña, que diga que se cerraron mis
    sesiones y que hable con un admin si no fui yo.
30. Como persona con una cuenta creada con Google o Microsoft, quiero poder usar la recuperación para
    crearme una contraseña, sin que la respuesta revele cómo se creó la cuenta.
31. Como persona con la cuenta desactivada, si pido el link quiero ver el mismo mensaje que los demás,
    aunque no me llegue nada.
32. Como plataforma, quiero limitar los pedidos a 10 por minuto por IP, con 429 y `Retry-After`, para
    frenar a quien prueba emails en masa.
33. Como persona, quiero que un mismo email no reciba más de un link por minuto ni más de cinco por
    hora, para que nadie me llene la bandeja; los pedidos de más reciben la misma respuesta, sin mail.
34. Como persona, quiero que el pedido funcione aunque Redis esté caído, aunque en ese rato no haya
    límites.
35. Como persona, quiero que si notificaciones no responde el pedido no me deje un link vivo que nunca
    me llegó, y que pueda volver a pedirlo enseguida.

### Servicios y operación

36. Como servicio de notificaciones, quiero obtener el email y el nombre vigentes de un usuario por su
    `user_id`, para que el email no viaje por los streams.
37. Como servicio de notificaciones, quiero obtener el contacto aunque la cuenta esté desactivada, para
    poder avisarle justamente que la desactivaron.
38. Como servicio de notificaciones, quiero recibir 404 solo si el usuario no existe, para darlo como
    falla definitiva y no reintentar.
39. Como servicio de notificaciones, quiero listar los contactos de los admins activos con una sola
    llamada, para mandar un aviso a cada uno.
40. Como servicio de identity, quiero que los endpoints de contacto solo respondan a tokens de servicio
    con `identity:contact_reader`, para que ningún usuario pueda leer emails ajenos.
41. Como servicio de identity, quiero pedir el mail de recuperación con el envío directo de
    notificaciones, con el link como parámetro secreto, para que el token no quede en ningún evento ni
    en el registro de envíos.
42. Como servicio de notificaciones, quiero que un evento repetido no genere dos mails, y que el aviso
    a cada admin tenga su propia clave de idempotencia (`event_id` más `user_id`).
43. Como servicio de notificaciones, quiero tratar los eventos sin `origen` como del sistema y los
    eventos de rol sin `solicitud_id` como cambios directos de un admin, para no romper con eventos
    publicados antes del cambio.
44. Como admin, quiero ver estos avisos en `/envios`, con su plantilla y su estado, como los demás.
45. Como admin, quiero poder editar el texto de las ocho plantillas desde `/plantillas`, sin desplegar
    código.
46. Como operador, quiero que al levantar el compose desde cero los avisos lleguen a Mailpit sin pasos
    a mano.

## Implementation Decisions

Se implementa en dos changes de OpenSpec, en este orden:

1. `etapa2-identity-notificaciones`: lo que vive en identity.
2. `etapa2-notifications-avisos-identity`: lo que vive en notificaciones.

### Identity

- **Endpoint de contacto de un usuario:** `GET /api/v1/usuarios/{user_id}/contacto`, solo tokens de
  servicio con `identity:contact_reader`. Responde 200 con `{user_id, email, nombre,
  registro_pendiente}`, con el contrato que notificaciones ya espera.
  - Devuelve cualquier cuenta que exista, activa o no.
  - `registro_pendiente` es siempre `false` hasta que existan los usuarios provisionales (Etapa III).
  - 404 si el usuario no existe; 401 sin token y 403 sin el rol.
- **Endpoint de contactos por rol:** `GET /api/v1/usuarios/contactos?rol=admin`, con el mismo permiso.
  Devuelve la lista de contactos de las cuentas activas con `admin` o `identity:admin`. Por ahora solo
  acepta `rol=admin`; otro valor responde 422.
- **Campo `origen` en `UsuarioRegistrado`** (aditivo, sigue en v1): `registro` cuando la cuenta la crea
  la persona (registro por API o por página, y el futuro login externo) y `sistema` cuando la crea un
  caso de uso de semillas (admin inicial y usuarios demo).
- **Campo `solicitud_id` en `RolAsignado` y `RolRevocado`** (aditivo, opcional, sigue en v1): lo llevan
  los eventos que publica la aprobación de una solicitud, tanto el rol asignado como el `customer`
  revocado. Los cambios directos de un admin no lo llevan.
- **Evento nuevo `ContrasenaRestablecida` v1** en el stream de usuarios, con solo el `user_id`, por la
  misma outbox que los demás.
- **Pedido de recuperación:** `POST /api/v1/auth/password-reset` con el email.
  - Responde siempre 202 con el mismo mensaje, salvo el límite por IP.
  - Si la cuenta existe y está activa, genera un token aleatorio, guarda solo su hash con un
    vencimiento de 30 minutos y anula el token anterior de esa cuenta.
  - Pide a notificaciones el envío directo de la plantilla `recuperar-contrasena` por email, con el
    `user_id` como destinatario, el nombre y el link como parámetro secreto, y una clave de
    idempotencia propia del pedido.
  - Cuenta inexistente o desactivada: misma respuesta y no hace nada más.
- **Límites del pedido,** con el limitador de Redis que ya usa el login:
  - por IP: 10 por minuto; al pasarlo responde 429 con `Retry-After`;
  - por email: uno cada 60 segundos y hasta cinco por hora; al pasarlo responde el mismo 202 sin mandar
    nada;
  - si Redis no está, deja pasar el pedido y registra un warning.
- **Falla de notificaciones:** timeout de 3 segundos y un reintento. Si vuelve a fallar, anula el token
  recién creado, no cuenta el intento en el límite por email, registra un error y responde el mismo
  202.
- **Restablecimiento:** `POST /api/v1/auth/password-reset/confirm` con el token y la contraseña nueva,
  con la misma política de contraseñas que el registro. En una sola transacción:
  - valida que el token exista, no esté usado y no esté vencido;
  - cambia la contraseña;
  - marca el token como usado;
  - revoca todos los refresh tokens de la cuenta;
  - publica `ContrasenaRestablecida` en la outbox.

  Token inválido, usado o vencido responde un error único, sin decir cuál de los tres es.
- **Páginas de identity:**
  - en el login, el link "¿Olvidaste tu contraseña?" a una página donde se escribe el email y se ve
    siempre el mismo mensaje;
  - `/restablecer?token=...`, con la contraseña nueva y su confirmación; si el token no sirve, muestra
    el error y un link para pedir otro;
  - al terminar, redirige al login con el aviso "contraseña actualizada, iniciá sesión".
- **Cliente de notificaciones en identity:** usa el token de servicio de identity, que en el compose ya
  tiene `notifications:send`, y la URL interna de notificaciones por variable.
- **Cuentas del login externo:** cuando exista el login con Google y Microsoft (Etapa II, todavía sin
  spec en `.scratch/`), el alta usa `origen=registro`. La recuperación les crea una contraseña igual
  que a las demás.

### Notificaciones

- **Streams nuevos:** consume `identity.usuario` e `identity.solicitud_rol` (ADR-0004) con su grupo,
  como `sales.cortesia`. El grupo se crea desde `$`, así que no hay avisos por eventos viejos.
- **Reglas,** indexadas por tipo y versión:

  | Evento | Condición | Plantilla | Destinatario |
  |---|---|---|---|
  | `UsuarioRegistrado` | `origen=registro`; sin `origen` se toma como `sistema` | `bienvenida` | el usuario |
  | `ContrasenaRestablecida` | siempre | `contrasena-restablecida` | el usuario |
  | `SolicitudRolCreada` | siempre | `solicitud-rol-nueva` | cada admin activo |
  | `SolicitudRolAprobada` | siempre | `solicitud-rol-aprobada` | quien la pidió |
  | `SolicitudRolRechazada` | siempre | `solicitud-rol-rechazada` | quien la pidió |
  | `RolAsignado` | sin `solicitud_id` | `rol-actualizado` (`accion=asignado`) | el usuario |
  | `RolRevocado` | sin `solicitud_id` y rol distinto de `customer` | `rol-actualizado` (`accion=revocado`) | el usuario |
  | `UsuarioDesactivado` | siempre | `cuenta-estado` (`estado=desactivada`) | el usuario |
  | `UsuarioReactivado` | siempre | `cuenta-estado` (`estado=reactivada`) | el usuario |

  `SolicitudRolCancelada` no genera aviso.
- **Aviso a los admins:** la regla de `SolicitudRolCreada` pide la lista de contactos de admins y crea
  un envío por admin, con la clave `event_id` más `user_id`. El nombre y el email de quien pide salen
  del endpoint de contacto individual. Si la lista viene vacía, no se crea ningún envío y se registra
  un warning.
- **Ocho plantillas del sistema,** solo email, en español y con la marca tiketeAR, sembradas por
  migración sin pisar lo editado:
  - `bienvenida`: nombre y link a `/events`.
  - `recuperar-contrasena`: link secreto, aviso de los 30 minutos y "si no lo pediste, ignoralo".
  - `contrasena-restablecida`: se cerraron las sesiones; si no fuiste vos, hablá con un admin.
  - `solicitud-rol-nueva`: nombre y email de quien pide, rol, servicio y link a la página de solicitudes
    de identity.
  - `solicitud-rol-aprobada`: rol legible, "volvé a iniciar sesión" y link al login.
  - `solicitud-rol-rechazada`: rol legible, sin motivo (identity no lo guarda).
  - `rol-actualizado`: variable `accion` y rol legible.
  - `cuenta-estado`: variable `estado`.
- **Nombres legibles de los roles:** una tabla en el código de notificaciones, por ejemplo
  `event_owner` → "organizador de eventos". Un rol que no está en la tabla se muestra tal cual.
- **Links:** las URLs públicas de identity (login, solicitudes) y de catalog (`/events`) se configuran
  por variable, con los valores del compose por defecto.
- **Directorio de identity:** el puerto de contactos suma la consulta de admins. Las fallas de identity
  se reintentan como las demás; el 404 sigue siendo `destinatario_inexistente`.

## Testing Decisions

- **Qué es un buen test:** prueba lo que se ve desde afuera de cada servicio y no los detalles internos.
  - En identity: respuestas de la API y de las páginas, eventos en la outbox y pedidos al puerto de
    notificaciones.
  - En notificaciones: los envíos que crea cada evento, con su plantilla, destinatario y estado.
- **Seam 1, casos de uso de identity con fakes,** como los tests unitarios de cuentas, sesiones y
  solicitudes (y sus fakes de repositorios y de outbox). Un fake del envío directo registra los pedidos
  y puede fallar. Cubren:
  - la respuesta igual para cuenta activa, desactivada e inexistente;
  - el token de un solo uso, el vencimiento a los 30 minutos y que el nuevo anula al anterior;
  - los límites por IP y por email, y el paso libre sin Redis;
  - la falla de notificaciones: un reintento, token anulado, intento no contado y 202;
  - el restablecimiento: contraseña cambiada, sesiones revocadas y `ContrasenaRestablecida` publicado;
  - `origen` en el registro y en las semillas;
  - `solicitud_id` en los eventos de la aprobación y su ausencia en los cambios directos.
- **Seam 1b, API de identity contra PostgreSQL,** como los tests de integración de usuarios y de auth:
  - el contacto individual con cuenta activa, desactivada e inexistente, sin token y sin rol;
  - los contactos de admins, que incluyen `identity:admin` y excluyen desactivados;
  - el pedido y la confirmación de la recuperación por la API.
- **Seam 1c, páginas de identity,** como los tests de páginas existentes: el link en el login, el
  formulario del pedido, el restablecimiento con token inválido y la redirección con el aviso.
- **Seam 2, reglas de notificaciones,** como los tests de eventos y de casos de uso que ya cubren
  `sales.cortesia`, con fakes del directorio (individual y de admins) y del canal:
  - cada fila de la tabla de reglas, con su plantilla y destinatario;
  - lo que no genera aviso: `origen=sistema` o ausente, roles con `solicitud_id`, la revocación de
    `customer` y la cancelación;
  - un envío por admin y ninguno con la lista vacía;
  - que un evento duplicado no genera envíos de más;
  - el render de las ocho plantillas con sus variables y los nombres legibles de los roles.
- **Seam 2b, consumidor con Redis real,** como el test del consumidor: lee los dos streams nuevos.
- **Verificación con Docker,** desde una copia limpia con Mailpit:
  - registrarse hace llegar la bienvenida;
  - "¿Olvidaste tu contraseña?" manda el link, el link permite restablecerla y llega el aviso de cambio;
  - una solicitud de organizador avisa al admin, y aprobarla manda un solo mail.

## Out of Scope

- Verificación del email al registrarse.
- El aviso `completar-registro` para usuarios provisionales: va con las cortesías, en la Etapa III.
- Avisos por SMS: identity no guarda teléfonos.
- Motivo del rechazo de una solicitud: identity no lo guarda.
- Avisos al crear o cancelar la propia solicitud.
- Cambio de contraseña con la sesión iniciada (sabiendo la actual) y cambio de email.
- Avisos por inicios de sesión sospechosos o desde dispositivos nuevos.
- Preferencias de notificación y baja de los avisos: siguen siendo transaccionales.
- Los avisos de sales, que ya están hechos.

## Further Notes

- Los campos nuevos son aditivos y los eventos siguen en v1: los consumidores actuales los ignoran.
- El cargador del dataset y el simulador registran usuarios por la API, así que generan bienvenidas. Si
  molestan en una carga grande, se desactiva la plantilla `bienvenida` desde `/plantillas`.
- Esta spec deja hecha la parte de identity que pide `.scratch/servicio-de-notificaciones/spec.md`
  (el endpoint de contacto). La llamada al envío directo para el link de registro queda para las
  cortesías; la recuperación de contraseña es el primer uso real de identity.

## Comments
- 2026-12-15 (cierre de la Etapa II): hecho con `etapa2-identity-notificaciones` y
  `etapa2-notifications-avisos-identity`, archivados el 2026-12-13.
