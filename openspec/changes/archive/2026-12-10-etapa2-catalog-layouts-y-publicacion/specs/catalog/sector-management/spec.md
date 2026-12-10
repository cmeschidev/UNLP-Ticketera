## ADDED Requirements

### Requirement: Asientos por fila configurables
Catalog SHALL aceptar para los sectores numerados cualquier `asientos_por_fila` entero entre 1 y 100,
tanto en el alta como en la edición, y SHALL persistirlo junto con el sector. La UI SHALL permitir
editar el valor en ese rango. Sales SHALL consumir el valor publicado para generar sus butacas.

#### Scenario: Valor variable aceptado
- **GIVEN** un borrador válido
- **WHEN** el dueño guarda un sector numerado con `capacidad = 25` y `asientos_por_fila = 5`
- **THEN** responde 200, el sector persiste `asientos_por_fila = 5` y genera 5 filas de 5 asientos

#### Scenario: Valores límite aceptados
- **GIVEN** un borrador válido
- **WHEN** el dueño guarda sectores numerados con `asientos_por_fila = 1` y con `asientos_por_fila = 100`
- **THEN** ambos se persisten y generan sus asientos con esa distribución

#### Scenario: Valor fuera del rango de dominio
- **GIVEN** un borrador válido
- **WHEN** se intenta guardar un sector numerado con `asientos_por_fila = 0` o `101`
- **THEN** responde 422 con el campo `asientos_por_fila` y no se persiste el cambio

#### Scenario: UI editable
- **GIVEN** el formulario de alta o edición de un borrador
- **WHEN** el dueño configura un sector numerado
- **THEN** el campo de asientos por fila muestra el valor actual, está habilitado y acepta enteros de 1 a 100

## MODIFIED Requirements

### Requirement: Modelo de sector
Catalog SHALL modelar cada sector de un evento con `id`, `nombre`, `es_numerado`, `capacidad`,
`precio`, `asientos_por_fila` y `orden`. Un sector numerado SHALL exigir `asientos_por_fila` entero
entre 1 y 100. Un sector general SHALL exigir `asientos_por_fila = null` y SHALL NOT tener asientos. El
precio SHALL ser un decimal finito mayor o igual a 0.

#### Scenario: Sector numerado válido
- **GIVEN** un borrador de un dueño autenticado
- **WHEN** agrega un sector con `es_numerado = true`, `capacidad = 25`, `precio = 1500.00` y `asientos_por_fila = 10`
- **THEN** el sector queda guardado con esos datos y con asientos generados

#### Scenario: Sector general válido
- **GIVEN** un borrador de un dueño autenticado
- **WHEN** agrega un sector con `es_numerado = false`, `capacidad = 500`, `precio = 1000.00` y `asientos_por_fila = null`
- **THEN** el sector queda guardado sin asientos

#### Scenario: Sector general con asientos por fila
- **WHEN** se intenta guardar un sector general con `asientos_por_fila` distinto de `null`
- **THEN** responde 422 con el campo correspondiente y no se persiste el cambio

### Requirement: Generación determinista de asientos
Para un sector numerado, Catalog SHALL generar automáticamente asientos a partir de `capacidad` y
`asientos_por_fila`. La cantidad de asientos SHALL ser exactamente igual a la capacidad. Las filas
SHALL nombrarse en orden alfabético `A..Z`, `AA..ZZ`, `AAA...` y la numeración SHALL reiniciar en 1
en cada fila. La última fila MAY quedar incompleta.

#### Scenario: Generación con última fila incompleta
- **GIVEN** un sector numerado con `capacidad = 25` y `asientos_por_fila = 10`
- **WHEN** Catalog genera sus asientos
- **THEN** crea 25 asientos en filas A, B y C, con números A1-A10, B1-B10 y C1-C5

#### Scenario: Generación más allá de la fila Z
- **GIVEN** un sector numerado con `capacidad = 270` y `asientos_por_fila = 10`
- **WHEN** Catalog genera sus asientos
- **THEN** crea filas A hasta Z y luego AA, con numeración 1 a 10 en cada fila

#### Scenario: Cantidad igual a la capacidad
- **GIVEN** un sector numerado con cualquier capacidad válida y cualquier `asientos_por_fila` entre 1 y 100
- **WHEN** Catalog genera sus asientos
- **THEN** la cantidad de asientos generados es exactamente la capacidad del sector

#### Scenario: Generación con filas de un asiento
- **GIVEN** un sector numerado con `capacidad = 3` y `asientos_por_fila = 1`
- **WHEN** Catalog genera sus asientos
- **THEN** crea los asientos A1, B1 y C1

### Requirement: Sección de sectores en el formulario
La interfaz de alta y edición SHALL incluir una sección de sectores en español y referirse al
usuario como dueño o creador del evento. En el alta SHALL ofrecer un sector `VIP` numerado como
sugerencia editable y eliminable, sin comportamiento especial. SHALL permitir agregar, editar y
eliminar sectores, editar el campo de asientos por fila entre 1 y 100 y mantener el orden de
creación sin reordenamiento.

#### Scenario: Sector VIP inicial
- **GIVEN** el formulario de alta
- **WHEN** se renderiza la sección de sectores
- **THEN** muestra un sector `VIP` numerado con capacidad y precio vacíos y 10 asientos por fila editable, y permite renombrarlo o eliminarlo

#### Scenario: Agregar, editar y eliminar sectores
- **GIVEN** un borrador con un sector
- **WHEN** el dueño agrega otro sector, edita el primero o elimina uno
- **THEN** la lista refleja los cambios en el orden de creación y el guardado envía la lista completa

#### Scenario: Sector general sin asientos por fila
- **GIVEN** un sector marcado como general
- **WHEN** se renderiza su configuración
- **THEN** no muestra asientos por fila ni previsualización de butacas

### Requirement: Previsualización y guardado en la interfaz
La previsualización SHALL mostrar las primeras 3 filas con hasta 10 asientos por fila (o la cantidad
real cuando el layout tenga menos) e indicar los totales de filas y asientos y las filas no
representadas. El formulario SHALL usar un único
guardado; ante un error SHALL NOT mostrar éxito parcial y SHALL conservar los valores editados. El
borrador backend-only SHALL incluir los sectores. Un evento publicado o un `admin` SHALL ver la
sección en solo lectura.

#### Scenario: Previsualización con leyenda
- **GIVEN** un sector de 500 asientos en filas de 10
- **WHEN** se renderiza la previsualización
- **THEN** muestra las filas A, B y C y una leyenda con 50 filas, 500 asientos y 47 filas adicionales no representadas

#### Scenario: Error de guardado sin éxito parcial
- **GIVEN** un formulario con metadatos válidos y un sector inválido
- **WHEN** se intenta guardar
- **THEN** no se muestra confirmación de guardado, se muestra el error correspondiente y los valores editados permanecen en el formulario

#### Scenario: Recuperación del borrador con sectores
- **GIVEN** una sesión que vence al enviar el formulario con sectores
- **WHEN** la sesión se renueva y vuelve a la misma operación
- **THEN** se restauran los metadatos y los sectores del borrador backend-only junto con el aviso de recuperación

#### Scenario: Solo lectura para publicado o admin
- **GIVEN** un evento publicado o una sesión `admin`
- **WHEN** se abre el detalle con sectores
- **THEN** la sección de sectores se muestra en solo lectura y no permite agregar, editar ni eliminar

### Requirement: Previsualización informativa de asientos
La respuesta de gestión de un borrador SHALL incluir, por cada sector numerado, la cantidad de
filas, la cantidad de asientos y una previsualización de las primeras 3 filas con hasta 10 asientos
por fila (o la cantidad real cuando el layout tenga menos). La previsualización SHALL ser informativa
y SHALL NOT exponer un mecanismo de selección de asientos. Los sectores generales SHALL NOT incluir
previsualización de asientos.

#### Scenario: Preview de sector numerado
- **GIVEN** un sector numerado con 50 filas y 500 asientos
- **WHEN** el dueño consulta el detalle del borrador
- **THEN** la respuesta incluye las filas A, B y C, indica 50 filas y 500 asientos totales y no incluye todas las filas

#### Scenario: Sector general sin preview
- **GIVEN** un sector general con capacidad 500
- **WHEN** el dueño consulta el detalle del borrador
- **THEN** la respuesta no incluye filas ni asientos para ese sector

### Requirement: Preservación de datos existentes
La migración SHALL preservar eventos, sectores, reservas, órdenes, tickets e inventario existentes.
Los asientos backfilleados para sectores numerados existentes SHALL reproducir exactamente los
identificadores deterministas ya generados por Sales para el mismo `sector_id`, capacidad y
distribución de asientos por fila.

#### Scenario: Backfill compatible con Sales
- **GIVEN** sectores numerados existentes con ids `s-1` a `s-6`
- **WHEN** se ejecuta la migración
- **THEN** los asientos generados en Catalog tienen los mismos ids que `sales.domain.listado` generaría para esos sectores

#### Scenario: Datos de venta preservados
- **GIVEN** reservas, tickets y asientos de inventario existentes en Sales
- **WHEN** se aplica la migración de Catalog
- **THEN** no se modifican filas de `sales` y los identificadores de asiento existentes siguen siendo válidos

## REMOVED Requirements

### Requirement: Restricción transitoria de asientos por fila
**Reason**: Se reemplaza la restricci?n transitoria por asientos por fila configurables.
