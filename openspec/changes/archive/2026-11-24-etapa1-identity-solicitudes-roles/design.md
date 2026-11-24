# Design

## Context

Ver `proposal.md` (Why). Estado actual de identity:

- `AsignarRol` y `RevocarRol` buscan el usuario sin bloquearlo, usan escrituras condicionales
  (`INSERT ... ON CONFLICT DO NOTHING RETURNING`, `DELETE`) y registran el evento solo si cambió una fila.
  `DesactivarUsuario` usa `UPDATE ... WHERE activo`. Reciben `actor_id`, no los roles del actor.
- Los endpoints de administración usan `require_roles("admin")`, que acepta solo tokens de usuario.
  `require_service` acepta solo tokens de servicio.
- Un cliente de servicio admite cualquier `<servicio>:<rol>` (también `identity:admin`), y un usuario puede
  recibir cualquier rol válido (también `identity:role_manager`).
- Los clientes se declaran por variables (`SERVICE_CLIENT_<ID>_SECRET`, `_ROLES`) y se sincronizan a la base.
- El outbox escribe todo en `identity:events:usuario`.
- `next_permitido` ya valida orígenes contra `auth_config.allowed_origins`.
- `/admin/usuarios` tiene botones para `event_owner` y `admin`, y no ofrece acciones sobre la cuenta propia.

## Goals / Non-Goals

**Goals:**
- Que ninguna combinación de operaciones simultáneas deje una solicitud sin resolver, un rol sin
  solicitud cerrada o eventos repetidos.
- Una sola regla de permisos para la API y las páginas.
- Habilitar un rol nuevo, para pedirlo y quitarlo, solo con configuración.

**Non-Goals:**
- Condiciones, datos y páginas de los servicios dueños de los roles.
- Emails, motivos, vencimientos o aprobación en varios pasos.
- Cambiar la emisión o la vigencia del token.

## Decisions

### D1. `SolicitudRol` como agregado propio

Entidad del dominio con las transiciones `aprobar`, `rechazar`, `cancelar` y `reenviar`; cada una valida el
estado y devuelve su evento, o `None` si no hay cambio. Tabla `solicitud_rol`:

| Columna | Tipo |
|---|---|
| `id` | `String(36)`, clave |
| `usuario_id` | `String(36)`, FK a `usuario`, `ON DELETE CASCADE` |
| `rol` | `String(64)` |
| `servicio` | `String(64)`, `client_id` sin FK (conserva el historial si el cliente deja de existir) |
| `resumen` / `link` / `referencia` | `String(500)` / `String(2048)` / `String(100)` opcional |
| `estado` | `String(16)`, con `CHECK` |
| `creada_en`, `actualizada_en` | con zona horaria |
| `decidida_por`, `decidida_en` | opcionales |

Índices: único parcial `(usuario_id, rol) WHERE estado = 'pendiente'`; `(estado, creada_en, id)` para el
panel; `(servicio, creada_en, id)` para la consulta del servicio.

Alternativa descartada: columnas en `usuario_rol`; mezcla roles vigentes con trámites y no guarda historial.

### D2. Concurrencia: bloquear siempre primero la fila del usuario

Crear, aprobar, rechazar, cancelar, asignar, quitar (también un servicio) y desactivar toman `SELECT ... FOR NO KEY UPDATE` sobre la fila
de `usuario` antes de leer o escribir solicitudes y roles de esa cuenta. Serializa por usuario todo lo que
compite y evita interbloqueos, porque hay un solo orden: usuario y después solicitud.

- Aprobar, rechazar y cancelar conocen solo el id de la solicitud: leen su `usuario_id` sin bloquear (no
  cambia nunca), bloquean al usuario y **releen** la solicitud.
- El índice único parcial sigue siendo la garantía final de "una pendiente". Si la inserción lo viola, el
  caso de uso relee y aplica la regla de reenvío.
- Las escrituras de roles siguen siendo condicionales.
- `FOR NO KEY UPDATE` y no `FOR UPDATE`: serializa igual estas operaciones sin frenar los logins, que insertan
  una sesión con clave foránea al usuario.

Alternativa descartada: bloquear solo la solicitud; no cubre asignar directamente mientras se crea una.
Alternativa descartada: versión optimista; obliga a reintentar en el caso normal de dos administradores.

```mermaid
sequenceDiagram
    participant S as catalog
    participant I as identity
    participant A as Administrador
    S->>I: POST /api/v1/role-requests (token de servicio)
    I->>I: bloquea usuario, valida, inserta pendiente + outbox
    I-->>S: 201 pendiente
    A->>I: POST /api/v1/admin/role-requests/{id}/approve
    I->>I: lee usuario_id, bloquea usuario, relee solicitud
    alt sigue pendiente y el actor puede
        I->>I: aprobada + rol + outbox (una transacción)
        I-->>A: 200 aprobada
        I--)S: SolicitudRolAprobada (Redis Streams)
    else ya decidida
        I-->>A: 409 con el estado actual
    end
```

### D3. Regla de permisos en el dominio

`puede_administrar_rol(actor, rol, cuenta)`, función pura con el id y los roles del actor, el rol y el id y
los roles de la cuenta:

1. actor con `admin`: sí;
2. actor sin `identity:admin`: no;
3. rol `admin` o que termina en `:admin`: no;
4. cuenta ajena con `admin` o `identity:admin`: no;
5. en otro caso, sí.

La usan `AsignarRol`, `RevocarRol`, `AprobarSolicitud`, `RechazarSolicitud` y las páginas para decidir qué
mostrar. Los casos de uso reciben un `Actor(id, roles)` en lugar de `actor_id` y lanzan `NoPermitido` (403).
Los roles del actor son los del token, como en el resto de la autorización: un `identity:admin` revocado
conserva el permiso hasta que vence su token (15 minutos como máximo). Los roles de la **cuenta** se leen de
la base, con la fila bloqueada. Orden: primero 404, después 403, después 409, para no revelar el estado a
quien no puede decidir.

Como el rol ahora se puede escribir a mano, `Rol` valida el máximo de 64 caracteres de la columna; antes, uno más
largo terminaba en un error 500.

La regla actual "un admin no se quita su propio admin" se conserva en `Usuario`.

### D4. Dos grupos de endpoints, separados por tipo de token

| Método y ruta | Token | Roles | Respuestas |
|---|---|---|---|
| `POST /api/v1/role-requests` | servicio | `identity:role_manager` | 201, 200 (reenvío), 401, 403, 404, 409, 422 |
| `GET /api/v1/role-requests` | servicio | `identity:role_manager` | 200, 401, 403, 422 |
| `GET /api/v1/role-requests/{id}` | servicio | `identity:role_manager` | 200, 401, 403, 404 |
| `POST /api/v1/role-requests/{id}/cancel` | servicio | `identity:role_manager` | 200, 401, 403, 404, 409 |
| `POST /api/v1/role-revocations` | servicio | `identity:role_manager` | 200, 401, 403, 404, 422 |
| `GET /api/v1/admin/role-requests` | usuario | `admin` o `identity:admin` | 200, 401, 403, 422 |
| `GET /api/v1/admin/role-requests/{id}` | usuario | `admin` o `identity:admin` | 200, 401, 403, 404 |
| `POST /api/v1/admin/role-requests/{id}/approve` | usuario | `admin` o `identity:admin` (D3) | 200, 401, 403, 404, 409 |
| `POST /api/v1/admin/role-requests/{id}/reject` | usuario | `admin` o `identity:admin` (D3) | 200, 401, 403, 404, 409 |

Cuerpo de creación: `user_id`, `rol`, `resumen`, `link`, `referencia` (opcional), con `extra="forbid"`.
Respuesta al servicio: `id`, `user_id`, `rol`, `servicio`, `resumen`, `link`, `referencia`, `estado`,
`creada_en`, `actualizada_en`, `decidida_en`. La de administración agrega `email`, `nombre`, `decidida_por` y
`puede_decidir`. El 409 de una decisión incluye `estado`. Los listados usan el paginado de `/api/v1/users`.

`GET /api/v1/users`, `GET /api/v1/users/{id}`, `PUT` y `DELETE` de roles pasan a `admin` o `identity:admin`;
`PUT` y `DELETE` suman el 403 de D3. Activar y desactivar siguen en `admin`.

`POST /api/v1/role-revocations` recibe `user_id` y `rol` y responde `user_id`, `rol` y `revocado`.

Los endpoints de servicio se protegen con `require_service` y los demás con `require_roles`, que rechazan el
otro tipo de token. Así un usuario con `identity:role_manager` no crea solicitudes y un servicio con
`identity:admin` no las decide. Alternativa descartada: una ruta común que distingue por rol.

Sin `Idempotency-Key`: crear es idempotente por `(usuario, rol, servicio)` mientras está pendiente, cancelar
lo es por estado, y una decisión repetida responde 409 con el estado.

### D5. Roles administrados por configuración

`SERVICE_CLIENT_<ID>_MANAGED_ROLES`, validada al arrancar junto a las demás. Vale para pedir y para quitar. Se lee de
la configuración en cada operación, sin guardarla en la base: es la misma fuente de la que se sincronizan los clientes.
Alternativa descartada: un rol de servicio por cada rol pedible (`identity:request_event_owner`): no puede
expresar `<servicio>:<rol>`, porque un rol no admite dos `:`.

### D6. Eventos en un stream propio

`SolicitudRol*` van a `identity:events:solicitud_rol` (un stream por agregado). El outbox toma el stream según
el tipo de evento. Entre ese stream y el de usuarios no hay orden garantizado: un consumidor no debe suponer
que `RolAsignado` llega antes que `SolicitudRolAprobada`. Nadie los consume todavía.

Datos: `solicitud_id`, `user_id`, `rol`, `servicio`, `referencia`, `decidida_por` (sin ese campo en la
creación y la cancelación). La referencia la define el servicio: el contrato aclara que no debe llevar datos
personales.

### D7. Cruces con las operaciones existentes

- `AsignarRol`: con el usuario bloqueado, si hay una pendiente de ese rol la aprueba en nombre del actor. Se
  hace aunque el usuario ya tuviera el rol.
- `AprobarSolicitud`: agrega el rol de forma condicional; si ya lo tenía, cierra la solicitud sin `RolAsignado`.
- `DesactivarUsuario`: rechaza las pendientes en nombre del actor y registra un evento por cada una.
- `RevocarRol`, la baja por un servicio (D8) y `ReactivarUsuario` no tocan solicitudes.

### D8. Baja directa por el servicio

`QuitarRolPorServicio` verifica que el rol esté habilitado, bloquea al usuario y quita el rol con la
escritura condicional de `RevocarRol`. No usa la regla de D3, que es para personas: el límite es la lista de
roles del cliente, que nunca incluye `admin`. Actúa aunque el rol lo haya asignado un administrador, porque
el servicio es el dueño de sus condiciones, y aunque la cuenta esté inactiva o sea de un administrador, porque
solo reduce permisos. No toca solicitudes: con el rol asignado no hay pendientes de ese rol.

El actor del evento es el `sub` del token (`svc:catalog`). Los UUID de usuario no pueden coincidir con él.

Alternativa descartada: una solicitud de baja con aprobación; demora quitar un permiso que ya no corresponde,
y el servicio es quien sabe que las condiciones dejaron de cumplirse.
Alternativa descartada: aceptar tokens de servicio en `DELETE /api/v1/users/{id}/roles/{rol}`; mezclaría en un
endpoint dos reglas de permisos.

### D9. Interfaz

- `/admin/solicitudes`: tabla con filtros y paginado; cada handler que decide vuelve a revisar la sesión. Un
  409 muestra un aviso y recarga. "Ver detalle" abre un `rx.dialog` con lo que identity guarda; adentro, el
  link al trámite en el servicio usa `target="_blank"` y `rel="noopener noreferrer"`, porque los datos
  validados solo los tiene el servicio. Resumen y referencia, como texto.
- `/admin/usuarios`: se reemplazan los botones fijos por una insignia con botón de quitar por cada rol y
  "Asignar rol", que abre un popup: el servicio sale de la lista de `ticketera-ui` y el nombre del rol se
  escribe, porque ningún servicio publica sus roles; para toda la plataforma, un select con los de negocio.
  Los errores se muestran en el popup. Un `admin` conserva el resguardo sobre la cuenta propia. El botón de activar o
  desactivar reemplaza a la etiqueta de estado, y el link a las solicitudes está junto a "Filtrar" (no en el
  encabezado). La decisión muestra el email de quien la tomó; la API conserva el id.
- Las dos páginas aceptan `identity:admin`, y en `/cuenta` ese rol también ve "Administrar usuarios".

### Microservicios, contratos, roles y datos

- **Afectados:** solo identity. Agregados `Usuario` y `SolicitudRol`.
- **Con otros servicios:** entrante y sync, la API de solicitudes y de bajas; saliente y async, los eventos. Identity no
  llama a nadie. Si identity no responde, el servicio reintenta la creación o la baja sin riesgo de duplicar. Si Redis
  no responde, las operaciones se completan y el outbox publica después.
- **Caché:** ninguna. El contador de pendientes se consulta en cada carga.
- **docker-compose:** sin contenedores ni puertos nuevos. `SERVICE_CLIENT_CATALOG_ROLES` suma
  `identity:role_manager` y se agrega `SERVICE_CLIENT_CATALOG_MANAGED_ROLES: event_owner`. Sin datos
  demo: el README muestra cómo pedir el rol con el token de servicio de catalog.

## Risks / Trade-offs

- [Un `identity:admin` podría buscar más poder] → no asigna `admin` ni `<servicio>:admin`, no toca cuentas de
  administradores y cada cambio queda en el evento con su autor. Conserva roles comunes sensibles como
  `catalog:moderator`: es lo acordado.
- [Un rol de administración futuro que no termine en `:admin` quedaría como común] → convención documentada en
  el README y la spec; el test de la regla la fija.
- [Token con roles viejos hasta 15 minutos] → igual que hoy con `admin`.
- [Un servicio comprometido o con una falla podría quitarle el rol a muchos usuarios] → solo los roles
  habilitados, cada baja queda en `RolRevocado` con su autor, y quitar el rol de la configuración lo frena. Un
  administrador los vuelve a asignar.
- [Un servicio comprometido podría llenar el panel] → solo roles habilitados y una pendiente por usuario y rol.
- [El link lleva al administrador a otra página] → solo orígenes permitidos, sin `javascript:`, en otra pestaña y desde el popup del detalle.
- [Bloquear al usuario serializa sus operaciones] → transacciones cortas, sin llamadas externas adentro.
- [Sin el change de catalog el flujo no está completo] → identity se verifica por API, y la asignación directa
  funciona.

## Migration Plan

1. Migración que crea `solicitud_rol` y sus índices; la baja la elimina.
2. Desplegar identity con la configuración de catalog. Sin la variable, ningún servicio puede pedir ni quitar roles.

Rollback: revertir y bajar la migración. Se pierde el historial de solicitudes; los roles se conservan.
