# sales/service-base Specification

## Purpose

Define la base del microservicio sales (Ventas): cómo arranca con el resto del sistema,
cómo informa su salud, cómo documenta su API, cómo valida la sesión de identity en la API y en
su interfaz, y dónde guarda sus datos. Las reglas de negocio del servicio se especifican en sus
changes de dominio.

## Requirements

### Requirement: Contenedor del servicio
El sistema SHALL incluir un contenedor `sales`, construido con su propio Dockerfile, que publica
la interfaz en el puerto `3003` y la API en el puerto `8003`, aplica sus migraciones al
arrancar y arranca sin depender de que identity esté disponible.

#### Scenario: Levantar el sistema
- **GIVEN** un clon limpio del repositorio, sin `.env`
- **WHEN** se ejecuta `docker compose up --build --wait`
- **THEN** el contenedor `sales` queda `healthy`, `http://localhost:3003` responde con la
  interfaz y `http://localhost:8003/docs` con Swagger

#### Scenario: Reinicio con la base ya migrada
- **GIVEN** el sistema levantado una vez
- **WHEN** se reinicia el contenedor `sales`
- **THEN** las migraciones no hacen cambios y el contenedor vuelve a quedar `healthy`

### Requirement: Datos en un schema propio
El servicio SHALL guardar sus tablas, incluida `alembic_version`, en el schema `sales`, con un
usuario de base de datos que solo tiene permisos sobre ese schema. `db-init` SHALL aprovisionarlo
por defecto.

#### Scenario: Migración inicial
- **WHEN** se aplican las migraciones sobre una base aprovisionada
- **THEN** el schema `sales` contiene `log_entry`, `alembic_version`, `estado_venta_evento`,
  `inventario_sector`, `inventario_asiento`, `reserva`, `item_reserva`, `intento_reserva`,
  `outbox`, `orden` y `ticket`, y el schema `public` no tiene tablas

#### Scenario: Migraciones repetidas
- **GIVEN** la base ya migrada
- **WHEN** se vuelven a aplicar las migraciones
- **THEN** el comando termina bien sin cambios

#### Scenario: Bajar la migración de órdenes y tickets
- **GIVEN** la base migrada hasta la última versión
- **WHEN** se baja una versión
- **THEN** el schema `sales` vuelve a tener solo `log_entry`, `alembic_version`,
  `estado_venta_evento`, `inventario_sector`, `inventario_asiento`, `reserva`, `item_reserva`,
  `intento_reserva` y `outbox`

#### Scenario: Bajar la migración de reservas
- **GIVEN** la base migrada hasta la versión de reservas
- **WHEN** se baja una versión
- **THEN** el schema `sales` vuelve a tener solo `log_entry`, `alembic_version`,
  `estado_venta_evento`, `inventario_sector` e `inventario_asiento`

#### Scenario: Bajar la migración de inventario
- **GIVEN** la base migrada hasta la versión de inventario
- **WHEN** se baja una versión
- **THEN** el schema `sales` vuelve a tener solo `log_entry` y `alembic_version`

### Requirement: Healthchecks
El servicio SHALL exponer `GET /health` (liveness, siempre 200 mientras el proceso responde) y
`GET /health/ready`, que responde 200 solo si la base y Redis responden, y 503 en caso
contrario, indicando cuál falla.

#### Scenario: Dependencias disponibles
- **WHEN** se consulta `GET /health/ready` con la base y Redis disponibles
- **THEN** responde 200 con `{"status": "ok", "database": true, "redis": true}`

#### Scenario: Redis detenido
- **GIVEN** Redis no responde
- **WHEN** se consulta `GET /health/ready`
- **THEN** responde 503 con `{"status": "unavailable", "database": true, "redis": false}`, en
  menos de un segundo

#### Scenario: Base no disponible
- **GIVEN** la base no responde
- **WHEN** se consulta `GET /health/ready`
- **THEN** responde 503 con `"database": false`

### Requirement: API documentada
El servicio SHALL servir su especificación OpenAPI en `/openapi.json` y Swagger UI en `/docs`, con
el resumen, los tags, el modelo de respuesta y las respuestas de error de cada endpoint.

#### Scenario: Endpoints documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `GET /health`, `GET /health/ready` (200 y 503) y `GET /api/v1/sesion`
  (200 con `SesionOut`, 401, 403 y 503)

#### Scenario: Endpoints de inventario documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `PUT /api/v1/events/{event_id}/inventory` (200, 401, 403, 404, 409, 422,
  502 y 503) y `GET /api/v1/events/{event_id}/availability` (200, 404 y 422), cada uno con su
  modelo de respuesta

#### Scenario: Endpoints de reservas documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `POST /api/v1/reservations` (201, 200, 400, 401, 403, 404, 409, 422 y 503),
  con el header `Idempotency-Key`, y `GET /api/v1/reservations/{reservation_id}` (200, 401, 403,
  404 y 422), cada uno con su modelo de respuesta

#### Scenario: Endpoints de checkout, órdenes y tickets documentados
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `POST /api/v1/reservations/{reservation_id}/checkout` (201, 200, 400, 401,
  403, 404, 409, 422, 502 y 503) con el header `Idempotency-Key`,
  `GET /api/v1/orders/{order_id}` y `GET /api/v1/orders/{order_id}/tickets` (200, 401, 403, 404 y
  422) y `GET /api/v1/tickets` (200, 401 y 403), cada uno con su modelo de respuesta

#### Scenario: Detalle de un ticket documentado
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta `POST /api/v1/tickets/consulta` (200 con `TicketDetalleOut`, 401, 403, 404 y
  422), con el cuerpo `ConsultaTicketIn` y el código como UUID

### Requirement: Usuario autenticado por la API
`GET /api/v1/sesion` SHALL devolver el id y los roles del access token (header
`Authorization: Bearer` o cookie `access_token`), validado con las claves públicas de identity.
Sin un token válido MUST responder 401, y si no puede obtener las claves de identity MUST
responder 503.

#### Scenario: Token válido
- **GIVEN** un access token vigente emitido por identity con los roles `customer` y `event_owner`
- **WHEN** se consulta `GET /api/v1/sesion` con el token en el header o en la cookie
- **THEN** responde 200 con `user_id` y `roles` ordenados

#### Scenario: Sin token o con token inválido
- **WHEN** se consulta `GET /api/v1/sesion` sin token, con un token malformado, vencido o firmado
  con otra clave
- **THEN** responde 401

#### Scenario: Identity no disponible
- **GIVEN** las claves de identity no se pueden obtener y no hay claves en caché
- **WHEN** se consulta `GET /api/v1/sesion` con un token
- **THEN** responde 503

#### Scenario: Consultas simultáneas con el caché vacío
- **GIVEN** el servicio recién iniciado, sin claves de identity en caché
- **WHEN** llegan varias consultas con token al mismo tiempo
- **THEN** todas se validan con una única consulta al JWKS de identity (single-flight de
  `ticketera-auth`), porque la API y las páginas comparten el mismo proveedor de claves

### Requirement: Página inicial con sesión
La página `/` SHALL exigir una sesión de identity: con un access token válido muestra el id y los
roles del usuario; sin él redirige a renovar la sesión y, si ya se intentó, al login de identity
(contrato de `ticketera-auth`); si no se pueden obtener las claves de identity, muestra un aviso
sin redirigir.

#### Scenario: Usuario con sesión
- **GIVEN** la cookie `access_token` con un token válido
- **WHEN** se abre `http://localhost:3003/`
- **THEN** la página muestra el id del usuario y sus roles

#### Scenario: Sin sesión
- **GIVEN** no hay cookie de access token
- **WHEN** se abre la página
- **THEN** redirige a `/api/v1/auth/refresh` de identity con `next` igual a la URL de la página

#### Scenario: Sin sesión después de renovar
- **GIVEN** la URL tiene `auth_refreshed=1` y no hay access token
- **WHEN** se abre la página
- **THEN** redirige al login de identity con `next` igual a la URL sin `auth_refreshed`

#### Scenario: Identity no disponible
- **GIVEN** un token y las claves de identity no se pueden obtener
- **WHEN** se abre la página
- **THEN** muestra un aviso de que la sesión no se pudo validar, sin redirigir

### Requirement: Identidad visual común
La interfaz SHALL usar los assets compartidos de `assets/`: el logo en el encabezado, el favicon
y la hoja de estilos `ticketera.css`, servidos en `/shared/...`.

#### Scenario: Assets en la interfaz
- **WHEN** se piden `http://localhost:3003/shared/brand/logo.svg` y
  `http://localhost:3003/shared/styles/ticketera.css`
- **THEN** responden 200 con el mismo contenido que `assets/brand/logo.svg` y
  `assets/styles/ticketera.css`

### Requirement: Encabezado de las páginas de sales
Las páginas de evento, reserva, compra, entrada, mis entradas y mis reservas SHALL mostrar el mismo
encabezado: el logo, que lleva a `/events` de catalog; "Mis reservas", solo para un `customer` con
reservas pendientes o en proceso de pago; "Mis entradas", solo para un `customer` con tickets; y el menú de usuario como
último elemento. El encabezado MUST NOT mostrar un link "Inicio", porque repite lo que hace el logo.

#### Scenario: Visitante sin sesión
- **GIVEN** un visitante sin sesión
- **WHEN** abre `http://localhost:3003/eventos/e-1`
- **THEN** el encabezado muestra el logo y el menú de usuario, sin "Inicio", "Mis reservas" ni
  "Mis entradas"

#### Scenario: Logo hacia el catálogo
- **GIVEN** cualquier página de sales con encabezado
- **WHEN** se elige el logo
- **THEN** lleva a `/events` de la interfaz de catalog

#### Scenario: Cliente con reservas pendientes y entradas
- **GIVEN** un `customer` con una reserva pendiente y tickets comprados
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra, en este orden, el logo, "Mis reservas", "Mis entradas" y el menú
  de usuario, sin "Inicio"

#### Scenario: Cliente sin reservas ni entradas
- **GIVEN** un `customer` sin reservas pendientes ni tickets
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra solo el logo y el menú de usuario

#### Scenario: Usuario sin rol customer
- **GIVEN** un usuario con sesión y solo los roles `event_owner` o `admin`
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra el logo y el menú de usuario, sin "Mis reservas" ni "Mis entradas"
