# notifications/service-statistics Specification

## Purpose
Define las estadísticas que notifications publica con el contrato común de `platform/service-statistics`.
Cubre los indicadores de la cola y de los envíos recientes, la salud según la base, Redis y los circuitos
hacia el SMTP, el SMS e identity, y quién las puede leer. Las consume el dashboard central.

## Requirements

### Requirement: Indicadores de notifications

`GET /api/v1/estadisticas` de notifications SHALL responder el estado del servicio `notifications` con su versión y estos indicadores, calculados al pedirlos: `envios_pendientes`, `pendiente_mas_antiguo` (minutos; sin valor si no hay pendientes), `enviadas_24h` y `fallidas_24h` (entre los creados en las últimas 24 h) y la tabla `envios_por_canal` (canal, pendientes, enviadas_24h, fallidas_24h; filas `email` y `sms`).

#### Scenario: Cola y envíos recientes

- **GIVEN** tres envíos pendientes por email, el más antiguo creado hace 12 minutos, uno pendiente por SMS, cinco enviados y dos fallidos por email creados en las últimas 24 h, y un fallido creado hace dos días
- **WHEN** el dashboard pide `GET /api/v1/estadisticas` con su token de servicio
- **THEN** recibe 200 con `envios_pendientes` 4, `pendiente_mas_antiguo` 12, `enviadas_24h` 5 y `fallidas_24h` 2
- **AND** la tabla `envios_por_canal` tiene las filas `email` (3, 5, 2) y `sms` (1, 0, 0)

#### Scenario: Cola vacía

- **GIVEN** no hay envíos
- **WHEN** se piden las estadísticas
- **THEN** los conteos valen 0, `pendiente_mas_antiguo` no tiene valor y lleva la nota "sin pendientes", y la tabla tiene las filas `email` y `sms` en cero

#### Scenario: Pedidos simultáneos

- **GIVEN** los mismos envíos
- **WHEN** llegan dos pedidos de estadísticas al mismo tiempo
- **THEN** los dos reciben 200 con los mismos conteos, y ninguno modifica la cola ni toma envíos para entregar

### Requirement: Salud y dependencias de notifications

Las estadísticas SHALL informar `postgres` (tipo `base`) y `redis` (tipo `redis`) con el chequeo de `/health/ready`, y `smtp` (tipo `smtp`), `sms` e `identity` (tipo `otro`) según su circuito: `caido` si está abierto. La salud MUST ser `caido` si falla la base (200 sin indicadores), `degradado` si falla Redis o hay un circuito abierto, y si no `ok`.

#### Scenario: Todo disponible

- **GIVEN** la base y Redis responden y los tres circuitos están cerrados
- **WHEN** se piden las estadísticas
- **THEN** la salud es `ok` y las cinco dependencias están en `ok`

#### Scenario: SMTP con el circuito abierto

- **GIVEN** el circuito hacia el SMTP se abrió por fallas seguidas al entregar
- **WHEN** se piden las estadísticas
- **THEN** recibe 200 con salud `degradado`, `smtp` en `caido` con el detalle "circuito abierto" y los indicadores calculados

#### Scenario: Redis caído

- **GIVEN** la base responde y Redis no
- **WHEN** se piden las estadísticas
- **THEN** recibe 200 con salud `degradado`, `redis` en `caido` y los indicadores calculados
- **AND** `smtp`, `sms` e `identity` llevan el detalle "sin datos del circuito" porque su estado se guarda en Redis

#### Scenario: Base caída

- **GIVEN** la base no responde
- **WHEN** se piden las estadísticas
- **THEN** recibe 200 con salud `caido`, `postgres` en `caido` y la lista de indicadores vacía

### Requirement: Quién lee las estadísticas de notifications

La ruta SHALL aceptar el token de servicio con `notifications:stats_reader` y a los usuarios con `admin` o `notifications:admin`. MUST responder 401 sin token, y 403 a un usuario sin esos roles, a un token de servicio sin `notifications:stats_reader` y a un usuario que solo tenga `notifications:stats_reader`.

#### Scenario: Administrador de notifications

- **GIVEN** un usuario con `notifications:admin`
- **WHEN** pide las estadísticas
- **THEN** recibe 200

#### Scenario: Sin token

- **GIVEN** un pedido sin `Authorization`
- **WHEN** pide las estadísticas
- **THEN** recibe 401

#### Scenario: Roles que no alcanzan

- **GIVEN** un usuario con `customer`, un token de servicio sin `notifications:stats_reader` (por ejemplo el de sales, con `notifications:send`) y un usuario con `notifications:stats_reader`
- **WHEN** cada uno pide las estadísticas
- **THEN** los tres reciben 403
