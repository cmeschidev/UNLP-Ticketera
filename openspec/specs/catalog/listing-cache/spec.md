# catalog/listing-cache Specification

## Purpose

Define la caché del listado público de eventos de catalog en Redis: qué se guarda y por cuánto
tiempo, cómo se invalida al publicar, cómo responde sin Redis o con la caché apagada y qué
estadísticas expone (ADR-0003).

## Requirements

### Requirement: Caché del listado público
`ListarEventos` SHALL leer primero de Redis, con la clave `catalog:cache:eventos:v<N>:<parámetros>`
y TTL de 60 s, y si no está SHALL consultar la base y guardar la página sin hacer esperar la
respuesta. `GET /api/v1/events` SHALL responder `Cache-Control: public, max-age=10`. La consulta
de un evento por id SHALL NOT cachearse.

#### Scenario: Segunda lectura desde la caché
- **WHEN** se pide dos veces la misma página con los mismos filtros dentro del TTL
- **THEN** la segunda no consulta la base y el contador `catalog:cache:stats:listado:aciertos` suma uno

#### Scenario: Header de la respuesta
- **WHEN** se consulta `GET /api/v1/events`
- **THEN** la respuesta lleva `Cache-Control: public, max-age=10`

### Requirement: Versión del catálogo al publicar
`PublicarEvento` SHALL subir la versión del catálogo en Redis después del commit y antes de avisar
a sales, de modo que la lectura siguiente del listado incluya el evento. Si la suba falla SHALL
seguir con la publicación y el aviso. Un borrador SHALL NOT aparecer en el listado.

#### Scenario: Publicar invalida el listado
- **GIVEN** una página del listado ya cacheada
- **WHEN** el owner publica un evento y sales recibe el aviso
- **THEN** la lectura siguiente del listado ya incluye el evento nuevo

#### Scenario: Redis caído al publicar
- **WHEN** Redis no responde al subir la versión
- **THEN** el evento se publica igual y se avisa a sales

### Requirement: Degradación sin Redis e interruptor
Cada operación contra Redis SHALL tener un plazo total (`CACHE_TIMEOUT_SEGUNDOS`, 0,5 s, resolución
del nombre incluida); ante un fallo SHALL leer de la base, contar el error en memoria y loguear
`cache_no_disponible`. Tras 5 fallos seguidos SHALL dejar de usar Redis 10 s y luego probar con una
sola operación. Con `CATALOG_CACHE_HABILITADA=false` SHALL NOT leer ni escribir en Redis.

#### Scenario: Redis caído
- **WHEN** Redis no responde
- **THEN** el listado responde lo mismo desde la base y se loguea `cache_no_disponible`

#### Scenario: Interruptor apagado
- **WHEN** `CATALOG_CACHE_HABILITADA=false`
- **THEN** no se escribe ninguna clave `catalog:cache:*` y se avisa al arrancar

### Requirement: Estadísticas de la caché de catalog
`GET /api/v1/cache/estadisticas` SHALL devolver `{servicio, habilitada, errores, datos}` con el dato
`listado` (aciertos, fallos y tasa de aciertos), solo para `admin`, `catalog:admin` o un token de
servicio con `catalog:stats_reader`.

#### Scenario: Autorización
- **WHEN** consulta un usuario `admin`
- **THEN** recibe 200 con el formato común; un cliente común recibe 403 y sin token 401
