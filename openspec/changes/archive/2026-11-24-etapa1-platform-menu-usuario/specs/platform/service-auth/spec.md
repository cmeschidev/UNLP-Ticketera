# Spec Delta

## MODIFIED Requirements

### Requirement: Datos del usuario disponibles para el endpoint
Cuando un request queda autenticado, el endpoint SHALL poder obtener el `user_id`, los roles y
el `jti` del token sin volver a validarlo ni consultar a identity. Si el token trae el claim
`email` como string no vacío, SHALL poder obtener también el email; si no lo trae, el email SHALL
quedar vacío sin que el token se rechace.

#### Scenario: Endpoint lee el usuario actual
- **GIVEN** un request autenticado de un usuario con roles `customer` y `event_owner`
- **WHEN** el endpoint pide el usuario actual
- **THEN** obtiene su `user_id` y los roles `customer` y `event_owner`

#### Scenario: Token con email
- **GIVEN** un request autenticado con un token de usuario que trae el claim `email` `cliente@ticketera.local`
- **WHEN** el endpoint pide el usuario actual
- **THEN** obtiene el email `cliente@ticketera.local`

#### Scenario: Token sin email
- **GIVEN** un request autenticado con un token de usuario válido sin el claim `email`
- **WHEN** el endpoint pide el usuario actual
- **THEN** el token se acepta y el email queda vacío

#### Scenario: Claim email con un valor que no es texto
- **GIVEN** un token de usuario válido cuyo claim `email` es un número o una lista
- **WHEN** el endpoint pide el usuario actual
- **THEN** el token se acepta y el email queda vacío
