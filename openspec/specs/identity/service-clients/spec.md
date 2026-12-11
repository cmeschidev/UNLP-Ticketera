# identity/service-clients Specification

## Purpose

Permite que un microservicio se identifique ante otro con un token de identity propio, obtenido
con OAuth 2.0 client credentials, sin usar credenciales de usuarios y con roles de servicio
limitados.

## Requirements

### Requirement: Clientes de servicio declarados por configuración
identity SHALL tomar los clientes de servicio de `SERVICE_CLIENTS` (lista de `client_id`) y, por
cada uno, `SERVICE_CLIENT_<ID>_SECRET` y `SERVICE_CLIENT_<ID>_ROLES`. Al arrancar SHALL crear o
actualizar cada cliente y desactivar los que ya no figuran. Arrancar dos veces con la misma
configuración SHALL dejar los mismos datos.

#### Scenario: Primer arranque
- **GIVEN** `SERVICE_CLIENTS=sales` con secreto y rol `payments:client`
- **WHEN** identity arranca
- **THEN** existe el cliente activo `sales` con el rol `payments:client`

#### Scenario: Arranque repetido
- **GIVEN** identity ya arrancó con una configuración
- **WHEN** vuelve a arrancar con la misma configuración
- **THEN** los clientes y sus roles no cambian y el arranque termina bien

#### Scenario: Cliente quitado de la configuración
- **GIVEN** el cliente `sales` existe
- **WHEN** identity arranca con `SERVICE_CLIENTS` sin `sales`
- **THEN** el cliente `sales` queda inactivo y ya no obtiene tokens

#### Scenario: Secreto rotado
- **GIVEN** el cliente `sales` existe con un secreto
- **WHEN** identity arranca con otro `SERVICE_CLIENT_SALES_SECRET`
- **THEN** solo el secreto nuevo permite obtener tokens

#### Scenario: Arranques simultáneos
- **GIVEN** dos réplicas de identity con la misma configuración
- **WHEN** arrancan a la vez
- **THEN** cada cliente existe una sola vez y las dos réplicas arrancan bien

### Requirement: Configuración de clientes válida
El arranque SHALL fallar con un mensaje que nombra la variable cuando un cliente listado no tiene
secreto, el secreto tiene menos de 16 caracteres, el `client_id` no es `[a-z0-9-]+` o un rol no
es válido.

#### Scenario: Secreto faltante
- **GIVEN** `SERVICE_CLIENTS=sales` sin `SERVICE_CLIENT_SALES_SECRET`
- **WHEN** identity arranca
- **THEN** el arranque falla nombrando `SERVICE_CLIENT_SALES_SECRET`

#### Scenario: Secreto corto
- **GIVEN** un secreto de 8 caracteres
- **WHEN** identity arranca
- **THEN** el arranque falla nombrando la variable del secreto

### Requirement: Solo roles de servicio
Un cliente de servicio SHALL tener solo roles con prefijo de servicio (`<servicio>:<rol>`). Un rol
de negocio (`admin`, `event_owner`, `customer`) en la configuración de un cliente SHALL hacer
fallar el arranque.

#### Scenario: Rol de negocio en un cliente
- **GIVEN** `SERVICE_CLIENT_SALES_ROLES=admin`
- **WHEN** identity arranca
- **THEN** el arranque falla nombrando `SERVICE_CLIENT_SALES_ROLES`

#### Scenario: Varios roles de servicio
- **GIVEN** `SERVICE_CLIENT_SALES_ROLES=payments:client,catalog:reader`
- **WHEN** identity arranca
- **THEN** el cliente `sales` queda con los dos roles

### Requirement: Emisión de un token de servicio
`POST /api/v1/oauth/token`, con cuerpo `application/x-www-form-urlencoded` con `grant_type`
`client_credentials`, `client_id` y `client_secret`, SHALL responder 200 con `access_token`,
`token_type` `Bearer` y `expires_in` a un cliente activo con el secreto correcto.

#### Scenario: Credenciales correctas
- **GIVEN** el cliente activo `sales`
- **WHEN** pide un token con su `client_id` y su secreto
- **THEN** responde 200 con `access_token`, `token_type` `Bearer` y `expires_in` 300

#### Scenario: Credenciales por HTTP Basic
- **GIVEN** el cliente activo `sales`
- **WHEN** pide un token con `grant_type` en el cuerpo y el `client_id` y el secreto en `Authorization: Basic`
- **THEN** responde 200 con un token

#### Scenario: Pedidos simultáneos
- **GIVEN** el cliente activo `sales`
- **WHEN** hace 5 pedidos de token a la vez
- **THEN** recibe 5 tokens válidos, cada uno con su propio `jti`

#### Scenario: Pedido repetido
- **GIVEN** el cliente activo `sales` que ya obtuvo un token
- **WHEN** vuelve a pedir uno con las mismas credenciales
- **THEN** recibe otro token válido y el anterior sigue valiendo hasta su vencimiento

### Requirement: Credenciales de cliente rechazadas
Un `client_id` inexistente, un cliente inactivo o un secreto incorrecto SHALL responder 401 con
`{"error": "invalid_client"}` y `WWW-Authenticate`, sin distinguir cuál de los tres casos ocurrió.

#### Scenario: Secreto incorrecto
- **WHEN** el cliente `sales` pide un token con un secreto incorrecto
- **THEN** responde 401 con `error` `invalid_client`

#### Scenario: Cliente inexistente
- **WHEN** se pide un token con el `client_id` `desconocido`
- **THEN** responde 401 con el mismo cuerpo que con un secreto incorrecto

#### Scenario: Cliente inactivo
- **GIVEN** el cliente `sales` inactivo
- **WHEN** pide un token con su secreto correcto
- **THEN** responde 401 con `error` `invalid_client`

### Requirement: Pedido de token mal formado
Un `grant_type` distinto de `client_credentials` SHALL responder 400 con
`{"error": "unsupported_grant_type"}`; un pedido sin `grant_type`, sin `client_id` o sin secreto,
400 con `{"error": "invalid_request"}`.

#### Scenario: Grant de contraseña
- **WHEN** se pide un token con `grant_type` `password`
- **THEN** responde 400 con `error` `unsupported_grant_type`

#### Scenario: Falta el secreto
- **WHEN** se pide un token con `grant_type` y `client_id` pero sin secreto
- **THEN** responde 400 con `error` `invalid_request`

### Requirement: Claims del token de servicio
El token de servicio SHALL estar firmado con RS256 por la clave publicada en el JWKS y contener
`iss`, `sub` `svc:<client_id>`, `roles` con los roles del cliente, `token_use` `service`, `iat`,
`exp` y `jti`. Su vigencia SHALL ser `SERVICE_TOKEN_TTL_SECONDS` (300 por defecto).

#### Scenario: Contenido del token
- **GIVEN** el cliente `sales` con rol `payments:client`
- **WHEN** obtiene un token
- **THEN** el token valida con el JWKS de identity y tiene `sub` `svc:sales`, `roles`
  `["payments:client"]`, `token_use` `service` y `exp` igual a `iat` + 300

#### Scenario: Token de usuario sin cambios
- **WHEN** un usuario hace login
- **THEN** su access token no tiene el claim `token_use`

### Requirement: Límite de intentos fallidos de un cliente
Después de 10 pedidos fallidos para un mismo `client_id` desde una misma IP en 5 minutos, identity
SHALL responder 429 con `Retry-After` hasta que pase la ventana, aunque el secreto sea correcto.

#### Scenario: Demasiados fallos
- **GIVEN** 10 pedidos con secreto incorrecto para `sales` desde la misma IP en un minuto
- **WHEN** llega el pedido 11 con el secreto correcto
- **THEN** responde 429 con `Retry-After`

#### Scenario: Otro cliente no se bloquea
- **GIVEN** `sales` bloqueado desde una IP
- **WHEN** `payments-simulador` pide un token desde la misma IP con su secreto correcto
- **THEN** responde 200

### Requirement: Secretos protegidos
identity SHALL guardar solo un hash resistente a fuerza bruta de cada secreto. Los secretos y los
tokens emitidos MUST NOT aparecer en logs, en la bitácora de solicitudes ni en mensajes de error.

#### Scenario: Secreto en la base
- **GIVEN** el cliente `sales` creado
- **WHEN** se lee su fila en la base
- **THEN** no contiene el secreto en claro

#### Scenario: Pedido fallido en los logs
- **WHEN** falla un pedido de token por secreto incorrecto
- **THEN** los logs registran el `client_id` y el motivo, y no contienen el secreto

### Requirement: Un cliente de servicio no es un usuario
Un cliente de servicio SHALL NOT poder hacer login de usuario, renovar sesión ni aparecer en la
administración de usuarios, y SHALL NOT recibir refresh token.

#### Scenario: Login con credenciales de cliente
- **WHEN** se intenta `POST /api/v1/auth/login` con `sales` como email y su secreto
- **THEN** responde 401 como cualquier login fallido

#### Scenario: Respuesta sin refresh token
- **WHEN** el cliente `sales` obtiene un token
- **THEN** la respuesta no trae refresh token ni setea cookies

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
