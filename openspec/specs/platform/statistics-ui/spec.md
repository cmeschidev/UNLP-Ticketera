# platform/statistics-ui Specification

## Purpose
Define cómo se muestra el estado de un servicio de tiketeAR (salud, dependencias, números y tablas) con los componentes compartidos de `ticketera-ui`, para que el dashboard central y los mini dashboards de cada servicio usen el mismo formato.

## Requirements

### Requirement: Tarjeta de estado compartida

`ticketera-ui` SHALL ofrecer la tarjeta que muestra el estado de un servicio: nombre, versión, salud o "no disponible" con su motivo, dependencias con su estado, números con unidad y nota, tablas con sus columnas y la hora de cada dato. El dashboard central y los mini dashboards MUST usarla, así un mismo estado se ve igual en todos.

#### Scenario: Mismo estado en dos interfaces

- **GIVEN** un `EstadoServicio` de identity con salud `ok`, dos dependencias, un número y una tabla
- **WHEN** se lo muestra en el dashboard central y en el mini dashboard de identity
- **THEN** las dos páginas muestran los mismos valores, etiquetas, colores de salud y columnas

#### Scenario: Indicador de un dominio nuevo

- **GIVEN** un estado con un número y una tabla que ninguna interfaz conoce
- **WHEN** se arma su tarjeta
- **THEN** se ven con su etiqueta, su valor, su unidad, su nota y sus columnas, sin cambios en `ticketera-ui`

### Requirement: Formato de valores y horas

Los valores de la tarjeta SHALL mostrarse en formato argentino: los enteros con punto de miles, los decimales con coma y dos decimales, y un valor ausente como `—`. Las horas MUST mostrarse en la hora de Argentina (UTC−3) como `HH:MM:SS`.

#### Scenario: Números

- **GIVEN** los valores `1234567`, `1234.5`, `3.0` y sin valor
- **WHEN** se arma la tarjeta
- **THEN** se muestran `1.234.567`, `1.234,50`, `3` y `—`

#### Scenario: Hora del dato

- **GIVEN** un dato calculado a las `21:05:09` UTC
- **WHEN** se arma la tarjeta
- **THEN** se muestra `18:05:09`
