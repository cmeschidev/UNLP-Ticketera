# Design

## Context

Es el único microservicio afectado: **notifications** (bounded context de avisos). Identity ya publica lo necesario desde `etapa2-identity-notificaciones` (PR #232), y este change no le cambia nada.

**Estado actual de notifications** (rama `service/notifications`, que está más adelante que `dev`):

- **Consumidor:** `ConsumidorDeEventos` lee con el grupo `notifications` los streams que tienen regla. El único es `sales.cortesia`, y queda apagado hasta la Etapa III.
- **Reglas:** `domain/eventos.py` tiene `REGLAS: (event_type, version) → Regla`. Cada regla es una función pura que devuelve **un** `AvisoAGenerar` para **un** `user_id`.
- **Idempotencia:** la tabla `notificacion` tiene `UNIQUE (event_id, plantilla)` (`uq_notificacion_evento`). El repositorio traduce la violación a `EventoDuplicado`.
- **Destinatario:** en la entrega, `DirectorioIdentity` resuelve el email del `user_id` con `GET /api/v1/usuarios/{id}/contacto`. Esa ruta no existe en identity: identity la publicó como `GET /api/v1/users/{id}/contact`.
- **Plantillas del sistema:**
  - se siembran por migración con `ON CONFLICT (nombre) DO NOTHING` y el contenido congelado en el archivo;
  - `domain/plantillas.py` las repite para tests y reglas;
  - `USOS` declara qué variables usa cada regla, para que un admin no rompa una plantilla del sistema al editarla;
  - hoy no se pueden desactivar: responden 409.

**Lo que publica identity**, con el envoltorio estándar en campos planos y `data` en JSON:

| Stream | Evento (v1) | `data` |
|---|---|---|
| `identity.usuario` | `UsuarioRegistrado` | `user_id`, `nombre`, `roles`, `origen` (`registro` \| `sistema`, ausente en eventos viejos) |
| | `RolAsignado` | `user_id`, `rol`, `asignado_por`, `solicitud_id`? |
| | `RolRevocado` | `user_id`, `rol`, `revocado_por`, `solicitud_id`? |
| | `UsuarioDesactivado` / `UsuarioReactivado` | `user_id`, `desactivado_por` / `reactivado_por` |
| | `ContrasenaRestablecida` | `user_id` |
| `identity.solicitud_rol` | `SolicitudRolCreada` / `Aprobada` / `Rechazada` / `Cancelada` | `solicitud_id`, `user_id`, `rol`, `servicio`, `referencia`, y `decidida_por` en las decididas |

**Endpoints de contacto de identity,** solo para tokens de servicio con `identity:contact_reader`. El cliente `notifications` ya tiene ese rol en el compose.

- `GET /api/v1/users/{user_id}/contact` devuelve 200 `{user_id, email, nombre, registro_pendiente}`, 404, 401 o 403.
- `GET /api/v1/users/contacts?role=admin` devuelve 200 `[{user_id, email, nombre, registro_pendiente}]`, con los admins activos (`admin` o `identity:admin`) ordenados por email; también 401 y 403.

## Goals / Non-Goals

**Goals:**
- Un aviso por cada fila de la tabla de reglas de la spec, sin avisos de más: aprobar una solicitud manda un solo mail.
- Un aviso por admin para cada solicitud nueva, idempotente por evento y destinatario.
- Las ocho plantillas de identity sembradas. El pedido de recuperación de identity, que hoy recibe 422 de notifications, empieza a funcionar sin pasos a mano.
- Las plantillas que solo usan las reglas de eventos se pueden desactivar, para cortar la bienvenida durante una carga masiva.

**Non-Goals:**
- Cambios en identity, en el compose o en el envío directo.
- SMS para estos avisos, preferencias de notificación y motivo del rechazo.
- El aviso `completar-registro`: va con las cortesías, en la Etapa III.
- Reprocesar eventos publicados antes de que exista el grupo.

## Decisions

### D1. Una regla devuelve una lista de avisos y puede pedir destinatarios a identity

`Regla = Callable[[Envoltorio, ContextoReglas], list[AvisoAGenerar | AvisoAAdmins]]`.

- **Lista vacía:** el evento tiene regla pero no corresponde avisar, por ejemplo `origen=sistema` o un `RolAsignado` con `solicitud_id`. El resultado es `SIN_AVISO`: se confirma y el log lo registra en `info` como `evento_sin_aviso`. No es `evento_invalido`.
- **`AvisoAGenerar(user_id, plantilla, parametros, canal)`:** igual que ahora.
- **`AvisoAAdmins(plantilla, parametros, solicitante_id)`:** un aviso para cada admin. Lo usa solo `SolicitudRolCreada`.

Las reglas siguen siendo puras: no llaman a identity. `RegistrarNotificacionDeEvento` expande un `AvisoAAdmins` **antes** de abrir la transacción, para no tener una conexión de la base abierta durante una llamada HTTP:

1. `directorio.contactos_admin()` devuelve la lista.
2. `directorio.contacto(solicitante_id)` agrega `solicitante_nombre` y `solicitante_email` a los parámetros.
3. Se arma un `AvisoAGenerar` por admin.

Qué pasa si falla:

| Falla | Resultado |
|---|---|
| `FallaTransitoria` (identity caído, circuito abierto, respuesta inválida) | se propaga, y el consumidor no confirma el mensaje: lo retoma `XAUTOCLAIM` |
| `FallaDefinitiva` (404 de quien pide) | `INVALIDO`, con el motivo |
| Lista de admins vacía | `SIN_AVISO` y un warning `solicitud_sin_admins` |

Alternativas descartadas:

- **Resolver los admins en la entrega:** obliga a guardar una notificación "a los admins" y abrirla en N envíos durante la entrega, con su propio estado. Es más complejo y el registro en `/envios` deja de ser uno por mail.
- **Inyectar el directorio en las reglas:** saca la I/O del dominio, pero al costo de que las reglas dejen de ser puras.

`aplicar_regla` mantiene el contrato actual:

- `None` si el tipo de evento no tiene regla: `SIN_REGLA`, por ejemplo eventos de identity que no figuran en la tabla;
- `VersionNoSoportada` si el tipo tiene regla para otra versión;
- `EventoInvalido` si faltan datos.

`SolicitudRolCancelada` **tiene** regla y devuelve una lista vacía: así queda documentado que no avisa a propósito.

```
consumidor          Registrar...Evento            identity                 PostgreSQL
    │ campos (SolicitudRolCreada) │                     │                         │
    │────────────────────────────▶│ aplicar_regla → [AvisoAAdmins]                │
    │                             │ GET users/contacts?role=admin                 │
    │                             │────────────────────▶│ [admin1, admin2]        │
    │                             │ GET users/{solicitante}/contact               │
    │                             │────────────────────▶│ {email, nombre}         │
    │                             │ BEGIN; INSERT n1 (admin1); INSERT n2 (admin2); COMMIT
    │                             │──────────────────────────────────────────────▶│
    │ ◀─ REGISTRADA (2) ──────────│ avisar(n1), avisar(n2)                        │
    │ XACK                        │                                               │
```

### D2. Idempotencia por evento, plantilla y destinatario

Una migración cambia `uq_notificacion_evento` de `(event_id, plantilla)` a `(event_id, plantilla, user_id)`.

- Los envíos directos tienen `event_id` nulo, así que la restricción no los afecta.
- Las notificaciones de un evento se insertan en **una** transacción. Si alguna ya existe, `EventoDuplicado` deshace todas y el resultado es `DUPLICADO`.
- Dos consumidores con el mismo evento: el segundo se bloquea en el índice único hasta que el primero confirma, y después falla con `EventoDuplicado`. Quedan exactamente N filas.
- Si entre dos entregas del mismo evento se agrega un admin, la segunda entrega es `DUPLICADO` y ese admin no recibe el aviso. Se acepta: un evento se procesa una vez.

El `downgrade` vuelve a `(event_id, plantilla)` y falla si ya hay avisos a varios admins del mismo evento (proposal, rollback).

`EventoProcesado` suma `notificacion_ids: tuple[str, ...]` y conserva `notificacion_id`, que es el primero, para no romper los tests ni el log existentes.

### D3. Reglas de identity

En `domain/eventos.py`, junto a la regla de cortesía. Cada regla valida con `_texto` los campos que usa; si falta uno, es `EventoInvalido`.

| Evento v1 | Devuelve |
|---|---|
| `UsuarioRegistrado` | `[]` salvo `origen == "registro"`; si es registro: `bienvenida` con `nombre` y `link_eventos = {catalog_ui_url}/events` |
| `ContrasenaRestablecida` | `contrasena-restablecida` con `link_login = {identity_ui_url}/login` |
| `SolicitudRolCreada` | `AvisoAAdmins(solicitud-rol-nueva, {rol: legible, servicio, link_solicitudes = {identity_ui_url}/admin/solicitudes}, solicitante_id=user_id)` |
| `SolicitudRolAprobada` | `solicitud-rol-aprobada` con `rol` legible y `link_login` |
| `SolicitudRolRechazada` | `solicitud-rol-rechazada` con `rol` legible |
| `SolicitudRolCancelada` | `[]` |
| `RolAsignado` | `[]` si trae `solicitud_id`; si no, `rol-actualizado` con `accion=asignado` y `rol` legible |
| `RolRevocado` | `[]` si trae `solicitud_id` o si `rol == "customer"`; si no, `rol-actualizado` con `accion=revocado` |
| `UsuarioDesactivado` | `cuenta-estado` con `estado=desactivada` y `link_login` |
| `UsuarioReactivado` | `cuenta-estado` con `estado=reactivada` y `link_login` |

- **`solicitud_id`:** cuenta como presente si es un string no vacío; `null` cuenta como ausente.
- **Nombres legibles:** `ROLES_LEGIBLES` en el dominio, con `admin`, `event_owner`, `customer` e `identity:admin`. Un rol desconocido se muestra tal cual.
- **Streams:** `STREAMS` pasa de `stream → event_type` a `stream → frozenset(event_types)`, y suma `identity.usuario` e `identity.solicitud_rol`. `STREAMS_ETAPA_III` sigue con solo `sales.cortesia`, así que `streams_con_regla()` devuelve los dos de identity por defecto.
- **Grupo:** se crea con `$` (ya es así), y por eso un primer arranque no avisa por los eventos de las semillas.
- **`USOS`:** suma lo que cada regla necesita de su plantilla. En `solicitud-rol-nueva` incluye `solicitante_nombre` y `solicitante_email`.

### D4. Plantilla inactiva al registrar un evento

Antes de renderizar, `RegistrarNotificacionDeEvento` mira `p.activa`. Si la plantilla está inactiva, el resultado es `PLANTILLA_INACTIVA`: se confirma sin notificación y el log lo registra en `info` como `plantilla_inactiva`, con la plantilla. Hoy ese caso caía en `INVALIDO`, con un warning.

Las notificaciones que ya estaban pendientes cuando se desactivó la plantilla siguen la regla actual de la entrega: quedan `fallida`, con `plantilla_invalida`.

### D5. Plantillas del sistema desactivables

`domain/plantillas.py` define `PLANTILLAS_DE_ENVIO_DIRECTO = {"completar-registro", "verificacion-email", "compra-confirmada", "recuperar-contrasena"}`, las que piden otros servicios con `POST /api/v1/envios`.

- Las demás plantillas del sistema son **desactivables**. Hoy son `cortesia-emitida` y las siete de los avisos de identity.
- `DesactivarPlantilla` y `_verificar_reglas`, que se usa en `PUT` con `activa: false`, responden 409 solo si la plantilla es del sistema **y** está en ese conjunto.
- `_verificar_reglas` sigue exigiendo las variables y el canal de las reglas, también para una plantilla inactiva.
- Reactivarla es `PUT` con `activa: true`, como ahora.

Alternativa descartada: una columna `desactivable` en la tabla. Es un dato que solo cambia con el código.

### D6. Directorio de identity

- **`DirectorioDeContactos`** suma `contactos_admin() -> list[Contacto]`.
- **`DirectorioIdentity`:**
  - pasa a `GET /api/v1/users/{user_id}/contact`;
  - suma `contactos_admin()` con `GET /api/v1/users/contacts?role=admin`.
  - Comparten el breaker, el token y los reintentos con `tenacity`, a través de un `_get(path)` común.
- **Respuestas:**
  - 404 en el contacto individual: `FallaDefinitiva("destinatario_inexistente")`, como ahora;
  - 5xx, timeout, 401 repetido o cuerpo inválido: `FallaTransitoria`;
  - en la lista, un elemento sin `user_id` o sin un email con `@` invalida la respuesta entera.
- **Datos:** el `Contacto` de la lista ignora `registro_pendiente`.
- **Breaker:** el mismo `identity`, porque una caída de identity afecta a las dos llamadas.

### D7. Ocho plantillas por migración

Una migración nueva siembra las ocho plantillas, igual que `b7e4d2a9c513`:

- revisa la anterior (la de D2), con el contenido congelado en el archivo y `ON CONFLICT (nombre) DO NOTHING`;
- el `downgrade` borra solo las que siguen con `sistema = true` y `version = 1`.

Las constantes de `domain/plantillas.py` repiten el contenido, y un test unitario compara el dominio con la migración.

Todas son solo `email`, en español y con el layout común que agrega el logo. Variables:

| Plantilla | Variables (requerida, secreta) |
|---|---|
| `bienvenida` | `nombre` (r), `link_eventos` (r) |
| `recuperar-contrasena` | `link` (r, s), `vigencia_minutos` (r), `nombre` |
| `contrasena-restablecida` | `link_login` (r) |
| `solicitud-rol-nueva` | `solicitante_nombre` (r), `solicitante_email` (r, s), `rol` (r), `servicio` (r), `link_solicitudes` (r) |
| `solicitud-rol-aprobada` | `rol` (r), `link_login` (r) |
| `solicitud-rol-rechazada` | `rol` (r) |
| `rol-actualizado` | `accion` (r: `asignado` \| `revocado`), `rol` (r) |
| `cuenta-estado` | `estado` (r: `desactivada` \| `reactivada`), `link_login` (r) |

- **`recuperar-contrasena`:** coincide con lo que manda identity: `nombre`, `link` y `vigencia_minutos=30`. El link es secreto, así que se guarda cifrado y aparece redactado en `/envios`.
- **`solicitud-rol-nueva`:** `solicitante_email` es secreto, para que el email de una persona no quede legible en el registro de envíos. Va cifrado con MultiFernet, como los demás secretos.
- **Base local con la plantilla creada a mano:** la migración no la pisa y la deja como no del sistema. Hay que borrarla o editarla a mano. Se avisa en el README.

### D8. Configuración

`NotificationsSettings` suma `catalog_ui_url`, que se lee de `TICKETERA_CATALOG_UI_URL`. El compose ya se la pasa a notifications con el ancla `menu-usuario`; por defecto vale `http://localhost:3002`.

`ContextoReglas` suma `catalog_ui_url`. La URL del login y de `/admin/solicitudes` sale de `identity_ui_url`, que ya existe (`AUTH_IDENTITY_UI_URL`).

### D9. Contratos y roles

- **Nada nuevo en la API de notifications.** El cambio de comportamiento de `DELETE /api/v1/plantillas/{nombre}` y de `PUT` con `activa: false` (D5) es el único que toca un endpoint, y sigue siendo solo para `admin`.
- **Eventos consumidos,** asincrónicos: los diez de identity de la tabla de Context. Si notifications está detenido, identity no se entera; los eventos esperan en el stream y se procesan al volver, mientras sigan dentro del tope de 10.000 mensajes.
- **Llamadas sincrónicas a identity:**
  - para expandir los avisos a los admins: si falla, el mensaje no se confirma (D1);
  - para resolver el destinatario en cada entrega: si falla, se reintenta con backoff, como ahora.
- **Envío directo desde identity** (`recuperar-contrasena`): sin cambios de contrato. Ahora la plantilla existe, y el 422 por plantilla inexistente deja de ocurrir.

### D10. Compose y demo

Sin contenedores, puertos ni variables nuevos. Al levantar desde cero:

- la migración siembra las doce plantillas del sistema;
- el consumidor crea los grupos de `identity.usuario` e `identity.solicitud_rol`;
- los eventos de las semillas de identity son de `origen=sistema`, y además se publican antes de que exista el grupo, así que no generan avisos.

**Verificación con Docker:** necesita el identity del PR #232. Hasta que esté en `dev`, se verifica desde un worktree temporal que mergea esta rama con `feature/identity/etapa2-identity-notificaciones` (o con `service/identity` ya actualizado), con `docker compose -p <proyecto>` y volúmenes nuevos. Así no se tocan los volúmenes `ticketera_*` del entorno local.

## Risks / Trade-offs

- **Orden de despliegue:** con un identity anterior al PR #232, el contacto individual da 404, y los avisos y la cortesía quedarían `fallida` con `destinatario_inexistente`, sin reintentos. Hay que integrar `service/identity` en `dev` antes que `service/notifications`; la descripción del PR lo indica.
- **Un evento de solicitud bloqueado por identity caído:** el mensaje sin confirmar y los que vinieron en su mismo lote se retoman con `XAUTOCLAIM` cada `NOTIFICATIONS_RECLAMO_SEGUNDOS` (60 s). Los avisos se demoran, pero no se pierden.
- **Admins agregados entre reintentos:** no reciben el aviso de un evento ya procesado (D2).
- **Cargas masivas:** el cargador del dataset y el simulador generan una bienvenida por cuenta. Se puede desactivar `bienvenida` desde `/plantillas` (D5).
- **Volumen en el stream:** `identity.usuario` tiene un tope aproximado de 10.000 mensajes. Si notifications está detenido mientras se registran más cuentas que eso, los eventos más viejos se pierden. Se acepta para la Etapa II.
- **README raíz:** el paso 22 que agregó #232 pide crear `recuperar-contrasena` a mano. Esta rama sale de `service/notifications` y no tiene ese paso, así que no lo puede corregir. Este change suma su propio paso de verificación de los avisos. Al integrar las dos ramas en `dev` hay que sacar del paso 22 la creación manual de la plantilla y unir los dos pasos; queda como seguimiento en las tareas.
