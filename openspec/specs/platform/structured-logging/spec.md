# platform/structured-logging Specification

## Purpose

Define el logging estructurado común a todos los microservicios: formato, campos obligatorios, destinos (consola, archivo y base de datos), correlación de requests entre servicios y protección de datos sensibles.

## Requirements

### Requirement: Formato JSON con campos obligatorios
Cada evento de log SHALL emitirse como un objeto JSON en una sola línea que incluye al menos `timestamp` (ISO 8601 en UTC), `level`, `service`, `logger` y `event`, más `request_id` y `user_id` cuando estén disponibles en el contexto.

#### Scenario: Evento con contexto de request
- **GIVEN** un servicio `identity` con logging configurado y un `request_id` en el contexto
- **WHEN** se registra el evento `usuario_creado` con nivel INFO
- **THEN** la línea emitida es un JSON válido con `service="identity"`, `level="info"`, `event="usuario_creado"`, el `request_id` del contexto y un `timestamp` en UTC

#### Scenario: Evento fuera de un request
- **GIVEN** un servicio con logging configurado y sin request en curso
- **WHEN** se registra un evento al iniciar el servicio
- **THEN** el JSON emitido contiene los campos obligatorios y no incluye `request_id`

### Requirement: Logs de librerías unificados
Los logs emitidos por librerías mediante el módulo `logging` estándar (por ejemplo el servidor web o el ORM) SHALL salir con el mismo formato JSON y por los mismos destinos que los logs del servicio.

#### Scenario: Log de una librería
- **GIVEN** un servicio con logging configurado
- **WHEN** una librería registra un mensaje con un logger estándar de nombre `uvicorn.error`
- **THEN** el mensaje aparece en los destinos configurados como JSON con `logger="uvicorn.error"` y los campos obligatorios

### Requirement: Nivel de log configurable
El nivel mínimo de log SHALL configurarse con la variable de entorno `LOG_LEVEL` y SHALL valer `INFO` si no está definida.

#### Scenario: Nivel por defecto
- **GIVEN** un servicio sin `LOG_LEVEL` definido
- **WHEN** se registran un evento DEBUG y uno INFO
- **THEN** solo se emite el evento INFO

#### Scenario: Nivel inválido
- **GIVEN** `LOG_LEVEL=VERBOSO`
- **WHEN** el servicio configura el logging al iniciar
- **THEN** la configuración falla con un error que indica los valores válidos

### Requirement: Salida a consola
Todos los eventos que superen el nivel configurado SHALL emitirse por la salida estándar.

#### Scenario: Evento en stdout
- **GIVEN** un servicio con logging configurado
- **WHEN** se registra un evento INFO
- **THEN** el evento aparece como una línea JSON en stdout

### Requirement: Salida a archivo de texto con rotación diaria
Los eventos SHALL escribirse, una línea JSON por evento, en el archivo indicado por `LOG_FILE_PATH` (por defecto `logs/<service-name>.log`), creando la carpeta si no existe y rotando el archivo una vez por día.

#### Scenario: Escritura en archivo
- **GIVEN** un servicio `identity` sin `LOG_FILE_PATH` definido y sin carpeta `logs/`
- **WHEN** se registra un evento
- **THEN** se crea `logs/identity.log` y contiene el evento como una línea JSON

#### Scenario: Rotación diaria
- **GIVEN** un archivo de log con eventos del día anterior
- **WHEN** se registra el primer evento de un día nuevo
- **THEN** el archivo anterior se renombra con el sufijo de su fecha y el evento nuevo se escribe en un archivo nuevo

### Requirement: Salida a base de datos
Cuando `LOG_TO_DB` está activado, los eventos SHALL guardarse en la tabla `log_entry` del schema propio del servicio, con columnas para los campos obligatorios y el JSON completo del evento.

#### Scenario: Evento persistido
- **GIVEN** un servicio aprovisionado con `LOG_TO_DB=true` y la tabla `log_entry` creada en su schema
- **WHEN** se registra un evento con `request_id`
- **THEN** en un plazo breve existe una fila en `log_entry` con su `timestamp`, `level`, `service`, `event`, `request_id` y el JSON completo

#### Scenario: Base desactivada
- **GIVEN** un servicio con `LOG_TO_DB` no definido
- **WHEN** se registran eventos
- **THEN** no se intenta ninguna conexión a la base para logging

### Requirement: La escritura en base no bloquea ni rompe el servicio
La escritura de logs en la base SHALL ser asíncrona respecto de quien registra el evento, y una falla de la base MUST NOT propagar errores al código del servicio ni generar logs recursivos.

#### Scenario: Base caída
- **GIVEN** un servicio con `LOG_TO_DB=true` cuya base no está disponible
- **WHEN** se registra un evento
- **THEN** la llamada de log retorna sin lanzar excepción, el evento igual se emite en stdout y en el archivo, y se informa la falla por la salida de error una sola vez por intervalo, no por cada evento

#### Scenario: Eventos pendientes al apagar
- **GIVEN** un servicio con eventos encolados para la base
- **WHEN** el servicio se apaga de forma ordenada
- **THEN** los eventos encolados se escriben antes de terminar

### Requirement: Identificador de request entrante
Para cada request HTTP entrante, el servicio SHALL tomar el `request_id` del header `X-Request-ID` o generar uno nuevo si falta o no es válido, incluirlo en todos los logs de ese request y devolverlo en el header `X-Request-ID` de la respuesta.

#### Scenario: Request con header
- **GIVEN** un servicio con el middleware de request activo
- **WHEN** recibe un request con `X-Request-ID: 7f3c...`
- **THEN** todos los logs de ese request tienen ese `request_id` y la respuesta incluye el mismo `X-Request-ID`

#### Scenario: Request sin header
- **GIVEN** un servicio con el middleware de request activo
- **WHEN** recibe un request sin `X-Request-ID`
- **THEN** se genera un `request_id` nuevo, se usa en sus logs y se devuelve en la respuesta

#### Scenario: Contextos aislados entre requests concurrentes
- **GIVEN** dos requests concurrentes con distinto `X-Request-ID`
- **WHEN** ambos registran eventos
- **THEN** cada evento lleva el `request_id` de su propio request

### Requirement: Propagación del identificador a otros servicios
El paquete de logging SHALL exponer los headers que un servicio debe agregar al llamar a otro servicio para propagar el `request_id` actual.

#### Scenario: Llamada a otro servicio
- **GIVEN** un request en curso con `request_id` `abc`
- **WHEN** el servicio obtiene los headers de propagación para una llamada saliente
- **THEN** los headers incluyen `X-Request-ID: abc`

### Requirement: Datos sensibles enmascarados
Los valores de los campos cuyo nombre indica datos sensibles (al menos `password`, `token`, `access_token`, `refresh_token`, `authorization`, `secret` y `api_key`, sin distinguir mayúsculas) y el header `Authorization` MUST reemplazarse por `***` en todos los destinos antes de emitirse.

#### Scenario: Contraseña en un evento
- **GIVEN** un servicio con logging configurado
- **WHEN** se registra un evento con el campo `password="secreta"`
- **THEN** en stdout, en el archivo y en la base el campo aparece como `password="***"` y el valor original no aparece en ningún destino

#### Scenario: Campo sensible anidado
- **GIVEN** un servicio con logging configurado
- **WHEN** se registra un evento con `datos={"usuario": "ana", "Token": "eyJ..."}`
- **THEN** el valor de `Token` aparece como `***` y `usuario` se mantiene
