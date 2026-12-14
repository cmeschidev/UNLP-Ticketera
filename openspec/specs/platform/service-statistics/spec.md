# platform/service-statistics Specification

## Purpose
Define el contrato compartido con el que cada servicio de tiketeAR publica su estado y sus estadísticas:
el formato, su validación, la ruta común y quién lo puede leer. El dashboard central, los mini
dashboards y el simulador lo usan sin conocer el dominio de cada servicio.

## Requirements

### Requirement: Formato del estado de un servicio

El contrato SHALL describir el estado de un servicio con su nombre, su versión, su salud (`ok`, `degradado` o `caido`), el momento del cálculo en UTC, una lista de dependencias y una lista de indicadores. Una dependencia MUST tener nombre, tipo (`base`, `redis`, `gateway`, `smtp` u `otro`) y estado (`ok` o `caido`).

#### Scenario: Estado completo válido

- **GIVEN** un estado con nombre `sales`, versión `0.3.0`, salud `ok`, momento en UTC, la dependencia `postgres` de tipo `base` en `ok` y un indicador
- **WHEN** se valida con el contrato
- **THEN** es válido y se serializa a JSON con esos campos

#### Scenario: Salud desconocida

- **GIVEN** un estado con salud `regular`
- **WHEN** se valida con el contrato
- **THEN** se rechaza nombrando el campo `salud`

### Requirement: Indicadores numéricos y tablas

Un indicador SHALL ser un número o una tabla, y siempre lleva clave única dentro del servicio y etiqueta. Un número tiene valor numérico o nulo, unidad opcional y nota opcional (por ejemplo "sin datos todavía"). Una tabla tiene columnas y filas con tantas celdas como columnas. Lo que no cumple MUST rechazarse.

#### Scenario: Número sin datos todavía

- **GIVEN** el indicador numérico `vendidas_hoy` con valor nulo y la nota "sin datos todavía"
- **WHEN** se valida
- **THEN** es válido y conserva la nota

#### Scenario: Fila con celdas de menos

- **GIVEN** una tabla con tres columnas y una fila de dos celdas
- **WHEN** se valida
- **THEN** se rechaza indicando la fila inválida

#### Scenario: Claves repetidas

- **GIVEN** un estado con dos indicadores de clave `eventos_vigentes`
- **WHEN** se valida
- **THEN** se rechaza nombrando la clave repetida

### Requirement: Ruta y autorización comunes

Cada servicio que publique estadísticas SHALL hacerlo en `GET /api/v1/estadisticas` con el contrato. MUST aceptar el token de servicio con el rol `<servicio>:stats_reader` y a los usuarios con `admin` o `<servicio>:admin`, y MUST rechazar al resto con 401 sin token o 403 con otro rol.

#### Scenario: Lectura del dashboard

- **GIVEN** el token de servicio del dashboard con `sales:stats_reader`
- **WHEN** pide `GET /api/v1/estadisticas` a sales
- **THEN** recibe 200 con un estado válido según el contrato

#### Scenario: Usuario sin rol

- **GIVEN** un usuario con solo `customer`
- **WHEN** pide `GET /api/v1/estadisticas` a sales
- **THEN** recibe 403
