# identity/service-statistics Specification

## Purpose
Define las estadísticas que identity publica con el contrato común de `platform/service-statistics`:
sus indicadores de cuentas, roles, solicitudes y eventos pendientes, su salud según la base y Redis, y
quién las puede leer. Las consumen el dashboard central y, más adelante, el mini dashboard de identity.

## Requirements

### Requirement: Indicadores de identity

`GET /api/v1/estadisticas` de identity SHALL responder el estado del servicio `identity` con su versión y estos indicadores, calculados al momento del pedido: `usuarios_activos`, `usuarios_inactivos`, la tabla `usuarios_por_rol` (columnas `rol` y `activos`, una fila por rol con al menos una cuenta activa, ordenadas por rol), `solicitudes_pendientes` y `eventos_sin_publicar`.

#### Scenario: Conteos de cuentas y roles

- **GIVEN** cuatro cuentas activas (una con `admin`, una con `event_owner` y dos con `customer`) y una cuenta desactivada con `customer`
- **WHEN** el dashboard pide `GET /api/v1/estadisticas` con su token de servicio
- **THEN** recibe 200 con `usuarios_activos` 4, `usuarios_inactivos` 1 y la tabla `usuarios_por_rol` con las filas `admin` 1, `customer` 2 y `event_owner` 1

#### Scenario: Pendientes de procesar

- **GIVEN** dos solicitudes de rol pendientes, una aprobada y un evento del outbox sin publicar
- **WHEN** se piden las estadísticas
- **THEN** `solicitudes_pendientes` vale 2 y `eventos_sin_publicar` vale 1

#### Scenario: Pedidos simultáneos

- **GIVEN** las mismas cuentas
- **WHEN** llegan dos pedidos de estadísticas al mismo tiempo
- **THEN** los dos reciben 200 con los mismos conteos, y ninguno modifica datos

### Requirement: Salud y dependencias de identity

Las estadísticas de identity SHALL informar las dependencias `postgres` (tipo `base`) y `redis` (tipo `redis`) con el mismo chequeo que `/health/ready`. La salud MUST ser `ok` con las dos disponibles, `degradado` si solo falla Redis, y `caido` si falla la base. Con la base caída responde 200 sin indicadores.

#### Scenario: Todo disponible

- **GIVEN** la base y Redis responden
- **WHEN** se piden las estadísticas
- **THEN** la salud es `ok` y las dos dependencias están en `ok`

#### Scenario: Redis caído

- **GIVEN** la base responde y Redis no
- **WHEN** se piden las estadísticas
- **THEN** recibe 200 con salud `degradado`, `redis` en `caido` y los indicadores calculados

#### Scenario: Base caída

- **GIVEN** la base no responde
- **WHEN** se piden las estadísticas
- **THEN** recibe 200 con salud `caido`, `postgres` en `caido` y la lista de indicadores vacía

### Requirement: Quién lee las estadísticas de identity

La ruta SHALL aceptar el token de servicio con `identity:stats_reader` y a los usuarios con `admin` o `identity:admin`. MUST responder 401 sin token, y 403 a un usuario sin esos roles, a un token de servicio sin `identity:stats_reader` y a un usuario que solo tenga `identity:stats_reader`.

#### Scenario: Administrador de identity

- **GIVEN** un usuario con `identity:admin`
- **WHEN** pide `GET /api/v1/estadisticas`
- **THEN** recibe 200

#### Scenario: Sin token

- **GIVEN** un pedido sin token
- **WHEN** pide `GET /api/v1/estadisticas`
- **THEN** recibe 401

#### Scenario: Cliente

- **GIVEN** un usuario con solo `customer`
- **WHEN** pide `GET /api/v1/estadisticas`
- **THEN** recibe 403

#### Scenario: Servicio sin el rol

- **GIVEN** el token de servicio de notifications, con `identity:contact_reader` y sin `identity:stats_reader`
- **WHEN** pide `GET /api/v1/estadisticas`
- **THEN** recibe 403

#### Scenario: Usuario con el rol de servicio

- **GIVEN** un usuario al que se le asignó `identity:stats_reader`
- **WHEN** pide `GET /api/v1/estadisticas`
- **THEN** recibe 403, porque ese rol solo vale en un token de servicio

### Requirement: Página de estado de identity

La interfaz de identity SHALL tener la página `/admin/estado` para `admin` e `identity:admin`, con la salud, las dependencias y los indicadores de identity calculados al abrirla, con el mismo formato que el dashboard central, la hora del cálculo y un botón "Refrescar". `/admin/usuarios` MUST tener un link a ella.

#### Scenario: Administrador de identity

- **GIVEN** un usuario con `identity:admin` y sesión iniciada
- **WHEN** abre `/admin/estado`
- **THEN** ve la salud `ok`, `postgres` y `redis` en `ok`, los usuarios activos e inactivos, la tabla por rol, las solicitudes pendientes y los eventos sin publicar

#### Scenario: Refrescar

- **GIVEN** la página abierta y una cuenta nueva registrada después
- **WHEN** aprieta "Refrescar"
- **THEN** `usuarios_activos` suma uno y la hora del cálculo cambia

#### Scenario: Sin permiso

- **GIVEN** un usuario con `customer` o con `event_owner`
- **WHEN** abre `/admin/estado`
- **THEN** ve "No tenés permiso para ver esta página." y ningún indicador

#### Scenario: Sin sesión

- **GIVEN** un visitante sin sesión
- **WHEN** abre `/admin/estado`
- **THEN** se lo lleva al login con `next` hacia `/admin/estado`

#### Scenario: Redis caído

- **GIVEN** la base responde y Redis no, con una sesión ya validada
- **WHEN** el administrador aprieta "Refrescar"
- **THEN** ve la salud `degradado`, `redis` en `caido` y los indicadores

#### Scenario: Link desde Usuarios

- **GIVEN** un administrador en `/admin/usuarios`
- **WHEN** sigue el link "Estado del servicio"
- **THEN** llega a `/admin/estado`
