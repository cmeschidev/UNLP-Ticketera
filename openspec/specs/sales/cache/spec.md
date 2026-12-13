# sales/cache Specification

## Purpose

Define el comportamiento común de la caché de sales en Redis: que una falla de Redis nunca corte un
pedido, que se pueda apagar por configuración y que informe sus aciertos, fallos y errores.

## Requirements

### Requirement: Falla de Redis sin cortar el pedido
Una lectura o escritura de la caché que falle (error de Redis, conexión rechazada, nombre que no
resuelve o plazo vencido) SHALL resolverse con el dato de la base de sales, con la misma respuesta
que sin caché, y SHALL registrar un log `cache_no_disponible`. Una escritura fallida SHALL
ignorarse, porque la copia vence sola.

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** se consulta la disponibilidad de un evento
- **THEN** responde 200 con los datos de la base, igual que sin caché, y queda un log `cache_no_disponible`

#### Scenario: Redis lento
- **GIVEN** Redis tarda más que `CACHE_TIMEOUT_SEGUNDOS` (0.5 s por defecto) en responder
- **WHEN** se consulta la disponibilidad
- **THEN** la lectura de la caché se abandona, responde desde la base y el timeout cuenta como un error

#### Scenario: Escritura fallida después de una reserva
- **GIVEN** Redis deja de responder justo después del commit de una reserva
- **WHEN** sales intenta reescribir la copia
- **THEN** la reserva responde igual que sin caché y la falla solo queda en el log

### Requirement: Plazo total de cada operación de la caché
Cada operación de la caché SHALL terminar, para quien la pidió, en `CACHE_TIMEOUT_SEGUNDOS` como
máximo, contando la resolución del nombre, la conexión, el comando y la respuesta, sin reintentos.
Sales SHALL tener como máximo 8 operaciones de caché en curso contra Redis por proceso, sin cola:
con las 8 ocupadas, una operación nueva SHALL seguir con la base al vencer su plazo.

#### Scenario: Nombre de Redis que tarda en resolver
- **GIVEN** resolver el nombre del host de Redis tarda 3 s
- **WHEN** se consulta la disponibilidad
- **THEN** la caché se abandona dentro de `CACHE_TIMEOUT_SEGUNDOS` y responde desde la base

#### Scenario: Consultas simultáneas con Redis detenido
- **GIVEN** Redis no responde y el corte está cerrado
- **WHEN** llegan 10 consultas de disponibilidad a la vez
- **THEN** cada una responde desde la base en `CACHE_TIMEOUT_SEGUNDOS` más el tiempo de la base, sin esperar a las demás

#### Scenario: Sin acumulación de operaciones colgadas
- **GIVEN** Redis cuelga todas las operaciones
- **WHEN** llegan 50 consultas a la vez
- **THEN** nunca hay más de 8 operaciones de caché en curso ni más de 8 conexiones a Redis

### Requirement: Corte después de fallas seguidas
Después de 5 fallas seguidas de Redis, sales SHALL dejar de consultarlo durante 10 s y SHALL leer
directo de la base. Pasado ese tiempo SHALL volver a probar con una sola operación a la vez:
mientras esa prueba no termine, las demás SHALL seguir con la base. El estado del corte SHALL vivir
en la memoria de cada proceso, no en Redis, y SHALL no hacer esperar a una operación por otra.

#### Scenario: Corte abierto
- **GIVEN** 5 lecturas seguidas fallaron contra Redis
- **WHEN** llega otra consulta de disponibilidad dentro de los 10 s
- **THEN** responde desde la base sin intentar Redis

#### Scenario: Recuperación
- **GIVEN** el corte abierto hace más de 10 s y Redis volvió a responder
- **WHEN** llega una consulta
- **THEN** sales vuelve a usar la caché

#### Scenario: Una sola prueba a la vez
- **GIVEN** el corte abierto hace más de 10 s y Redis sigue sin responder
- **WHEN** llegan 20 consultas a la vez
- **THEN** solo una intenta Redis, las otras 19 responden desde la base sin esperarla, y el corte vuelve a abrirse

### Requirement: Interruptor de caché
La variable `SALES_CACHE_HABILITADA` SHALL encender o apagar la caché de sales, encendida por
defecto. Apagada, sales SHALL leer siempre de la base, no SHALL escribir nada de caché en Redis y
SHALL registrar un aviso al arrancar. Los headers HTTP SHALL ser los mismos en los dos casos.

#### Scenario: Caché apagada
- **GIVEN** `SALES_CACHE_HABILITADA=false`
- **WHEN** se reserva una entrada y se consulta la disponibilidad
- **THEN** las dos operaciones responden como sin caché y Redis no tiene ninguna clave `sales:cache:disponibilidad:`; los contadores `sales:cache:stats:` no se escriben, pero los que ya había se conservan

#### Scenario: Valor por defecto
- **GIVEN** `SALES_CACHE_HABILITADA` no está definida
- **WHEN** arranca sales
- **THEN** la caché está encendida

#### Scenario: Valor inválido
- **GIVEN** `SALES_CACHE_HABILITADA=quizas`
- **WHEN** arranca sales
- **THEN** el arranque falla con un error que nombra la variable

### Requirement: Estadísticas de la caché
`GET /api/v1/cache/estadisticas` SHALL responder 200 con `servicio` (`sales`), `habilitada`,
`errores` y, por dato, `aciertos`, `fallos` y `tasa_aciertos` (`aciertos / (aciertos + fallos)`, o
`null` sin lecturas). Lo SHALL poder leer un usuario `admin` o `sales:admin`, o un token de servicio
con `sales:stats_reader`.

#### Scenario: Lectura de un admin
- **GIVEN** la disponibilidad se consultó 10 veces, 9 desde la caché
- **WHEN** un usuario `admin` llama a `GET /api/v1/cache/estadisticas`
- **THEN** responde 200 con `"servicio": "sales"` y en `datos.disponibilidad` `aciertos` 9, `fallos` 1 y `tasa_aciertos` 0.9

#### Scenario: Sin lecturas
- **GIVEN** nadie consultó la disponibilidad desde que se crearon los contadores
- **WHEN** un usuario `admin` consulta las estadísticas
- **THEN** `aciertos` y `fallos` son 0 y `tasa_aciertos` es `null`

#### Scenario: Token de servicio con el rol
- **WHEN** un token de servicio con `sales:stats_reader` consulta las estadísticas
- **THEN** responde 200

#### Scenario: Sin token
- **WHEN** se consulta sin token
- **THEN** responde 401

#### Scenario: Usuario sin el rol
- **WHEN** un usuario `customer` consulta las estadísticas
- **THEN** responde 403

#### Scenario: Servicio sin el rol
- **WHEN** un token de servicio sin `sales:stats_reader` consulta las estadísticas
- **THEN** responde 403

#### Scenario: Caché apagada
- **GIVEN** `SALES_CACHE_HABILITADA=false`
- **WHEN** un usuario `admin` consulta las estadísticas
- **THEN** responde 200 con `"habilitada": false`

#### Scenario: Redis caído
- **GIVEN** Redis no responde y hubo 3 errores en este proceso
- **WHEN** un usuario `admin` consulta las estadísticas
- **THEN** responde 200 con `errores` 3 y los contadores de aciertos y fallos en `null`

#### Scenario: Consultas simultáneas
- **GIVEN** 100 consultas de disponibilidad simultáneas del mismo evento con la copia en Redis
- **WHEN** terminan y un `admin` consulta las estadísticas
- **THEN** `aciertos` aumentó exactamente en 100
