# Spec Delta

## ADDED Requirements

### Requirement: Roles de negocio excluyentes
Una cuenta SHALL tener `customer` o alguno de `admin` y `event_owner`, nunca `customer` junto con
ellos. Al asignar `admin` o `event_owner`, identity SHALL quitar `customer` en la misma transacción.
Al revocar el último de `admin` y `event_owner`, SHALL devolver `customer`. Asignar `customer` a una
cuenta con `admin` o `event_owner` SHALL responder 409. Los roles `<servicio>:<permiso>` no cuentan
para esta regla.

#### Scenario: Asignar event owner a un cliente
- **GIVEN** un usuario con solo `customer`
- **WHEN** un admin le asigna `event_owner`
- **THEN** el usuario queda con `event_owner`, sin `customer`, y se publican `RolAsignado` de
  `event_owner` y `RolRevocado` de `customer`

#### Scenario: Asignar admin a un cliente
- **GIVEN** un usuario con solo `customer`
- **WHEN** un admin le asigna `admin`
- **THEN** el usuario queda con `admin`, sin `customer`

#### Scenario: Revocar el último rol excluyente
- **GIVEN** un usuario con solo `event_owner`
- **WHEN** un admin le revoca `event_owner`
- **THEN** el usuario queda con `customer` y se publican `RolRevocado` de `event_owner` y `RolAsignado`
  de `customer`

#### Scenario: Revocar uno de dos roles excluyentes
- **GIVEN** un usuario con `admin` y `event_owner`
- **WHEN** un admin le revoca `event_owner`
- **THEN** el usuario queda con `admin` y no recibe `customer`

#### Scenario: Asignar customer a un admin
- **GIVEN** un usuario con `admin`
- **WHEN** un admin le asigna `customer`
- **THEN** se responde 409 con un mensaje que explica que `customer` no se combina con `admin` ni
  `event_owner`, y los roles no cambian

#### Scenario: Roles de servicio
- **GIVEN** un usuario con `customer`
- **WHEN** un admin le asigna `catalog:admin`
- **THEN** el usuario queda con `customer` y `catalog:admin`

#### Scenario: Asignaciones concurrentes
- **WHEN** llegan a la vez la asignación de `event_owner` y la de `customer` para el mismo cliente
- **THEN** el usuario termina con `event_owner` y sin `customer`: la asignación de `customer` que se
  aplica después responde 409, y nunca quedan los dos roles

### Requirement: Normalización de las cuentas existentes
Una migración de la base de identity SHALL quitar `customer` a toda cuenta que tenga `admin` o
`event_owner`, sin publicar eventos, y SHALL poder ejecutarse más de una vez sin cambios adicionales.

#### Scenario: Base con roles combinados
- **GIVEN** una base con el admin inicial con `admin` y `customer`, y un owner con `customer` y
  `event_owner`
- **WHEN** se aplican las migraciones
- **THEN** el admin queda con `admin` y el owner con `event_owner`, y los clientes no cambian

#### Scenario: Migración repetida
- **WHEN** la migración se vuelve a ejecutar sobre una base ya normalizada
- **THEN** ningún rol cambia

## MODIFIED Requirements

### Requirement: Asignación de roles
`PUT /api/v1/users/{id}/roles/{rol}` SHALL agregar el rol al usuario y responder 200 con la
cuenta actualizada. SHALL exigir el rol `admin` o, dentro de sus límites, `identity:admin`, y SHALL
ser idempotente: asignar un rol que el usuario ya tiene responde 200 sin cambios. Si hay una
solicitud pendiente de ese rol, SHALL cerrarla como aprobada en la misma transacción. Asignar `admin` o
`event_owner` SHALL quitar `customer` (ver "Roles de negocio excluyentes").

#### Scenario: Promover a event owner
- **GIVEN** un usuario con rol `customer`
- **WHEN** un admin envía `PUT /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200 con el rol `event_owner`, sin `customer`, y se publican `RolAsignado` y
  `RolRevocado` de `customer`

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

#### Scenario: Asignación con una solicitud pendiente
- **GIVEN** un usuario con una solicitud pendiente de `event_owner`
- **WHEN** un admin le asigna `event_owner` directamente
- **THEN** se responde 200, la solicitud queda `aprobada` por ese admin y se publican `RolAsignado` y `SolicitudRolAprobada`

#### Scenario: Asignación sin solicitud
- **GIVEN** un usuario sin solicitudes
- **WHEN** un admin le asigna `event_owner`
- **THEN** se responde 200 y no se crea ninguna solicitud

#### Scenario: Asignación y aprobación a la vez
- **WHEN** un admin asigna el rol y otro aprueba a la vez la solicitud pendiente de ese rol
- **THEN** el usuario tiene el rol una sola vez, la solicitud queda `aprobada` y se publica un único `RolAsignado` y un único `SolicitudRolAprobada`

### Requirement: Revocación de roles
`DELETE /api/v1/users/{id}/roles/{rol}` SHALL quitar el rol y responder 200 con la cuenta
actualizada. SHALL exigir el rol `admin` o, dentro de sus límites, `identity:admin`, y
SHALL ser idempotente. Un admin MUST NOT poder quitarse a sí mismo el rol `admin`. Revocar un rol
MUST NOT modificar las solicitudes de ese rol. Revocar el último de `admin` y `event_owner` SHALL devolver
`customer`.

#### Scenario: Revocar event owner
- **GIVEN** un usuario con solo `event_owner`
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200 con rol `customer` y se publican `RolRevocado` y `RolAsignado` de `customer`

#### Scenario: Revocar un rol que no tiene
- **WHEN** un admin revoca `event_owner` a un usuario que no lo tiene
- **THEN** se responde 200 sin cambios y no se publica ningún evento

#### Scenario: Admin se quita su propio rol admin
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/admin` con su propio id
- **THEN** se responde 409 y conserva el rol `admin`

#### Scenario: Revocar un rol que se aprobó
- **GIVEN** un usuario con `event_owner` por una solicitud aprobada
- **WHEN** un admin le revoca `event_owner`
- **THEN** se responde 200 y la solicitud sigue `aprobada`
