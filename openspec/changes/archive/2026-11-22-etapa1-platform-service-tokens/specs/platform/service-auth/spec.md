# Spec Delta

## ADDED Requirements

### Requirement: Tipo de token
Un token válido SHALL clasificarse por su claim `token_use`: sin el claim o con `user` es un token
de usuario y con `service`, un token de servicio. Cualquier otro valor SHALL rechazarse como
inválido. El endpoint SHALL poder conocer el tipo del token autenticado.

#### Scenario: Token de usuario sin claim
- **GIVEN** un token válido sin `token_use`
- **WHEN** se valida
- **THEN** se acepta como token de usuario

#### Scenario: Token de servicio
- **GIVEN** un token válido con `token_use` `service` y `sub` `svc:sales`
- **WHEN** se valida
- **THEN** se acepta como token de servicio con `user_id` `svc:sales`

#### Scenario: Valor desconocido
- **GIVEN** un token bien firmado con `token_use` `admin`
- **WHEN** se valida
- **THEN** se rechaza como inválido

### Requirement: Token de servicio en un endpoint de usuario
Un endpoint autenticado o que exige roles SHALL aceptar por defecto solo tokens de usuario. Un
token de servicio válido SHALL recibir 403 sin ejecutar el endpoint, aunque tenga el rol pedido.

#### Scenario: Servicio en un endpoint autenticado
- **GIVEN** un endpoint que requiere autenticación
- **WHEN** llega un request con un token de servicio válido
- **THEN** se responde 403 y la lógica del endpoint no se ejecuta

#### Scenario: Servicio con el rol pedido
- **GIVEN** un endpoint de usuario que exige `payments:client`
- **WHEN** llega un token de servicio con `payments:client`
- **THEN** se responde 403

### Requirement: Endpoint exclusivo de servicios
Un endpoint SHALL poder exigir un token de servicio con al menos uno de los roles indicados. Sin
token SHALL responder 401; con un token de usuario o un token de servicio sin esos roles, 403.

#### Scenario: Servicio con el rol requerido
- **GIVEN** un endpoint de servicios que exige `payments:client`
- **WHEN** llega un token de servicio con `payments:client`
- **THEN** la lógica del endpoint se ejecuta

#### Scenario: Usuario con el mismo rol
- **GIVEN** un endpoint de servicios que exige `payments:client`
- **WHEN** llega un token de usuario al que un admin le asignó `payments:client`
- **THEN** se responde 403

#### Scenario: Servicio sin el rol
- **GIVEN** un endpoint de servicios que exige `payments:client`
- **WHEN** llega un token de servicio con solo `catalog:reader`
- **THEN** se responde 403

#### Scenario: Sin token
- **GIVEN** un endpoint de servicios
- **WHEN** llega un request sin token
- **THEN** se responde 401

### Requirement: Endpoint para usuarios y servicios
Un endpoint SHALL poder exigir roles aceptando tanto tokens de usuario como de servicio. El
request se autoriza si el token tiene al menos uno de los roles, sea del tipo que sea.

#### Scenario: Admin o servicio lector
- **GIVEN** un endpoint que exige `admin` o `catalog:reader` y acepta servicios
- **WHEN** llegan un token de usuario con `admin` y un token de servicio con `catalog:reader`
- **THEN** la lógica del endpoint se ejecuta en los dos casos

#### Scenario: Usuario sin rol
- **GIVEN** el mismo endpoint
- **WHEN** llega un token de usuario con solo `customer`
- **THEN** se responde 403

### Requirement: Token de servicio en la cookie
Un token de servicio que llega en la cookie `access_token` SHALL rechazarse como inválido: los
servicios envían su token solo en el header `Authorization`. Una página protegida que lo recibe
SHALL tratarlo como una sesión inválida.

#### Scenario: Endpoint con cookie de servicio
- **GIVEN** un endpoint autenticado
- **WHEN** llega un token de servicio válido solo en la cookie
- **THEN** se responde 401

#### Scenario: Página con cookie de servicio
- **GIVEN** una página protegida
- **WHEN** se abre con un token de servicio en la cookie
- **THEN** se trata como sesión inválida y no se muestra la página

### Requirement: Obtención de un token de servicio
Un servicio configurado con `SERVICE_CLIENT_ID` y `SERVICE_CLIENT_SECRET` SHALL poder obtener un
token de servicio de identity (`AUTH_TOKEN_URL`) con client credentials y adjuntarlo como
`Authorization: Bearer` a sus requests HTTP salientes.

#### Scenario: Primera llamada saliente
- **GIVEN** un servicio configurado como cliente `sales`
- **WHEN** hace su primer request a otro servicio
- **THEN** pide un token a identity y el request sale con `Authorization: Bearer` y ese token

#### Scenario: Sin credenciales configuradas
- **GIVEN** un servicio sin `SERVICE_CLIENT_ID`
- **WHEN** intenta hacer un request saliente autenticado
- **THEN** falla con un error de configuración que nombra `SERVICE_CLIENT_ID`, sin llamar a identity

### Requirement: Reutilización y renovación del token de servicio
El cliente SHALL reutilizar el token mientras le quede más del 20% de su vigencia y pedir uno nuevo
cuando quede menos. Varias llamadas simultáneas sin token vigente SHALL provocar un solo pedido a
identity.

#### Scenario: Token vigente
- **GIVEN** un token obtenido hace 1 minuto con vigencia de 5 minutos
- **WHEN** se hacen 10 requests salientes
- **THEN** todos usan ese token y no hay pedidos nuevos a identity

#### Scenario: Token por vencer
- **GIVEN** un token al que le quedan 30 segundos de 5 minutos de vigencia
- **WHEN** se hace un request saliente
- **THEN** se pide un token nuevo antes de enviarlo

#### Scenario: Llamadas simultáneas
- **GIVEN** un servicio sin token vigente
- **WHEN** 20 requests salientes arrancan a la vez
- **THEN** identity recibe un solo pedido de token y los 20 requests salen con el mismo token

### Requirement: Reintento ante un 401 del destino
Si el servicio destino responde 401 a un request con token de servicio, el cliente SHALL descartar
el token, obtener uno nuevo y reintentar ese request una sola vez.

#### Scenario: Token rechazado
- **GIVEN** un token que el destino rechaza con 401
- **WHEN** se hace el request
- **THEN** se pide un token nuevo, se reintenta una vez y se devuelve la respuesta del reintento

#### Scenario: Rechazo persistente
- **GIVEN** un destino que responde 401 a cualquier token
- **WHEN** se hace el request
- **THEN** se reintenta una sola vez y se devuelve el 401

### Requirement: identity no disponible para tokens de servicio
Si identity no responde dentro del timeout o devuelve error al pedir un token, el request saliente
SHALL fallar con un error propio que indica que no hay token de servicio, sin enviarse sin token.
Tras un fallo, el cliente SHALL esperar un intervalo mínimo antes de volver a pedir.

#### Scenario: identity caído
- **GIVEN** identity no responde
- **WHEN** un servicio sin token vigente hace un request saliente
- **THEN** el request falla con el error de token no disponible dentro del timeout configurado y
  el destino no recibe nada

#### Scenario: Credenciales rechazadas
- **GIVEN** un `SERVICE_CLIENT_SECRET` incorrecto
- **WHEN** se hace un request saliente
- **THEN** falla con el error de token no disponible y el log registra `invalid_client` sin el
  secreto

#### Scenario: Fallos seguidos
- **GIVEN** un pedido de token que acaba de fallar
- **WHEN** llegan más requests salientes dentro del intervalo mínimo
- **THEN** fallan enseguida sin nuevos pedidos a identity

### Requirement: Tokens de servicio de prueba
El paquete SHALL permitir a los tests emitir tokens de servicio con el `client_id`, los roles y la
vigencia que elijan, y simular el endpoint de token de identity, sin red.

#### Scenario: Test de un endpoint de servicios
- **GIVEN** un servicio configurado con las claves de prueba
- **WHEN** un test emite un token de servicio con `payments:client` y llama a un endpoint que lo exige
- **THEN** el endpoint se ejecuta sin requests a identity
