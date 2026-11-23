# Spec Delta

## ADDED Requirements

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
Mientras catalog no los publique, sales SHALL completar: el inicio con `fecha_inicio` y
`hora_inicio` en hora de Argentina (UTC−3); el fin, inicio + `SALES_DURACION_EVENTO_HORAS` (3);
la venta, de `inicio_venta` al inicio; el owner, `SALES_OWNER_PROVISORIO_ID`; y los asientos de un
sector numerado, generados desde su capacidad en filas de 10 con ids estables.

#### Scenario: Fechas del evento
- **GIVEN** un evento con `fecha_inicio` 2026-12-15, `hora_inicio` 20:00 e `inicio_venta`
  2026-11-01T00:00:00Z
- **WHEN** se sincroniza
- **THEN** sales guarda el inicio 2026-12-15T23:00Z, el fin 2026-12-16T02:00Z y la venta desde
  2026-11-01T00:00Z hasta el inicio

#### Scenario: Asientos generados
- **GIVEN** un sector numerado de capacidad 25
- **WHEN** se sincroniza
- **THEN** sales tiene 25 asientos: A1..A10, B1..B10 y C1..C5, todos `DISPONIBLE`

#### Scenario: Ids de asiento estables
- **GIVEN** un evento ya sincronizado
- **WHEN** se vuelve a sincronizar sin cambios
- **THEN** cada asiento conserva su id y el resultado es `sin_cambios`

#### Scenario: Owner provisorio
- **WHEN** se compra una entrada de un evento sincronizado desde el listado
- **THEN** sales envía a payments `SALES_OWNER_PROVISORIO_ID` como owner del evento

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

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: Aplicación de la configuración vigente
**Reason**: Catalog no expone `sales-configuration` ni asientos paginados; la configuración sale
del listado público y se aplica con las mismas garantías (todo o nada por evento).
**Migration**: Ver "Sincronización desde el listado de catalog" y "Datos provisorios del listado".

### Requirement: Estado de venta según catalog
**Reason**: El listado solo trae eventos publicados y no informa estados; el estado se deriva de
la presencia del evento en el listado.
**Migration**: Ver "Evento que deja de publicarse". Los estados informados por catalog vuelven con
el contrato definitivo (`etapa1-sales-contrato-catalog`).

### Requirement: Configuración inválida de catalog
**Reason**: Con asientos generados desde la capacidad ya no hay asientos que no coincidan; el
resto de las validaciones se aplica a cada evento del listado.
**Migration**: Ver "Evento inválido en el listado". La notificación de un evento inválido sigue
respondiendo 502 `CATALOG_INVALID_CONFIGURATION`.

### Requirement: Datos demo
**Reason**: Sales vende los eventos reales del listado de catalog; el evento demo y
`SALES_DEMO_SEED` se quitan.
**Migration**: Usar los eventos demo de catalog (`e-1`, `e-2`, `e-3`). El evento demo de una base
existente queda `SUSPENDIDO` (ver "Evento que deja de publicarse").
