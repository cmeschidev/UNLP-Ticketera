# Spec Delta

## MODIFIED Requirements

### Requirement: Creación de un evento en borrador
`POST /api/v1/owner/events` SHALL exigir un token válido de identity con el rol `event_owner` y
SHALL crear un evento con `id` UUID4 de 36 caracteres, `owner_id` igual a `Principal.user_id`,
`publicado = false` y `estado` `"borrador"`. El cuerpo SHALL ser `EventoGestionIn`, el DTO único de
alta y edición, con `sectores` opcional; alta y edición no usan DTOs separados. Cuando `sectores`
está presente como lista, Catalog SHALL crear el evento y sus sectores de forma atómica; si algún
sector es inválido, SHALL NOT persistir el evento ni los sectores. Ausente o `null` SHALL crear el
borrador sin sectores. Un cuerpo con `owner_id`, `publicado`, `estado` o `id` de evento SHALL
responderse 422. La respuesta SHALL ser 201 con `EventoGestionOut`.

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
`PUT /api/v1/owner/events/{evento_id}` SHALL exigir `admin` o `event_owner`. El caso de uso SHALL
autorizar a `admin` para cualquier evento y a `event_owner` solo si es propietario; otro owner SHALL
recibir 404. SHALL editar solo borradores y no modificar `id`, `owner_id` ni `estado`. El cuerpo
SHALL aceptar metadatos y un campo opcional `sectores`. La ausencia de `sectores` SHALL conservar
los sectores existentes; una lista vacía SHALL eliminarlos; una lista presente SHALL reemplazarlos
completamente. La actualización de metadatos y sectores SHALL ejecutarse en una sola transacción:
si falla cualquier validación, no se persiste ningún cambio. Solo el dueño del evento SHALL poder
modificar sectores; un `admin` que envíe `sectores` SHALL recibir 403. La UPDATE SHALL ser
condicional por id, `publicado = false` y propiedad. La edición SHALL aplicar *last-write-wins*: no
hay control de versiones ni bloqueo optimista, y dos ediciones simultáneas de un borrador pueden
pisarse; la última escritura confirmada define el estado final.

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

### Requirement: Publicación de un evento
`POST /api/v1/owner/events/{evento_id}/publish` SHALL exigir `admin` o `event_owner`; `admin` publica
cualquier evento, `event_owner` solo el suyo y otro owner recibe 404. SHALL validar, incluido que el
evento tenga `tipo` y que tenga al menos un sector válido, cambiar `publicado` a `true` con UPDATE
condicional y no modificar `owner_id`. Un evento publicado SHALL quedar inmutable en metadatos y en
su configuración comercial (sectores, asientos, capacidad y precio). Responde 200 con `estado`
`publicado`; 409 si ya publicado o inválido, con `campo`.

#### Scenario: Publicación válida
- **GIVEN** un borrador propio con fechas válidas, tipo y al menos un sector válido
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
La validación SHALL combinar `fecha_inicio` y `hora_inicio` en `America/Argentina/Buenos_Aires`,
convertir a UTC y comparar timestamps completos con `inicio_venta`. SHALL rechazar inicio no posterior
al ahora e `inicio_venta` igual o posterior al inicio, con el mensaje «El inicio de venta debe ser
anterior a la fecha y hora del evento». Las reglas de publicación SHALL responder 409 con `campo`;
`inicio_venta` naive y las reglas de tipo SHALL responder 422. La publicación sin sectores SHALL
responder 409 con `campo` `sectores`. No se agrega columna de zona horaria.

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

### Requirement: Límites del change
La gestión de eventos SHALL crear y persistir sectores y asientos de Catalog para borradores. Este
change SHALL NOT introducir la publicación de mensajes en Redis Streams ni la escritura en outbox,
SHALL NOT llamar a Sales ni a Payments, SHALL NOT modificar inventario/reservas/tickets de Sales, y
SHALL NOT cargar ni editar las imágenes del evento, que en la Etapa I solo define la semilla de
demo. La eventual publicación de eventos de dominio queda en un change independiente.

#### Scenario: Sin sectores ni imágenes
- **GIVEN** un evento creado por un owner sin sectores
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
