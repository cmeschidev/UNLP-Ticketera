## MODIFIED Requirements

### Requirement: Aprobación
`POST /api/v1/admin/role-requests/{id}/approve` SHALL pasar la solicitud a `aprobada`, agregar el rol al
usuario y registrar los eventos en una sola transacción, y responder 200. Los eventos de roles que publica
SHALL llevar el `solicitud_id` de la solicitud. SHALL exigir un token de
usuario con `admin` o `identity:admin` y que el actor pueda asignar ese rol a esa cuenta. Aprobar `admin`
o `event_owner` SHALL quitar `customer` en la misma transacción.

#### Scenario: Aprobar
- **GIVEN** una solicitud pendiente de `event_owner`
- **WHEN** un admin la aprueba
- **THEN** se responde 200 con estado `aprobada` y quién decidió, el usuario tiene el rol y ya no tiene `customer`, y se publican `SolicitudRolAprobada`, `RolAsignado` y `RolRevocado` de `customer`, los dos últimos con el `solicitud_id`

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
