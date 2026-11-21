# identity/role-management Specification

## Purpose

Define los roles de la Ticketera, quién puede asignarlos o revocarlos, cómo se reflejan en los
tokens y qué eventos publica identity al cambiarlos, siendo identity el único servicio que
administra roles.

## Requirements

### Requirement: Roles válidos
Un rol SHALL ser uno de los roles de negocio (`admin`, `event_owner` o `customer`) o un permiso
con prefijo de servicio, de la forma `<servicio>:<rol>` (minúsculas, dígitos y guion bajo). Un
usuario SHALL poder tener varios roles a la vez, sin repetidos.

#### Scenario: Rol desconocido
- **WHEN** un admin intenta asignar el rol `superuser`
- **THEN** se responde 422 y los roles del usuario no cambian

#### Scenario: Permiso con prefijo de servicio
- **WHEN** un admin asigna el rol `catalog:moderator`
- **THEN** la asignación se acepta

### Requirement: Asignación de roles
`PUT /api/v1/users/{id}/roles/{rol}` SHALL agregar el rol al usuario y responder 200 con la
cuenta actualizada. SHALL exigir el rol `admin` y SHALL ser idempotente: asignar un rol que el
usuario ya tiene responde 200 sin cambios.

#### Scenario: Promover a event owner
- **GIVEN** un usuario con rol `customer`
- **WHEN** un admin envía `PUT /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200 con roles `customer` y `event_owner`, y se publica `RolAsignado`

#### Scenario: Asignación repetida
- **GIVEN** un usuario que ya tiene `event_owner`
- **WHEN** un admin repite `PUT /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200, el rol aparece una sola vez y no se publica otro evento

#### Scenario: Asignaciones concurrentes
- **WHEN** llegan a la vez dos `PUT /api/v1/users/{id}/roles/event_owner` para el mismo usuario
- **THEN** los dos responden 200, el usuario tiene el rol una sola vez y se publica un único `RolAsignado`

#### Scenario: Asignación a un usuario inexistente
- **WHEN** un admin asigna un rol a un id que no existe
- **THEN** se responde 404

#### Scenario: Asignación sin rol admin
- **WHEN** un usuario con rol `event_owner` envía `PUT /api/v1/users/{id}/roles/admin`
- **THEN** se responde 403 y los roles no cambian

### Requirement: Revocación de roles
`DELETE /api/v1/users/{id}/roles/{rol}` SHALL quitar el rol y responder 200 con la cuenta
actualizada. SHALL exigir el rol `admin` y SHALL ser idempotente. Un admin MUST NOT poder
quitarse a sí mismo el rol `admin`.

#### Scenario: Revocar event owner
- **GIVEN** un usuario con roles `customer` y `event_owner`
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200 con rol `customer` y se publica `RolRevocado`

#### Scenario: Revocar un rol que no tiene
- **WHEN** un admin revoca `event_owner` a un usuario que no lo tiene
- **THEN** se responde 200 sin cambios y no se publica ningún evento

#### Scenario: Admin se quita su propio rol admin
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/admin` con su propio id
- **THEN** se responde 409 y conserva el rol `admin`

### Requirement: Roles reflejados en los tokens
Los tokens emitidos después de un cambio de roles SHALL incluir los roles actuales. Un access
token emitido antes del cambio SHALL seguir con los roles anteriores hasta que vence (15 minutos
como máximo).

#### Scenario: Rol revocado con sesión abierta
- **GIVEN** un usuario con `event_owner` y un access token vigente
- **WHEN** un admin le revoca `event_owner` y el usuario renueva su sesión
- **THEN** el access token nuevo no incluye `event_owner`

### Requirement: Eventos de cambios de usuarios
Identity SHALL publicar en Redis Streams `UsuarioRegistrado`, `RolAsignado`, `RolRevocado`,
`UsuarioDesactivado` y `UsuarioReactivado`, guardados en la misma transacción que el cambio
(outbox). El payload SHALL tener `event_id`, `event_type`, `version`, `occurred_at`,
`request_id` y los datos del cambio, sin email ni datos de credenciales.

#### Scenario: Evento de un rol asignado
- **WHEN** un admin asigna `event_owner` a un usuario
- **THEN** se publica `RolAsignado` (versión 1) con `user_id`, `rol`, `asignado_por` y el `request_id` del request

#### Scenario: Evento de un registro
- **WHEN** se registra un usuario
- **THEN** se publica `UsuarioRegistrado` con `user_id`, `nombre` y `roles`, sin el email ni la contraseña

#### Scenario: Cambio que falla
- **GIVEN** la transacción de una asignación de rol falla al confirmarse
- **WHEN** termina el request
- **THEN** el rol no cambia y no se publica ningún evento

#### Scenario: Redis caído al confirmar
- **GIVEN** Redis no responde
- **WHEN** un admin asigna un rol
- **THEN** la asignación responde 200 y el evento se publica cuando Redis vuelve a estar disponible
