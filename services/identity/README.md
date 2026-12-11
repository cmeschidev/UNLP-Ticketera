# identity — Identidad y acceso

Microservicio N = 1 de tiketeAR: interfaz Reflex en `http://localhost:3001` y API en
`http://localhost:8001` (Swagger en `/docs`).

Gestiona usuarios, sesiones y roles, y es el único que emite los JWT (RS256) que validan los
demás servicios con su clave pública (`GET /api/v1/auth/jwks`). Hay dos tipos de token:

| Tipo | Cómo se obtiene | `sub` | Vigencia | Refresh |
|---|---|---|---|---|
| Usuario | login (`/api/v1/auth/login` o la interfaz) | id del usuario (UUID) | 15 min | sí (cookie) |
| Servicio | `POST /api/v1/oauth/token` (client credentials) | `svc:<client_id>` | 5 min | no |

## Adónde lleva cada redirección

| Acción | Con un `next` permitido | Sin `next`, o no permitido |
|---|---|---|
| Login, o `/login` abierto con una sesión vigente | `next` | URL de inicio de los roles |
| `GET /api/v1/auth/refresh` con sesión | `next`, con `auth_refreshed=1` | URL de inicio de los roles, con `auth_refreshed=1` |
| `GET /api/v1/auth/refresh` sin sesión | `/login?next=...&sesion=requerida` | `/login?sesion=requerida` |
| `POST /api/v1/auth/logout` | `next` | sin `next`, 204; no permitido, la entrada |

La URL de inicio y la entrada (`/events` de catalog) son reglas de
[`ticketera-ui`](../../packages/ticketera-ui/README.md#url-de-inicio). `/login` muestra el formulario,
aunque haya una sesión vigente, con `sesion=requerida`, `error` o `registrado`: así una página que no
acepta la sesión no entra en un ciclo de redirecciones. La `/` lleva a la entrada, y el login y el
registro conservan `next` entre sí.

## Clientes de servicio

Un cliente de servicio es un microservicio que llama a la API de otro, por ejemplo `sales`
creando intentos de pago en payments. No es un usuario: no hace login, no tiene sesiones y no
aparece en la administración de usuarios.

### Declarar un cliente

Los clientes se declaran por variables de entorno de identity. identity los sincroniza al
arrancar: crea los nuevos, actualiza roles y secretos y desactiva los que ya no están en la lista.

```bash
SERVICE_CLIENTS=sales,payments-simulador
SERVICE_CLIENT_SALES_SECRET=dev-sales-secret-change-me     # 16 caracteres o más
SERVICE_CLIENT_SALES_ROLES=payments:client,catalog:reader,notifications:send  # solo roles <servicio>:<rol>
SERVICE_TOKEN_TTL_SECONDS=300
```

- El `<ID>` de las variables es el `client_id` en mayúsculas con `-` cambiado por `_`
  (`payments-simulador` usa `SERVICE_CLIENT_PAYMENTS_SIMULADOR_SECRET`).
- Un cliente solo puede tener roles con prefijo de servicio. Un rol de negocio (`admin`,
  `event_owner`, `customer`), un secreto corto o faltante, o un `client_id` que no sea
  `[a-z0-9-]+` hacen fallar el arranque con un mensaje que nombra la variable.
- identity guarda solo el hash argon2 del secreto. Los secretos del `docker-compose.yml` son
  **solo de desarrollo**: fuera de la máquina local, definirlos con variables de entorno del
  despliegue.

### Pedir un token

```bash
# credenciales en HTTP Basic (recomendado)
curl -s -u sales:dev-sales-secret-change-me -d grant_type=client_credentials \
  http://localhost:8001/api/v1/oauth/token

# o en el cuerpo
curl -s -d grant_type=client_credentials -d client_id=sales \
  -d client_secret=dev-sales-secret-change-me http://localhost:8001/api/v1/oauth/token
```

Respuesta: `{"access_token": "...", "token_type": "Bearer", "expires_in": 300}`. El token tiene
`sub` `svc:sales`, los roles del cliente y `token_use` `service`. Se usa como cualquier access
token: `Authorization: Bearer <token>`.

| Código | Cuerpo | Cuándo |
|---|---|---|
| 200 | token | credenciales correctas |
| 400 | `{"error": "invalid_request"}` | falta un dato o se mandan credenciales por dos vías |
| 400 | `{"error": "unsupported_grant_type"}` | `grant_type` distinto de `client_credentials` |
| 401 | `{"error": "invalid_client"}` | cliente inexistente, inactivo o secreto incorrecto (no se distingue cuál) |
| 429 | `{"error": "slow_down"}` y `Retry-After` | 10 fallos de ese cliente desde la misma IP en 5 minutos |

## Roles y permisos de administración

| Acción | `admin` | `identity:admin` |
|---|---|---|
| Ver usuarios y solicitudes | sí | sí |
| Asignar, quitar, aprobar o rechazar roles comunes | sí | sí |
| Asignar, quitar, aprobar o rechazar `admin` y cualquier `<servicio>:admin` | sí | no |
| Modificar cuentas ajenas con `admin` o `identity:admin` | sí | no |
| Activar y desactivar cuentas | sí | no |

Un rol **común** es el que no es `admin` ni termina en `:admin`. Es una convención con peso: un rol de
administración de un servicio tiene que llamarse `<servicio>:admin`, porque cualquier otro lo puede
asignar un `identity:admin`. La regla está en `identity/domain/permisos.py` y la usan la API y las
páginas. Se evalúa con los roles del token: un permiso quitado se respeta cuando vence (15 minutos como
máximo).

### Roles de negocio excluyentes

Una cuenta es cliente (`customer`) o administra u organiza (`admin`, `event_owner`), nunca las dos cosas
y nunca ninguna: siempre tiene un rol de negocio.
La regla vive en el agregado `Usuario` (`identity/domain/usuario.py`) y la aplican la API, las páginas, las
solicitudes de roles y la baja por un servicio:

- Asignar o aprobar `admin` o `event_owner` quita `customer` en la misma transacción.
- Revocar el último de los dos devuelve `customer`.
- Asignar `customer` a una cuenta con `admin` o `event_owner` responde 409.
- Revocar `customer` responde 409: solo se quita al asignar `admin` o `event_owner`. En `/admin/usuarios`
  no tiene "Quitar".
- Los roles `<servicio>:<permiso>` no cuentan para esta regla.

El `customer` que se quita o se devuelve se publica como `RolRevocado` o `RolAsignado`. La migración
`c4e1a7d2f905` normalizó las cuentas creadas antes de la regla, y `673363b0e71b` le asigna `customer` a
toda cuenta que había quedado sin rol de negocio (activa o no); ninguna de las dos publica eventos.

## Solicitudes de roles

El servicio dueño de un rol (catalog, para `event_owner`) valida sus condiciones, guarda los datos y le
pide a identity que se apruebe el rol. Identity no conoce las condiciones ni recibe los datos: solo un
resumen, un link al detalle y una referencia. Un administrador lo decide en `/admin/solicitudes`.

| Endpoint | Token | Qué hace |
|---|---|---|
| `POST /api/v1/role-requests` | servicio | pide el rol (201) o actualiza su pendiente (200) |
| `GET /api/v1/role-requests[/{id}]` | servicio | consulta las propias |
| `POST /api/v1/role-requests/{id}/cancel` | servicio | cancela una propia pendiente |
| `POST /api/v1/role-revocations` | servicio | quita un rol, en el momento y sin aprobación |
| `GET /api/v1/admin/role-requests[/{id}]` | usuario | consulta todas |
| `POST /api/v1/admin/role-requests/{id}/approve` y `/reject` | usuario | decide una pendiente |

- Los de servicio exigen `identity:role_manager` y un rol habilitado para ese cliente; los de usuario,
  `admin` o `identity:admin`. Cada grupo rechaza el otro tipo de token.
- Estados: `pendiente`, `aprobada`, `rechazada` y `cancelada` (los tres últimos, finales). Hay una sola
  pendiente por usuario y rol. Decidir una que ya no está pendiente responde 409 con su `estado`.
- Asignar el rol directamente cierra la pendiente como aprobada, y desactivar la cuenta la rechaza.
- El resumen y la referencia **no deben llevar datos personales**: la referencia viaja en los eventos. El
  link tiene que apuntar a un origen de `AUTH_ALLOWED_ORIGINS`.

**Eventos** (versión 1, stream `identity:events:solicitud_rol`): `SolicitudRolCreada`,
`SolicitudRolAprobada`, `SolicitudRolRechazada` y `SolicitudRolCancelada`, con `solicitud_id`, `user_id`,
`rol`, `servicio`, `referencia` y, en las decisiones, `decidida_por`. Los cambios de roles siguen en
`identity:events:usuario` (`RolAsignado`, `RolRevocado`); entre los dos streams no hay orden garantizado.
En una baja hecha por un servicio, `revocado_por` es `svc:<client_id>`.

**Habilitar un rol nuevo** es solo configuración, en el cliente del servicio dueño:

```bash
SERVICE_CLIENT_PAYMENTS_ROLES=...,identity:role_manager
SERVICE_CLIENT_PAYMENTS_MANAGED_ROLES=payments:operador
```

La lista vale para pedir y para quitar, y nunca admite `admin`: con una configuración inválida identity no
arranca.

## Tests

```bash
uv run pytest -m "not integration"   # unitarios
uv run pytest                        # todos (requiere Docker: PostgreSQL y Redis con testcontainers)
```
