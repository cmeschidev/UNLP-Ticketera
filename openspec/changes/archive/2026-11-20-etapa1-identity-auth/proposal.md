# Proposal

## Why

La Ticketera tiene tres tipos de usuario (administradores, event owners y clientes), y ningún
servicio de negocio puede funcionar sin saber quién hace cada request ni con qué rol: el
catálogo necesita distinguir al organizador de un evento, y las ventas, al cliente que compra.
Hace falta un único servicio, `identity`, que sea el dueño de los usuarios, las credenciales y
los roles, y que emita los tokens que el resto de los servicios valida con `ticketera-auth`
(`etapa1-platform-auth`). Es el primer microservicio del sistema (N = 1) y el resto depende de
él.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf` y cubre **autenticación**, los
**tres tipos de usuario** del enunciado con sus roles, y los **mockups** de las pantallas de
identity.

## What Changes

- Nuevo microservicio `services/identity/` (Reflex con una API FastAPI montada, DDD por
  capas), con su schema y su usuario de PostgreSQL, su Dockerfile y su contenedor en
  `docker-compose.yml`. Usa la interfaz en `:3001` y la API en `:8001`, con Swagger en
  `/docs`, `/health` y `/health/ready`.
- **Cuentas de usuario:** autoregistro de clientes (con email único sin distinguir mayúsculas
  de minúsculas, y contraseña de al menos 8 caracteres hasheada con Argon2id), consulta de la
  propia cuenta, y desactivación y reactivación de usuarios por un admin (un admin no puede
  desactivarse ni quitarse el rol `admin` a sí mismo). La Etapa I no incluye verificación de
  email ni recuperación de contraseña.
- **Admin inicial:** al arrancar, identity crea el primer admin a partir de variables de
  entorno, de forma idempotente (con valores por defecto para uso local).
- **Sesiones:**
  - El login con email y contraseña emite un access token JWT RS256 de 15 minutos (`sub`,
    `roles`, `iat`, `exp`, `iss`, `jti`) y un refresh token opaco de 7 días, ambos en cookies
    `HttpOnly` y `SameSite=Lax`. El access token se emite con `Path=/` y el refresh token con
    `Path=/api/v1/auth`.
  - El refresh token se guarda hasheado, se rota en cada uso, y si se reutiliza un token ya
    rotado se revoca toda su familia.
  - Desde la interfaz, el login es un POST de formulario HTML a la API de identity, que setea
    las cookies y redirige. Los event handlers de Reflex corren por websocket y no pueden setear
    cookies `HttpOnly`. Los clientes de la API usan el login JSON, que además devuelve el access
    token en el cuerpo.
  - La renovación se hace por redirección (`GET /api/v1/auth/refresh?next=<url>`), que vuelve a
    `next` con `auth_refreshed=1` agregado (contrato de `etapa1-platform-auth`). `next` solo
    puede apuntar a orígenes permitidos.
  - Un refresh concurrente con el mismo token (por ejemplo, dos pestañas a la vez) dentro de un
    período de gracia corto no se toma como reuso.
  - El logout revoca el refresh token y borra las cookies.
  - El login tiene rate limit por IP y por email en Redis (429 con `Retry-After`) y no bloquea
    cuentas.
- **Clave de firma:** un par RSA. En desarrollo se genera al primer arranque y se guarda en un
  volumen. La clave pública se publica en `GET /api/v1/auth/jwks` con su `kid`. La Etapa I no
  incluye rotación de claves.
- **Roles:**
  - Los roles de negocio son `admin`, `event_owner` y `customer`, y un usuario puede tener
    varios.
  - Al registrarse, el usuario recibe `customer`.
  - Solo un admin puede asignar o revocar roles; así se promueve a un usuario a
    `event_owner`.
  - Los roles se reflejan en el próximo access token. Revocar un rol o desactivar al usuario
    tiene efecto en 15 minutos como máximo, y desactivarlo revoca sus refresh tokens al
    momento.
- **Eventos de dominio** por outbox a Redis Streams: `UsuarioRegistrado`, `RolAsignado`,
  `RolRevocado`, `UsuarioDesactivado` y `UsuarioReactivado` (versionados, con `request_id` y sin
  datos personales como el email). Ningún servicio los
  consume todavía.
- **Interfaz Reflex:** pantallas de login, registro y "mi cuenta", y una pantalla de admin para
  listar usuarios, asignar o revocar roles y desactivar. Los mockups van en
  `docs/mockups/identity/`.
- **Datos demo** idempotentes: un usuario de cada rol, con credenciales documentadas en el
  README.
- Usa `ticketera-logging` (logging y bitácora de solicitudes) y `ticketera-auth` (protección de
  sus propios endpoints).

## Capabilities

### New Capabilities
- `identity/user-accounts`: el ciclo de vida de una cuenta: registro, unicidad del email,
  política de contraseña, consulta de la propia cuenta, desactivación, admin inicial y
  usuarios demo.
- `identity/sessions`: login, emisión y renovación de tokens (access y refresh con rotación y
  detección de reuso), logout, revocación, rate limit del login y publicación de la clave
  pública (JWKS).
- `identity/role-management`: los roles de negocio, quién puede asignarlos o revocarlos, cómo
  se reflejan en los tokens y los eventos que se publican al cambiarlos.

### Modified Capabilities
<!-- Ninguna: agregar el servicio a `SERVICES`, al compose y al README cumple los requisitos
     existentes de `platform/local-deployment` y `platform/service-databases` sin
     cambiarlos. -->

## Impact

- **Código:** nuevo `services/identity/` (domain, application, infrastructure, presentation y
  tests unit/integration), con migraciones de Alembic en el schema `identity`.
- **APIs:** `/api/v1/auth/*` (register, login, refresh, logout, jwks) y `/api/v1/users/*` (me,
  listado, roles y desactivación para admin). Las rutas de auth y los nombres de las cookies
  siguen el contrato fijado por `etapa1-platform-auth`.
- **Dependencias:** Argon2 (`argon2-cffi`), la librería JWT/JOSE elegida en `ticketera-auth`,
  Redis (rate limit y outbox) y los paquetes compartidos `ticketera-logging` y
  `ticketera-auth`.
- **Infraestructura:**
  - `docker-compose.yml`: contenedor `identity`, `identity` agregado a `SERVICES` del db-init,
    un volumen para la clave de firma y variables del admin inicial.
  - `.env.example`.
- **Documentación:** README (puertos, URLs, credenciales demo, verificación),
  `docs/mockups/identity/` y la entrada en `docs/bitacora.md` al archivar.
- **Orden:** requiere que `etapa1-platform-auth` esté integrado en `service/platform` (y por lo
  tanto disponible para `service/identity`).

## Rollback

Revertir el merge en `service/identity`: se elimina el servicio y su contenedor, se lo quita de
`SERVICES` y se restauran el compose, `.env.example` y el README. Los datos del schema
`identity` y el volumen de la clave se descartan con `docker compose down -v`. Como ningún
servicio depende todavía de identity, el rollback no afecta a otros servicios. Una vez que el
catálogo dependa de identity, revertirlo exige revertir primero esas integraciones.
