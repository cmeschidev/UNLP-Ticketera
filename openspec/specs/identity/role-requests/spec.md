# identity/role-requests Specification

## Purpose
Permite que el servicio dueño de un rol le pida a identity que se apruebe ese rol para un usuario, que
un administrador lo decida, que el servicio conozca el resultado y que lo quite cuando ya no corresponde, sin que identity conozca las
condiciones del rol ni guarde los datos con los que se validaron.

## Requirements

### Requirement: Creación de una solicitud de rol
`POST /api/v1/role-requests` SHALL crear una solicitud `pendiente` con usuario, rol, resumen, link al
detalle y referencia opcional, y responder 201. SHALL exigir un token de servicio con el rol
`identity:role_manager`. El servicio solicitante SHALL tomarse del token, nunca del cuerpo.

#### Scenario: Solicitud aceptada
- **GIVEN** un usuario activo sin el rol `event_owner`, y catalog habilitado para pedirlo
- **WHEN** catalog envía la solicitud con su token de servicio
- **THEN** se responde 201 con la solicitud `pendiente` y `servicio` igual a `catalog`, y se publica `SolicitudRolCreada`

#### Scenario: Sin token
- **WHEN** se envía la solicitud sin token
- **THEN** se responde 401 y no se crea nada

#### Scenario: Token de usuario
- **GIVEN** un usuario con los roles `admin` e `identity:role_manager`
- **WHEN** envía la solicitud con su token de usuario
- **THEN** se responde 403 y no se crea nada

#### Scenario: Servicio sin el rol de servicio
- **GIVEN** un cliente de servicio sin `identity:role_manager`
- **WHEN** envía la solicitud
- **THEN** se responde 403 y no se crea nada

### Requirement: Roles que un servicio puede pedir
Un servicio SHALL poder pedir solo los roles que tiene habilitados en la configuración. Pedir otro rol,
incluido `admin`, SHALL responder 403 sin crear nada.

#### Scenario: Rol no habilitado
- **GIVEN** catalog habilitado solo para `event_owner`
- **WHEN** catalog pide `payments:operador` para un usuario
- **THEN** se responde 403 y no se crea nada

#### Scenario: Rol nuevo por configuración
- **GIVEN** payments habilitado por configuración para `payments:operador`
- **WHEN** payments pide ese rol para un usuario activo
- **THEN** se responde 201, sin cambios de código ni de base

### Requirement: Validez del usuario solicitado
La solicitud SHALL responder 404 si el usuario no existe y 409 si su cuenta está inactiva o si ya tiene
el rol, sin crear nada.

#### Scenario: Usuario inexistente
- **WHEN** catalog pide `event_owner` para un id que no existe
- **THEN** se responde 404

#### Scenario: Cuenta inactiva
- **WHEN** catalog pide `event_owner` para una cuenta inactiva
- **THEN** se responde 409

#### Scenario: Rol que ya tiene
- **WHEN** catalog pide `event_owner` para un usuario que ya lo tiene
- **THEN** se responde 409

### Requirement: Datos de la solicitud
El resumen SHALL tener entre 1 y 500 caracteres, y la referencia, si viene, entre 1 y 100. El link SHALL
ser una URL absoluta `http` o `https`, de hasta 2048 caracteres, cuyo origen está en la lista de orígenes
permitidos. Un dato inválido SHALL responder 422 sin crear nada. Identity MUST NOT aceptar otros campos.

#### Scenario: Link a un origen no permitido
- **WHEN** catalog envía un link a `https://evil.example/detalle`
- **THEN** se responde 422

#### Scenario: Link con un esquema peligroso
- **WHEN** catalog envía un link `javascript:alert(1)`
- **THEN** se responde 422

#### Scenario: Resumen vacío o muy largo
- **WHEN** catalog envía un resumen vacío o de 501 caracteres
- **THEN** se responde 422

#### Scenario: Campos de más
- **WHEN** catalog agrega un campo `cuit` al cuerpo
- **THEN** se responde 422 y el dato no se guarda

### Requirement: Una solicitud pendiente por usuario y rol
SHALL existir como máximo una solicitud pendiente por usuario y rol, garantizado por la base. Reenviarla
desde el mismo servicio SHALL responder 200 con la misma solicitud y actualizar resumen, link y
referencia, sin publicar eventos. Si la pendiente es de otro servicio, SHALL responder 409.

#### Scenario: Reenvío
- **GIVEN** una solicitud pendiente de catalog
- **WHEN** catalog la reenvía con otro resumen
- **THEN** se responde 200 con el mismo id y el resumen nuevo, y no se publica otro evento

#### Scenario: Solicitudes simultáneas
- **WHEN** llegan a la vez dos solicitudes de catalog del mismo rol para el mismo usuario
- **THEN** queda una sola pendiente, una responde 201 y la otra 200, y se publica un único `SolicitudRolCreada`

#### Scenario: Pendiente de otro servicio
- **GIVEN** una solicitud pendiente de catalog por `event_owner`
- **WHEN** otro servicio habilitado pide `event_owner` para el mismo usuario
- **THEN** se responde 409 y la pendiente no cambia

#### Scenario: Nueva solicitud después de un rechazo
- **GIVEN** una solicitud `rechazada` o `cancelada`
- **WHEN** catalog pide el mismo rol para el mismo usuario
- **THEN** se responde 201 con una solicitud nueva, y la anterior se conserva

### Requirement: Cancelación por el servicio
`POST /api/v1/role-requests/{id}/cancel` SHALL pasar a `cancelada` una solicitud pendiente propia y
responder 200. SHALL exigir un token de servicio con `identity:role_manager` y SHALL ser idempotente.
Una ajena o inexistente SHALL responder 404, y una aprobada o rechazada, 409.

#### Scenario: Cancelar
- **GIVEN** una solicitud pendiente de catalog
- **WHEN** catalog la cancela
- **THEN** se responde 200 con estado `cancelada` y se publica `SolicitudRolCancelada`

#### Scenario: Cancelar dos veces
- **GIVEN** una solicitud ya cancelada por catalog
- **WHEN** catalog la cancela otra vez
- **THEN** se responde 200 y no se publica otro evento

#### Scenario: Solicitud de otro servicio
- **WHEN** payments cancela una solicitud de catalog
- **THEN** se responde 404 y la solicitud no cambia

#### Scenario: Solicitud ya aprobada
- **WHEN** catalog cancela una solicitud aprobada
- **THEN** se responde 409 y conserva su estado

### Requirement: Baja de un rol por el servicio
`POST /api/v1/role-revocations` SHALL quitar a un usuario un rol que el servicio tiene habilitado, en el
momento y sin aprobación, y responder 200 indicando si hubo un cambio. SHALL exigir un token de servicio con
`identity:role_manager`, SHALL ser idempotente y SHALL aplicarse sin importar cómo se asignó el rol ni si la
cuenta está activa.

#### Scenario: Quitar event owner
- **GIVEN** un usuario con solo `event_owner`, y catalog habilitado para `event_owner`
- **WHEN** catalog quita `event_owner` con su token de servicio
- **THEN** se responde 200 con `revocado` verdadero, el usuario recupera `customer` y se publica `RolRevocado` con `revocado_por` igual a `svc:catalog`

#### Scenario: Rol asignado directamente por un admin
- **GIVEN** un usuario con `event_owner` asignado sin solicitud
- **WHEN** catalog lo quita
- **THEN** se responde 200 y el usuario ya no tiene el rol

#### Scenario: Rol que no tiene
- **WHEN** catalog quita `event_owner` a un usuario que no lo tiene, o repite la baja
- **THEN** se responde 200 con `revocado` falso y no se publica ningún evento

#### Scenario: Rol no habilitado
- **WHEN** catalog quita `admin`, `customer` o `payments:operador`
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Usuario inexistente
- **WHEN** catalog quita un rol a un id que no existe
- **THEN** se responde 404

#### Scenario: Token de usuario
- **WHEN** un usuario con `admin` e `identity:role_manager` usa este endpoint con su token
- **THEN** se responde 403

#### Scenario: Servicio sin el rol de servicio
- **WHEN** un cliente sin `identity:role_manager` quita un rol
- **THEN** se responde 403

#### Scenario: Datos inválidos
- **WHEN** catalog envía un rol mal formado o un campo de más
- **THEN** se responde 422 y los roles no cambian

#### Scenario: Bajas simultáneas
- **WHEN** llegan a la vez dos bajas del mismo rol para el mismo usuario
- **THEN** las dos responden 200, una sola con `revocado` verdadero, y se publica un único `RolRevocado`

#### Scenario: Baja y aprobación a la vez
- **WHEN** catalog quita el rol y un admin aprueba a la vez una solicitud de ese rol
- **THEN** la solicitud queda `aprobada` y el usuario tiene o no el rol según cuál se confirmó última

#### Scenario: Solicitudes anteriores
- **GIVEN** un usuario con el rol por una solicitud aprobada
- **WHEN** catalog quita el rol y después lo vuelve a pedir
- **THEN** la solicitud anterior sigue `aprobada` y se crea una pendiente nueva

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** catalog quita un rol
- **THEN** se responde 200 y el evento se publica cuando Redis vuelve

#### Scenario: Token del usuario
- **GIVEN** un usuario con sesión abierta al que catalog le quita el rol
- **WHEN** renueva su sesión
- **THEN** el access token nuevo no incluye el rol

### Requirement: Consulta por el servicio
`GET /api/v1/role-requests` SHALL devolver una página de las solicitudes propias, filtrable por estado,
rol y usuario, y `GET /api/v1/role-requests/{id}` una propia. SHALL exigir un token de servicio con
`identity:role_manager`. Una solicitud ajena SHALL responder 404.

#### Scenario: Solo las propias
- **GIVEN** solicitudes de catalog y de payments
- **WHEN** catalog consulta el listado
- **THEN** se responde 200 solo con las de catalog

#### Scenario: Solicitud ajena
- **WHEN** catalog consulta por id una solicitud de payments
- **THEN** se responde 404

### Requirement: Consulta por un administrador
`GET /api/v1/admin/role-requests` SHALL devolver una página de solicitudes, filtrable por estado y rol,
con el email y el nombre del usuario, el servicio y quién decidió y cuándo;
`GET /api/v1/admin/role-requests/{id}` SHALL devolver una. SHALL exigir un token de usuario con `admin` o
`identity:admin`.

#### Scenario: Pendientes
- **WHEN** un admin consulta las solicitudes con estado `pendiente`
- **THEN** se responde 200 solo con las pendientes, de la más antigua a la más nueva, y el total

#### Scenario: Administrador de identity
- **WHEN** un `identity:admin` consulta las solicitudes
- **THEN** se responde 200 con todas, incluidas las que no puede decidir

#### Scenario: Sin permiso
- **WHEN** un `customer` o un servicio con `identity:admin` consulta las solicitudes
- **THEN** se responde 403

#### Scenario: Parámetros inválidos
- **WHEN** un admin consulta con un estado desconocido o una página menor que 1
- **THEN** se responde 422

### Requirement: Aprobación
`POST /api/v1/admin/role-requests/{id}/approve` SHALL pasar la solicitud a `aprobada`, agregar el rol al
usuario y registrar los eventos en una sola transacción, y responder 200. Los eventos de roles que publica
SHALL llevar el `solicitud_id` de la solicitud. SHALL exigir un token de
usuario con `admin` o `identity:admin` y que el actor pueda asignar ese rol a esa cuenta. Aprobar `admin`
o `event_owner` SHALL quitar `customer` en la misma transacción.

#### Scenario: Aprobar
- **GIVEN** una solicitud pendiente de `event_owner`
- **WHEN** un admin la aprueba
- **THEN** se responde 200 con estado `aprobada` y quién decidió, el usuario tiene el rol y ya no tiene `customer`, y se publican `SolicitudRolAprobada`, `RolAsignado` y `RolRevocado` de `customer`, los dos últimos con el `solicitud_id`

#### Scenario: Rol visible al renovar la sesión
- **GIVEN** un usuario con sesión abierta cuya solicitud se aprobó
- **WHEN** renueva su sesión
- **THEN** el access token nuevo incluye el rol

#### Scenario: Solicitud inexistente
- **WHEN** un admin aprueba un id que no existe
- **THEN** se responde 404

#### Scenario: Falla al confirmar
- **GIVEN** la transacción de la aprobación falla al confirmarse
- **WHEN** termina el request
- **THEN** la solicitud sigue pendiente, el usuario no tiene el rol y no se publica ningún evento

### Requirement: Rechazo
`POST /api/v1/admin/role-requests/{id}/reject` SHALL pasar la solicitud a `rechazada` y responder 200, sin
pedir ni aceptar un motivo. SHALL exigir un token de usuario con `admin` o `identity:admin` y que el actor
pueda asignar ese rol a esa cuenta.

#### Scenario: Rechazar
- **GIVEN** una solicitud pendiente
- **WHEN** un admin la rechaza
- **THEN** se responde 200 con estado `rechazada` y quién decidió, los roles del usuario no cambian y se publica `SolicitudRolRechazada`

#### Scenario: Solicitud inexistente
- **WHEN** un admin rechaza un id que no existe
- **THEN** se responde 404

### Requirement: Decisión única
Una solicitud SHALL decidirse una sola vez: `aprobada`, `rechazada` y `cancelada` son finales. Decidir una
que ya no está pendiente SHALL responder 409 con su estado actual, sin cambios ni eventos. Con
operaciones simultáneas SHALL valer la primera que se confirma.

#### Scenario: Solicitud ya decidida
- **GIVEN** una solicitud rechazada
- **WHEN** un admin la aprueba
- **THEN** se responde 409 con el estado `rechazada` y el usuario no recibe el rol

#### Scenario: Dos decisiones a la vez
- **WHEN** un admin aprueba y otro rechaza a la vez la misma solicitud
- **THEN** una responde 200 y la otra 409, y los roles y los eventos corresponden solo a la primera

#### Scenario: Aprobación y cancelación a la vez
- **WHEN** un admin aprueba y catalog cancela a la vez la misma solicitud
- **THEN** vale una sola, la otra responde 409, y el usuario tiene el rol solo si ganó la aprobación

### Requirement: Límites de identity:admin en las solicitudes
Un `identity:admin` que no es `admin` MUST NOT aprobar ni rechazar solicitudes de un rol `<servicio>:admin`
ni de cuentas ajenas que tienen `admin` o `identity:admin`. SHALL responder 403 sin cambios.

#### Scenario: Solicitud de un rol de administración
- **GIVEN** una solicitud pendiente de `payments:admin`
- **WHEN** un `identity:admin` la aprueba o la rechaza
- **THEN** se responde 403 y sigue pendiente

#### Scenario: Solicitud para la cuenta de un admin
- **GIVEN** una solicitud pendiente de `event_owner` para un usuario con `admin`
- **WHEN** un `identity:admin` la aprueba
- **THEN** se responde 403 y sigue pendiente

#### Scenario: Solicitud común
- **GIVEN** una solicitud pendiente de `event_owner` para un `customer`
- **WHEN** un `identity:admin` la aprueba
- **THEN** se responde 200 y el usuario tiene el rol

### Requirement: Eventos de solicitudes
Identity SHALL publicar por outbox `SolicitudRolCreada`, `SolicitudRolAprobada`, `SolicitudRolRechazada` y
`SolicitudRolCancelada` (versión 1) en el stream `identity.solicitud_rol`, con un tope aproximado de 10.000
mensajes, con id, usuario, rol, servicio, referencia y, si la hubo, quién decidió. MUST NOT incluir
resumen, link, email ni nombre.

#### Scenario: Contenido
- **WHEN** un admin aprueba una solicitud con referencia `tramite-7`
- **THEN** el evento tiene `solicitud_id`, `user_id`, `rol`, `servicio`, `referencia` y `decidida_por`, y no tiene resumen, link, email ni nombre

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** un admin rechaza una solicitud
- **THEN** se responde 200 y el evento se publica cuando Redis vuelve

#### Scenario: Stream de solicitudes
- **WHEN** un usuario crea una solicitud de rol
- **THEN** `SolicitudRolCreada` se publica en `identity.solicitud_rol`

### Requirement: Página de solicitudes
`/admin/solicitudes` SHALL mostrar las solicitudes a un `admin` o `identity:admin`: por defecto las
pendientes, con filtros por estado y rol, y en cada una usuario, rol, servicio, resumen como texto, fecha y,
si la hubo, la decisión con el email de quien la tomó. "Ver detalle" SHALL abrir un popup en la misma página con los datos de la solicitud
y el link al trámite en el servicio, que abre otra pestaña. SHALL ofrecer aprobar y rechazar solo en las
pendientes que el actor puede decidir.

#### Scenario: Ver el detalle
- **WHEN** un admin presiona "Ver detalle" en una solicitud
- **THEN** ve un popup con usuario, rol, servicio, resumen, referencia, fecha y estado, sin salir de la página

#### Scenario: Aprobar desde la página
- **GIVEN** un admin con una solicitud pendiente a la vista
- **WHEN** presiona "Aprobar"
- **THEN** el usuario recibe el rol y la solicitud deja de aparecer entre las pendientes

#### Scenario: Ya decidida por otro
- **GIVEN** un admin con una solicitud a la vista que otro ya rechazó
- **WHEN** presiona "Aprobar"
- **THEN** la página avisa que ya fue decidida y se actualiza

#### Scenario: Acciones de un administrador de identity
- **WHEN** un `identity:admin` ve una solicitud de `payments:admin`
- **THEN** la ve sin los botones de aprobar y rechazar

#### Scenario: Resumen hostil
- **GIVEN** un resumen con `<script>alert(1)</script>`
- **WHEN** se abre la página
- **THEN** aparece como texto y no se ejecuta

#### Scenario: Sin permiso
- **WHEN** un `customer` abre la página
- **THEN** ve el aviso de acceso no autorizado

### Requirement: Solicitudes fuera de la vista del usuario
Identity MUST NOT mostrar las solicitudes al usuario común ni permitirle crearlas o cancelarlas: eso lo
hace el servicio dueño del rol.

#### Scenario: Página de cuenta
- **GIVEN** un `customer` con una solicitud pendiente
- **WHEN** abre su página de cuenta
- **THEN** no ve la solicitud
