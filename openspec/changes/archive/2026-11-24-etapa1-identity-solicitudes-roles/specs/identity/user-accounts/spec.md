# Spec Delta

## MODIFIED Requirements

### Requirement: Consulta de usuarios por un admin
`GET /api/v1/users` SHALL devolver una página de cuentas, filtrable por email (parcial) y por
rol, ordenada por fecha de alta. `GET /api/v1/users/{id}` SHALL devolver una cuenta. Ambos
endpoints SHALL exigir el rol `admin` o `identity:admin`.

#### Scenario: Listado filtrado por rol
- **GIVEN** existen cuentas con y sin el rol `event_owner`
- **WHEN** un admin envía `GET /api/v1/users?role=event_owner`
- **THEN** se responde 200 solo con las cuentas que tienen ese rol, con la información de paginación

#### Scenario: Usuario inexistente
- **WHEN** un admin envía `GET /api/v1/users/{id}` con un id que no existe
- **THEN** se responde 404

#### Scenario: Usuario sin rol admin
- **WHEN** un usuario con rol `customer` envía `GET /api/v1/users`
- **THEN** se responde 403

#### Scenario: Administrador de identity
- **WHEN** un `identity:admin` envía `GET /api/v1/users`
- **THEN** se responde 200 con el listado

### Requirement: Desactivación de usuarios
`POST /api/v1/users/{id}/deactivate` SHALL marcar la cuenta como inactiva y revocar al momento
todos sus refresh tokens. SHALL exigir el rol `admin` y SHALL ser idempotente. Un admin MUST NOT
poder desactivar su propia cuenta. Las solicitudes de roles pendientes de la cuenta SHALL pasar a
`rechazada` en la misma transacción, con ese admin como autor de la decisión.

#### Scenario: Desactivar un usuario activo
- **GIVEN** un usuario activo con una sesión abierta
- **WHEN** un admin envía `POST /api/v1/users/{id}/deactivate`
- **THEN** se responde 200 con `activo=false`, sus refresh tokens quedan revocados y se publica `UsuarioDesactivado`

#### Scenario: Desactivar dos veces
- **GIVEN** un usuario ya inactivo
- **WHEN** un admin repite `POST /api/v1/users/{id}/deactivate`
- **THEN** se responde 200 con `activo=false` y no se publica otro evento

#### Scenario: Admin intenta desactivarse
- **WHEN** un admin envía `POST /api/v1/users/{id}/deactivate` con su propio id
- **THEN** se responde 409 y su cuenta sigue activa

#### Scenario: Desactivar con solicitudes pendientes
- **GIVEN** un usuario con una solicitud pendiente de `event_owner`
- **WHEN** un admin lo desactiva
- **THEN** la solicitud queda `rechazada` y se publican `UsuarioDesactivado` y `SolicitudRolRechazada`

#### Scenario: Reactivar después
- **GIVEN** una solicitud rechazada al desactivar la cuenta
- **WHEN** un admin reactiva la cuenta
- **THEN** la solicitud sigue `rechazada`

#### Scenario: Aprobación y desactivación a la vez
- **WHEN** un admin aprueba la solicitud y otro desactiva la cuenta a la vez
- **THEN** la solicitud queda `aprobada` o `rechazada` según cuál se confirmó primero, y nunca pendiente

#### Scenario: Administrador de identity
- **WHEN** un `identity:admin` sin `admin` desactiva o reactiva una cuenta
- **THEN** se responde 403 y la cuenta no cambia
