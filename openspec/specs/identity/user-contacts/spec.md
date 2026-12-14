# identity/user-contacts Specification

## Purpose
Permite que otro servicio obtenga el email y el nombre de un usuario, o de los administradores, para
avisarle algo, sin que identity exponga esos datos a tokens de usuario ni a servicios sin el rol de
lectura de contactos.

## Requirements

### Requirement: Contacto de un usuario
`GET /api/v1/users/{user_id}/contact` SHALL responder 200 con `user_id`, `email`, `nombre` y
`registro_pendiente` de cualquier cuenta que exista, activa o desactivada. `registro_pendiente` SHALL
ser `false` mientras no existan los usuarios provisionales. SHALL exigir un token de servicio con
`identity:contact_reader`: sin token SHALL responder 401, y con un token de usuario o de servicio sin
ese rol, 403. Un usuario inexistente SHALL responder 404.

#### Scenario: Cuenta activa
- **GIVEN** una cuenta activa de `Ana` con el email `ana@example.com`
- **WHEN** un servicio con `identity:contact_reader` pide su contacto
- **THEN** se responde 200 con su `user_id`, `ana@example.com`, `Ana` y `registro_pendiente` `false`

#### Scenario: Cuenta desactivada
- **GIVEN** una cuenta desactivada
- **WHEN** un servicio con `identity:contact_reader` pide su contacto
- **THEN** se responde 200 con su email y su nombre

#### Scenario: Usuario inexistente
- **WHEN** un servicio con `identity:contact_reader` pide el contacto de un id que no existe
- **THEN** se responde 404

#### Scenario: Sin el rol de servicio
- **WHEN** un usuario con `admin`, o un servicio sin `identity:contact_reader`, pide un contacto
- **THEN** se responde 403

#### Scenario: Sin token
- **WHEN** se pide un contacto sin token
- **THEN** se responde 401

### Requirement: Contactos de los administradores
`GET /api/v1/users/contacts?role=admin` SHALL responder 200 con la lista de contactos (`user_id`,
`email`, `nombre`, `registro_pendiente`) de las cuentas activas que tienen `admin` o `identity:admin`,
cada una una sola vez. SHALL exigir lo mismo que el contacto de un usuario. Otro valor de `role`, o
ninguno, SHALL responder 422.

#### Scenario: Admins activos
- **GIVEN** un admin activo, otro desactivado, una cuenta con `identity:admin` y otra con `admin` e `identity:admin`
- **WHEN** un servicio con `identity:contact_reader` pide los contactos de `role=admin`
- **THEN** la lista tiene tres contactos: el admin activo, la cuenta con `identity:admin` y la que tiene los dos roles

#### Scenario: Rol no admitido
- **WHEN** se piden los contactos de `role=customer`
- **THEN** se responde 422

#### Scenario: Sin el rol de servicio
- **WHEN** un servicio sin `identity:contact_reader` pide los contactos de los admins
- **THEN** se responde 403
