# event-management Specification

## Purpose

Define la gestión de eventos de `catalog` por parte de un organizador: creación de borradores con
sectores y asientos numerados, edición atómica de metadatos y sectores, consulta de los propios,
detalle con estado y publicación válida que exige al menos un sector configurado, con autorización
por rol y propiedad. Un `admin` global puede consultar, editar y publicar cualquier evento sin
cambiar su propietario, pero solo el dueño gestiona los sectores. La configuración comercial
(sectores, asientos, capacidad y precio) queda inmutable al publicar. El inventario, las reservas y
las ventas siguen siendo responsabilidad de `sales`; esta capability no modifica el contrato público
del catálogo ni introduce mensajes o integraciones con otros servicios.

## Requirements

### Requirement: Creación de un evento en borrador
`POST /api/v1/owner/events` SHALL exigir un token con rol `event_owner` y SHALL crear un evento en
`"borrador"` con `id` UUID4, `owner_id` igual a `Principal.user_id` y `publicado = false`. El cuerpo
SHALL ser `EventoGestionIn` con `sectores` opcional: una lista se guarda atómicamente y no persiste
nada si algo es inválido; ausente o `null` crea el borrador sin sectores. Un cuerpo con
`owner_id`, `publicado`, `estado` o `id` SHALL responderse 422. Responde 201 con `EventoGestionOut`.

#### Scenario: Owner crea un borrador
- **GIVEN** un access token válido con el rol `event_owner`
- **WHEN** envía `POST /api/v1/owner/events` con nombre, descripción, lugar, dirección, fecha_inicio, hora_inicio e inicio_venta válidos
- **THEN** responde 201 con `id` de 36 caracteres, `owner_id` igual al `sub` del token, `estado` `"borrador"`, `precio_desde` `null` y `sectores: []`

#### Scenario: Owner crea un borrador con sectores
- **GIVEN** un access token válido con el rol `event_owner`
- **WHEN** envía `POST /api/v1/owner/events` con metadatos válidos y una lista de sectores válidos
- **THEN** responde 201 con `id` de 36 caracteres, `owner_id` igual al `sub` del token, `estado` `"borrador"` y los sectores creados con sus asientos

#### Scenario: Creación atómica con sector inválido
- **GIVEN** un access token válido con el rol `event_owner`
- **WHEN** envía `POST /api/v1/owner/events` con metadatos válidos y un sector inválido
- **THEN** responde 422 y no se crea ni el evento ni ningún sector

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
- **WHEN** faltan nombre, descripción, lugar, dirección, fecha_inicio, hora_inicio o inicio_venta, o tienen tipos inválidos
- **THEN** responde 422 y no se crea ningún evento

#### Scenario: Campos de texto obligatorios del contrato
- **GIVEN** un cuerpo con todos los campos válidos
- **WHEN** se omite `descripcion` o `direccion`, o se envían `null` o `""`
- **THEN** responde 422 y no se crea ni edita ningún evento

#### Scenario: Venta igual o posterior al inicio al crear
- **GIVEN** datos con `inicio_venta` igual o posterior al instante calculado de `fecha_inicio` e `hora_inicio` en `America/Argentina/Buenos_Aires`
- **WHEN** se crea el borrador
- **THEN** responde 422 con `campo` `inicio_venta`, el mensaje «El inicio de venta debe ser anterior a la fecha y hora del evento» y no se crea ningún evento

### Requirement: Edición de un borrador
`PUT /api/v1/owner/events/{evento_id}` SHALL exigir `admin` o `event_owner`; otro owner SHALL recibir
404. SHALL editar solo borradores sin cambiar `id`, `owner_id` ni `estado`. El cuerpo SHALL aceptar
metadatos y `sectores` opcional con semántica de conservar, eliminar o reemplazar. Metadatos y
sectores SHALL guardarse en una sola transacción. Solo el dueño SHALL modificar sectores. La UPDATE
SHALL ser condicional por id, `publicado = false` y propiedad, con *last-write-wins*.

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

#### Scenario: Venta igual o posterior al inicio al editar
- **GIVEN** un borrador propio
- **WHEN** se edita con `inicio_venta` igual o posterior al instante calculado de inicio
- **THEN** responde 422 con `campo` `inicio_venta`, el mensaje «El inicio de venta debe ser anterior a la fecha y hora del evento» y el borrador conserva sus datos anteriores

#### Scenario: Owner edita metadatos y sectores en una sola operación
- **GIVEN** un borrador propio con un sector
- **WHEN** envía `PUT` con metadatos válidos y una nueva lista de sectores válida
- **THEN** responde 200 con metadatos y sectores actualizados en la misma respuesta

#### Scenario: Falla la validación de sectores y no se guardan metadatos
- **GIVEN** un borrador propio
- **WHEN** envía `PUT` con un cambio válido de nombre y un sector inválido
- **THEN** responde 422 y el evento conserva tanto los metadatos como los sectores anteriores

#### Scenario: Ausencia del campo sectores conserva la configuración
- **GIVEN** un borrador propio con sectores
- **WHEN** envía `PUT` solo con metadatos, sin el campo `sectores`
- **THEN** responde 200 con los metadatos nuevos y los sectores y asientos anteriores intactos

#### Scenario: Lista vacía de sectores elimina la configuración
- **GIVEN** un borrador propio con sectores
- **WHEN** envía `PUT` con `sectores: []`
- **THEN** responde 200, el evento queda sin sectores y sus asientos se eliminan

#### Scenario: Admin no puede modificar sectores
- **GIVEN** un token de usuario con rol `admin` y un borrador de otro owner
- **WHEN** envía `PUT` con el campo `sectores` presente, incluso con una lista vacía
- **THEN** responde 403 y no se modifica el evento

#### Scenario: Admin puede modificar metadatos sin tocar sectores
- **GIVEN** un token de usuario con rol `admin` y un borrador de otro owner con sectores
- **WHEN** envía `PUT` con metadatos válidos y sin el campo `sectores`
- **THEN** responde 200, actualiza los metadatos y conserva los sectores y el `owner_id` original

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
`POST /api/v1/owner/events/{evento_id}/publish` SHALL exigir `admin` o `event_owner`; otro owner SHALL
recibir 404. SHALL validar `tipo` y al menos un sector válido, cambiar `publicado` a `true` con
UPDATE condicional y no modificar `owner_id`. El evento publicado SHALL quedar inmutable en metadatos
y configuración comercial. Responde 200 con `estado` `publicado`; 409 si ya publicado o inválido,
con `campo`.

#### Scenario: Publicación válida
- **GIVEN** un borrador propio con fechas válidas y tipo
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
- **GIVEN** un borrador cuya fecha de inicio ya pasó o cuya venta comienza en o después del inicio
- **WHEN** se intenta publicar
- **THEN** responde 409 con el `campo` involucrado y sigue siendo borrador

#### Scenario: Publicación sin tipo
- **GIVEN** un borrador con fechas válidas y sin `tipo`
- **WHEN** se intenta publicar
- **THEN** responde 409 con `campo` `tipo` y el mensaje «Elegí el tipo del evento antes de publicarlo», y sigue siendo borrador

#### Scenario: Publicación sin sectores
- **GIVEN** un borrador propio con fechas válidas y tipo pero sin sectores
- **WHEN** se intenta publicar
- **THEN** responde 409 con `campo` `sectores` y sigue siendo borrador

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

### Requirement: Validaciones temporales y de la publicación
La validación SHALL combinar `fecha_inicio` y `hora_inicio` en `America/Argentina/Buenos_Aires` y
compararlas con `inicio_venta`. SHALL rechazar inicio no posterior al ahora e `inicio_venta` igual o
posterior al inicio, con el mensaje «El inicio de venta debe ser anterior a la fecha y hora del
evento». Las reglas de publicación SHALL responder 409 con `campo`; `inicio_venta` naive y las reglas
de tipo, 422; la publicación sin sectores, 409 con `campo` `sectores`. No se agrega `zona_horaria`.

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
- **THEN** responde 409 con `campo` `inicio_venta` y el mensaje «El inicio de venta debe ser anterior a la fecha y hora del evento»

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
- **GIVEN** un borrador con fechas válidas y tipo pero sin sectores
- **WHEN** se publica
- **THEN** responde 409 con `campo` `sectores` y sigue siendo borrador

#### Scenario: Texto vacío
- **WHEN** se crea o edita con `nombre` o `lugar` vacío
- **THEN** responde 422 y no se guarda ese valor

#### Scenario: Sin columna de zona horaria
- **GIVEN** la validación temporal de un evento
- **WHEN** se inspecciona el esquema del schema `catalog`
- **THEN** no existe columna `zona_horaria`

### Requirement: Fin del evento opcional y coherente
El dominio y la API SHALL aceptar `fecha_fin` y `hora_fin` opcionales; si una viene, la otra también,
y el fin en `America/Argentina/Buenos_Aires` SHALL ser estrictamente posterior al inicio. La interfaz de
gestión SHALL exigirlo. Al editar por API, omitirlo SHALL conservar el fin guardado y enviarlo en
`null` SHALL quitarlo.

#### Scenario: Creación con fin válido
- **GIVEN** un token `event_owner` y metadatos válidos
- **WHEN** envía `POST /api/v1/owner/events` con `fecha_fin` y `hora_fin` posteriores al inicio
- **THEN** responde 201 y el detalle devuelve el mismo fin

#### Scenario: Creación sin fin
- **GIVEN** un cliente que omite `fecha_fin` y `hora_fin`, como el dataset o un catalog anterior
- **WHEN** se crea el borrador
- **THEN** responde 201 con `fecha_fin` y `hora_fin` en `null` y el evento sigue siendo válido

#### Scenario: Fin incompleto
- **WHEN** se envía solo `fecha_fin` o solo `hora_fin`
- **THEN** responde 422 con `campo` `fecha_fin` y el mensaje «Completá la fecha y la hora de fin del evento», sin guardar

#### Scenario: Fin no posterior al inicio
- **GIVEN** un evento que empieza el 2026-12-15 a las 20:00 en la zona de referencia
- **WHEN** se envía un fin igual o anterior a ese instante
- **THEN** responde 422 con `campo` `hora_fin` y el mensaje «El fin del evento debe ser posterior a su inicio», sin guardar

#### Scenario: Edición actualiza o quita el fin
- **GIVEN** un borrador con fin
- **WHEN** se edita con otro fin válido, o con ambos campos en `null`
- **THEN** el detalle refleja el fin nuevo o queda sin fin, según el cuerpo

#### Scenario: Edición de un cliente antiguo conserva el fin
- **GIVEN** un borrador con fin, creado por un cliente nuevo
- **WHEN** un cliente anterior a `fecha_fin`/`hora_fin` edita el borrador sin enviar esos campos
- **THEN** responde 200 con los metadatos nuevos y el fin original conservado

#### Scenario: La interfaz exige el fin
- **GIVEN** el formulario de alta o edición de un evento
- **WHEN** se envía sin la fecha o la hora de fin, o con un fin no posterior al inicio
- **THEN** muestra el error en el campo correspondiente y no guarda el evento

### Requirement: Validación de contenido de texto
Los textos SHALL normalizarse en NFC y validarse con longitudes 1–200 (`nombre` y `lugar`),
1–1000 (`descripcion`) y 1–300 (`direccion`) en dominio, API e interfaz. SHALL rechazar vacío, NUL,
controles no permitidos y contenido sin letras ni números; SHALL permitir Unicode, puntuación y
saltos de línea en `descripcion`. No se SHALL agregar sanitizadores: SQL parametrizado y render como
texto siguen siendo la defensa.

#### Scenario: Vacíos y solo espacios
- **WHEN** se crea o edita con cualquiera de los cuatro campos vacío o compuesto solo por espacios
- **THEN** responde 422 con el campo correspondiente y no se guarda

#### Scenario: NUL y caracteres de control
- **WHEN** un campo de texto contiene `\x00` u otro carácter de control no permitido
- **THEN** responde 422 con el campo correspondiente y no se guarda

#### Scenario: Contenido exclusivamente simbólico
- **WHEN** un campo de texto contiene solo símbolos, sin letras ni números
- **THEN** responde 422 con el campo correspondiente y no se guarda

#### Scenario: Unicode y puntuación legítima
- **GIVEN** textos acentuados con apóstrofos, comillas y signos de puntuación
- **WHEN** se crea o edita un evento
- **THEN** se normalizan en NFC, se conservan tal cual y se guardan sin rechazo

#### Scenario: Saltos de línea en descripción
- **GIVEN** una descripción con saltos de línea y hasta 1000 caracteres
- **WHEN** se crea o edita el evento
- **THEN** se guarda con los saltos de línea; los saltos en los demás campos de texto se rechazan

#### Scenario: Longitudes límite
- **WHEN** se envían textos de longitud exactamente máxima y de un carácter por encima
- **THEN** los primeros se aceptan y los segundos responden 422 con el campo correspondiente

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

#### Scenario: Origen del websocket de eventos de Reflex
- **GIVEN** el backend de Reflex ejecutándose en modo producción con `deploy_url` `http://localhost:3002`
- **WHEN** un navegador abre el websocket de eventos desde ese origen o desde un origen ajeno
- **THEN** el primero conecta y el segundo es rechazado por la comprobación de `Origin` de Reflex, sin tocar paquetes compartidos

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
- **THEN** documenta las cinco rutas de gestión con el tag `owner-events`, sus respuestas de error y los valores posibles de `tipo`

#### Scenario: Forma de la respuesta
- **GIVEN** un evento propio
- **WHEN** se consulta su detalle
- **THEN** el cuerpo incluye `id`, `nombre`, `descripcion`, `fecha_inicio`, `hora_inicio`, `fecha_fin`, `hora_fin`, `lugar`, `direccion`, `inicio_venta`, `tipo`, `owner_id`, `estado`, `precio_desde` y `sectores`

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

### Requirement: Formulario de alta y edición de eventos
El formulario compartido SHALL conectar `crear` en alta y `guardar` en edición, persistir el
`owner_id` del `Principal` y no redirigir al detalle tras el alta. SHALL incluir el selector de tipo
y usar superficie oscura, controles claros, `noValidate`, errores por campo con
`aria-invalid`/`aria-describedby`, revalidación dependiente y valores conservados. SHALL NOT usar
`alert()` ni mostrar el UUID.

#### Scenario: El alta usa crear y la edición usa guardar
- **GIVEN** el componente renderizado de cada página de formulario
- **WHEN** se inspecciona el handler conectado a `on_submit`
- **THEN** el del alta es `crear` y el de la edición es `guardar`, en un mismo componente compartido

#### Scenario: Alta persistida y recuperable
- **GIVEN** un `event_owner` autenticado con UUID y un formulario completo
- **WHEN** envía el formulario de alta y después abre "Mis eventos" y el detalle por id
- **THEN** el evento se guardó con ese UUID como `owner_id` y con el tipo elegido, aparece en su listado y se recupera por id

#### Scenario: Todos los campos obligatorios y visibles
- **GIVEN** el formulario de alta o edición
- **WHEN** se renderiza
- **THEN** los ocho campos, incluido "Tipo de evento" con sus seis opciones en español, están marcados como obligatorios, con ayuda, sobre contenedor oscuro e inputs claros con texto legible

#### Scenario: Errores simultáneos y revalidación dependiente
- **GIVEN** un formulario enviado con varios campos vacíos o inválidos, incluido un `inicio_venta` igual o posterior al inicio y sin tipo
- **WHEN** se envía y después se corrige uno de los campos, incluidos fecha, hora, venta o tipo
- **THEN** todos los errores aparecen a la vez bajo su campo con resaltado, `aria-invalid` y `aria-describedby`; los valores se conservan; el error corregido desaparece y el de venta se recalcula; no aparece ninguna burbuja nativa ni `alert()`

#### Scenario: Regla temporal junto al campo
- **GIVEN** el campo "Inicio de la venta"
- **WHEN** se renderiza o se envía un valor igual o posterior al inicio
- **THEN** aparece junto al campo el texto «El inicio de venta debe ser anterior a la fecha y hora del evento»

#### Scenario: Sin mensajes internos en la interfaz
- **GIVEN** el formulario o el detalle renderizado
- **WHEN** se inspeccionan los textos visibles
- **THEN** no aparece el UUID del propietario ni etiquetas de estados internos; el estado se expresa como Borrador o Publicado y el tipo con su nombre en español

#### Scenario: Ninguna confirmación en un fallo
- **GIVEN** un envío con errores de validación, sin permiso o con el catálogo no disponible
- **WHEN** se procesa el envío
- **THEN** no se muestra ninguna confirmación de guardado ni de publicación, solo el error por campo o el aviso genérico correspondiente

#### Scenario: Borrador anterior sin tipo
- **GIVEN** un borrador creado antes de este change, sin tipo
- **WHEN** el owner intenta publicarlo desde el detalle
- **THEN** ve junto a "Tipo de evento" el mensaje «Elegí el tipo del evento antes de publicarlo» y el evento sigue en borrador

### Requirement: Preservación del borrador ante el vencimiento de la sesión

El formulario de alta y edición SHALL preservar en el backend los siete campos enviados, incluidos
los valores de autofill, cuando la sesión vence entre la carga y el submit. El borrador SHALL ligarse
al usuario autorizado y a la operación concreta, y SHALL restaurarse solo tras verificar autorización,
identidad, operación y vigencia. SHALL NOT hidratarse al cliente ni ejecutar escrituras automáticas.

#### Scenario: Vencimiento de la sesión entre la carga y el submit

- **GIVEN** un formulario completo y una sesión que vence al enviarlo, de modo que el envío redirige a renovar
- **WHEN** se procesa el submit
- **THEN** no se crea ni edita ningún evento, y los siete campos enviados quedan en un borrador backend-only ligado al usuario autorizado y a la operación `nuevo` o `detalle:<evento_id>`

#### Scenario: Recuperación después de renovar la sesión

- **GIVEN** un borrador vigente guardado por el submit anterior y una sesión renovada del mismo usuario y la misma operación
- **WHEN** la página vuelve a cargarse
- **THEN** los siete campos se restauran, aparece el aviso ámbar «Recuperamos los datos de tu formulario. Revisalos y volvé a guardar.» y no se ejecuta ninguna escritura automática

#### Scenario: La recuperación no depende de `auth_refreshed`

- **GIVEN** un borrador vigente y una sesión renovada del mismo usuario y la misma operación
- **WHEN** la página se carga sin el indicador `auth_refreshed=1` en la URL
- **THEN** el borrador también se restaura y el aviso ámbar aparece

#### Scenario: Valores de autofill que solo existen en `form_data`

- **GIVEN** un formulario cuyos campos fueron autocompletados por el navegador sin disparar `on_change`, por lo que el estado no los refleja
- **WHEN** el submit dispara la renovación y luego la página vuelve a cargarse con la misma identidad y operación
- **THEN** los siete valores enviados se recuperan desde `form_data` y se restauran

#### Scenario: Borrador de otro usuario

- **GIVEN** un borrador guardado por un usuario y una sesión renovada con otro `user_id`
- **WHEN** la página vuelve a cargarse
- **THEN** el borrador se descarta sin restaurarse, no se reetiqueta al nuevo usuario y el formulario queda vacío

#### Scenario: Borrador de otra operación

- **GIVEN** un borrador guardado para `nuevo` o para `detalle:<evento_id>` y una página que se carga para otra operación
- **WHEN** la página vuelve a cargarse
- **THEN** el borrador se descarta, no se aplica sobre el otro evento y la operación actual conserva sus propios datos

#### Scenario: Borrador vencido

- **GIVEN** un borrador guardado hace 3600 segundos o más
- **WHEN** la página vuelve a cargarse con la misma identidad y operación
- **THEN** el borrador se descarta, el formulario queda vacío y no aparece el aviso ámbar

#### Scenario: Edición pendiente sobre un evento publicado

- **GIVEN** un borrador de edición y un evento que se publicó mientras el borrador estaba vigente
- **WHEN** se abre el detalle del evento publicado
- **THEN** el borrador se descarta, la vista es de solo lectura y no se restauran los campos pendientes

#### Scenario: Descarte tras éxito, publicación o cancelación explícita

- **GIVEN** un borrador recuperado o pendiente
- **WHEN** el alta o la edición termina con éxito, el evento se publica, o el usuario pulsa «Descartar»
- **THEN** el borrador y el aviso se eliminan y, en la cancelación explícita, el formulario queda vacío sin reaparecer en una carga posterior

#### Scenario: El borrador no se hidrata al cliente

- **GIVEN** el estado de Reflex del formulario
- **WHEN** se serializan las variables enviadas al navegador
- **THEN** el borrador y su vínculo de usuario/operación no forman parte de las variables hidratadas

#### Scenario: Doble submit secuencial y concurrente

- **GIVEN** un formulario de alta o edición
- **WHEN** se envía dos veces de forma secuencial mientras `guardando` está activo, o dos veces de forma concurrente antes de que el flag se active
- **THEN** el reenvío secuencial se ignora, pero el envío concurrente puede ejecutar el caso de uso más de una vez; la interfaz SHALL NOT presentar el flag como garantía de idempotencia

#### Scenario: Admin autorizado recupera su edición

- **GIVEN** un `admin` sin `event_owner` que editó un evento ajeno y perdió la sesión al enviar
- **WHEN** renueva la sesión y vuelve al mismo `detalle:<evento_id>`
- **THEN** recupera los campos enviados con el aviso ámbar y conserva el `owner_id` original sin escribir hasta que guarde de nuevo

### Requirement: Recorridos, confirmación de publicación y detalle
La interfaz SHALL ofrecer alta, edición y publicación desde Mis eventos y volver allí con los
mensajes aprobados. El detalle publicado SHALL ser de solo lectura. La publicación SHALL usar el
modal acordado; las confirmaciones SHALL ser one-shot en estado de Reflex, no generables por URL.
El `admin` sin `event_owner` SHALL conservar el acceso por id y ver la confirmación en el detalle.

#### Scenario: Alta y edición vuelven a Mis eventos
- **GIVEN** un `event_owner` autenticado
- **WHEN** guarda un borrador nuevo o guarda cambios en un borrador propio
- **THEN** vuelve a Mis eventos y ve «Evento guardado correctamente» o «Cambios guardados correctamente»; el evento figura con su estado

#### Scenario: Publicación confirmada vuelve a Mis eventos
- **GIVEN** un borrador propio y el modal de publicación
- **WHEN** confirma con «Publicar evento»
- **THEN** vuelve a Mis eventos, ve «Evento publicado» y el evento figura como Publicado

#### Scenario: Cancelar la publicación
- **GIVEN** el modal abierto sobre un borrador
- **WHEN** pulsa «Cancelar»
- **THEN** el modal se cierra, el evento sigue en Borrador y no aparece ninguna confirmación

#### Scenario: Detalle publicado de solo lectura
- **GIVEN** un evento publicado
- **WHEN** se abre su detalle
- **THEN** los datos se muestran como texto, hay una acción «Volver a Mis eventos» y no hay botones Editar, Publicar ni inputs deshabilitados

#### Scenario: Notificación one-shot
- **GIVEN** una confirmación pendiente en el estado de Reflex tras una operación exitosa
- **WHEN** carga Mis eventos y después recarga la página o abre una URL con indicadores de guardado
- **THEN** el mensaje se muestra una sola vez, se consume al cargar y no reaparece ni se genera por la URL

#### Scenario: Admin sin rol de propietario
- **GIVEN** una sesión `admin` sin `event_owner` que edita o publica un evento por id
- **WHEN** la operación termina con éxito
- **THEN** ve la confirmación en el detalle de solo lectura, conserva el `owner_id` original y no es redirigido a Mis eventos

### Requirement: Límites del change
Catalog SHALL persistir sectores y asientos de sus borradores. SHALL NOT publicar por Redis Streams
ni escribir en outbox, cargar o editar imágenes del evento, llamar a Payments ni modificar
directamente inventario, reservas o tickets de Sales. La única llamada a Sales SHALL ser la
notificación de inventario posterior a una publicación exitosa.

#### Scenario: Sin sectores ni imágenes
- **GIVEN** un evento creado por un owner sin sectores
- **WHEN** se consulta su detalle
- **THEN** `sectores` es `[]` y no hay campos de imagen

#### Scenario: Sin eventos de dominio
- **GIVEN** un evento publicado desde la gestión
- **WHEN** se inspecciona Redis y la tabla `outbox` de `catalog`
- **THEN** no hay mensajes nuevos ni filas nuevas de outbox

#### Scenario: Sin llamadas cross-service no relacionadas
- **GIVEN** un owner crea, edita y publica un evento
- **WHEN** se observan las comunicaciones de `catalog`
- **THEN** no hay llamadas HTTP a Payments y la única llamada a Sales es `PUT /api/v1/events/{evento_id}/inventory` tras la publicación

### Requirement: Notificación de inventario tras publicar
Tras persistir la publicación, Catalog SHALL enviar `PUT /api/v1/events/{evento_id}/inventory` a
Sales con un token de servicio. Una falla de Sales o Identity SHALL preservar la publicación; el
ciclo periódico de Sales reconcilia el inventario.

#### Scenario: Notificación a Sales
- **GIVEN** un borrador válido y Sales disponible
- **WHEN** se publica
- **THEN** Catalog envía `PUT /api/v1/events/{evento_id}/inventory` con token de servicio y Sales sincroniza sus butacas

#### Scenario: Sales no disponible
- **GIVEN** un borrador válido y Sales o Identity caídos
- **WHEN** se publica
- **THEN** responde 200 con `estado` `"publicado"` y el evento sigue publicado

### Requirement: Tipo del evento en la gestión
`EventoGestionIn` SHALL aceptar `tipo` opcional, con un valor de la lista fija concierto, jazz,
teatro, electrónica, folk o danza, o `null`, en el alta y en la edición de un borrador.
`EventoGestionOut` SHALL devolver `tipo`. Un valor fuera de la lista SHALL responder 422 sin
guardar. Los campos de imagen SHALL NOT aceptarse en el cuerpo.

#### Scenario: Alta con tipo
- **GIVEN** un token de `event_owner`
- **WHEN** crea un borrador con `tipo` `teatro`
- **THEN** responde 201 con `tipo` `"teatro"`, y el detalle lo devuelve igual

#### Scenario: Edición del tipo
- **GIVEN** un borrador propio sin tipo
- **WHEN** lo edita con `tipo` `folk`
- **THEN** responde 200 con `tipo` `"folk"`

#### Scenario: Tipo inválido
- **WHEN** se crea o edita un borrador con `tipo` `cumbia`
- **THEN** responde 422 con el detalle de `tipo` y no se guarda ningún cambio

#### Scenario: Alta sin tipo
- **WHEN** se crea un borrador sin `tipo` o con `tipo` `null`
- **THEN** responde 201 con `tipo` `null`

#### Scenario: Intento de cargar imágenes
- **WHEN** el cuerpo de alta o edición incluye `imagen_hero` o `imagen_tile`
- **THEN** responde 422 y no se crea ni edita ningún evento

#### Scenario: Edición repetida
- **GIVEN** un borrador propio
- **WHEN** se envía dos veces la misma edición con `tipo` `danza`
- **THEN** las dos responden 200 y el borrador queda con `tipo` `"danza"`
