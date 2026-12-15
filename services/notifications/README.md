# notifications — Notificaciones

Microservicio N = 5 de tiketeAR: interfaz Reflex en `http://localhost:3005` y API en
`http://localhost:8005` (Swagger en `/docs`).

Es el único servicio que se comunica con las personas. Escucha los eventos de dominio de los demás
servicios y recibe pedidos directos de envío. Todo envío pasa por una **cola durable** y después se
entrega por **email** o **SMS** con una **plantilla** administrable: el servicio inyecta en ella las
variables que vienen en el pedido.

En local, los mails llegan a Mailpit (`http://localhost:8025`) y los SMS al gateway simulado del propio
servicio (`http://localhost:3005/fake-sms`).

## Contratos con otros servicios

| Contrato | Dirección | Tipo | Si falla |
|---|---|---|---|
| `sales.cortesia.emitida` v1, stream `sales.cortesia` | sales → notifications | async (Redis Streams) | los mensajes esperan en el stream y se procesan al volver |
| `POST /api/v1/envios` | servicio → notifications | sync, token de servicio (`notifications:send`); solo encola | si la base no está, 503 de readiness; el cliente reintenta con la misma clave |
| `identity.usuario` v1 (`UsuarioRegistrado`, `RolAsignado`, `RolRevocado`, `UsuarioDesactivado`, `UsuarioReactivado`, `ContrasenaRestablecida`) | identity → notifications | async (Redis Streams) | los mensajes esperan en el stream y se procesan al volver |
| `identity.solicitud_rol` v1 (`SolicitudRolCreada`, `…Aprobada`, `…Rechazada`, `…Cancelada`) | identity → notifications | async (Redis Streams) | ídem |
| `GET /api/v1/users/{user_id}/contact` | notifications → identity (solo envíos por evento, al entregar) | sync, token de servicio (`identity:contact_reader`) | la entrega queda pendiente y se reintenta con backoff |
| `GET /api/v1/users/contacts?role=admin` | notifications → identity (al registrar el aviso de una solicitud de rol nueva) | sync, token de servicio (`identity:contact_reader`) | el evento no se confirma y se reintenta al reclamarlo |
| SMTP / gateway SMS | notifications → proveedor | sync, al entregar | reintento con backoff y circuit breaker por canal: un canal caído no frena al otro |

Payload de `sales.cortesia.emitida` (versión 1), además del envoltorio estándar (`event_id`,
`event_type`, `version`, `occurred_at`, `request_id`):

```json
{"entrada_id": "...", "evento_id": "...", "evento_nombre": "Recital X",
 "inicio_evento": "2026-12-01T21:00:00-03:00", "user_id": "<invitado>", "owner_id": "<owner>"}
```

**Orden de despliegue:** identity tiene que publicar los eventos con `origen` y `solicitud_id` y exponer
las rutas `/api/v1/users/...` antes de que llegue esta versión de notifications (identity primero).

## Envío directo

```http
POST /api/v1/envios
Authorization: Bearer <token de servicio con notifications:send>
Idempotency-Key: registro-u-1-20261122

{"plantilla": "completar-registro",
 "canal": "email",
 "destinatario": {"user_id": "u-1", "email": "ana@ejemplo.com"},
 "parametros": {"link": "http://localhost:3001/completar-registro/<token>", "nombre": "Ana"}}
```

Por SMS, `"canal": "sms"` y `"destinatario": {"telefono": "+5492215550101"}` (E.164). `user_id` es
opcional.

| Código | Cuándo |
|---|---|
| 202 | `{"envio_id", "estado": "pendiente", "creada_en"}`: encolado, sin esperar la entrega |
| 400 | falta `Idempotency-Key` |
| 401 / 403 | sin token, token de usuario o servicio sin `notifications:send` |
| 409 | la misma clave del mismo cliente con otro cuerpo |
| 422 | plantilla inexistente o inactiva, canal sin variante, destinatario o parámetros inválidos; un error por campo en `detail[].loc` |

- El pedido se valida renderizando la plantilla una vez: lo que se acepta se puede entregar.
- La misma clave con el mismo cuerpo devuelve la respuesta original sin encolar otro envío; dos
  pedidos simultáneos con la misma clave producen un solo envío.
- Los parámetros que la plantilla declara **secretos** (`link` en `completar-registro`) se guardan
  cifrados con Fernet (`NOTIFICATIONS_CLAVE_CIFRADO`) mientras el envío está pendiente, se borran al
  quedar `enviada` o `fallida` y en el registro figuran como `[redactado]`. Si no se pueden descifrar
  (clave rotada sin conservar la anterior), el envío queda `fallida` con `secreto_ilegible`.

## Avisos de identity

Las reglas de `notifications/domain/eventos.py` convierten cada evento en cero, uno o varios avisos por
email. Los roles se muestran con su nombre legible (`admin` → "administrador", `event_owner` →
"organizador de eventos", `customer` → "cliente", `identity:admin` → "administrador de usuarios").

| Evento | Aviso | A quién |
|---|---|---|
| `UsuarioRegistrado` con `origen=registro` | `bienvenida` | al usuario (no a los demo, al alta por admin ni al registro de compra) |
| `ContrasenaRestablecida` | `contrasena-restablecida` | al usuario |
| `SolicitudRolCreada` | `solicitud-rol-nueva` | a cada admin activo (si no hay ninguno, el evento se confirma sin aviso) |
| `SolicitudRolAprobada` / `…Rechazada` | `solicitud-rol-aprobada` / `solicitud-rol-rechazada` | a quien la pidió |
| `SolicitudRolCancelada` | ninguno | — |
| `RolAsignado` / `RolRevocado` sin `solicitud_id` | `rol-actualizado` | al usuario (no al revocar `customer`); con `solicitud_id` ya avisó la aprobación |
| `UsuarioDesactivado` / `UsuarioReactivado` | `cuenta-estado` | al usuario |

La recuperación de contraseña no pasa por eventos: identity pide `recuperar-contrasena` por envío
directo. Si la plantilla de un evento está inactiva, el evento se confirma sin aviso
(`plantilla_inactiva`).

## Plantillas

Viven en la tabla `plantilla` y se administran por API (`/api/v1/plantillas`, solo `admin`) o con el
editor en `http://localhost:3005/plantillas`.

- Cada plantilla tiene un nombre (kebab-case), una descripción, **variables** declaradas (requerida,
  secreta) y una **variante por canal**: `email` con asunto, HTML y texto; `sms` con texto.
- Sintaxis Jinja2: `{{ variable }}`, `{% if nombre %}…{% endif %}`, `{% for e in entradas %}…{% endfor %}`.
  Las variables llegan en el diccionario `parametros` del pedido y admiten cualquier valor JSON.
- El HTML se escapa y se inserta en un layout fijo con el **logo de tiketeAR** en línea (`cid:logo-tiketear`).
  El texto y el SMS no se escapan. El SMS lleva el prefijo `tiketeAR: ` y tiene hasta 480 caracteres.
- Al guardar se valida la sintaxis, que solo se usen variables declaradas y que no haya accesos a
  atributos internos (`__class__`, `_privado`). El render corre en un sandbox inmutable.
- Control de versión optimista: `PUT` lleva la `version` leída y responde 409 si cambió.
- Se desactivan (baja lógica) con `DELETE` y se reactivan con `PUT`. Las **del sistema** que piden
  otros servicios por envío directo (`completar-registro`, `verificacion-email`, `compra-confirmada`,
  `recuperar-contrasena`) no se pueden desactivar; las que solo usan las reglas de eventos sí (así se
  apaga un aviso). Ninguna del sistema puede perder la variante o las variables que usan las reglas.

| Plantilla | Sistema | Canales | Variables | Secretas |
|---|---|---|---|---|
| `cortesia-emitida` | sí (regla de `sales.cortesia.emitida`) | email | `evento_nombre`, `inicio_evento`, `link_registro` | ninguna |
| `completar-registro` | sí (la pide identity) | email, sms | `link`, `nombre` (opcional) | `link` |
| `verificacion-email` | sí (la pide sales en la compra sin sesión) | email | `codigo`, `vigencia_minutos`, `nombre` (opcional) | `codigo` |
| `compra-confirmada` | sí (la pide sales al aprobarse una compra) | email, sms | `evento_nombre`, `inicio_evento`, `cantidad_entradas`, `link`; opcionales `nombre`, `entradas` (lista de `{sector, asiento}`) y `codigo_compra` | `link`, `codigo_compra` |
| `recuperar-contrasena` | sí (la pide identity) | email | `link`, `vigencia_minutos`, `nombre` (opcional) | `link` |
| `bienvenida` | sí (regla de `UsuarioRegistrado`) | email | `nombre`, `link_eventos` | ninguna |
| `contrasena-restablecida` | sí (regla de `ContrasenaRestablecida`) | email | `link_login` | ninguna |
| `solicitud-rol-nueva` | sí (regla de `SolicitudRolCreada`) | email | `solicitante_nombre`, `solicitante_email`, `rol`, `servicio`, `link_solicitudes` | `solicitante_email` |
| `solicitud-rol-aprobada` | sí (regla de `SolicitudRolAprobada`) | email | `rol`, `link_login` | ninguna |
| `solicitud-rol-rechazada` | sí (regla de `SolicitudRolRechazada`) | email | `rol` | ninguna |
| `rol-actualizado` | sí (reglas de `RolAsignado` y `RolRevocado`) | email | `accion` (`asignado` o `revocado`), `rol` | ninguna |
| `cuenta-estado` | sí (reglas de `UsuarioDesactivado` y `UsuarioReactivado`) | email | `estado` (`desactivada` o `reactivada`), `link_login` | ninguna |

Las migraciones las cargan con `ON CONFLICT DO NOTHING`: no pisan lo que un admin haya editado
(`9c3e5b7a2d41` las dos primeras, `b7e4d2a9c513` las de compra, `d4a1f7c3e925` las de identity). Sales manda las variables ya
formateadas: notifications no formatea fechas ni montos.

| Método y ruta | Qué hace |
|---|---|
| `GET /api/v1/plantillas?activa=&canal=` | lista |
| `GET /api/v1/plantillas/{nombre}` | detalle con variables y variantes |
| `POST /api/v1/plantillas` | alta (201; 409 si el nombre existe) |
| `PUT /api/v1/plantillas/{nombre}` | modificación con `version` (409 si cambió o si toca lo que usa una regla) |
| `DELETE /api/v1/plantillas/{nombre}` | desactivar (204; 409 si es del sistema y otro servicio la pide por envío directo) |
| `POST /api/v1/plantillas/{nombre}/vista-previa` | `{canal, parametros}` → asunto, HTML (con el logo como `data:` URI) y texto, sin enviar |

## Cola, entrega y reintentos

- **La cola es la tabla `notificacion`** (durable): encolar es insertar una fila `pendiente`. Después
  del commit se avisa por el stream `notifications:cola` de Redis (`XADD … MAXLEN ~ 1000`). Es una
  señal interna del servicio, no un evento de dominio: por eso lleva dos puntos (ADR-0004).
- El **worker de entrega** espera ese aviso con `XREAD BLOCK`; si no llega, entrega igual por sondeo
  cada `NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS`, también con Redis caído. Al arrancar entrega lo
  que haya quedado pendiente. Toma cada envío con `SELECT … FOR UPDATE SKIP LOCKED`, así varias
  réplicas no se pisan.
- Al entregar: descifra los secretos, renderiza con la versión vigente de la plantilla, resuelve el
  destinatario (el del pedido o, en los envíos por evento, el email vigente en identity) y lo manda
  por el canal. Registra la versión de la plantilla usada.
- Falla transitoria (canal o identity caídos, 5xx, timeout): reintento con backoff exponencial
  (`NOTIFICATIONS_BACKOFF_SEGUNDOS` · 2^(intentos-1)) hasta `NOTIFICATIONS_MAX_INTENTOS`; después
  `fallida`. Falla definitiva, sin reintentos: `destinatario_inexistente`, dirección o número rechazado
  (`destinatario_rechazado`), `secreto_ilegible` o `plantilla_invalida` (la plantilla cambió y ya no
  renderiza con esos parámetros). Una notificación que falla no frena a las demás.
- Circuit breaker por dependencia en Redis (`notifications:breaker:identity`, `:smtp` y `:sms`): 5
  fallas seguidas lo abren 30 segundos.
- `GET /api/v1/envios` (filtros `estado`, `canal`, `plantilla`, `user_id`; paginado con `limite` y
  `desde`) y `GET /api/v1/envios/{envio_id}`, solo `admin`. La página `/envios` muestra lo mismo.

## Estadísticas para el dashboard

`GET /api/v1/estadisticas` publica el estado de notifications con el contrato de
[`ticketera-estadisticas`](../../packages/ticketera-estadisticas/README.md). Pueden leerlo:
- el token de servicio con `notifications:stats_reader` (en el compose, el cliente `dashboard`);
- los usuarios con `admin` o `notifications:admin`.

Sin token responde 401. Responde 403 en estos casos:
- otro rol;
- un servicio sin ese rol (por ejemplo, uno que solo tiene `notifications:send`);
- una persona con `notifications:stats_reader`, porque ese rol solo vale en un token de servicio.

| Indicador | Qué cuenta |
|---|---|
| `envios_pendientes` | envíos en la cola, de cualquier fecha |
| `pendiente_mas_antiguo` | minutos desde que se creó el pendiente más antiguo. Sin pendientes no tiene valor y lleva la nota "sin pendientes" |
| `enviadas_24h` / `fallidas_24h` | enviados y fallidos entre los creados en las últimas 24 h |
| `envios_por_canal` | tabla `canal` / `pendientes` / `enviadas_24h` / `fallidas_24h`, con las filas `email` y `sms` |

Dependencias:
- `postgres` y `redis`, con el mismo chequeo que `/health/ready`;
- `smtp` (tipo `smtp`), `sms` e `identity` (tipo `otro`), según su circuit breaker:
  - abierto: `caido` con "circuito abierto";
  - en prueba: `ok` con "circuito en prueba";
  - cerrado: `ok`.

  El circuito refleja las entregas reales, no prueba la conexión: sin envíos, el del SMTP sigue
  cerrado aunque el SMTP esté caído.

Salud:
- `caido` si falla la base. Responde 200, sin indicadores y sin leer los circuitos;
- `degradado` si falla Redis o hay un circuito abierto. Los indicadores se calculan igual. Sin Redis,
  los circuitos no se leen y se informan en `ok` con "sin datos del circuito";
- `ok` en los demás casos.

Los conteos se hacen en cada pedido, con índices y sin bloquear filas. El dashboard guarda la respuesta
25 s.

## Gateway SMS simulado

Con `NOTIFICATIONS_SMS_SIMULADOR=true` (por defecto en el compose) el servicio expone la "API del
proveedor" bajo `/fake-sms/api` y el canal SMS la llama por HTTP, como a un proveedor real:

| Método y ruta | Qué hace |
|---|---|
| `POST /fake-sms/api/mensajes` | `{para, texto}` → 202 `{mensaje_id}`; 404 si el número termina en `0000` (no existe) |
| `GET` / `DELETE /fake-sms/api/mensajes` | bandeja (más reciente primero, hasta 500) / vaciarla |
| `GET` / `PUT /fake-sms/api/fallas` | `{caido, latencia_ms, tasa_error}`: caído responde 503, la tasa de error 500 |

La bandeja vive en Redis (`notifications:simulador_de_sms:bandeja`, con las fallas en
`notifications:simulador_de_sms:fallas`) y se vacía al arrancar el servicio. La página `http://localhost:3005/fake-sms`
la muestra y permite cambiar las fallas (no pide sesión, como Mailpit). Deshabilitado, todo responde 404.

## Cómo agregar una notificación por evento

1. Crear la plantilla por API o en el editor (o en la migración si es del sistema, con `sistema=true`).
2. Una regla en `notifications/domain/eventos.py`: una función que valida `data` y devuelve
   una lista de avisos (`AvisoAGenerar` para un usuario, `AvisoAAdmins` para cada admin activo; vacía si
   no corresponde avisar), registrada en `REGLAS` con su `(event_type, version)`, el stream en `STREAMS` y lo
   que usa de la plantilla en `USOS` (así el editor no deja romperla). Si el productor del evento
   llega en una etapa posterior, sumar el stream a `STREAMS_ETAPA_III`: el consumidor no lo crea ni
   lo lee hasta que se active `NOTIFICATIONS_CONSUMIR_ETAPA_III`.
3. Tests de la regla. Los productores no cambian.

## Variables

| Variable | Por defecto | Uso |
|---|---|---|
| `NOTIFICATIONS_SMTP_HOST` / `NOTIFICATIONS_SMTP_PORT` | `mailpit` / `1025` | servidor SMTP |
| `NOTIFICATIONS_REMITENTE` | `tiketeAR <no-responder@tiketear.local>` | remitente de los mails |
| `NOTIFICATIONS_SMS_URL` | `http://localhost:8005/fake-sms/api` | gateway SMS (por defecto, el simulado) |
| `NOTIFICATIONS_SMS_TIMEOUT_SEGUNDOS` | `3` | timeout del gateway SMS |
| `NOTIFICATIONS_SMS_SIMULADOR` | `true` | monta el gateway simulado y la página `/fake-sms` |
| `NOTIFICATIONS_CLAVE_CIFRADO` | una clave de desarrollo | claves Fernet separadas por coma: la primera cifra, todas descifran |
| `NOTIFICATIONS_IDENTITY_URL` | `http://identity:8001` | API de identity (contactos) |
| `AUTH_IDENTITY_UI_URL` | `http://localhost:3001` | enlaces a identity en los avisos (login, solicitudes) |
| `TICKETERA_CATALOG_UI_URL` | `http://localhost:3002` | enlace a la cartelera en la bienvenida |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | `notifications` / el del compose | token de servicio |
| `NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS` | `10` | sondeo de la cola si no llega el aviso |
| `NOTIFICATIONS_BACKOFF_SEGUNDOS` | `30` | base del backoff |
| `NOTIFICATIONS_MAX_INTENTOS` | `6` | intentos antes de `fallida` |
| `NOTIFICATIONS_RECLAMO_SEGUNDOS` | `60` | inactividad para reclamar eventos sin confirmar y para borrar consumidores viejos sin pendientes |
| `NOTIFICATIONS_CONSUMIR_ETAPA_III` | `false` | lee también los streams de la Etapa III (`sales.cortesia`), para probar las cortesías a mano |

Para rotar la clave de cifrado sin perder envíos pendientes: `NOTIFICATIONS_CLAVE_CIFRADO=nueva,vieja`,
y quitar la vieja cuando no queden pendientes cifrados con ella.

## Estructura

```text
notifications/
├── domain/           # Notificacion, Plantilla, renderizado (Jinja2 sandbox), canales, reglas y puertos
├── application/      # casos de uso: encolar, registrar por evento, entregar, consultas y plantillas
├── infrastructure/   # SQL, cola (aviso Redis + worker), consumidor, SMTP, SMS por HTTP, Fernet, identity
├── fake_sms/         # gateway SMS simulado (API y bandeja en Redis)
├── assets/           # logo-mail.png (el logo de tiketeAR para los mails)
├── presentation/
│   ├── api/          # /health, /api/v1/sesion, /api/v1/envios, /api/v1/plantillas
│   └── pages/        # /envios, /plantillas (editor) y /fake-sms
├── container.py      # raíz de composición (perezosa)
└── settings.py       # variables de entorno
```

## Desarrollo

```bash
uv run reflex run          # interfaz :3005 y API :8005 (requiere PostgreSQL, Redis y un SMTP)
uv run pytest -m "not integration"
uv run pytest -m integration   # PostgreSQL y Redis con testcontainers (requiere Docker)
```
