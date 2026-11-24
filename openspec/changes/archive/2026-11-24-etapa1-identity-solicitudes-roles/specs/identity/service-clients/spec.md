# Spec Delta

## ADDED Requirements

### Requirement: Roles administrados por cliente
Cada cliente de servicio SHALL poder declarar en `SERVICE_CLIENT_<ID>_MANAGED_ROLES` los roles que puede
pedir y quitar a un usuario, separados por comas; sin la variable, ninguno. El arranque SHALL
fallar nombrando la variable si un rol no es válido, si incluye `admin` o si el cliente no tiene
`identity:role_manager`.

#### Scenario: Cliente habilitado
- **GIVEN** `SERVICE_CLIENT_CATALOG_MANAGED_ROLES=event_owner` y catalog con `identity:role_manager`
- **WHEN** identity arranca
- **THEN** catalog puede pedir y quitar `event_owner` y ningún otro rol

#### Scenario: Sin la variable
- **GIVEN** un cliente con `identity:role_manager` y sin roles administrados
- **WHEN** pide o quita un rol
- **THEN** se responde 403

#### Scenario: Rol admin
- **GIVEN** una lista que incluye `admin`
- **WHEN** identity arranca
- **THEN** el arranque falla nombrando la variable

#### Scenario: Rol inválido
- **GIVEN** una lista que incluye `superuser`
- **WHEN** identity arranca
- **THEN** el arranque falla nombrando la variable

#### Scenario: Cliente sin el rol de servicio
- **GIVEN** una lista con `event_owner` en un cliente sin `identity:role_manager`
- **WHEN** identity arranca
- **THEN** el arranque falla nombrando la variable

#### Scenario: Cambio de configuración
- **GIVEN** un cliente al que se le quita un rol administrado
- **WHEN** identity se reinicia y el cliente pide o quita ese rol
- **THEN** se responde 403, y sus solicitudes y los roles ya asignados no cambian
