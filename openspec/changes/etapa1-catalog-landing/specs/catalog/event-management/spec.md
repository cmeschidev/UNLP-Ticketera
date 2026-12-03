## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Publicación de un evento
`POST /api/v1/owner/events/{evento_id}/publish` SHALL exigir `admin` o `event_owner`; `admin` publica
cualquier evento, `event_owner` solo el suyo y otro owner recibe 404. SHALL validar, incluido que el
evento tenga `tipo`, cambiar `publicado` a `true` con UPDATE condicional y no modificar `owner_id`.
Responde 200 con `estado` `publicado`; 409 si ya publicado o inválido, con `campo`.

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
- **THEN** el cuerpo incluye `id`, `nombre`, `descripcion`, `fecha_inicio`, `hora_inicio`, `lugar`, `direccion`, `inicio_venta`, `tipo`, `owner_id`, `estado`, `precio_desde` y `sectores`

#### Scenario: Base no disponible
- **GIVEN** PostgreSQL no responde de forma identificable
- **WHEN** se consulta o muta un evento propio
- **THEN** responde 503 con detalle genérico y `request_id`

#### Scenario: Fallo inesperado
- **GIVEN** un error no reconocido como indisponibilidad
- **WHEN** se gestiona un evento
- **THEN** responde 500 con detalle genérico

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

### Requirement: Límites del change
La gestión de eventos SHALL NOT crear sectores, asientos ni inventario, SHALL NOT publicar mensajes
en Redis Streams ni escribir en outbox, SHALL NOT llamar a Sales ni a Payments, y SHALL NOT cargar ni
editar las imágenes del evento, que en la Etapa I solo define la semilla de demo.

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
