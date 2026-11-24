# Spec Delta

## Purpose
Permite que un usuario pida en catalog el rol `event_owner`, que catalog le pida a identity que se apruebe y
que el usuario y los administradores sigan el trámite, sin que catalog asigne roles por su cuenta.

## ADDED Requirements

### Requirement: Pedido del rol
`POST /api/v1/owner/application` SHALL crear un trámite para el usuario del token y responder 201 con su
estado. SHALL exigir un token de usuario. El usuario SHALL tomarse del token y MUST NOT aceptarse en el cuerpo.

#### Scenario: Pedido aceptado
- **GIVEN** un usuario con sesión, sin `event_owner` y sin un trámite en curso
- **WHEN** pide el rol
- **THEN** se responde 201 con el trámite y catalog le pide a identity la aprobación de `event_owner` para ese usuario

#### Scenario: Sin token
- **WHEN** se pide el rol sin token
- **THEN** se responde 401 y no se crea nada

#### Scenario: Token de servicio
- **WHEN** un servicio pide el rol con su token
- **THEN** se responde 403 y no se crea nada

#### Scenario: Usuario en el cuerpo
- **WHEN** el cuerpo incluye `user_id`
- **THEN** se responde 422 y no se crea nada

#### Scenario: Ya es event owner
- **GIVEN** un usuario con `event_owner` en su token
- **WHEN** pide el rol
- **THEN** se responde 409 y no se crea nada

### Requirement: Un trámite en curso por usuario
SHALL existir como máximo un trámite en curso (`por_enviar` o `pendiente`) por usuario, garantizado por la
base. Pedir el rol con uno en curso SHALL responder 409. Después de un trámite terminado SHALL poder pedirse
otro, y los anteriores SHALL conservarse.

#### Scenario: Pedido repetido
- **GIVEN** un usuario con un trámite `pendiente`
- **WHEN** pide el rol otra vez
- **THEN** se responde 409 y el trámite no cambia

#### Scenario: Pedidos simultáneos
- **WHEN** llegan a la vez dos pedidos del mismo usuario
- **THEN** uno responde 201, el otro 409, y queda un solo trámite y una sola solicitud en identity

#### Scenario: Pedido después de un rechazo
- **GIVEN** un usuario con un trámite `rechazado`
- **WHEN** pide el rol
- **THEN** se responde 201 con un trámite nuevo

### Requirement: Condiciones del rol
Antes de crear el trámite SHALL evaluarse las condiciones que catalog define para el rol. Si alguna no se
cumple, SHALL responder 409 con los motivos, sin crear el trámite ni llamar a identity. Sin condiciones
definidas, todo usuario que puede pedir el rol las cumple.

#### Scenario: Condición incumplida
- **GIVEN** una condición que el usuario no cumple
- **WHEN** pide el rol
- **THEN** se responde 409 con el motivo e identity no recibe ninguna solicitud

#### Scenario: Sin condiciones definidas
- **WHEN** un usuario sin el rol lo pide
- **THEN** se responde 201

### Requirement: Solicitud enviada a identity
La solicitud a identity SHALL llevar el usuario, el rol `event_owner`, un resumen fijo, el link a
`/admin/owner-applications/{id}` y el id del trámite como referencia. MUST NOT llevar datos personales.

#### Scenario: Contenido
- **GIVEN** un trámite recién creado
- **WHEN** catalog lo envía
- **THEN** identity recibe la solicitud con esos campos y el trámite pasa a `pendiente`

#### Scenario: Envío repetido
- **GIVEN** identity recibió la solicitud y la respuesta se perdió
- **WHEN** catalog la envía otra vez
- **THEN** en identity hay una sola solicitud y el trámite pasa a `pendiente`

### Requirement: Identity no disponible
El pedido SHALL aceptarse aunque identity no responda: el trámite SHALL quedar `por_enviar` y enviarse
cuando identity vuelva, sin intervención. Un rechazo definitivo de identity (usuario inexistente, cuenta
inactiva o rol ya asignado) SHALL dejarlo `fallido`.

#### Scenario: Identity caída
- **GIVEN** un usuario con un token vigente e identity detenida
- **WHEN** pide el rol
- **THEN** se responde 201 con el trámite `por_enviar`

#### Scenario: Identity vuelve
- **GIVEN** un trámite `por_enviar`
- **WHEN** identity vuelve a responder
- **THEN** el trámite pasa a `pendiente` sin que el usuario haga nada

#### Scenario: Rol asignado mientras tanto
- **GIVEN** un trámite `por_enviar` de un usuario al que un administrador ya le asignó el rol
- **WHEN** catalog lo envía
- **THEN** el trámite queda `fallido` y el usuario puede consultarlo

#### Scenario: Catalog sin permiso para pedir el rol
- **GIVEN** identity responde 403
- **WHEN** catalog envía un trámite
- **THEN** el trámite sigue `por_enviar`, se registra un error y se reintenta más tarde

### Requirement: Decisión de identity
El trámite SHALL pasar a `aprobado`, `rechazado` o `cancelado` según los eventos de
`identity:events:solicitud_rol` de las solicitudes de catalog por `event_owner`. Un evento repetido, ajeno o
desconocido MUST NOT cambiar nada. Un trámite terminado MUST NOT cambiar de estado.

#### Scenario: Aprobación
- **GIVEN** un trámite `pendiente`
- **WHEN** un administrador aprueba la solicitud en identity
- **THEN** el trámite pasa a `aprobado` con la fecha de la decisión

#### Scenario: Rechazo
- **GIVEN** un trámite `pendiente`
- **WHEN** un administrador la rechaza
- **THEN** el trámite pasa a `rechazado`

#### Scenario: Evento repetido
- **WHEN** llega dos veces el mismo evento de aprobación
- **THEN** el trámite se actualiza una sola vez

#### Scenario: Evento de otro servicio o rol
- **WHEN** llega una aprobación de otro servicio o de otro rol
- **THEN** ningún trámite cambia

#### Scenario: Decisión antes que la respuesta
- **GIVEN** un trámite `por_enviar` cuya respuesta de identity todavía no llegó
- **WHEN** llega su evento de aprobación
- **THEN** el trámite queda `aprobado`, y la respuesta posterior no lo devuelve a `pendiente`

### Requirement: Eventos perdidos
Un trámite `pendiente` sin novedades por más del intervalo configurado SHALL consultarse en identity y tomar
el estado de su solicitud.

#### Scenario: Evento que no llegó
- **GIVEN** una solicitud aprobada cuyo evento se perdió
- **WHEN** pasa el intervalo de consulta
- **THEN** el trámite pasa a `aprobado`

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** un usuario pide el rol
- **THEN** se responde 201, y la decisión se aplica por consulta o cuando Redis vuelve

### Requirement: Consulta del trámite propio
`GET /api/v1/owner/application` SHALL responder el último trámite del usuario del token, o 404 si no tiene.
SHALL exigir un token de usuario y MUST NOT mostrar trámites ajenos.

#### Scenario: Con trámite
- **GIVEN** un usuario con un trámite rechazado y uno pendiente más nuevo
- **WHEN** lo consulta
- **THEN** se responde 200 con el pendiente

#### Scenario: Sin trámite
- **WHEN** lo consulta un usuario que nunca pidió el rol
- **THEN** se responde 404

#### Scenario: Sin token
- **WHEN** se consulta sin token
- **THEN** se responde 401

### Requirement: Detalle para administradores
`GET /api/v1/admin/owner-applications/{id}` SHALL responder el trámite a un usuario con `admin`,
`identity:admin` o `catalog:admin`, 403 al resto y 404 si no existe. Catalog MUST NOT decidir el trámite.

#### Scenario: Administrador
- **WHEN** un `identity:admin` consulta un trámite
- **THEN** se responde 200 con usuario, estado y fechas

#### Scenario: Otro usuario
- **WHEN** lo consulta el propio usuario del trámite, sin esos roles
- **THEN** se responde 403

#### Scenario: Inexistente
- **WHEN** un admin consulta un id que no existe
- **THEN** se responde 404

### Requirement: Página del trámite
`/owner/application` SHALL exigir una sesión y mostrar el estado del trámite o, si el usuario puede pedirlo, el
botón para hacerlo. Aprobado y sin el rol en la sesión, SHALL ofrecer renovarla.

#### Scenario: Pedir el rol
- **GIVEN** un cliente sin trámite
- **WHEN** abre la página y presiona "Quiero ser organizador"
- **THEN** ve que su pedido está en revisión

#### Scenario: Aprobado
- **GIVEN** un trámite aprobado y una sesión anterior a la aprobación
- **WHEN** el usuario renueva la sesión desde la página
- **THEN** su sesión tiene `event_owner`

#### Scenario: Condición incumplida
- **WHEN** el pedido se rechaza por una condición
- **THEN** la página muestra los motivos y no crea el trámite

#### Scenario: Sin sesión
- **WHEN** un visitante abre la página
- **THEN** se lo redirige a iniciar sesión y vuelve a ella

### Requirement: Página del detalle
`/admin/owner-applications/{id}` SHALL mostrar el trámite a un `admin`, `identity:admin` o `catalog:admin`,
con un link a las solicitudes de identity, donde se decide.

#### Scenario: Desde la solicitud
- **GIVEN** un admin en el detalle de una solicitud en identity
- **WHEN** abre el trámite en catalog
- **THEN** ve el usuario, el estado y las fechas, y el link para volver a decidir

#### Scenario: Sin permiso
- **WHEN** un `customer` abre la página
- **THEN** ve el aviso de acceso no autorizado y ningún dato del trámite

### Requirement: Link en el encabezado
El encabezado de `/events` SHALL mostrar "Quiero ser organizador", con destino `/owner/application`, a un
usuario con sesión y sin `event_owner`.

#### Scenario: Cliente
- **WHEN** un `customer` abre `/events`
- **THEN** ve el link en el encabezado y no en el menú de usuario

#### Scenario: Event owner o visitante
- **WHEN** abre `/events` un `event_owner` o un visitante
- **THEN** no ve el link
