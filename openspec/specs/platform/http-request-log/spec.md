# platform/http-request-log Specification

## Purpose

Define la bitácora de solicitudes HTTP común a todos los microservicios: cada request se mide desde que llega hasta que se responde, pasando por la autenticación, y su resultado y duración quedan registrados de forma consultable.

## Requirements

### Requirement: Registro de cada solicitud
Cada solicitud HTTP que recibe un servicio SHALL generar exactamente una entrada en la bitácora, con el evento `http_request` y al menos: `request_id`, método, path, status code, `duration_ms`, resultado de la autenticación, `user_id` (si está autenticado), IP del cliente y `timestamp`.

#### Scenario: Request exitoso
- **GIVEN** un servicio con la bitácora activa y un endpoint `GET /api/v1/ping` que responde 200
- **WHEN** se lo invoca una vez
- **THEN** se registra una única entrada `http_request` con `method="GET"`, `path="/api/v1/ping"`, `status_code=200`, un `duration_ms` mayor que 0 y el `request_id` devuelto en `X-Request-ID`

### Requirement: Orden de procesamiento
El tiempo SHALL medirse desde que la solicitud llega al servicio hasta que se envía la respuesta, e incluye la identificación del request, la autenticación y el procesamiento del endpoint, en ese orden.

#### Scenario: La autenticación se incluye en la duración
- **GIVEN** un mecanismo de autenticación que tarda 50 ms
- **WHEN** se invoca un endpoint que responde de inmediato
- **THEN** la entrada registrada tiene un `duration_ms` de al menos 50

### Requirement: Autenticación conectable
La bitácora SHALL aceptar un mecanismo de autenticación provisto por cada servicio. Sin credenciales, el request continúa como anónimo; con credenciales inválidas, se responde 401 sin ejecutar el endpoint; sin mecanismo configurado, todos los requests son anónimos.

#### Scenario: Request sin credenciales
- **GIVEN** un servicio con un mecanismo de autenticación configurado
- **WHEN** recibe un request sin header `Authorization`
- **THEN** el endpoint se ejecuta y la entrada registra `auth="anonymous"` y no tiene `user_id`

#### Scenario: Credenciales válidas
- **GIVEN** un servicio con un mecanismo de autenticación que acepta el token del usuario `u-123`
- **WHEN** recibe un request con ese token
- **THEN** el endpoint se ejecuta, la entrada registra `auth="authenticated"` y `user_id="u-123"`, y los logs emitidos por el endpoint también incluyen ese `user_id`

#### Scenario: Credenciales inválidas
- **GIVEN** un servicio con un mecanismo de autenticación que rechaza el token recibido
- **WHEN** recibe un request con ese token
- **THEN** responde 401 sin ejecutar el endpoint, y la entrada registra `status_code=401` y `auth="rejected"`

### Requirement: Solicitudes fallidas también se registran
Una solicitud cuyo procesamiento lanza una excepción no controlada SHALL registrarse con `status_code=500`, su duración y el tipo de error, y el nivel de la entrada SHALL reflejar el resultado: `info` para status menores a 400, `warning` para 4xx y `error` para 5xx.

#### Scenario: Excepción en el endpoint
- **GIVEN** un endpoint que lanza una excepción no controlada
- **WHEN** se lo invoca
- **THEN** el cliente recibe 500 y se registra una entrada con `status_code=500`, nivel `error`, `duration_ms` y el tipo de la excepción

#### Scenario: Recurso inexistente
- **GIVEN** un servicio con la bitácora activa
- **WHEN** se invoca un path que no existe
- **THEN** se registra una entrada con `status_code=404` y nivel `warning`

### Requirement: Path agrupado por ruta
Cuando el request coincide con una ruta declarada, la entrada SHALL incluir también la plantilla de esa ruta, para poder agrupar las solicitudes por endpoint sin depender de los ids.

#### Scenario: Ruta con parámetro
- **GIVEN** un endpoint declarado como `/api/v1/eventos/{evento_id}`
- **WHEN** se invoca `/api/v1/eventos/42`
- **THEN** la entrada tiene `path="/api/v1/eventos/42"` y `route="/api/v1/eventos/{evento_id}"`

### Requirement: Sin datos sensibles en la bitácora
La bitácora MUST NOT registrar headers, cuerpos de request o respuesta, ni los parámetros de query cuyo nombre indique datos sensibles.

#### Scenario: Token en header y en query
- **GIVEN** un request con `Authorization: Bearer abc` y query `?token=xyz&page=2`
- **WHEN** se registra la entrada
- **THEN** la entrada no contiene `abc` ni `xyz` y conserva `page=2`

### Requirement: Paths excluidos
Los paths de chequeo de salud (`/health` y `/health/ready` por defecto) MUST NOT registrarse en la bitácora, y la lista de exclusiones SHALL poder configurarse por servicio.

#### Scenario: Healthcheck
- **GIVEN** un servicio con la bitácora activa y la configuración por defecto
- **WHEN** Docker invoca `GET /health` cada pocos segundos
- **THEN** no se registra ninguna entrada para esos requests

### Requirement: Bitácora consultable por servicio
Las entradas SHALL emitirse por los mismos destinos del logging estructurado, de modo que, con la salida a base de datos activa, la bitácora de un servicio pueda consultarse en su tabla `log_entry` filtrando por el evento `http_request`.

#### Scenario: Consulta en la base
- **GIVEN** un servicio con `LOG_TO_DB=true` que recibió 3 requests
- **WHEN** se consulta `log_entry` filtrando por `event='http_request'`
- **THEN** se obtienen 3 filas con su `request_id`, status y duración en el `payload`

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
