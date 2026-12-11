# sector-management Specification

## Purpose

Define la configuración comercial de los eventos de `catalog`: sectores numerados y generales con
capacidad, precio, orden y asientos deterministas. Cubre la validación y generación de asientos, la
gestión exclusiva del dueño sobre borradores, el reemplazo atómico de la configuración, la consulta
en el detalle y la experiencia de la interfaz para agregar, editar, eliminar y previsualizar
sectores.

## Requirements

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

### Requirement: Orden persistente de los sectores
Catalog SHALL persistir la posición de cada sector dentro del evento en `orden`, un entero mayor o
igual a 0, asignado por el orden de la lista recibida en el alta y en cada reemplazo. `orden` SHALL
NOT formar parte del contrato de entrada y la UI SHALL NOT permitir reordenar sectores.

#### Scenario: Orden de creación conservado
- **GIVEN** un borrador con los sectores A y B
- **WHEN** el dueño agrega el sector C y guarda
- **THEN** Catalog los persiste y los devuelve en el orden A, B, C

### Requirement: Límites de capacidad por tipo
La capacidad SHALL ser mayor a 0. La capacidad de un sector numerado SHALL ser menor o igual a
10.000. La capacidad de un sector general SHALL ser menor o igual a 100.000.

#### Scenario: Capacidad inválida por tipo
- **WHEN** se intenta guardar un sector numerado con capacidad 10.001 o un sector general con capacidad 100.001
- **THEN** responde 422 con el campo `capacidad` y no se persiste el cambio

#### Scenario: Capacidad no positiva
- **WHEN** se intenta guardar un sector con capacidad 0 o negativa
- **THEN** responde 422 con el campo `capacidad` y no se persiste el cambio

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

### Requirement: Identificador determinista de asiento
Cada asiento SHALL tener un identificador determinista y estable calculado como UUID5 del namespace
`5a1e5c47-0000-4000-8000-00000000a51e` sobre la clave `"{sector_id}:{fila}:{numero}"`. Dos
generaciones con el mismo sector y layout SHALL producir los mismos identificadores.

#### Scenario: Identificador estable
- **GIVEN** un sector existente con el mismo `sector_id`, capacidad y asientos por fila
- **WHEN** se vuelve a calcular la generación
- **THEN** cada asiento obtiene el mismo `id`, fila y número

#### Scenario: Vector dorado compatible con Sales
- **GIVEN** un sector con id `s-1`, capacidad 10 y 10 asientos por fila
- **WHEN** Catalog genera sus asientos
- **THEN** los ids coinciden con los que `sales.domain.listado` genera para ese mismo sector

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

### Requirement: Gestión de sectores solo en borrador
Solo el dueño del evento SHALL poder agregar, modificar o eliminar sectores de sus propios eventos.
Las mutaciones de sectores SHALL permitirse únicamente cuando el evento está en borrador. Un evento
publicado SHALL rechazar cambios en sectores, asientos, capacidades o precios.

#### Scenario: Dueño modifica sectores de su borrador
- **GIVEN** un borrador propio con un sector
- **WHEN** el dueño guarda una nueva configuración de sectores válida
- **THEN** responde 200 con la configuración actualizada y los sectores reemplazados de forma atómica

#### Scenario: Evento publicado inmutable
- **GIVEN** un evento publicado
- **WHEN** el dueño intenta cambiar sus sectores
- **THEN** responde 409 y la configuración comercial no cambia

#### Scenario: Otro dueño no accede
- **GIVEN** un borrador de otro dueño
- **WHEN** un usuario con rol `event_owner` intenta modificar sus sectores
- **THEN** responde 404 y no se persiste ningún cambio

### Requirement: Reemplazo completo y validación de identificadores de sector
La edición de sectores SHALL tratar la lista recibida como reemplazo completo. Un sector con `id`
presente SHALL conservar su identificador solo si ese `id` pertenece al evento. Un sector sin `id`
SHALL recibir un identificador nuevo. Los identificadores duplicados, inexistentes en el evento o
pertenecientes a otro evento SHALL rechazarse. La ausencia del campo `sectores` SHALL conservar la
configuración existente; una lista vacía SHALL eliminar los sectores del borrador.

#### Scenario: Conservación de identificador existente
- **GIVEN** un borrador con un sector de id `s-10`
- **WHEN** el dueño envía `sectores` incluyendo `id = "s-10"` con datos válidos modificados
- **THEN** el sector conserva el id `s-10` y actualiza sus datos

#### Scenario: Sector nuevo sin identificador
- **GIVEN** un borrador existente
- **WHEN** el dueño envía un sector sin `id`
- **THEN** Catalog asigna un UUID nuevo al sector

#### Scenario: Identificador ajeno o inexistente rechazado
- **GIVEN** un borrador propio y un sector que pertenece a otro evento
- **WHEN** una petición directa a la API envía ese `id` en la lista de sectores
- **THEN** responde 422, no reasigna el sector y no persiste ningún cambio

#### Scenario: Identificadores duplicados rechazados
- **GIVEN** un borrador propio
- **WHEN** una petición directa a la API envía el mismo `id` de sector dos veces
- **THEN** responde 422 y no persiste ningún cambio

### Requirement: Consulta de sectores en el detalle
`GET /api/v1/owner/events/{evento_id}` SHALL devolver por cada sector su `id`, `nombre`,
`es_numerado`, `capacidad`, `precio`, `asientos_por_fila`, la cantidad de filas y de asientos, y
una previsualización acotada. Un `admin` SHALL poder consultar los sectores de cualquier evento; un
`event_owner` solo los de sus propios eventos y otro dueño SHALL recibir 404. La respuesta SHALL NOT
incluir la lista completa de asientos.

#### Scenario: Detalle con sectores
- **GIVEN** un borrador propio con un sector numerado de 500 asientos
- **WHEN** el dueño consulta el detalle
- **THEN** la respuesta incluye los datos del sector, la cantidad de filas y asientos y la previsualización acotada

#### Scenario: Admin consulta sectores ajenos
- **GIVEN** un token `admin` y un evento de otro dueño con sectores
- **WHEN** consulta el detalle
- **THEN** responde 200 con los sectores del evento sin modificarlos

#### Scenario: Dueño ajeno no consulta sectores
- **GIVEN** un evento de otro dueño
- **WHEN** un `event_owner` ajeno consulta el detalle
- **THEN** responde 404

#### Scenario: Sectores de un evento publicado
- **GIVEN** un evento publicado con sectores y asientos
- **WHEN** se consulta el detalle
- **THEN** responde 200 con la misma configuración comercial y sin acciones de edición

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

### Requirement: Seguridad ante peticiones directas
Toda mutación de sectores SHALL usar parámetros enlazados y el filtro de propiedad calculado desde
el token. El backend SHALL rechazar ids de sector ajenos o inexistentes, ids duplicados, intentos de
modificar eventos publicados y envíos de sectores por parte de un `admin`. El cuerpo SHALL NOT
aceptar `owner_id` ni `evento_id` para elegir el alcance. Los errores SHALL ser genéricos, sin SQL
ni detalles internos.

#### Scenario: Acceso indebido a un sector de otro evento
- **GIVEN** un borrador propio y un sector que pertenece a otro evento
- **WHEN** una petición directa a `PUT /api/v1/owner/events/{evento_id}` envía ese `id` de sector
- **THEN** responde 422, no reasigna el sector y no persiste ningún cambio

#### Scenario: Acceso indebido a un evento ajeno
- **GIVEN** un borrador de otro dueño
- **WHEN** una petición directa intenta modificarlo con un token `event_owner` ajeno
- **THEN** responde 404 y no se persiste ningún cambio

#### Scenario: Admin intenta gestionar sectores
- **GIVEN** un token `admin` y un borrador ajeno con sectores
- **WHEN** una petición directa envía `sectores`
- **THEN** responde 403 y no se modifica la configuración del evento

#### Scenario: Manipulación de la inmutabilidad
- **GIVEN** un evento publicado con sectores
- **WHEN** una petición directa envía metadatos o sectores nuevos
- **THEN** responde 409 y la configuración comercial del evento no cambia

#### Scenario: Identificador inexistente en el evento
- **GIVEN** un borrador propio sin el sector `s-ajeno`
- **WHEN** una petición directa envía `s-ajeno` como `id` de sector
- **THEN** responde 422 y no se persiste ningún cambio

#### Scenario: Intento de inyección en campos del sector
- **GIVEN** un borrador propio
- **WHEN** una petición directa envía en nombre, precio o capacidad contenido con `;`, comillas o comentarios SQL
- **THEN** responde 422 o guarda el texto como valor literal, sin ejecutar SQL y sin modificar otras tablas

#### Scenario: Intento de elegir el alcance desde el cuerpo
- **GIVEN** un token `event_owner`
- **WHEN** una petición directa incluye `owner_id` o `evento_id` en el cuerpo
- **THEN** responde 422 y no se crea ni modifica ningún evento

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
