# Spec Delta

## ADDED Requirements

### Requirement: Código de rechazo indicado por el mecanismo
Cuando el mecanismo de autenticación rechaza un request porque no puede verificar las
credenciales (y no porque sean inválidas), SHALL poder indicar otro código de error, y la
bitácora SHALL responder con ese código sin ejecutar el endpoint. Si el mecanismo no indica
ninguno, SHALL usarse 401. Solo una respuesta 401 lleva `WWW-Authenticate: Bearer`.

#### Scenario: Mecanismo que no puede verificar
- **GIVEN** un mecanismo que rechaza el request indicando el código 503
- **WHEN** llega un request con credenciales
- **THEN** se responde 503 sin `WWW-Authenticate`, el endpoint no se ejecuta y la entrada registra `status_code=503` y `auth="rejected"`

#### Scenario: Rechazo sin código indicado
- **GIVEN** un mecanismo que rechaza el request sin indicar un código
- **WHEN** llega el request
- **THEN** se responde 401 con `WWW-Authenticate: Bearer`

### Requirement: Resultado de la autenticación disponible para el endpoint
Cuando el mecanismo acepta un request, el endpoint SHALL poder leer el resultado de la
autenticación, incluidos los datos del usuario que el mecanismo haya adjuntado, sin volver a
autenticar el request.

#### Scenario: Endpoint lee los datos adjuntos
- **GIVEN** un mecanismo que acepta el request del usuario `u-123` y adjunta sus roles
- **WHEN** el endpoint lee el resultado de la autenticación
- **THEN** obtiene `user_id="u-123"` y los roles adjuntos, y el mecanismo se ejecutó una sola vez

#### Scenario: Endpoint en un request anónimo
- **GIVEN** un request sin credenciales
- **WHEN** el endpoint lee el resultado de la autenticación
- **THEN** obtiene un resultado anónimo, sin usuario
