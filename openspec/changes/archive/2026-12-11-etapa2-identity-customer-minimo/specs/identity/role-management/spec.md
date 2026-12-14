## ADDED Requirements

### Requirement: Rol de negocio mínimo
Toda cuenta SHALL tener al menos un rol de negocio (`admin`, `event_owner` o `customer`); los roles
`<servicio>:<permiso>` no cuentan. Por eso `DELETE /api/v1/users/{id}/roles/customer` a una cuenta
que tiene `customer` SHALL responder 409 sin cambiar los roles ni publicar eventos: `customer` solo
se quita al asignar `admin` o `event_owner`. A una cuenta sin `customer`, SHALL responder 200 sin
cambios.

#### Scenario: Revocar customer
- **GIVEN** un usuario con `customer` y `catalog:moderator`
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/customer`
- **THEN** se responde 409 con un mensaje que explica que `customer` solo se quita al asignar
  `admin` o `event_owner`, los roles no cambian y no se publica ningún evento

#### Scenario: Revocar customer repetido
- **GIVEN** un usuario con solo `customer`
- **WHEN** un admin envía dos veces `DELETE /api/v1/users/{id}/roles/customer`
- **THEN** las dos responden 409 y el usuario sigue con `customer`

#### Scenario: Revocar customer a una cuenta sin customer
- **GIVEN** un usuario con solo `event_owner`
- **WHEN** un admin le revoca `customer`
- **THEN** se responde 200 sin cambios y no se publica ningún evento

#### Scenario: Revocación de customer y asignación de event owner a la vez
- **GIVEN** un usuario con solo `customer`
- **WHEN** llegan a la vez la revocación de `customer` y la asignación de `event_owner`
- **THEN** el usuario termina con `event_owner` y sin `customer`; la revocación responde 409 si se
  aplica antes, o 200 sin cambios si se aplica después, y el usuario nunca queda sin rol de negocio

## MODIFIED Requirements

### Requirement: Revocación de roles
`DELETE /api/v1/users/{id}/roles/{rol}` SHALL quitar el rol y responder 200 con la cuenta
actualizada. SHALL exigir el rol `admin` o, dentro de sus límites, `identity:admin`, y
SHALL ser idempotente. Un admin MUST NOT poder quitarse a sí mismo el rol `admin`. Revocar un rol
MUST NOT modificar las solicitudes de ese rol. Revocar el último de `admin` y `event_owner` SHALL devolver
`customer`. Revocar `customer` SHALL responder 409 (ver "Rol de negocio mínimo").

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

### Requirement: Administración de roles en la interfaz
`/admin/usuarios` SHALL permitir, a un `admin` o `identity:admin`, quitar cada uno de los roles de un usuario
salvo `customer` y asignarle cualquier rol válido desde un popup, mostrando solo las acciones que el
actor puede hacer. En el popup se elige el servicio y se escribe el nombre del rol o, para toda la
plataforma, se elige entre los roles de negocio que la cuenta no tiene y el actor puede asignar.

#### Scenario: Asignar un permiso de servicio
- **WHEN** un admin presiona "Asignar rol" en un usuario, elige `catalog`, escribe `moderator` y confirma
- **THEN** el usuario tiene `catalog:moderator`, el popup se cierra y la tabla se actualiza

#### Scenario: Asignar un rol de negocio
- **GIVEN** un usuario con `customer`
- **WHEN** un `identity:admin` abre el popup para toda la plataforma
- **THEN** puede elegir `event_owner`, y no `customer` ni `admin`

#### Scenario: Sin quitar customer
- **GIVEN** un usuario con `customer` y `catalog:moderator`
- **WHEN** un admin ve su fila
- **THEN** `catalog:moderator` tiene la acción "Quitar" y `customer` no

#### Scenario: Rol inválido
- **WHEN** un administrador confirma un rol inválido o que no puede asignar
- **THEN** el popup sigue abierto con el motivo y los roles no cambian

#### Scenario: Acciones según el actor
- **WHEN** un `identity:admin` ve la cuenta de un `admin`
- **THEN** no tiene acciones sobre ella, y en todas las cuentas ve el estado como etiqueta, sin botón

### Requirement: Normalización de las cuentas existentes
Una migración de la base de identity SHALL quitar `customer` a toda cuenta que tenga `admin` o
`event_owner`, y otra SHALL asignar `customer` a toda cuenta sin ningún rol de negocio, activa o
no. Ninguna de las dos SHALL publicar eventos, y SHALL poder ejecutarse más de una vez sin cambios
adicionales.

#### Scenario: Base con roles combinados
- **GIVEN** una base con el admin inicial con `admin` y `customer`, y un owner con `customer` y
  `event_owner`
- **WHEN** se aplican las migraciones
- **THEN** el admin queda con `admin` y el owner con `event_owner`, y los clientes no cambian

#### Scenario: Base con cuentas sin rol de negocio
- **GIVEN** una base con una cuenta activa sin roles, una desactivada sin roles y una con solo
  `catalog:moderator`
- **WHEN** se aplican las migraciones
- **THEN** las tres quedan con `customer`, la tercera conserva `catalog:moderator`, y no se publica
  ningún evento

#### Scenario: Migración repetida
- **WHEN** la migración se vuelve a ejecutar sobre una base ya normalizada
- **THEN** ningún rol cambia
