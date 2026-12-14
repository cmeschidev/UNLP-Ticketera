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
`PUT /api/v1/events/{event_id}/inventory` (sin cuerpo, rol de servicio `sales:inventario`)
SHALL sincronizar por `GET /api/v1/events/{evento_id}` de Catalog con `catalog:reader`,
sin recorrer el listado. SHALL responder 200 con ID, estado local, cantidad de sectores
y asientos y resultado (`creado`, `actualizado` o `sin_cambios`). La reconciliación
periódica sigue usando el listado completo.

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

#### Scenario: Consulta directa por id
- **GIVEN** el listado de catalog tiene cientos de eventos y se notifica el último
- **WHEN** sales sincroniza ese evento por la notificación
- **THEN** hace una única consulta individual por id, sin pedir ninguna página del listado

### Requirement: Sincronización desde el listado de catalog
Al arrancar y cada `CATALOG_SYNC_INTERVALO_SEGUNDOS` (60 por defecto), sales SHALL leer todas las
páginas del listado público `GET /api/v1/events` de catalog, sin token, y SHALL sincronizar cada
evento por separado: todo o nada por evento, serializado por evento y sin frenar a los demás.

#### Scenario: Primer ciclo con eventos publicados
- **GIVEN** catalog publica los eventos `e-1`, `e-2` y `e-3`, que sales no conoce
- **WHEN** corre el ciclo de sincronización
- **THEN** sales tiene los tres eventos `HABILITADO` con sus sectores y asientos

#### Scenario: Ciclo repetido sin cambios
- **GIVEN** los eventos de catalog ya sincronizados
- **WHEN** corre otro ciclo y el listado no cambió
- **THEN** el inventario queda igual

#### Scenario: Eventos en varias páginas
- **GIVEN** catalog devuelve el listado en 3 páginas
- **WHEN** corre el ciclo
- **THEN** sales sincroniza los eventos de las 3 páginas

#### Scenario: Catalog caído durante el ciclo
- **GIVEN** catalog no responde, o falla al pedir la segunda página
- **WHEN** corre el ciclo
- **THEN** el inventario no cambia, ningún evento pasa a `SUSPENDIDO` y el ciclo se reintenta con
  espera creciente

#### Scenario: Dos réplicas a la vez
- **WHEN** dos réplicas de sales corren el ciclo al mismo tiempo sobre un evento nuevo
- **THEN** el evento queda con una sola fila por sector y por asiento

### Requirement: Datos provisorios del listado
Sales SHALL interpretar el inicio en UTC−3 y la venta desde `inicio_venta`, con cierre efectivo una
hora antes del inicio (fijo, de sales). SHALL usar `fecha_fin` + `hora_fin` del listado como fin
cuando ambas vienen; si faltan, fin = inicio + `SALES_DURACION_EVENTO_HORAS`. Un fin a medias o no
posterior al inicio SHALL rechazar el evento. SHALL usar `owner_id` o `SALES_OWNER_PROVISORIO_ID` si
falta, y rechazar una `moneda` distinta de `ARS`.

#### Scenario: Fechas del evento sin fin en el listado
- **GIVEN** un evento con `fecha_inicio` 2026-12-15, `hora_inicio` 20:00 e `inicio_venta`
  2026-11-01T00:00:00Z, sin `fecha_fin` ni `hora_fin`
- **WHEN** se sincroniza
- **THEN** sales guarda el inicio 2026-12-15T23:00Z, el fin 2026-12-16T02:00Z y la venta desde
  2026-11-01T00:00Z hasta el inicio

#### Scenario: Fin real del listado
- **GIVEN** un evento con `fecha_inicio` 2026-12-15, `hora_inicio` 20:00, `fecha_fin` 2026-12-16 y
  `hora_fin` 01:30
- **WHEN** se sincroniza
- **THEN** sales guarda el fin real 2026-12-16T04:30Z en lugar de la duración provisoria

#### Scenario: Fin a medias en el listado
- **GIVEN** un evento que trae solo `fecha_fin` o solo `hora_fin`
- **WHEN** se sincroniza
- **THEN** sales lo saltea como inválido y sincroniza los demás

#### Scenario: Fin no posterior al inicio
- **GIVEN** un evento cuyo fin real es igual o anterior a su inicio
- **WHEN** se sincroniza
- **THEN** sales lo saltea como inválido y sincroniza los demás

#### Scenario: Owner del listado
- **GIVEN** un evento del listado con `owner_id` `00000000-0000-4000-8000-000000000101`
- **WHEN** se compra una entrada de ese evento
- **THEN** sales envía a payments `00000000-0000-4000-8000-000000000101` como owner del evento

#### Scenario: Owner provisorio
- **GIVEN** un evento del listado sin `owner_id` o con `owner_id` vacío
- **WHEN** se sincroniza
- **THEN** sales usa `SALES_OWNER_PROVISORIO_ID` como owner

#### Scenario: Owner que cambia
- **GIVEN** un evento ya sincronizado con el owner provisorio
- **WHEN** el listado empieza a traer su `owner_id`
- **THEN** el ciclo lo cuenta como actualizado y sales guarda el owner nuevo

#### Scenario: Moneda distinta de ARS
- **GIVEN** un evento del listado con `moneda` `USD`
- **WHEN** se sincroniza
- **THEN** sales lo saltea como inválido y sincroniza los demás

#### Scenario: Moneda ausente
- **GIVEN** un evento del listado sin `moneda`, de un catalog anterior a ese campo
- **WHEN** se sincroniza
- **THEN** sales asume `ARS` y lo sincroniza

### Requirement: Distribución de asientos desde el listado
Sales SHALL generar los asientos de cada sector numerado a partir de su capacidad y
`asientos_por_fila`. Si el campo falta o es `null`, SHALL usar 10. Un valor no nulo que no sea un
entero de 1 a 100 SHALL invalidar la configuración del evento. Sales SHALL ignorar el campo en los
sectores generales.

#### Scenario: Asientos generados con el layout del listado
- **GIVEN** un sector numerado de capacidad 25 y `asientos_por_fila` 5
- **WHEN** se sincroniza
- **THEN** sales tiene 25 asientos: A1..A5, B1..B5, C1..C5, D1..D5 y E1..E5, todos `DISPONIBLE`

#### Scenario: Sector sin asientos por fila
- **GIVEN** un sector numerado de capacidad 25 con `asientos_por_fila` ausente o `null`
- **WHEN** se sincroniza
- **THEN** sales asume 10 asientos por fila y genera A1..A10, B1..B10 y C1..C5, todos `DISPONIBLE`

#### Scenario: Layout inválido
- **GIVEN** un sector numerado con `asientos_por_fila` 0, 101 o de otro tipo
- **WHEN** se sincroniza
- **THEN** sales marca la configuración del evento como inválida y no crea filas para ese evento

#### Scenario: Sector general ignora el layout
- **GIVEN** un sector general con `asientos_por_fila` 20
- **WHEN** se sincroniza
- **THEN** sales no genera asientos para ese sector

#### Scenario: Ids de asiento estables
- **GIVEN** un evento ya sincronizado
- **WHEN** se vuelve a sincronizar sin cambios
- **THEN** cada asiento conserva su id y el resultado es `sin_cambios`

### Requirement: Evento que deja de publicarse
Si un ciclo leyó el listado completo y un evento `HABILITADO` de sales no está en él, sales SHALL
pasarlo a `SUSPENDIDO` sin borrar reservas, órdenes ni tickets. Si vuelve a aparecer SHALL volver a
`HABILITADO`. Un evento `CANCELADO` SHALL quedar `CANCELADO`.

#### Scenario: Evento despublicado
- **GIVEN** el evento `e-2` `HABILITADO` con tickets vendidos
- **WHEN** catalog deja de publicarlo y corre el ciclo
- **THEN** `e-2` queda `SUSPENDIDO`, deja de estar a la venta y sus tickets siguen `VALIDO`

#### Scenario: Evento que vuelve a publicarse
- **GIVEN** el evento `e-2` `SUSPENDIDO` porque no estaba en el listado
- **WHEN** catalog lo vuelve a publicar sin cambios comerciales y corre el ciclo
- **THEN** `e-2` vuelve a `HABILITADO`

#### Scenario: Evento demo de una base anterior
- **GIVEN** una base con el evento demo `900001` y compras
- **WHEN** corre el primer ciclo
- **THEN** `900001` queda `SUSPENDIDO` y sus compras y tickets siguen visibles

### Requirement: Evento inválido en el listado
Un evento del listado que no se puede convertir (campos faltantes, `inicio_venta` posterior al
inicio, capacidad o precio negativos, ids repetidos o con formato inválido) SHALL saltearse con un
aviso en el log, sin cambios en ese evento y sin frenar la sincronización de los demás.

#### Scenario: Venta que empieza después del evento
- **GIVEN** un evento cuyo `inicio_venta` es posterior a su inicio
- **WHEN** corre el ciclo
- **THEN** ese evento no se sincroniza y los demás sí

#### Scenario: Sector con id inválido
- **WHEN** el listado trae un sector con un id de más de 36 caracteres
- **THEN** su evento no se sincroniza y se registra un aviso

#### Scenario: Notificación de un evento inválido
- **GIVEN** el evento `e-9` del listado con `inicio_venta` posterior a su inicio
- **WHEN** llega `PUT /api/v1/events/e-9/inventory` con un token válido
- **THEN** responde 502 `CATALOG_INVALID_CONFIGURATION` y no crea filas

### Requirement: Reprogramación y cancelación
Sales SHALL aplicar los cambios de fechas del evento y de la ventana de ventas que informa el
listado, sin modificar sectores, asientos ni cantidades. Un evento `CANCELADO` en sales SHALL
quedar `CANCELADO`: la sincronización no lo reactiva.

#### Scenario: Evento reprogramado
- **GIVEN** el evento `e-1` sincronizado
- **WHEN** catalog cambia su `fecha_inicio`, `hora_inicio` o `inicio_venta` y corre el ciclo
- **THEN** sales guarda las fechas nuevas y los sectores y asientos no cambian

#### Scenario: Evento cancelado
- **GIVEN** el evento `e-1` `CANCELADO` en sales
- **WHEN** corre el ciclo y `e-1` sigue en el listado
- **THEN** el evento sigue `CANCELADO`

### Requirement: Configuración comercial inmutable
Para un evento ya sincronizado, sales SHALL rechazar con 409 `IMMUTABLE_CONFIGURATION` una
configuración que agrega o quita sectores o asientos, o cambia su tipo, capacidad, precio, fila o
número, sin aplicar ningún cambio, tampoco de estado o fechas. En la sincronización periódica el
evento SHALL quedar como estaba, con un aviso en el log.

#### Scenario: Precio cambiado
- **GIVEN** el evento 101 sincronizado con el sector "Campo" a 8000.00
- **WHEN** catalog informa "Campo" a 9000.00 y envía la notificación
- **THEN** responde 409 `IMMUTABLE_CONFIGURATION` y el inventario queda como estaba

#### Scenario: Sector nuevo
- **WHEN** catalog agrega un sector a un evento ya sincronizado
- **THEN** responde 409 `IMMUTABLE_CONFIGURATION`

#### Scenario: Cambio comercial en el ciclo periódico
- **GIVEN** el evento `e-1` sincronizado con "Campo" a 50.00
- **WHEN** catalog publica "Campo" a 60.00 y corre el ciclo
- **THEN** `e-1` sigue con "Campo" a 50.00, se registra un aviso y los demás eventos se sincronizan

### Requirement: Consulta rechazada por catalog
Si catalog rechaza la consulta del listado con un 4xx distinto de 404, sales SHALL responder 502
`CATALOG_REJECTED` a la notificación, sin reintentar y sin cambios; en el ciclo periódico SHALL
registrar el rechazo y no cambiar nada.

#### Scenario: Sales sin permiso en catalog
- **GIVEN** catalog responde 403 al listado
- **WHEN** llega la notificación
- **THEN** sales responde 502 `CATALOG_REJECTED` y no reintenta

### Requirement: Evento inexistente en catalog
Si el evento de una notificación no está en el listado completo de catalog, sales SHALL responder
404 `EVENT_NOT_FOUND` sin cambiar ese evento en el inventario local.

#### Scenario: Evento no publicado
- **WHEN** llega la notificación de un evento que no está en el listado de catalog
- **THEN** responde 404 `EVENT_NOT_FOUND` y no crea filas

### Requirement: Catalog no disponible
Si catalog no responde dentro del timeout, responde 5xx después de los reintentos o el circuito
hacia catalog está abierto, sales SHALL responder 503 `CATALOG_UNAVAILABLE` con `Retry-After` a la
notificación, sin cambios en el inventario. La consulta al listado no usa token de servicio.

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

### Requirement: Lugar e imágenes del evento
Al sincronizar un evento, sales SHALL guardar su lugar y las rutas de sus imágenes (`imagen_hero` e
`imagen_tile`) tal como las informa catalog, o nulas si no las tiene. Son datos descriptivos: SHALL
actualizarse como el nombre o las fechas y MUST NOT considerarse un cambio comercial. Una ruta que
no cumple el formato de catalog SHALL guardarse como nula, con un aviso en el log, sin rechazar el
evento.

#### Scenario: Evento con lugar e imágenes
- **GIVEN** catalog publica el evento `e-1` en "Teatro Argentino" con `imagen_tile` `eventos/e1.webp`
- **WHEN** sales lo sincroniza
- **THEN** guarda ese lugar y esa ruta, y el resultado es `creado`

#### Scenario: Lugar cambiado
- **GIVEN** `e-1` sincronizado en "Teatro Argentino"
- **WHEN** catalog informa "Sala Ópera" y se sincroniza
- **THEN** el resultado es `actualizado`, el lugar es "Sala Ópera" y el inventario no cambia

#### Scenario: Catalog sin los campos
- **GIVEN** una consulta individual de catalog que no trae `lugar` ni las imágenes
- **WHEN** sales sincroniza el evento por la notificación
- **THEN** la sincronización se completa y el lugar y las imágenes quedan como estaban

#### Scenario: Ruta inválida
- **WHEN** catalog informa `imagen_hero` `https://otro.sitio/x.png`
- **THEN** sales guarda `imagen_hero` nula, registra un aviso y sincroniza el resto del evento
