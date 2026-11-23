# sales/inventory-sync Specification

## Purpose

Define el inventario local de cada evento en sales (estado de venta, sectores y asientos) y cómo
se sincroniza desde el listado público de catalog, de forma periódica o a pedido, completando con
datos provisorios lo que catalog todavía no publica.

## Requirements

### Requirement: Inventario local por evento
Sales SHALL guardar, por evento, su estado de venta (nombre, owner, estado, fechas del evento y
de la ventana de ventas), sus sectores (`NUMERADO` o `GENERAL`, capacidad, cantidades reservada
y vendida, precio) y, en los numerados, un asiento por lugar con su estado (`DISPONIBLE`,
`RESERVADO`, `VENDIDO`). Los ids de catalog SHALL guardarse como texto de hasta 36 caracteres y el
owner como texto de hasta 64.

#### Scenario: Evento sincronizado
- **GIVEN** un evento con un sector numerado de 50 asientos y un sector general de capacidad 200
- **WHEN** se sincroniza
- **THEN** sales tiene el evento, los dos sectores con cantidades reservada y vendida en 0 y 50
  asientos `DISPONIBLE`

### Requirement: Ids de catalog como texto
Los ids que vienen de catalog (evento, sector y asiento) SHALL ser texto opaco de 1 a 36 caracteres
entre letras, dígitos, `-` y `_`, y la API de sales SHALL enviarlos y recibirlos como strings JSON.
Un id con otro formato, o enviado como número JSON, SHALL responder 422. El `owner_id` del evento
SHALL ser texto de 1 a 64 caracteres.

#### Scenario: Id con formato de catalog
- **GIVEN** el evento `e-1` de catalog con el sector `s-1`
- **WHEN** se sincroniza y se consulta su disponibilidad
- **THEN** sales guarda `e-1` y `s-1` tal cual y la respuesta los devuelve como `"e-1"` y `"s-1"`

#### Scenario: Id UUID
- **WHEN** catalog informa el evento `3f2b8c1e-9a4d-4e7b-8c2f-1d5e6a7b8c9d`
- **THEN** sales lo acepta como id del evento

#### Scenario: Id demasiado largo o con caracteres inválidos
- **WHEN** se consulta un evento con un id de 37 caracteres o con un espacio o una `/`
- **THEN** responde 422

#### Scenario: Id enviado como número
- **WHEN** un cliente envía `"evento_id": 900001` (número JSON) en lugar de `"900001"`
- **THEN** responde 422

#### Scenario: Owner de texto
- **WHEN** catalog informa un evento con `owner_id` `o-1`
- **THEN** sales lo guarda y lo envía a payments como `o-1`

#### Scenario: Datos existentes migrados
- **GIVEN** una base con el evento demo `900001`, sus reservas, órdenes y tickets
- **WHEN** se aplica la migración
- **THEN** los ids quedan como `"900001"`, el owner como su UUID en texto, y las reservas, órdenes
  y tickets siguen asociados al evento

### Requirement: Invariantes del inventario garantizadas por la base
La base SHALL rechazar cualquier escritura que deje un sector con `cantidad_reservada +
cantidad_vendida` mayor que su capacidad o con valores negativos, dos sectores o asientos con el
mismo id de catalog, un asiento `RESERVADO` sin reserva y vencimiento (o con ellos en otro
estado), o un evento con fechas incoherentes.

#### Scenario: Sobreventa de un sector
- **GIVEN** un sector general de capacidad 10 con 8 reservadas y 2 vendidas
- **WHEN** una escritura intenta sumar 1 a la cantidad reservada
- **THEN** la base la rechaza y el sector queda como estaba

#### Scenario: Asiento duplicado
- **GIVEN** un asiento con id de catalog 7001
- **WHEN** se intenta insertar otro asiento con el id 7001
- **THEN** la base lo rechaza

#### Scenario: Asiento reservado sin reserva
- **WHEN** se intenta pasar un asiento a `RESERVADO` sin reserva ni vencimiento
- **THEN** la base lo rechaza

#### Scenario: Fechas incoherentes
- **WHEN** se intenta guardar un evento cuya venta termina después del inicio del evento
- **THEN** la base lo rechaza

### Requirement: Notificación de sincronización
`PUT /api/v1/events/{event_id}/inventory`, sin cuerpo, SHALL sincronizar ese evento desde catalog
y responder 200 con el id del evento, su estado local, la cantidad de sectores y de asientos y el
resultado (`creado`, `actualizado` o `sin_cambios`). Solo SHALL aceptar tokens de servicio con el
rol `sales:inventario`.

#### Scenario: Primera notificación de un evento
- **GIVEN** catalog publica el evento 101 con un sector numerado y uno general
- **WHEN** catalog envía `PUT /api/v1/events/101/inventory` con su token de servicio
- **THEN** responde 200 con `resultado` `creado` y estado `HABILITADO`

#### Scenario: Sin token
- **WHEN** llega la notificación sin token
- **THEN** responde 401 y no consulta a catalog

#### Scenario: Token de usuario
- **WHEN** llega la notificación con el token de un usuario `admin`
- **THEN** responde 403 y no consulta a catalog

#### Scenario: Servicio sin el rol
- **WHEN** llega la notificación con un token de servicio sin el rol `sales:inventario`
- **THEN** responde 403 y no consulta a catalog

#### Scenario: Id de evento no numérico
- **GIVEN** catalog publica el evento `e-1`
- **WHEN** llega `PUT /api/v1/events/e-1/inventory` con un token válido
- **THEN** sincroniza el evento `e-1` y responde 200 con `"evento_id": "e-1"`

#### Scenario: Id de evento con formato inválido
- **WHEN** llega la notificación con un `event_id` de más de 36 caracteres con un token válido
- **THEN** responde 422 y no consulta a catalog

### Requirement: Aplicación de la configuración vigente
Ante cada notificación, sales SHALL consultar la configuración de venta vigente del evento en
catalog (con todos sus asientos) y SHALL aplicarla en una sola transacción: crea lo que falta y
actualiza el estado y las fechas. El evento SHALL quedar `HABILITADO` solo si toda la
configuración se aplicó.

#### Scenario: Notificación repetida sin cambios
- **GIVEN** el evento 101 ya sincronizado
- **WHEN** catalog vuelve a enviar la notificación y la configuración no cambió
- **THEN** responde 200 con `resultado` `sin_cambios` y el inventario queda igual

#### Scenario: Asientos en varias páginas
- **GIVEN** un sector numerado cuyos asientos catalog devuelve en 3 páginas
- **WHEN** se sincroniza
- **THEN** sales guarda todos los asientos de las 3 páginas

#### Scenario: Falla a mitad de la consulta
- **GIVEN** catalog responde la configuración pero falla al pedir la segunda página de asientos
- **WHEN** se sincroniza un evento nuevo
- **THEN** no queda ninguna fila del evento y responde 503

### Requirement: Estado de venta según catalog
Sales SHALL derivar el estado local del estado de catalog: `publicado` → `HABILITADO`,
`suspendido` → `SUSPENDIDO`, `cancelado` → `CANCELADO` y cualquier otro → `PENDIENTE`.

#### Scenario: Evento suspendido
- **GIVEN** el evento 101 `HABILITADO`
- **WHEN** catalog lo informa `suspendido` y envía la notificación
- **THEN** el evento queda `SUSPENDIDO` y responde 200 con `resultado` `actualizado`

#### Scenario: Estado desconocido
- **WHEN** catalog informa un estado que sales no conoce
- **THEN** el evento queda `PENDIENTE`

### Requirement: Reprogramación y cancelación
Sales SHALL aplicar los cambios de fechas del evento y de la ventana de ventas y el paso a
`CANCELADO`, sin modificar sectores, asientos ni cantidades.

#### Scenario: Evento reprogramado
- **GIVEN** el evento 101 sincronizado
- **WHEN** catalog cambia el inicio, el fin y la ventana de ventas y envía la notificación
- **THEN** sales guarda las fechas nuevas y los sectores y asientos no cambian

#### Scenario: Evento cancelado
- **WHEN** catalog cancela el evento 101 y envía la notificación
- **THEN** el evento queda `CANCELADO`

### Requirement: Configuración comercial inmutable
Para un evento ya sincronizado, sales SHALL rechazar con 409 `IMMUTABLE_CONFIGURATION` una
configuración que agrega o quita sectores o asientos, o cambia su tipo, capacidad, precio, fila o
número, sin aplicar ningún cambio, tampoco de estado o fechas.

#### Scenario: Precio cambiado
- **GIVEN** el evento 101 sincronizado con el sector "Campo" a 8000.00
- **WHEN** catalog informa "Campo" a 9000.00 y envía la notificación
- **THEN** responde 409 `IMMUTABLE_CONFIGURATION` y el inventario queda como estaba

#### Scenario: Sector nuevo
- **WHEN** catalog agrega un sector a un evento ya sincronizado
- **THEN** responde 409 `IMMUTABLE_CONFIGURATION`

### Requirement: Configuración inválida de catalog
Sales SHALL rechazar con 502 `CATALOG_INVALID_CONFIGURATION`, sin cambios, una configuración que
no cumple el contrato: campos faltantes, fechas incoherentes, capacidad o precio negativos, tipo
de sector desconocido, ids repetidos o un sector numerado cuya capacidad no es su cantidad de
asientos.

#### Scenario: Capacidad que no coincide con los asientos
- **WHEN** catalog informa un sector numerado de capacidad 50 con 48 asientos
- **THEN** responde 502 `CATALOG_INVALID_CONFIGURATION` y no guarda el evento

#### Scenario: Venta que termina después del inicio
- **WHEN** catalog informa `ventas_hasta` posterior a `inicia_en`
- **THEN** responde 502 `CATALOG_INVALID_CONFIGURATION`

### Requirement: Consulta rechazada por catalog
Si catalog rechaza la consulta con un 4xx distinto de 404 (por ejemplo 401 o 403 por el token de
servicio de sales), sales SHALL responder 502 `CATALOG_REJECTED` sin reintentar y sin cambios.

#### Scenario: Sales sin permiso en catalog
- **GIVEN** el cliente de servicio `sales` no tiene el rol que exige catalog
- **WHEN** llega la notificación
- **THEN** catalog responde 403, sales responde 502 `CATALOG_REJECTED` y no reintenta

### Requirement: Evento inexistente en catalog
Si catalog responde 404 para el evento, sales SHALL responder 404 `EVENT_NOT_FOUND` sin cambiar el
inventario local.

#### Scenario: Evento no publicado
- **WHEN** llega la notificación de un evento que catalog no encuentra
- **THEN** responde 404 `EVENT_NOT_FOUND` y no crea filas

### Requirement: Catalog no disponible
Si catalog no responde dentro del timeout, responde 5xx después de los reintentos, el circuito
hacia catalog está abierto o no se obtiene el token de servicio, sales SHALL responder 503
`CATALOG_UNAVAILABLE` con `Retry-After`, sin cambios en el inventario, para que catalog reintente.

#### Scenario: Catalog caído con un evento nuevo
- **GIVEN** catalog no responde
- **WHEN** llega la notificación del evento 102, que sales no conoce
- **THEN** responde 503 `CATALOG_UNAVAILABLE` y el evento 102 no existe en sales

#### Scenario: Catalog caído con un evento conocido
- **GIVEN** el evento 101 `HABILITADO` y catalog no responde
- **WHEN** llega su notificación
- **THEN** responde 503 y el evento sigue `HABILITADO` con los mismos datos

#### Scenario: Error transitorio
- **GIVEN** catalog responde 503 una vez y después 200
- **WHEN** llega la notificación
- **THEN** sales reintenta y responde 200

#### Scenario: Circuito abierto
- **GIVEN** las últimas consultas a catalog fallaron hasta abrir el circuito
- **WHEN** llega otra notificación
- **THEN** responde 503 sin llamar a catalog

### Requirement: Sincronización serializada por evento
Las sincronizaciones de un mismo evento SHALL ejecutarse de a una, desde la consulta a catalog
hasta la escritura local. Las de eventos distintos SHALL poder ejecutarse a la vez.

#### Scenario: Notificaciones simultáneas del mismo evento
- **GIVEN** el evento 103, que sales no conoce
- **WHEN** llegan 5 notificaciones simultáneas del evento 103
- **THEN** las 5 responden 200, una con `creado` y las demás con `sin_cambios`, y el evento tiene
  una sola fila por sector y por asiento

#### Scenario: Una consulta vieja no pisa una nueva
- **GIVEN** una sincronización del evento 101 en curso que leyó la fecha de inicio anterior
- **WHEN** catalog reprograma el evento y envía otra notificación mientras tanto
- **THEN** la segunda sincronización consulta a catalog después de que termina la primera y la
  fecha final guardada es la nueva

#### Scenario: Eventos distintos en paralelo
- **WHEN** llegan a la vez notificaciones de los eventos 101 y 104
- **THEN** la del 104 no espera a que termine la del 101

### Requirement: Datos demo
Al arrancar, con `SALES_DEMO_SEED` activado (por defecto), sales SHALL crear, si no existe, un
evento demo `HABILITADO` con la venta abierta, un sector numerado y uno general. Si el evento demo
ya existe, el arranque SHALL dejarlo sin cambios.

#### Scenario: Primer arranque
- **GIVEN** una base recién migrada
- **WHEN** arranca sales
- **THEN** existe el evento demo con el sector numerado "Platea" de 50 asientos y el sector
  general "Campo" de capacidad 200, con la venta abierta

#### Scenario: Reinicio
- **GIVEN** el evento demo ya creado
- **WHEN** se reinicia sales
- **THEN** el evento demo, sus sectores y sus asientos no cambian

#### Scenario: Réplicas simultáneas
- **WHEN** dos réplicas de sales arrancan a la vez sobre la misma base
- **THEN** existe un solo evento demo con un solo juego de sectores y asientos

#### Scenario: Seed desactivado
- **GIVEN** `SALES_DEMO_SEED=false`
- **WHEN** arranca sales sobre una base vacía
- **THEN** no se crea el evento demo
