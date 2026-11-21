# Design

## Context

- Es el primer microservicio. Del lado de la plataforma ya están el workspace uv,
  `ticketera-dbtools` (`db-init` aprovisiona los servicios de `SERVICES`, que hoy está vacío) y
  `ticketera-logging`. `etapa1-platform-auth` agrega `ticketera-auth` y fija el contrato que
  identity implementa (cookies, claims, rutas de JWKS/refresh/login y `auth_refreshed=1`; ver la
  decisión 7 de su design).
- El compose tiene una dependencia provisoria `redis → db-init`, que hacía que `up --wait`
  aceptara la salida de `db-init`. Este change la mueve a `identity`.
- **Bounded context:** Identidad y Acceso (`services/identity`, N = 1: UI `:3001`, API `:8001`).
  - **Agregado `Usuario`:** id, email normalizado, nombre, hash de contraseña, roles, activo,
    fecha de alta, versión.
  - **Agregado `SesionRefresh`:** una familia de refresh tokens (una por login), con sus tokens
    (hash, emitido, vence, rotado, reemplazado por) y su revocación.
  - **Eventos de dominio:** `UsuarioRegistrado`, `RolAsignado`, `RolRevocado`,
    `UsuarioDesactivado` y `UsuarioReactivado`.
- Requisitos: specs `identity/user-accounts`, `identity/sessions` e `identity/role-management`.
  Motivación: proposal.md.

## Goals / Non-Goals

**Goals:**
- Que identity sirva de molde para los próximos servicios: estructura DDD, Reflex con la API
  montada, migraciones, healthchecks, outbox, Dockerfile y tests.
- Que el sistema completo levante con `docker compose up --build`, con usuarios demo listos para
  probar.

**Non-Goals:**
- Verificación de email, recuperación de contraseña, cambio de contraseña o de datos de la
  cuenta y OAuth/login social.
- Rotación de la clave de firma y varias claves activas a la vez.
- Consumidores de los eventos de identity. El primero será el de recomendaciones, en la
  Etapa II.
- Un template genérico de servicio. Identity es la referencia; extraer un template, si hace
  falta, va en otro change.

## Decisions

### 1. Estructura del servicio

```
services/identity/
  pyproject.toml          # deps: reflex, ticketera-logging, ticketera-auth, argon2-cffi,
                          #       pyjwt[crypto], redis, email-validator
  rxconfig.py             # app_name, db_url=DATABASE_URL, puertos 3001/8001, api_url publica
  Dockerfile, entrypoint.sh
  alembic/                # migraciones (reflex db makemigrations / migrate), schema identity
  identity/
    identity.py           # rx.App(api_transformer=api.app) + paginas
    domain/               # Usuario, SesionRefresh, Email, Rol, eventos, errores, repositorios (Protocol)
    application/          # casos de uso + puertos (PasswordHasher, TokenIssuer, RateLimiter, Clock, UnitOfWork)
    infrastructure/       # rx.Model (UsuarioRow, RolRow, RefreshTokenRow, OutboxRow), repos SQL,
                          # argon2, firma RS256 + claves, rate limit Redis, relay del outbox, bootstrap
    presentation/
      api/                # routers FastAPI + DTOs Pydantic, dependencias ticketera-auth
      pages/              # login, registro, cuenta, admin_usuarios + sus State
  tests/unit/  tests/integration/
```

El dominio no importa Reflex, SQLModel ni FastAPI. Los casos de uso reciben puertos, y los
tests unitarios usan implementaciones en memoria.

### 2. Endpoints

Todos van bajo `/api/v1`. Las respuestas de error usan `{"detail": "..."}`. Las dependencias
`current_user` y `require_roles` vienen de `ticketera-auth`.

| Método y path | Rol | Request | Respuesta OK | Errores |
|---|---|---|---|---|
| `POST /auth/register` | público | `RegistroIn {email, nombre (1-100), password (8-128)}` | 201 `UsuarioOut` | 409 email existente, 422 |
| `POST /auth/login` | público | `LoginIn {email, password}` | 200 `TokenOut {access_token, token_type, expires_in}` + cookies | 401, 422, 429 |
| `POST /auth/login/form` | público (control de `Origin`) | form `email, password, next?` | 303 → `next` + cookies | 303 → login de la UI con `error=credenciales` (o `error=limite` con 429 lógico), 403 por origen |
| `GET /auth/refresh?next=` | cookie refresh | — | 302 → `next` + `auth_refreshed=1` + cookies | 302 → login de la UI |
| `POST /auth/refresh` | cookie refresh | — | 200 `TokenOut` + cookies | 401 |
| `POST /auth/logout?next=` | — (control de `Origin`) | — | 204, o 303 → `next` | 403 por origen |
| `GET /auth/jwks` | público | — | 200 `{"keys": [JWK]}` | — |
| `GET /users/me` | autenticado | — | 200 `UsuarioOut` | 401 |
| `GET /users?email=&role=&page=&size=` | `admin` | — | 200 `PaginaUsuarios {items, page, size, total}` | 401, 403, 422 |
| `GET /users/{id}` | `admin` | — | 200 `UsuarioOut` | 401, 403, 404 |
| `PUT /users/{id}/roles/{rol}` | `admin` | — | 200 `UsuarioOut` | 401, 403, 404, 422 rol inválido |
| `DELETE /users/{id}/roles/{rol}` | `admin` | — | 200 `UsuarioOut` | 401, 403, 404, 409 propio admin, 422 |
| `POST /users/{id}/deactivate` | `admin` | — | 200 `UsuarioOut` | 401, 403, 404, 409 propio |
| `POST /users/{id}/activate` | `admin` | — | 200 `UsuarioOut` | 401, 403, 404 |
| `GET /health`, `GET /health/ready` | público | — | 200 / 200 si responden la base y Redis, 503 si no | — |

`UsuarioOut = {id, email, nombre, roles: [str], activo, creado_en}`. `size` está acotado
a 100.

Para los endpoints que modifican usuarios no se usa `Idempotency-Key`: son idempotentes por
naturaleza (PUT y DELETE de un rol, activar y desactivar), y el registro repetido responde 409.
`Idempotency-Key` queda para la compra, el pago y la devolución.

### 3. Login desde la interfaz: formulario HTML, no un event handler

Los event handlers de Reflex corren por websocket, y desde ahí no se puede setear una cookie
`HttpOnly`: `rx.Cookie` la escribe JavaScript. Por eso la página `/login` renderiza un
`<form method="post" action="<identity_api>/api/v1/auth/login/form">` nativo, sin `on_submit`.
El navegador hace una navegación de primer nivel y la respuesta 303 setea las cookies.

```
Navegador                 identity UI (:3001)            identity API (:8001)
  | GET /login?next=X          |                               |
  |--------------------------->| form action=API/login/form    |
  |<---------------------------|                               |
  | POST /api/v1/auth/login/form  (email, password, next=X)    |
  |----------------------------------------------------------->| rate limit -> verificar argon2
  |                            |                               | crear SesionRefresh (familia + token)
  |<-- 303 Location: X  Set-Cookie access_token, refresh_token-|
  | GET X (p.ej. :3002/mis-eventos) con cookies                |
```

El registro sí usa un event handler, que llama al caso de uso en el mismo proceso: no necesita
cookies. Al terminar redirige a `/login?registrado=1`. El logout es otro formulario nativo, a
`POST /auth/logout?next=<identity_ui>/login`.

- **Alternativa: código de intercambio.** El handler valida las credenciales, genera un código
  de un solo uso y redirige a `GET /auth/session?code=`, que setea las cookies. Se descarta
  porque agrega estado y un endpoint más. Queda como plan B si `rx.el.form` no permite un
  `action` nativo en la versión de Reflex que se use (ver Risks).

**Verificación con Reflex 0.11.0 (tarea 1.3):** `rx.el.form(...)` sin `on_submit` **no** hace un
POST nativo: `Form.create` le agrega `on_submit=prevent_default` y el JSX compilado tiene
`onSubmit: handleSubmit_…` con `ev.preventDefault()`. Pasando `on_submit=None` de forma explícita,
el `<form>` compilado queda solo con `action` y `method`, sin `onSubmit`, y el navegador hace el
POST nativo. Se verificó compilando una página de prueba temporal (`reflex compile`) e
inspeccionando el JSX generado. Los formularios de login y logout se crean con
`on_submit=None`; no hace falta el código de intercambio.

### 4. Tokens y claves

- **Access token:** RS256, header `kid`, claims `sub`, `roles` (ordenados), `iat`, `exp`
  (`ACCESS_TOKEN_TTL_SECONDS`, 900), `iss` (`identity`) y `jti` (uuid4).
- **Clave:** RSA 2048 en PEM, en `SIGNING_KEY_PATH` (`/data/keys/signing.pem`, volumen
  `identity-keys`). Al arrancar se carga, o se genera si no existe, escribiendo a un archivo
  temporal y renombrándolo de forma atómica, con un `flock` para que dos réplicas no la generen
  a la vez. El `kid` es el thumbprint RFC 7638 (SHA-256, base64url) de la clave pública.
- **Validación propia:** identity monta `RequestLogMiddleware` con un `JwtAuthenticator` de
  `ticketera-auth` que usa un `StaticKeyProvider` con su propia clave pública. No se consulta a
  sí mismo por HTTP.

### 5. Refresh tokens: rotación, reuso y concurrencia

Tablas `sesion_refresh (id, usuario_id, creada_en, revocada_en)` y `refresh_token (id,
sesion_id, token_hash UNIQUE, emitido_en, vence_en, rotado_en, reemplazado_por)`. El valor es
`secrets.token_urlsafe(32)` y se guarda con `sha256(valor)`. Con 256 bits de entropía no hace
falta un hash lento.

```
refresh(valor):
  BEGIN
  fila = SELECT ... FROM refresh_token WHERE token_hash = sha256(valor) FOR UPDATE   # serializa
  si no existe / vencido / sesion revocada / usuario inactivo -> rechazar (borrar cookie)
  si fila.rotado_en is null:
      nuevo = insertar token (misma sesion, vence = ahora + 7 d); fila.rotado_en = ahora; fila.reemplazado_por = nuevo
      emitir access (roles actuales) ; Set-Cookie access + refresh(nuevo)
  sino si ahora - fila.rotado_en <= REFRESH_REUSE_GRACE_SECONDS (30):
      emitir solo access ; Set-Cookie access (el refresh no se toca)      # pestañas concurrentes
  sino:
      sesion.revocada_en = ahora ; log warning "refresh_reuse_detected" (sin el token) -> rechazar
  COMMIT
```

- **Bloqueo pesimista** (`SELECT ... FOR UPDATE`) sobre la fila del token. Dos renovaciones
  concurrentes con el mismo token se ejecutan una después de la otra: la segunda ve
  `rotado_en` reciente y entra por la rama de gracia. Se elige el bloqueo pesimista y no el
  optimista porque el conflicto es esperable (pestañas) y reintentar no aporta nada.
- Desactivar un usuario hace `UPDATE sesion_refresh SET revocada_en = now() WHERE usuario_id = ?
  AND revocada_en IS NULL` en la misma transacción.
- **Logout:** revoca la sesión del token de la cookie.
- **Limpieza:** las filas vencidas hace más de 30 días se borran en el arranque y una vez por
  día desde la tarea en segundo plano del relay.

### 6. Concurrencia sobre `Usuario`

- **Email único:** índice único sobre `email` (ya normalizado). Si dos registros concurrentes
  chocan, el `IntegrityError` del segundo se traduce a 409.
- **Roles:** tabla `usuario_rol (usuario_id, rol)` con PK compuesta, más una columna `version`
  en `usuario` como **bloqueo optimista**.
  - Asignar un rol hace `INSERT ... ON CONFLICT DO NOTHING`. El evento se registra en el outbox
    solo si se insertó la fila (`rowcount = 1`), así que dos asignaciones concurrentes publican un
    único `RolAsignado`.
  - Revocar un rol hace `DELETE`, y el evento se registra solo si `rowcount = 1`.
  - Activar o desactivar hace `UPDATE ... WHERE activo = <estado anterior>`, y el evento se
    registra solo si cambió una fila.

  Este patrón hace la idempotencia natural, sin locks explícitos. La columna `version` protege
  los cambios que leen y escriben el agregado completo.
- **Admin inicial y demo:** se crean con `INSERT ... ON CONFLICT (email) DO NOTHING` y
  `INSERT ... ON CONFLICT DO NOTHING` sobre el rol. Así dos réplicas que arrancan a la vez no
  fallan.

### 7. Outbox y eventos (contrato asíncrono)

- La tabla `outbox (id, event_id UNIQUE, event_type, version, stream, payload JSONB,
  occurred_at, request_id, published_at NULL)` se escribe en la misma transacción que el cambio.
- El **relay** es una tarea asyncio que se lanza en el `lifespan` de la app FastAPI montada. Cada
  1 s hace `SELECT ... WHERE published_at IS NULL ORDER BY id LIMIT 100 FOR UPDATE SKIP LOCKED`,
  un `XADD` a Redis por cada evento y marca `published_at`. `SKIP LOCKED` permite varias
  réplicas. Si Redis está caído, los eventos se quedan en la tabla y se reintentan en el próximo
  ciclo, con backoff de hasta 30 s y un log de advertencia. La entrega es *at-least-once*: los
  consumidores deduplican por `event_id`.
- **Stream:** `identity:events:usuario`, uno por agregado. El campo `event_type` distingue el
  tipo de evento.

| Evento | v | Datos |
|---|---|---|
| `UsuarioRegistrado` | 1 | `user_id`, `nombre`, `roles` |
| `RolAsignado` | 1 | `user_id`, `rol`, `asignado_por` |
| `RolRevocado` | 1 | `user_id`, `rol`, `revocado_por` |
| `UsuarioDesactivado` | 1 | `user_id`, `desactivado_por` |
| `UsuarioReactivado` | 1 | `user_id`, `reactivado_por` |

Todos los eventos llevan además `event_id`, `event_type`, `version`, `occurred_at` y
`request_id`. Los datos no incluyen el email, porque ningún consumidor lo necesita: los otros
servicios refieren a los usuarios por id.

### 8. Rate limit del login (Redis)

| Clave | Ventana | Límite | Qué cuenta |
|---|---|---|---|
| `identity:ratelimit:login:ip:<ip>` | 60 s | 30 | Todos los intentos |
| `identity:ratelimit:login:email:<sha256(email)>` | 15 min | 5 | Solo los intentos fallidos |

Se implementa con `INCR` + `EXPIRE NX` por ventana fija. La respuesta 429 lleva `Retry-After`
igual al TTL restante. El email se guarda hasheado para que no aparezca en claro en Redis.
**Si Redis falla, el login no se bloquea:** se registra un log de advertencia y se sigue, igual
que con los fallos de caché del config. La IP se toma de `scope["client"]`. En el compose no
hay proxy, así que `X-Forwarded-For` no se tiene en cuenta.

Para que no se pueda adivinar si un email existe midiendo el tiempo de respuesta, cuando el
email no existe se verifica igual contra un hash Argon2 fijo.

### 9. Interfaz Reflex

| Ruta | Acceso | Contenido |
|---|---|---|
| `/login` | público | Formulario nativo (decisión 3), mensajes de `error`/`registrado` y link a registro |
| `/registro` | público | Event handler, errores por campo y luego `/login?registrado=1` |
| `/cuenta` | autenticado | Datos y roles, botón de logout (formulario nativo) y link a admin si tiene `admin` |
| `/admin/usuarios` | `admin` | Tabla paginada con filtros por email y rol, asignar o revocar `event_owner` y `admin`, activar y desactivar |
| `/` | — | Redirige a `/cuenta` |

Las páginas protegidas llaman a `resolve_page_session` de `ticketera-auth` en `on_load`. Los
handlers de admin que modifican datos lo vuelven a llamar antes de ejecutar el caso de uso. Así,
un rol revocado durante la sesión se respeta en cuanto vence el access token.

Mockups en `docs/mockups/identity/`, uno por pantalla (SVG o PNG con su fuente editable).

### 10. Configuración

| Variable | Por defecto |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg://identity:identity@db:5432/ticketera` |
| `REDIS_URL` | `redis://redis:6379/0` |
| `ACCESS_TOKEN_TTL_SECONDS` / `REFRESH_TOKEN_TTL_SECONDS` | `900` / `604800` |
| `REFRESH_REUSE_GRACE_SECONDS` | `30` |
| `SIGNING_KEY_PATH` | `/data/keys/signing.pem` |
| `COOKIE_SECURE` / `COOKIE_DOMAIN` | `false` / sin definir (cookie host-only) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_NOMBRE` | `admin@ticketera.local` / `admin1234` / `Administrador` |
| `DEMO_DATA` | `true` (`owner@ticketera.local` y `cliente@ticketera.local`, contraseña `demo1234`) |
| `AUTH_*` | Las de `ticketera-auth`, incluido `AUTH_ALLOWED_ORIGINS` para validar `next` y `Origin` |
| `LOG_*` | Las de `ticketera-logging` |

### 11. Docker Compose

- **Contenedor `identity`:** se construye con `services/identity/Dockerfile`, con contexto en la
  raíz, porque necesita `uv.lock` y los paquetes del workspace.
  - Etapa de build: `uv sync --locked --package identity --no-dev` y `reflex export
    --frontend-only` (descarga bun/node durante el build).
  - Puertos `${IDENTITY_UI_PORT:-3001}:3001` y `${IDENTITY_API_PORT:-8001}:8001`.
  - Volúmenes `identity-keys:/data/keys` y `./logs:/app/logs`.
  - `depends_on`: `db-init` (`service_completed_successfully`), `db` y `redis`
    (`service_healthy`).
  - Healthcheck: `curl -f http://localhost:8001/health/ready`.
- **Entrypoint:** aplica `reflex db migrate` y después `reflex run --env prod`. El admin inicial
  y los datos demo se crean en el arranque de la app.
- `SERVICES` pasa a tener `identity` por defecto, y se quita la dependencia `redis → db-init`.
- `.env.example` y el README se actualizan con los puertos 3001/8001, Swagger en
  `http://localhost:8001/docs`, las credenciales demo y los pasos para verificar.

### Interacciones con otros servicios

- **Identity → otros servicios:** solo eventos asíncronos (Redis Streams). Si Redis falla, el
  outbox los retiene.
- **Otros servicios → identity:**
  - `GET /auth/jwks`, sincrónico. Su comportamiento ante fallas lo define `ticketera-auth`.
  - Redirecciones del navegador a `/auth/refresh` y `/login`.
- Identity no llama a ningún otro servicio.

**Caché:** identity no agrega cachés. El JWKS que cachean los demás servicios se describe en
`etapa1-platform-auth`.

## Risks / Trade-offs

- **[`rx.el.form` puede no permitir un `action` nativo sin interceptar el submit]** → La primera
  tarea de la interfaz lo verifica con la versión fijada de Reflex. Si no funciona, se usa el
  código de intercambio (decisión 3, alternativa), sin cambiar las specs.
- **[El build de Reflex descarga bun/node, y antivirus o proxies con inspección TLS pueden
  romperlo]** → Las versiones quedan fijadas, y el README documenta el problema y su solución
  (excepción de dominio en el antivirus).
- **[El período de gracia permite que un token robado se use hasta 30 s después de la rotación
  sin detección]** → Solo emite access tokens de 15 minutos, no refresh tokens nuevos. Es el
  costo de no desloguear al usuario que tiene varias pestañas.
- **[Rate limit en modo fail-open]** → Mientras Redis está caído, no hay protección contra fuerza
  bruta. Queda en una advertencia en el log, y Redis tiene healthcheck en el compose.
- **[Credenciales por defecto conocidas]** → Son solo para uso local, como dicen
  `.env.example` y el README. En producción se definen las variables.
- **[La clave de firma vive en un volumen: `down -v` la regenera e invalida todas las
  sesiones]** → Es el comportamiento esperado de un reset completo.

## Migration Plan

1. Requiere `etapa1-platform-auth` integrado en `service/platform`. Crear `service/identity`
   desde `main` (con platform ya integrado) y `feature/identity/etapa1-identity-auth` desde
   `service/identity`.
2. La primera migración de Alembic crea las tablas del schema `identity`.
3. **Rollback:** revertir el merge en `service/identity` y hacer `docker compose down -v` para
   descartar el schema y el volumen de la clave. Ningún otro servicio depende todavía de
   identity.

## Open Questions

- La versión exacta de Reflex se fija al crear el `pyproject.toml` del servicio: la última
  estable que sea compatible con el `sqlmodel` y el `fastapi` del workspace. No cambia las
  specs ni las tareas.

## Notas de implementación

Diferencias con lo planeado que surgieron al implementar (Reflex 0.11.0):

- **Modelos:** las tablas se definen con `SQLModel` y `table=True`, no con `rx.Model`, que Reflex
  0.11 marca como deprecado. `reflex db makemigrations` las incluye igual porque comparten
  `SQLModel.metadata`. La tabla `log_entry` de `ticketera-logging` entra en la misma migración.
- **Escrituras condicionales:** los `INSERT ... ON CONFLICT DO NOTHING` usan `RETURNING` para
  saber si insertaron una fila. SQLAlchemy solo garantiza `rowcount` para `UPDATE` y `DELETE`, y
  con `rowcount` las asignaciones concurrentes no registraban el evento. Los `UPDATE` y `DELETE`
  siguen usando `rowcount`.
- **Cliente de Redis:** sin reintentos propios y con timeouts de 0,5 s. Con los reintentos por
  defecto de redis-py, un login con Redis caído tardaba más de 10 s; el fail-open tiene que ser
  inmediato, y el relay del outbox ya tiene su propio backoff.
- **Emails `.local`:** `email-validator` rechaza los dominios de uso especial. Como las cuentas
  del admin inicial y demo usan `@ticketera.local`, se quita `local` de esa lista (la librería la
  documenta como configurable).
- **Contenedor:** en Reflex 0.11, `reflex run --env prod` corre frontend y backend en un mismo
  puerto y vuelve a compilar el frontend en cada arranque. Para mantener la interfaz en `:3001` y
  la API en `:8001`, el frontend se compila una vez en el build (`reflex export --frontend-only`)
  y en el arranque lo sirve granian con el mount de Reflex (`identity.frontend_server`), mientras
  la API corre con `reflex run --env prod --backend-only`. bun se copia de la imagen
  `oven/bun:1.4.4` (la versión que pide Reflex 0.11), así queda fijado y no se descarga su script.
- **Estado de Reflex:** con `REDIS_URL` definido, Reflex usa Redis como state manager, lo que
  permite más de un worker.
