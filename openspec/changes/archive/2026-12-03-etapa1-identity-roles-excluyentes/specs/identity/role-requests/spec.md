# Spec Delta

## MODIFIED Requirements

### Requirement: Baja de un rol por el servicio
`POST /api/v1/role-revocations` SHALL quitar a un usuario un rol que el servicio tiene habilitado, en el
momento y sin aprobación, y responder 200 indicando si hubo un cambio. SHALL exigir un token de servicio con
`identity:role_manager`, SHALL ser idempotente y SHALL aplicarse sin importar cómo se asignó el rol ni si la
cuenta está activa.

#### Scenario: Quitar event owner
- **GIVEN** un usuario con solo `event_owner`, y catalog habilitado para `event_owner`
- **WHEN** catalog quita `event_owner` con su token de servicio
- **THEN** se responde 200 con `revocado` verdadero, el usuario recupera `customer` y se publica `RolRevocado` con `revocado_por` igual a `svc:catalog`

#### Scenario: Rol asignado directamente por un admin
- **GIVEN** un usuario con `event_owner` asignado sin solicitud
- **WHEN** catalog lo quita
- **THEN** se responde 200 y el usuario ya no tiene el rol

#### Scenario: Rol que no tiene
- **WHEN** catalog quita `event_owner` a un usuario que no lo tiene, o repite la baja
- **THEN** se responde 200 con `revocado` falso y no se publica ningún evento

#### Scenario: Rol no habilitado
- **WHEN** catalog quita `admin`, `customer` o `payments:operador`
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Usuario inexistente
- **WHEN** catalog quita un rol a un id que no existe
- **THEN** se responde 404

#### Scenario: Token de usuario
- **WHEN** un usuario con `admin` e `identity:role_manager` usa este endpoint con su token
- **THEN** se responde 403

#### Scenario: Servicio sin el rol de servicio
- **WHEN** un cliente sin `identity:role_manager` quita un rol
- **THEN** se responde 403

#### Scenario: Datos inválidos
- **WHEN** catalog envía un rol mal formado o un campo de más
- **THEN** se responde 422 y los roles no cambian

#### Scenario: Bajas simultáneas
- **WHEN** llegan a la vez dos bajas del mismo rol para el mismo usuario
- **THEN** las dos responden 200, una sola con `revocado` verdadero, y se publica un único `RolRevocado`

#### Scenario: Baja y aprobación a la vez
- **WHEN** catalog quita el rol y un admin aprueba a la vez una solicitud de ese rol
- **THEN** la solicitud queda `aprobada` y el usuario tiene o no el rol según cuál se confirmó última

#### Scenario: Solicitudes anteriores
- **GIVEN** un usuario con el rol por una solicitud aprobada
- **WHEN** catalog quita el rol y después lo vuelve a pedir
- **THEN** la solicitud anterior sigue `aprobada` y se crea una pendiente nueva

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** catalog quita un rol
- **THEN** se responde 200 y el evento se publica cuando Redis vuelve

#### Scenario: Token del usuario
- **GIVEN** un usuario con sesión abierta al que catalog le quita el rol
- **WHEN** renueva su sesión
- **THEN** el access token nuevo no incluye el rol

### Requirement: Aprobación
`POST /api/v1/admin/role-requests/{id}/approve` SHALL pasar la solicitud a `aprobada`, agregar el rol al
usuario y registrar los eventos en una sola transacción, y responder 200. SHALL exigir un token de
usuario con `admin` o `identity:admin` y que el actor pueda asignar ese rol a esa cuenta. Aprobar `admin`
o `event_owner` SHALL quitar `customer` en la misma transacción.

#### Scenario: Aprobar
- **GIVEN** una solicitud pendiente de `event_owner`
- **WHEN** un admin la aprueba
- **THEN** se responde 200 con estado `aprobada` y quién decidió, el usuario tiene el rol y ya no tiene `customer`, y se publican `SolicitudRolAprobada`, `RolAsignado` y `RolRevocado` de `customer`

#### Scenario: Rol visible al renovar la sesión
- **GIVEN** un usuario con sesión abierta cuya solicitud se aprobó
- **WHEN** renueva su sesión
- **THEN** el access token nuevo incluye el rol

#### Scenario: Solicitud inexistente
- **WHEN** un admin aprueba un id que no existe
- **THEN** se responde 404

#### Scenario: Falla al confirmar
- **GIVEN** la transacción de la aprobación falla al confirmarse
- **WHEN** termina el request
- **THEN** la solicitud sigue pendiente, el usuario no tiene el rol y no se publica ningún evento
