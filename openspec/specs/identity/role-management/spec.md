# identity/role-management Specification

## Purpose

Define los roles de la Ticketera, quién puede asignarlos o revocarlos, cómo se reflejan en los
tokens y qué eventos publica identity al cambiarlos, siendo identity el único servicio que
administra roles.

## Requirements

### Requirement: Roles válidos
Un rol SHALL ser uno de los roles de negocio (`admin`, `event_owner` o `customer`) o un permiso
con prefijo de servicio, de la forma `<servicio>:<rol>` (minúsculas, dígitos y guion bajo). Un
usuario SHALL poder tener varios roles a la vez, sin repetidos.

#### Scenario: Rol desconocido
- **WHEN** un admin intenta asignar el rol `superuser`
- **THEN** se responde 422 y los roles del usuario no cambian

#### Scenario: Permiso con prefijo de servicio
- **WHEN** un admin asigna el rol `catalog:moderator`
- **THEN** la asignación se acepta

### Requirement: Asignación de roles
`PUT /api/v1/users/{id}/roles/{rol}` SHALL agregar el rol al usuario y responder 200 con la
cuenta actualizada. SHALL exigir el rol `admin` o, dentro de sus límites, `identity:admin`, y SHALL
ser idempotente: asignar un rol que el usuario ya tiene responde 200 sin cambios. Si hay una
solicitud pendiente de ese rol, SHALL cerrarla como aprobada en la misma transacción. Asignar `admin` o
`event_owner` SHALL quitar `customer` (ver "Roles de negocio excluyentes").

#### Scenario: Promover a event owner
- **GIVEN** un usuario con rol `customer`
- **WHEN** un admin envía `PUT /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200 con el rol `event_owner`, sin `customer`, y se publican `RolAsignado` y
  `RolRevocado` de `customer`

#### Scenario: Asignación repetida
- **GIVEN** un usuario que ya tiene `event_owner`
- **WHEN** un admin repite `PUT /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200, el rol aparece una sola vez y no se publica otro evento

#### Scenario: Asignaciones concurrentes
- **WHEN** llegan a la vez dos `PUT /api/v1/users/{id}/roles/event_owner` para el mismo usuario
- **THEN** los dos responden 200, el usuario tiene el rol una sola vez y se publica un único `RolAsignado`

#### Scenario: Asignación a un usuario inexistente
- **WHEN** un admin asigna un rol a un id que no existe
- **THEN** se responde 404

#### Scenario: Asignación sin rol admin
- **WHEN** un usuario con rol `event_owner` envía `PUT /api/v1/users/{id}/roles/admin`
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Asignación con una solicitud pendiente
- **GIVEN** un usuario con una solicitud pendiente de `event_owner`
- **WHEN** un admin le asigna `event_owner` directamente
- **THEN** se responde 200, la solicitud queda `aprobada` por ese admin y se publican `RolAsignado` y `SolicitudRolAprobada`

#### Scenario: Asignación sin solicitud
- **GIVEN** un usuario sin solicitudes
- **WHEN** un admin le asigna `event_owner`
- **THEN** se responde 200 y no se crea ninguna solicitud

#### Scenario: Asignación y aprobación a la vez
- **WHEN** un admin asigna el rol y otro aprueba a la vez la solicitud pendiente de ese rol
- **THEN** el usuario tiene el rol una sola vez, la solicitud queda `aprobada` y se publica un único `RolAsignado` y un único `SolicitudRolAprobada`

### Requirement: Revocación de roles
`DELETE /api/v1/users/{id}/roles/{rol}` SHALL quitar el rol y responder 200 con la cuenta
actualizada. SHALL exigir el rol `admin` o, dentro de sus límites, `identity:admin`, y
SHALL ser idempotente. Un admin MUST NOT poder quitarse a sí mismo el rol `admin`. Revocar un rol
MUST NOT modificar las solicitudes de ese rol. Revocar el último de `admin` y `event_owner` SHALL devolver
`customer`. Revocar `customer` SHALL responder 409 (ver "Rol de negocio mínimo").

#### Scenario: Revocar event owner
- **GIVEN** un usuario con solo `event_owner`
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/event_owner`
- **THEN** se responde 200 con rol `customer` y se publican `RolRevocado` y `RolAsignado` de `customer`

#### Scenario: Revocar un rol que no tiene
- **WHEN** un admin revoca `event_owner` a un usuario que no lo tiene
- **THEN** se responde 200 sin cambios y no se publica ningún evento

#### Scenario: Admin se quita su propio rol admin
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/admin` con su propio id
- **THEN** se responde 409 y conserva el rol `admin`

#### Scenario: Revocar un rol que se aprobó
- **GIVEN** un usuario con `event_owner` por una solicitud aprobada
- **WHEN** un admin le revoca `event_owner`
- **THEN** se responde 200 y la solicitud sigue `aprobada`

### Requirement: Roles reflejados en los tokens
Los tokens emitidos después de un cambio de roles SHALL incluir los roles actuales. Un access
token emitido antes del cambio SHALL seguir con los roles anteriores hasta que vence (15 minutos
como máximo).

#### Scenario: Rol revocado con sesión abierta
- **GIVEN** un usuario con `event_owner` y un access token vigente
- **WHEN** un admin le revoca `event_owner` y el usuario renueva su sesión
- **THEN** el access token nuevo no incluye `event_owner`

### Requirement: Eventos de cambios de usuarios
Identity SHALL publicar en el stream de Redis `identity.usuario` `UsuarioRegistrado`, `RolAsignado`,
`RolRevocado`, `UsuarioDesactivado`, `UsuarioReactivado` y `ContrasenaRestablecida`, guardados en la misma
transacción que el cambio (outbox), con un tope aproximado de 10.000 mensajes en el stream. El payload
SHALL tener `event_id`, `event_type`, `version`, `occurred_at`, `request_id` y los datos del cambio, sin
email ni datos de credenciales.

#### Scenario: Evento de un rol asignado
- **WHEN** un admin asigna `event_owner` a un usuario sin solicitudes pendientes
- **THEN** se publica `RolAsignado` (versión 1) en `identity.usuario` con `user_id`, `rol`, `asignado_por` y el `request_id` del request, sin `solicitud_id`

#### Scenario: Evento de un registro
- **WHEN** una persona se registra
- **THEN** se publica `UsuarioRegistrado` con `user_id`, `nombre`, `roles` y `origen` `registro`, sin el email ni la contraseña

#### Scenario: Contraseña restablecida
- **WHEN** una persona restablece su contraseña
- **THEN** se publica `ContrasenaRestablecida` (versión 1) en `identity.usuario` con solo el `user_id` en los datos

#### Scenario: Cambio que falla
- **GIVEN** la transacción de una asignación de rol falla al confirmarse
- **WHEN** termina el request
- **THEN** el rol no cambia y no se publica ningún evento

#### Scenario: Redis caído al confirmar
- **GIVEN** Redis no responde
- **WHEN** un admin asigna un rol
- **THEN** la asignación responde 200 y el evento se publica cuando Redis vuelve a estar disponible

#### Scenario: Evento pendiente al desplegar
- **GIVEN** un `RolAsignado` registrado en el outbox con el stream `identity:events:usuario` y todavía sin publicar
- **WHEN** se migra la base y el relay lo publica
- **THEN** sale por `identity.usuario`

### Requirement: Origen y solicitud en los eventos de usuarios
`UsuarioRegistrado` SHALL llevar `origen`: `registro` cuando la cuenta la crea la persona y `sistema`
cuando la crea identity al arrancar (admin inicial y usuarios demo). `RolAsignado` y `RolRevocado` SHALL
llevar `solicitud_id` cuando el cambio cierra una solicitud de rol (su aprobación, o la asignación
directa del rol pedido), incluido el `customer` que se quita, y SHALL NOT llevarlo en los demás cambios.
Los dos campos son aditivos y los eventos siguen en la versión 1.

#### Scenario: Registro hecho por el sistema
- **WHEN** identity crea el admin inicial o un usuario demo al arrancar
- **THEN** su `UsuarioRegistrado` tiene `origen` `sistema`

#### Scenario: Roles que cierran una solicitud
- **GIVEN** un usuario `customer` con una solicitud pendiente de `event_owner`
- **WHEN** un admin la aprueba, o le asigna `event_owner` directamente
- **THEN** `RolAsignado` de `event_owner` y `RolRevocado` de `customer` llevan el `solicitud_id` de esa solicitud

### Requirement: Límites de identity:admin sobre los roles
Un `identity:admin` que no es `admin` SHALL poder asignar y quitar roles comunes, también en su propia
cuenta. MUST NOT asignar ni quitar `admin` ni ningún `<servicio>:admin`, ni modificar los roles de cuentas
ajenas que tienen `admin` o `identity:admin`: SHALL responder 403 sin cambios. Un rol común es el que no es
`admin` ni termina en `:admin`.

#### Scenario: Rol común
- **WHEN** un `identity:admin` asigna `event_owner` o `catalog:moderator` a un `customer`
- **THEN** se responde 200 y el usuario tiene el rol

#### Scenario: Intento de crear un admin
- **WHEN** un `identity:admin` asigna `admin` a cualquier cuenta, incluida la propia
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Intento de administrar otro servicio
- **WHEN** un `identity:admin` se asigna `payments:admin`, o se lo asigna a otra cuenta
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Intento de crear otro administrador de identity
- **WHEN** un `identity:admin` asigna `identity:admin` a otra cuenta
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Cuenta de un admin
- **WHEN** un `identity:admin` asigna o quita cualquier rol a una cuenta con `admin`
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Cuenta de otro administrador de identity
- **WHEN** un `identity:admin` asigna o quita un rol común a otra cuenta con `identity:admin`
- **THEN** se responde 403 y los roles no cambian

#### Scenario: Cuenta propia
- **WHEN** un `identity:admin` se asigna `event_owner`
- **THEN** se responde 200 y tiene el rol

#### Scenario: Administrador de otro servicio
- **WHEN** un usuario con `payments:admin` y sin `admin` ni `identity:admin` asigna un rol
- **THEN** se responde 403

#### Scenario: Admin con los dos roles
- **WHEN** un usuario con `admin` e `identity:admin` asigna `payments:admin`
- **THEN** se responde 200

### Requirement: Administración de roles en la interfaz
`/admin/usuarios` SHALL permitir, a un `admin` o `identity:admin`, quitar cada uno de los roles de un usuario
salvo `customer` y asignarle cualquier rol válido desde un popup, mostrando solo las acciones que el
actor puede hacer. En el popup se elige el servicio y se escribe el nombre del rol o, para toda la
plataforma, se elige entre los roles de negocio que la cuenta no tiene y el actor puede asignar.

#### Scenario: Asignar un permiso de servicio
- **WHEN** un admin presiona "Asignar rol" en un usuario, elige `catalog`, escribe `moderator` y confirma
- **THEN** el usuario tiene `catalog:moderator`, el popup se cierra y la tabla se actualiza

#### Scenario: Asignar un rol de negocio
- **GIVEN** un usuario con `customer`
- **WHEN** un `identity:admin` abre el popup para toda la plataforma
- **THEN** puede elegir `event_owner`, y no `customer` ni `admin`

#### Scenario: Sin quitar customer
- **GIVEN** un usuario con `customer` y `catalog:moderator`
- **WHEN** un admin ve su fila
- **THEN** `catalog:moderator` tiene la acción "Quitar" y `customer` no

#### Scenario: Rol inválido
- **WHEN** un administrador confirma un rol inválido o que no puede asignar
- **THEN** el popup sigue abierto con el motivo y los roles no cambian

#### Scenario: Acciones según el actor
- **WHEN** un `identity:admin` ve la cuenta de un `admin`
- **THEN** no tiene acciones sobre ella, y en todas las cuentas ve el estado como etiqueta, sin botón

### Requirement: Estado y solicitudes en la página de usuarios
En `/admin/usuarios` el estado de cada cuenta SHALL ser un botón que la activa o la desactiva para quien
puede hacerlo, y una etiqueta para el resto. La página SHALL mostrar junto a los filtros un link a las
solicitudes con la cantidad de pendientes.

#### Scenario: Desactivar desde el estado
- **WHEN** un admin presiona "Desactivar" en el estado de una cuenta activa
- **THEN** la cuenta queda inactiva y el botón pasa a ser "Activar"

#### Scenario: Contador
- **GIVEN** dos solicitudes pendientes
- **WHEN** un admin abre `/admin/usuarios`
- **THEN** ve el link a las solicitudes con un 2

### Requirement: Roles de negocio excluyentes
Una cuenta SHALL tener `customer` o alguno de `admin` y `event_owner`, nunca `customer` junto con
ellos. Al asignar `admin` o `event_owner`, identity SHALL quitar `customer` en la misma transacción.
Al revocar el último de `admin` y `event_owner`, SHALL devolver `customer`. Asignar `customer` a una
cuenta con `admin` o `event_owner` SHALL responder 409. Los roles `<servicio>:<permiso>` no cuentan
para esta regla.

#### Scenario: Asignar event owner a un cliente
- **GIVEN** un usuario con solo `customer`
- **WHEN** un admin le asigna `event_owner`
- **THEN** el usuario queda con `event_owner`, sin `customer`, y se publican `RolAsignado` de
  `event_owner` y `RolRevocado` de `customer`

#### Scenario: Asignar admin a un cliente
- **GIVEN** un usuario con solo `customer`
- **WHEN** un admin le asigna `admin`
- **THEN** el usuario queda con `admin`, sin `customer`

#### Scenario: Revocar el último rol excluyente
- **GIVEN** un usuario con solo `event_owner`
- **WHEN** un admin le revoca `event_owner`
- **THEN** el usuario queda con `customer` y se publican `RolRevocado` de `event_owner` y `RolAsignado`
  de `customer`

#### Scenario: Revocar uno de dos roles excluyentes
- **GIVEN** un usuario con `admin` y `event_owner`
- **WHEN** un admin le revoca `event_owner`
- **THEN** el usuario queda con `admin` y no recibe `customer`

#### Scenario: Asignar customer a un admin
- **GIVEN** un usuario con `admin`
- **WHEN** un admin le asigna `customer`
- **THEN** se responde 409 con un mensaje que explica que `customer` no se combina con `admin` ni
  `event_owner`, y los roles no cambian

#### Scenario: Roles de servicio
- **GIVEN** un usuario con `customer`
- **WHEN** un admin le asigna `catalog:admin`
- **THEN** el usuario queda con `customer` y `catalog:admin`

#### Scenario: Asignaciones concurrentes
- **WHEN** llegan a la vez la asignación de `event_owner` y la de `customer` para el mismo cliente
- **THEN** el usuario termina con `event_owner` y sin `customer`: la asignación de `customer` que se
  aplica después responde 409, y nunca quedan los dos roles

### Requirement: Normalización de las cuentas existentes
Una migración de la base de identity SHALL quitar `customer` a toda cuenta que tenga `admin` o
`event_owner`, y otra SHALL asignar `customer` a toda cuenta sin ningún rol de negocio, activa o
no. Ninguna de las dos SHALL publicar eventos, y SHALL poder ejecutarse más de una vez sin cambios
adicionales.

#### Scenario: Base con roles combinados
- **GIVEN** una base con el admin inicial con `admin` y `customer`, y un owner con `customer` y
  `event_owner`
- **WHEN** se aplican las migraciones
- **THEN** el admin queda con `admin` y el owner con `event_owner`, y los clientes no cambian

#### Scenario: Base con cuentas sin rol de negocio
- **GIVEN** una base con una cuenta activa sin roles, una desactivada sin roles y una con solo
  `catalog:moderator`
- **WHEN** se aplican las migraciones
- **THEN** las tres quedan con `customer`, la tercera conserva `catalog:moderator`, y no se publica
  ningún evento

#### Scenario: Migración repetida
- **WHEN** la migración se vuelve a ejecutar sobre una base ya normalizada
- **THEN** ningún rol cambia

### Requirement: Rol de negocio mínimo
Toda cuenta SHALL tener al menos un rol de negocio (`admin`, `event_owner` o `customer`); los roles
`<servicio>:<permiso>` no cuentan. Por eso `DELETE /api/v1/users/{id}/roles/customer` a una cuenta
que tiene `customer` SHALL responder 409 sin cambiar los roles ni publicar eventos: `customer` solo
se quita al asignar `admin` o `event_owner`. A una cuenta sin `customer`, SHALL responder 200 sin
cambios.

#### Scenario: Revocar customer
- **GIVEN** un usuario con `customer` y `catalog:moderator`
- **WHEN** un admin envía `DELETE /api/v1/users/{id}/roles/customer`
- **THEN** se responde 409 con un mensaje que explica que `customer` solo se quita al asignar
  `admin` o `event_owner`, los roles no cambian y no se publica ningún evento

#### Scenario: Revocar customer repetido
- **GIVEN** un usuario con solo `customer`
- **WHEN** un admin envía dos veces `DELETE /api/v1/users/{id}/roles/customer`
- **THEN** las dos responden 409 y el usuario sigue con `customer`

#### Scenario: Revocar customer a una cuenta sin customer
- **GIVEN** un usuario con solo `event_owner`
- **WHEN** un admin le revoca `customer`
- **THEN** se responde 200 sin cambios y no se publica ningún evento

#### Scenario: Revocación de customer y asignación de event owner a la vez
- **GIVEN** un usuario con solo `customer`
- **WHEN** llegan a la vez la revocación de `customer` y la asignación de `event_owner`
- **THEN** el usuario termina con `event_owner` y sin `customer`; la revocación responde 409 si se
  aplica antes, o 200 sin cambios si se aplica después, y el usuario nunca queda sin rol de negocio
