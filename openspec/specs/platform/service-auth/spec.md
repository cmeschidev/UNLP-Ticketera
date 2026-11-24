# platform/service-auth Specification

## Purpose

Define cómo cualquier microservicio de la Ticketera autentica un request a partir del access
token JWT emitido por `identity`, cómo autoriza por roles y cómo una interfaz renueva una sesión
vencida, de forma idéntica en todos los servicios y sin acceder a los datos de identity.

## Requirements

### Requirement: Fuente del access token
Un servicio SHALL obtener el access token del header `Authorization: Bearer <token>` o, si no
viene, de la cookie `access_token`. Si vienen los dos, SHALL usar el del header. Un request sin
ninguno de los dos SHALL tratarse como anónimo.

#### Scenario: Token en el header
- **GIVEN** un access token válido
- **WHEN** el request lo envía en `Authorization: Bearer`
- **THEN** el request queda autenticado con el `sub` del token como `user_id`

#### Scenario: Token en la cookie
- **GIVEN** un access token válido
- **WHEN** el request lo envía solo en la cookie `access_token`
- **THEN** el request queda autenticado con el `sub` del token como `user_id`

#### Scenario: Header y cookie a la vez
- **GIVEN** un token válido en el header y un token de otro usuario en la cookie
- **WHEN** llega el request
- **THEN** el request queda autenticado con el usuario del token del header

#### Scenario: Sin token
- **GIVEN** un request sin header `Authorization` ni cookie `access_token`
- **WHEN** llega el request
- **THEN** el request continúa como anónimo y el endpoint se ejecuta

#### Scenario: Header con formato inválido
- **GIVEN** un header `Authorization` que no tiene la forma `Bearer <token>`
- **WHEN** llega el request
- **THEN** el request se rechaza con 401 sin ejecutar el endpoint

### Requirement: Validación del access token
Un access token SHALL aceptarse solo si está firmado con RS256 por una clave publicada por
identity, su `iss` coincide con el emisor configurado, no está vencido y contiene los claims
`sub`, `roles` (lista de strings), `iat`, `exp` y `jti`. Para `exp` e `iat` SHALL tolerarse una
diferencia de reloj de hasta 30 segundos.

#### Scenario: Token válido
- **GIVEN** un token RS256 firmado con la clave publicada, con `iss` correcto, sin vencer y con todos los claims
- **WHEN** se valida
- **THEN** se acepta y expone `user_id`, `roles` y `jti`

#### Scenario: Token vencido
- **GIVEN** un token cuyo `exp` pasó hace más de 30 segundos
- **WHEN** se valida
- **THEN** se rechaza como vencido

#### Scenario: Token recién vencido dentro de la tolerancia
- **GIVEN** un token cuyo `exp` pasó hace 10 segundos
- **WHEN** se valida
- **THEN** se acepta

#### Scenario: Firma inválida
- **GIVEN** un token firmado con una clave que identity no publicó
- **WHEN** se valida
- **THEN** se rechaza como inválido

#### Scenario: Algoritmo no permitido
- **GIVEN** un token con `alg` `none` o `HS256`
- **WHEN** se valida
- **THEN** se rechaza como inválido sin intentar verificarlo con otro algoritmo

#### Scenario: Emisor incorrecto
- **GIVEN** un token bien firmado cuyo `iss` no es el emisor configurado
- **WHEN** se valida
- **THEN** se rechaza como inválido

#### Scenario: Falta un claim requerido
- **GIVEN** un token bien firmado sin el claim `roles`
- **WHEN** se valida
- **THEN** se rechaza como inválido

### Requirement: Resultado de la autenticación en la bitácora
El mecanismo de autenticación SHALL integrarse con la bitácora de solicitudes HTTP: un token
válido deja el request autenticado con su `user_id`, la falta de token lo deja anónimo, y un
token inválido o vencido hace que se responda 401 sin ejecutar el endpoint. Los tres casos
SHALL quedar registrados con su resultado.

#### Scenario: Request autenticado registrado
- **GIVEN** un request con un token válido
- **WHEN** se completa
- **THEN** su entrada en la bitácora tiene `auth=authenticated` y el `user_id` del token

#### Scenario: Token vencido rechazado y registrado
- **GIVEN** un request con un token vencido
- **WHEN** llega al servicio
- **THEN** se responde 401 con `WWW-Authenticate: Bearer`, el endpoint no se ejecuta y la entrada tiene `auth=rejected`

#### Scenario: Request anónimo registrado
- **GIVEN** un request sin token
- **WHEN** se completa
- **THEN** su entrada en la bitácora tiene `auth=anonymous` y no tiene `user_id`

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

### Requirement: Endpoint que requiere autenticación
Un endpoint declarado como autenticado SHALL responder 401 con `WWW-Authenticate: Bearer` a un
request anónimo, sin ejecutar su lógica.

#### Scenario: Request anónimo a endpoint autenticado
- **GIVEN** un endpoint que requiere autenticación
- **WHEN** llega un request sin token
- **THEN** se responde 401 y la lógica del endpoint no se ejecuta

#### Scenario: Request autenticado a endpoint autenticado
- **GIVEN** un endpoint que requiere autenticación
- **WHEN** llega un request con un token válido
- **THEN** la lógica del endpoint se ejecuta

### Requirement: Autorización por roles
Un endpoint SHALL poder exigir uno o más roles. El request se autoriza si el token tiene al
menos uno de ellos y, si no, se responde 403. Los roles SHALL compararse como strings exactos,
lo que incluye los roles con prefijo de servicio (`<servicio>:<rol>`).

#### Scenario: Usuario con el rol requerido
- **GIVEN** un endpoint que exige `admin`
- **WHEN** llega un request de un usuario con roles `customer` y `admin`
- **THEN** la lógica del endpoint se ejecuta

#### Scenario: Usuario sin el rol requerido
- **GIVEN** un endpoint que exige `admin`
- **WHEN** llega un request de un usuario con rol `customer`
- **THEN** se responde 403 y la lógica del endpoint no se ejecuta

#### Scenario: Cualquiera de varios roles
- **GIVEN** un endpoint que exige `admin` o `event_owner`
- **WHEN** llega un request de un usuario con rol `event_owner`
- **THEN** la lógica del endpoint se ejecuta

#### Scenario: Rol con prefijo de servicio
- **GIVEN** un endpoint que exige `catalog:moderator`
- **WHEN** llega un request de un usuario con rol `moderator` sin prefijo
- **THEN** se responde 403

#### Scenario: Anónimo en endpoint con rol
- **GIVEN** un endpoint que exige `admin`
- **WHEN** llega un request sin token
- **THEN** se responde 401, no 403

### Requirement: Obtención de la clave pública de identity
Un servicio SHALL obtener las claves públicas del endpoint JWKS de identity y SHALL
mantenerlas en memoria durante un TTL configurable. Cuando un token trae un `kid` que no está
en memoria, SHALL volver a consultar el JWKS antes de rechazarlo.

#### Scenario: Clave en memoria
- **GIVEN** las claves se obtuvieron hace menos que el TTL
- **WHEN** se valida un token cuyo `kid` está en memoria
- **THEN** no se consulta a identity

#### Scenario: TTL vencido
- **GIVEN** las claves se obtuvieron hace más que el TTL
- **WHEN** se valida un token
- **THEN** se vuelve a consultar el JWKS de identity

#### Scenario: Clave nueva de identity
- **GIVEN** identity empezó a firmar con un `kid` que no está en memoria
- **WHEN** se valida un token con ese `kid`
- **THEN** se vuelve a consultar el JWKS y el token se acepta si la clave aparece

#### Scenario: Kid desconocido para identity
- **GIVEN** un token con un `kid` que no aparece ni después de volver a consultar el JWKS
- **WHEN** se valida
- **THEN** se rechaza como inválido

### Requirement: Consultas concurrentes al JWKS
Si varios requests necesitan a la vez consultar el JWKS, el servicio SHALL hacer una sola
consulta y todos esos requests SHALL usar su resultado. Además, SHALL dejar un intervalo mínimo
configurable entre consultas, para que tokens con `kid` inventados no generen una consulta
cada uno.

#### Scenario: Requests concurrentes con caché vacío
- **GIVEN** el servicio no tiene claves en memoria
- **WHEN** llegan 20 requests concurrentes con tokens válidos
- **THEN** se hace una única consulta al JWKS y los 20 requests quedan autenticados

#### Scenario: Muchos kid inventados
- **GIVEN** las claves se consultaron hace menos que el intervalo mínimo
- **WHEN** llegan 100 requests con tokens de `kid` distintos y desconocidos
- **THEN** no se hace ninguna consulta nueva al JWKS y los requests se rechazan con 401

### Requirement: Identity no disponible
Si el JWKS no responde dentro del timeout, el servicio SHALL seguir validando con las últimas
claves obtenidas, aunque haya pasado su TTL. Si nunca obtuvo claves, SHALL responder 503 a los
requests con token, sin ejecutar el endpoint. Los requests anónimos SHALL seguir funcionando.

#### Scenario: Identity caído con claves anteriores
- **GIVEN** el servicio obtuvo las claves antes, su TTL venció y el JWKS no responde
- **WHEN** llega un request con un token válido firmado con esas claves
- **THEN** el request queda autenticado

#### Scenario: Identity caído sin claves
- **GIVEN** el servicio nunca obtuvo las claves y el JWKS no responde
- **WHEN** llega un request con un token
- **THEN** se responde 503, el endpoint no se ejecuta y la entrada de la bitácora tiene `auth=rejected`

#### Scenario: Anónimo con identity caído
- **GIVEN** el JWKS no responde
- **WHEN** llega un request sin token a un endpoint público
- **THEN** el endpoint se ejecuta normalmente

#### Scenario: Recuperación después de una falla
- **GIVEN** una consulta al JWKS falló
- **WHEN** pasa el intervalo de espera configurado y llega un request que necesita claves
- **THEN** el servicio vuelve a consultar el JWKS

### Requirement: Protección de origen para requests con cookie
Un request que modifica estado (`POST`, `PUT`, `PATCH` o `DELETE`) y se autentica con la cookie
SHALL rechazarse con 403 si trae un header `Origin` que no está en la lista de orígenes
permitidos. Los requests autenticados con el header `Authorization` no SHALL estar sujetos a
este control.

#### Scenario: Origen permitido
- **GIVEN** `http://localhost:3002` está en los orígenes permitidos
- **WHEN** llega un `POST` con la cookie `access_token` válida y `Origin: http://localhost:3002`
- **THEN** la lógica del endpoint se ejecuta

#### Scenario: Origen no permitido
- **WHEN** llega un `POST` con la cookie `access_token` válida y `Origin: https://evil.example`
- **THEN** se responde 403 y la lógica del endpoint no se ejecuta

#### Scenario: Lectura desde otro origen
- **WHEN** llega un `GET` con la cookie `access_token` válida y `Origin: https://evil.example`
- **THEN** el control de origen no se aplica

#### Scenario: Token en el header
- **WHEN** llega un `POST` con `Authorization: Bearer` válido y `Origin: https://evil.example`
- **THEN** el control de origen no se aplica y la lógica del endpoint se ejecuta

### Requirement: Renovación de sesión en las interfaces
Cuando una página protegida de una interfaz Reflex se abre sin un access token válido en la
cookie, SHALL redirigir a `GET /api/v1/auth/refresh` de identity con el parámetro `next` igual
a la URL completa de la página, codificada.

#### Scenario: Access token vencido en una página protegida
- **GIVEN** una página protegida en `http://localhost:3002/mis-eventos`
- **WHEN** se abre con un access token vencido en la cookie
- **THEN** se redirige a `<identity>/api/v1/auth/refresh?next=http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos`

#### Scenario: Sin cookie en una página protegida
- **WHEN** una página protegida se abre sin la cookie `access_token`
- **THEN** se redirige al endpoint de refresh de identity con la página en `next`

#### Scenario: Página protegida con token válido
- **WHEN** una página protegida se abre con un access token válido
- **THEN** la página se muestra y conoce el `user_id` y los roles del usuario

#### Scenario: Página pública
- **WHEN** una página no protegida se abre sin token
- **THEN** la página se muestra sin redirigir

### Requirement: Sin bucle de renovación
Si una página protegida se abre con el parámetro `auth_refreshed=1` (identity lo agrega al
volver de una renovación) y aun así no tiene un access token válido, SHALL redirigir al login
de identity con la página en `next`, en lugar de volver a intentar la renovación.

#### Scenario: La renovación no dejó un token válido
- **GIVEN** el navegador no guardó la cookie que emitió identity
- **WHEN** la página protegida se abre con `auth_refreshed=1` y sin token válido
- **THEN** se redirige al login de identity con `next` igual a la página, sin `auth_refreshed`

### Requirement: Página que exige un rol
Una página protegida que exige roles SHALL mostrar un aviso de acceso no autorizado, sin
redirigir, cuando el usuario tiene un token válido pero ninguno de los roles exigidos.

#### Scenario: Cliente en una página de admin
- **GIVEN** una página que exige `admin`
- **WHEN** la abre un usuario con token válido y rol `customer`
- **THEN** se muestra el aviso de acceso no autorizado y no se redirige ni al login ni al refresh

### Requirement: Configuración por variables de entorno
El emisor esperado, la URL del JWKS, el TTL de las claves, el intervalo mínimo entre consultas,
la URL pública de identity y los orígenes permitidos SHALL configurarse por variables de
entorno, y todas SHALL tener un valor por defecto que funcione con el `docker-compose.yml`
local.

#### Scenario: Sin variables definidas
- **GIVEN** ninguna variable de autenticación definida
- **WHEN** un servicio arranca dentro del compose local
- **THEN** valida tokens contra el JWKS del contenedor `identity` y redirige a las URLs de identity en `localhost`

#### Scenario: Variable inválida
- **GIVEN** el TTL de las claves definido como `abc`
- **WHEN** el servicio arranca
- **THEN** el arranque falla con un mensaje que nombra la variable inválida

### Requirement: El token no se registra
Los access tokens, refresh tokens y valores de cookies MUST NOT aparecer en logs ni en
mensajes de error. Un rechazo SHALL registrarse solo con su motivo (vencido, inválido, sin
claves, origen no permitido).

#### Scenario: Rechazo de un token vencido
- **WHEN** se rechaza un request con un token vencido
- **THEN** los logs del request contienen el motivo `expired` y no contienen el token ni ninguna parte de él

### Requirement: Tokens de prueba sin identity
El paquete SHALL ofrecer a los servicios una forma de generar un par de claves, emitir tokens
con los claims y la vigencia que el test elija y usarlos para validar, sin levantar identity
ni hacer requests de red.

#### Scenario: Test de autorización de un servicio
- **GIVEN** un servicio configurado con las claves de prueba
- **WHEN** un test emite un token con rol `event_owner` y llama a un endpoint que exige ese rol
- **THEN** el endpoint se ejecuta sin que haya ningún request a identity

#### Scenario: Test con token vencido
- **WHEN** un test emite un token ya vencido y llama a un endpoint autenticado
- **THEN** recibe 401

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
