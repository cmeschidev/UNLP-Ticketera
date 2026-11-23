# Spec Delta

## Purpose

Define la gestión de eventos de `catalog` por parte de un organizador: creación de borradores,
edición, consulta de los propios, detalle con estado y publicación válida, con autorización por
rol y propiedad. Un `admin` global puede consultar, editar y publicar cualquier evento sin cambiar
su propietario. No modifica el contrato público del catálogo ni introduce sectores, inventario,
mensajes o integraciones.

## ADDED Requirements

### Requirement: Creación de un evento en borrador
`POST /api/v1/owner/events` SHALL exigir un token válido de identity con el rol `event_owner` y
SHALL crear un evento con `id` UUID4 de 36 caracteres, `owner_id` igual a `Principal.user_id`,
`publicado = false`, `estado` `"borrador"` y `sectores: []`, con todos los campos obligatorios ya
cargados. El cuerpo SHALL ser `EventoGestionIn`; un cuerpo con `owner_id`, `publicado`, `estado`,
`sectores` o `id` SHALL responderse 422. La respuesta SHALL ser 201 con `EventoGestionOut`.

#### Scenario: Owner crea un borrador
- **GIVEN** un access token válido con el rol `event_owner`
- **WHEN** envía `POST /api/v1/owner/events` con nombre, lugar, fecha_inicio, hora_inicio e inicio_venta válidos
- **THEN** responde 201 con `id` de 36 caracteres, `owner_id` igual al `sub` del token, `estado` `"borrador"`, `precio_desde` `null` y `sectores: []`

#### Scenario: Intento de inyectar el propietario
- **GIVEN** un token de `event_owner`
- **WHEN** el cuerpo incluye `owner_id` con el id de otro usuario
- **THEN** responde 422 y no se crea ningún evento

#### Scenario: Sin token
- **WHEN** se llama a `POST /api/v1/owner/events` sin token
- **THEN** responde 401 con `WWW-Authenticate: Bearer` y no se crea ningún evento

#### Scenario: Rol insuficiente
- **GIVEN** un token con rol `customer` o un token de servicio
- **WHEN** se llama a `POST /api/v1/owner/events`
- **THEN** responde 403 y no se crea ningún evento

#### Scenario: Admin sin rol de organizador
- **GIVEN** un token de usuario con rol `admin` pero sin `event_owner`
- **WHEN** se llama a `POST /api/v1/owner/events`
- **THEN** responde 403

#### Scenario: Datos obligatorios inválidos
- **WHEN** faltan nombre, lugar, fecha_inicio, hora_inicio o inicio_venta, o tienen tipos inválidos
- **THEN** responde 422 y no se crea ningún evento

### Requirement: Edición de un borrador
`PUT /api/v1/owner/events/{evento_id}` SHALL exigir `admin` o `event_owner`. El caso de uso SHALL
autorizar a `admin` para cualquier evento y a `event_owner` solo si es propietario; otro owner SHALL
recibir 404. SHALL editar solo borradores sin modificar `id`, `owner_id` ni `estado`. La UPDATE SHALL
ser condicional por id, `publicado = false` y propiedad.

#### Scenario: Owner edita su borrador
- **GIVEN** un borrador del owner autenticado
- **WHEN** envía `PUT` con nombre, descripción, lugar, dirección, fecha_inicio, hora_inicio e inicio_venta nuevos
- **THEN** responde 200 con los datos nuevos, el mismo `id` y `owner_id`, y `estado` `"borrador"`

#### Scenario: Admin sin event_owner edita un borrador ajeno
- **GIVEN** un token de usuario con rol `admin` y sin `event_owner`, y un borrador de otro owner
- **WHEN** envía `PUT` con datos válidos
- **THEN** responde 200 y el `owner_id` del evento sigue siendo el del propietario original

#### Scenario: Evento ya publicado
- **GIVEN** un evento publicado (propio o ajeno con admin)
- **WHEN** envía `PUT`
- **THEN** responde 409 y los datos no cambian

#### Scenario: Evento ajeno sin ser admin
- **GIVEN** un borrador cuyo `owner_id` difiere del `Principal.user_id` de un token `event_owner` sin `admin`
- **WHEN** envía `PUT`
- **THEN** responde 404, sin revelar si el evento existe

#### Scenario: Reintento idéntico
- **GIVEN** una respuesta 200 de `PUT` con un cuerpo dado
- **WHEN** se repite el mismo `PUT` con el mismo cuerpo sobre el mismo borrador
- **THEN** responde 200 con los mismos datos y `owner_id`, y no se crea otro evento

#### Scenario: Ediciones simultáneas
- **GIVEN** un borrador y dos `PUT` concurrentes con datos distintos
- **WHEN** llegan a la vez
- **THEN** ambos responden 200 y el estado final es el de la última escritura confirmada

#### Scenario: Actualización condicional
- **GIVEN** un borrador propio
- **WHEN** se ejecuta la edición
- **THEN** la UPDATE usa `WHERE id = :id AND publicado = false AND (:owner_id IS NULL OR owner_id = :owner_id)` y no escribe `id`, `owner_id` ni `estado`

### Requirement: Consulta de eventos propios
`GET /api/v1/owner/events` SHALL exigir `event_owner`; un `admin` sin ese rol SHALL recibir 403.
SHALL devolver solo los eventos cuyo `owner_id` iguala al `Principal.user_id`, incluyendo
borradores y publicados, en una envoltura `PaginaEventosPropios` (`items`, `page`, `size`, `total`)
ordenada por `fecha_inicio` e `id`, con `page` >= 1 y `size` 1..100.

#### Scenario: Owner ve ambos estados
- **GIVEN** un owner con un borrador y un evento publicado propios
- **WHEN** consulta `GET /api/v1/owner/events?page=1&size=20`
- **THEN** responde 200 con ambos en `items`, con sus `estado` `"borrador"` y `"publicado"`, y `total` 2

#### Scenario: Eventos de otro owner
- **GIVEN** otro owner con eventos propios
- **WHEN** un owner consulta su listado
- **THEN** ninguno de los eventos del otro owner aparece en `items` ni se cuenta en `total`

#### Scenario: Admin sin event_owner no puede usar Mis eventos
- **GIVEN** un token de usuario con rol `admin` y sin `event_owner`
- **WHEN** consulta `GET /api/v1/owner/events`
- **THEN** responde 403; no existe listado global ni panel de administración

#### Scenario: Paginación
- **GIVEN** más eventos propios que `size`
- **WHEN** consulta `page=2&size=2`
- **THEN** responde 200 con la página siguiente en el orden por `fecha_inicio` e `id` y `total` general

#### Scenario: Parámetros inválidos
- **WHEN** consulta con `page=0`, `size=101` o `size=abc`
- **THEN** responde 422 y la base no se modifica

#### Scenario: Acceso no autorizado
- **GIVEN** un request anónimo, con rol `customer` o con token de servicio
- **WHEN** consulta el listado propio
- **THEN** responde 401 o 403 respectivamente

### Requirement: Detalle de un evento propio
`GET /api/v1/owner/events/{evento_id}` SHALL exigir `admin` o `event_owner`. Un `admin` SHALL poder
consultar cualquier evento; un `event_owner` solo el suyo; otro `event_owner` SHALL recibir 404.
La respuesta SHALL ser 200 con `EventoGestionOut`, incluido `estado` y `owner_id`.

#### Scenario: Detalle propio
- **GIVEN** un borrador propio
- **WHEN** se consulta su `evento_id`
- **THEN** responde 200 con todos sus campos y `estado` `"borrador"`

#### Scenario: Detalle ajeno sin ser admin
- **GIVEN** un evento de otro owner y un token con rol `event_owner` sin `admin`
- **WHEN** se consulta el detalle
- **THEN** responde 404

#### Scenario: Admin sin event_owner consulta un evento ajeno
- **GIVEN** un token de usuario con rol `admin` y sin `event_owner`
- **WHEN** consulta el detalle de un evento de otro owner
- **THEN** responde 200 con el `owner_id` real del evento, sin modificarlo

#### Scenario: Token inválido
- **GIVEN** un token vencido o firmado con otra clave
- **WHEN** se consulta el detalle
- **THEN** responde 401 del middleware, sin ejecutar el endpoint

### Requirement: Publicación de un evento
`POST /api/v1/owner/events/{evento_id}/publish` SHALL exigir `admin` o `event_owner`; `admin` publica
cualquier evento, `event_owner` solo el suyo y otro owner recibe 404. SHALL validar, cambiar
`publicado` a `true` con UPDATE condicional y no modificar `owner_id`. Responde 200 con `estado`
`publicado`; 409 si ya publicado o inválido, con `campo`.

#### Scenario: Publicación válida
- **GIVEN** un borrador propio con fechas válidas
- **WHEN** se publica
- **THEN** responde 200 con `estado` `"publicado"`, y el evento aparece en `GET /api/v1/events` y en la página `/events` sin otros cambios

#### Scenario: Publicación repetida
- **GIVEN** un evento ya publicado
- **WHEN** se vuelve a pedir su publicación
- **THEN** responde 409 y no se modifica el evento

#### Scenario: Doble publicación simultánea
- **GIVEN** un borrador
- **WHEN** llegan dos pedidos de publicación al mismo tiempo
- **THEN** uno responde 200 y el otro 409, y el evento queda publicado una sola vez

#### Scenario: Publicación inválida
- **GIVEN** un borrador cuya fecha de inicio ya pasó o cuya venta termina después del inicio
- **WHEN** se intenta publicar
- **THEN** responde 409 con el `campo` involucrado y sigue siendo borrador

#### Scenario: Publicación ajena sin ser admin
- **GIVEN** un borrador de otro owner y un token con rol `event_owner` sin `admin`
- **WHEN** se intenta publicar
- **THEN** responde 404 y el evento sigue en borrador

#### Scenario: Admin sin event_owner publica un evento ajeno
- **GIVEN** un borrador de otro owner y un token de usuario con rol `admin` y sin `event_owner`
- **WHEN** se publica
- **THEN** responde 200 con `estado` `"publicado"` y el `owner_id` permanece intacto

#### Scenario: Transición condicional
- **GIVEN** un borrador válido
- **WHEN** se publica
- **THEN** la UPDATE usa `WHERE id = :id AND publicado = false AND (:owner_id IS NULL OR owner_id = :owner_id)` y cambia solo `publicado`

### Requirement: Validaciones de la publicación
La validación SHALL combinar `fecha_inicio` y `hora_inicio` en `America/Argentina/Buenos_Aires`,
convertir a UTC y comparar timestamps completos con `inicio_venta`. SHALL rechazar inicio no posterior
al ahora o venta posterior; SHALL aceptar venta igual. `inicio_venta` naive SHALL responder 422 y las
reglas de tipo, 422. Las reglas de publicación SHALL responder 409 con `campo`. No se agrega columna
de zona horaria.

#### Scenario: Fecha anterior a hoy
- **GIVEN** un borrador con `fecha_inicio` anterior a la fecha actual en la zona de referencia
- **WHEN** se intenta publicar
- **THEN** responde 409 con `campo` `fecha_inicio`

#### Scenario: Evento de hoy con hora ya pasada
- **GIVEN** un reloj fijo en 12:00 de la zona de referencia y un borrador con `fecha_inicio` hoy y `hora_inicio` 10:00
- **WHEN** se intenta publicar
- **THEN** responde 409 con `campo` `hora_inicio`

#### Scenario: Evento de hoy con hora futura
- **GIVEN** un reloj fijo en 12:00 y un borrador con fecha hoy y hora 14:00
- **WHEN** se intenta publicar
- **THEN** responde 200

#### Scenario: Instante límite exacto
- **GIVEN** un reloj fijo y un borrador cuyo `inicio` coincide exactamente con ese instante
- **WHEN** se intenta publicar
- **THEN** responde 409 con `campo` `hora_inicio`

#### Scenario: Venta posterior el mismo día
- **GIVEN** un borrador que empieza a las 20:00 y con `inicio_venta` a las 21:00 del mismo día en UTC equivalente
- **WHEN** se intenta publicar
- **THEN** responde 409 con `campo` `inicio_venta`

#### Scenario: Venta exactamente al inicio
- **GIVEN** un borrador con `inicio_venta` igual al instante de inicio calculado
- **WHEN** se publica
- **THEN** responde 200

#### Scenario: Venta un segundo antes del inicio
- **GIVEN** un borrador con `inicio_venta` un segundo menor que el inicio
- **WHEN** se publica
- **THEN** responde 200

#### Scenario: inicio_venta sin zona horaria
- **WHEN** se crea o edita un evento con `inicio_venta` naive
- **THEN** responde 422 y no se guarda

#### Scenario: Hora local inexistente
- **GIVEN** una fecha/hora que no existe en la zona de referencia por un cambio de horario
- **WHEN** se intenta publicar
- **THEN** responde 409 con `campo` `hora_inicio`

#### Scenario: Publicación sin sectores
- **GIVEN** un borrador creado sin sectores y con fechas válidas
- **WHEN** se publica
- **THEN** responde 200 y el listado público lo muestra con `precio_desde` `null` y `sectores: []`

#### Scenario: Texto vacío
- **WHEN** se crea o edita con `nombre` o `lugar` vacío
- **THEN** responde 422 y no se guarda ese valor

#### Scenario: Sin columna de zona horaria
- **GIVEN** la validación temporal de un evento
- **WHEN** se inspecciona el esquema del schema `catalog`
- **THEN** no existe columna `zona_horaria`

### Requirement: Seguridad, propiedad y errores
Toda consulta y escritura SHALL usar parámetros enlazados. El caso de uso SHALL elegir el filtro:
`None` solo para `admin`, `user_id` para el owner y 404 para otro owner. `None` SHALL NOT aceptarse
desde el request. Errores SHALL usar `ErrorOut` genérico con `X-Request-ID`, sin SQL, DSN,
credenciales, tokens ni stack traces. Cookie con `Origin` no permitido SHALL responder 403; tokens
de servicio SHALL estar excluidos.

#### Scenario: Filtro de propiedad decidido en el caso de uso
- **GIVEN** un evento del owner A, el owner B y un admin sin `event_owner`
- **WHEN** cada uno consulta el mismo `evento_id`
- **THEN** A recibe 200 con filtro `owner_id = A`, B recibe 404, y el admin recibe 200 con filtro nulo; las tres consultas usan `(:owner_id IS NULL OR owner_id = :owner_id)`

#### Scenario: Intento de inyección
- **WHEN** se envía un `evento_id` o un parámetro con `;`, comillas o comentarios SQL
- **THEN** se responde 404 o 422 según corresponda, la consulta usa parámetros enlazados y la tabla `evento` queda intacta

#### Scenario: Origen no permitido
- **GIVEN** un token de owner enviado en cookie y un `Origin` distinto de los permitidos
- **WHEN** envía `POST` o `PUT`
- **THEN** responde 403 y no se ejecuta la mutación

#### Scenario: Error sin filtración
- **GIVEN** una excepción cuyo mensaje contiene SQL, DSN, credenciales, tokens y stack traces
- **WHEN** el cliente recibe la respuesta
- **THEN** el cuerpo contiene solo `ErrorOut` con mensaje genérico y `X-Request-ID`, sin esos valores

#### Scenario: Rol revocado
- **GIVEN** un token emitido antes de que un admin revocara `event_owner`
- **WHEN** se usa ese token vigente y, después, uno renovado sin el rol
- **THEN** el primero sigue autorizado hasta vencer y el renovado responde 403

#### Scenario: Filtro nulo no proviene del request
- **GIVEN** un request con un parámetro `owner_id` vacío o nulo
- **WHEN** consulta un evento
- **THEN** el caso de uso ignora ese valor y aplica solo el filtro calculado desde los roles del token

#### Scenario: Token de servicio
- **GIVEN** un token de servicio
- **WHEN** usa cualquier ruta de gestión de eventos
- **THEN** responde 403 por `require_roles`

### Requirement: Contrato de API y documentación
Las cinco rutas de gestión SHALL documentarse en `/openapi.json` y `/docs` bajo el tag
`owner-events`, con summary en español, `response_model`, esquemas `EventoGestionIn`,
`EventoGestionOut`, `PaginaEventosPropios` y `ErrorOut`, y los códigos 401/403/404/409/422/503/500
que correspondan. La indisponibilidad identificable de PostgreSQL SHALL responder 503 y un fallo
inesperado, 500.

#### Scenario: OpenAPI
- **WHEN** se consulta `/openapi.json`
- **THEN** documenta las cinco rutas de gestión con el tag `owner-events` y sus respuestas de error

#### Scenario: Forma de la respuesta
- **GIVEN** un evento propio
- **WHEN** se consulta su detalle
- **THEN** el cuerpo incluye `id`, `nombre`, `descripcion`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `owner_id`, `estado`, `precio_desde` y `sectores`

#### Scenario: Base no disponible
- **GIVEN** PostgreSQL no responde de forma identificable
- **WHEN** se consulta o muta un evento propio
- **THEN** responde 503 con detalle genérico y `request_id`

#### Scenario: Fallo inesperado
- **GIVEN** un error no reconocido como indisponibilidad
- **WHEN** se gestiona un evento
- **THEN** responde 500 con detalle genérico

### Requirement: Página de gestión del organizador
Las páginas `/owner/events` y `/owner/events/nuevo` SHALL exigir sesión de identity con
`event_owner`; `/owner/events/{evento_id}` SHALL exigir `event_owner` o `admin`. SHALL mostrar
"Mis eventos", "Nuevo evento", "Publicar", "Borrador" y "Publicado", SHALL NOT incluir ruta ni
enlace `/admin/...`, y los datos del evento SHALL renderizarse como texto escapado.

#### Scenario: Owner gestiona sus eventos
- **GIVEN** una sesión válida de `owner@ticketera.local`
- **WHEN** abre `/owner/events`
- **THEN** ve sus borradores y publicados con su estado, y puede crear, editar y publicar

#### Scenario: Admin sin event_owner no ve Mis eventos ni un panel global
- **GIVEN** una sesión válida con rol `admin` y sin `event_owner`
- **WHEN** abre `/owner/events` o intenta `/admin/events`
- **THEN** el primero muestra "Sin permiso" sin cargar eventos y el segundo no existe

#### Scenario: Admin consulta un evento por id
- **GIVEN** una sesión válida con rol `admin` y sin `event_owner`
- **WHEN** abre `/owner/events/{evento_id}` de otro owner
- **THEN** ve el detalle con el `owner_id` original y puede editarlo o publicarlo sin cambiarlo

#### Scenario: Sin sesión
- **GIVEN** un navegador sin cookie `access_token`
- **WHEN** abre `/owner/events`
- **THEN** redirige a renovar la sesión en identity

#### Scenario: Usuario sin rol
- **GIVEN** una sesión válida con rol `customer`
- **WHEN** abre `/owner/events`
- **THEN** muestra "Sin permiso" y no carga eventos

#### Scenario: Contenido hostil
- **GIVEN** un evento propio cuyo `nombre` contiene `<script>alert(1)</script>`
- **WHEN** se muestra en la gestión
- **THEN** aparece como texto escapado, sin elemento `script` inyectado

### Requirement: Límites del change
Este change SHALL NOT crear sectores, asientos ni inventario, SHALL NOT publicar mensajes en Redis
Streams ni escribir en outbox, SHALL NOT llamar a Sales ni a Payments, y SHALL NOT agregar campos
de imagen al contrato de `catalog`.

#### Scenario: Sin sectores ni imágenes
- **GIVEN** un evento creado por un owner
- **WHEN** se consulta su detalle
- **THEN** `sectores` es `[]` y no hay campos de imagen

#### Scenario: Sin eventos de dominio
- **GIVEN** un evento publicado desde la gestión
- **WHEN** se inspecciona Redis y la tabla `outbox` de `catalog`
- **THEN** no hay mensajes nuevos ni filas nuevas de outbox

#### Scenario: Sin llamadas cross-service
- **GIVEN** un owner crea, edita y publica un evento
- **WHEN** se observan las comunicaciones de `catalog`
- **THEN** no hay llamadas HTTP a Sales ni a Payments
