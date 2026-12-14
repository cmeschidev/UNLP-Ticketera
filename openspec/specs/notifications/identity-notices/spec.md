# notifications/identity-notices Specification

## Purpose
Avisos por email que notifications manda al reaccionar a los eventos de identity: bienvenida al registrarse,
contraseña restablecida, solicitudes de rol (a los admins y a quien la pidió), cambios de rol hechos por un
admin y estado de la cuenta, con los roles nombrados de forma legible.

## Requirements

### Requirement: Bienvenida al registrarse
`UsuarioRegistrado` (versión 1) con `origen` `registro` SHALL generar un aviso `bienvenida` para su
`user_id`, con el `nombre` del evento y el link a `/events` de catalog. Con `origen` `sistema`, o sin
`origen`, MUST NOT generar aviso.

#### Scenario: Persona que se registra
- **GIVEN** un `UsuarioRegistrado` con `user_id`, `nombre` `Ana` y `origen` `registro`
- **WHEN** se procesa
- **THEN** se registra una notificación `bienvenida` para ese `user_id`, y el mail entregado saluda a `Ana` y enlaza a `/events`

#### Scenario: Usuario creado por el sistema
- **WHEN** se procesa un `UsuarioRegistrado` con `origen` `sistema`
- **THEN** se confirma sin notificación

#### Scenario: Evento anterior al campo origen
- **WHEN** se procesa un `UsuarioRegistrado` sin `origen`
- **THEN** se confirma sin notificación, como si fuera del sistema

#### Scenario: Plantilla desactivada
- **GIVEN** un admin desactivó la plantilla `bienvenida`
- **WHEN** se procesa un `UsuarioRegistrado` con `origen` `registro`
- **THEN** se confirma sin notificación y el log registra `plantilla_inactiva` con el nombre de la plantilla

### Requirement: Aviso de contraseña restablecida
`ContrasenaRestablecida` (versión 1) SHALL generar un aviso `contrasena-restablecida` para su
`user_id`, que dice que se cerraron todas las sesiones, que indica hablar con un admin si no fue la
persona y que enlaza al login de identity.

#### Scenario: Contraseña cambiada
- **WHEN** se procesa un `ContrasenaRestablecida` con un `user_id`
- **THEN** se registra una notificación `contrasena-restablecida` para ese `user_id` y el mail entregado enlaza al login

### Requirement: Aviso a los admins de una solicitud de rol
`SolicitudRolCreada` (versión 1) SHALL generar un aviso `solicitud-rol-nueva` por cada contacto que
devuelve identity en `GET /api/v1/users/contacts?role=admin`, con el nombre y el email de quien pide,
el rol legible, el servicio y el link a `/admin/solicitudes` de identity. Con la lista vacía MUST NOT
generar avisos y SHALL registrar un warning.

#### Scenario: Dos admins
- **GIVEN** identity devuelve dos admins activos
- **WHEN** se procesa un `SolicitudRolCreada` de `event_owner` pedido por `catalog` para `Ana`
- **THEN** se registran dos notificaciones `solicitud-rol-nueva`, una por admin, y cada mail menciona a `Ana`, su email, "organizador de eventos" y `catalog`

#### Scenario: Sin admins
- **GIVEN** identity devuelve la lista vacía
- **WHEN** se procesa un `SolicitudRolCreada`
- **THEN** se confirma sin notificaciones y el log registra un warning

#### Scenario: Evento repetido
- **GIVEN** un `SolicitudRolCreada` ya procesado con dos admins
- **WHEN** llega otra vez el mismo `event_id`
- **THEN** no se crea ninguna notificación más

### Requirement: Datos de una solicitud no disponibles
Si identity no responde al pedir los admins o el contacto de quien pide, el mensaje de
`SolicitudRolCreada` MUST NOT confirmarse, para que se reprocese más tarde. Si quien pide no existe
(404), SHALL confirmarse sin avisos y registrar el motivo en el log.

#### Scenario: Identity caído
- **GIVEN** identity no responde
- **WHEN** se procesa un `SolicitudRolCreada`
- **THEN** no se registra ninguna notificación, el mensaje queda pendiente y, cuando identity vuelve, se reprocesa y se avisa a los admins

#### Scenario: Quien pide no existe
- **GIVEN** identity responde 404 al contacto de quien pide
- **WHEN** se procesa un `SolicitudRolCreada`
- **THEN** se confirma sin notificaciones y el log registra `evento_invalido` con el motivo

### Requirement: Resultado de una solicitud de rol
`SolicitudRolAprobada` (versión 1) SHALL generar un aviso `solicitud-rol-aprobada` para su `user_id`,
con el rol legible, la indicación de volver a iniciar sesión y el link al login.
`SolicitudRolRechazada` (versión 1) SHALL generar un aviso `solicitud-rol-rechazada`, con el rol
legible y sin motivo. `SolicitudRolCancelada` MUST NOT generar aviso.

#### Scenario: Solicitud aprobada
- **WHEN** se procesa un `SolicitudRolAprobada` de `event_owner`
- **THEN** se registra una notificación `solicitud-rol-aprobada` para el `user_id` de la solicitud, y el mail dice "organizador de eventos" y pide volver a iniciar sesión

#### Scenario: Solicitud rechazada
- **WHEN** se procesa un `SolicitudRolRechazada` de `event_owner`
- **THEN** se registra una notificación `solicitud-rol-rechazada` para el `user_id` de la solicitud

#### Scenario: Solicitud cancelada
- **WHEN** se procesa un `SolicitudRolCancelada`
- **THEN** se confirma sin notificación

### Requirement: Cambios de rol hechos por un admin
`RolAsignado` (versión 1) sin `solicitud_id` SHALL generar un aviso `rol-actualizado` con `accion`
`asignado` y el rol legible. `RolRevocado` (versión 1) sin `solicitud_id` y con un rol distinto de
`customer` SHALL generar `rol-actualizado` con `accion` `revocado`. Los que traen `solicitud_id` y la
revocación de `customer` MUST NOT generar aviso.

#### Scenario: Asignación directa
- **WHEN** se procesa un `RolAsignado` de `event_owner` sin `solicitud_id`
- **THEN** se registra una notificación `rol-actualizado` con `accion` `asignado`, y el mail dice que ahora tiene el rol "organizador de eventos"

#### Scenario: Revocación directa
- **WHEN** se procesa un `RolRevocado` de `event_owner` sin `solicitud_id`
- **THEN** se registra una notificación `rol-actualizado` con `accion` `revocado`

#### Scenario: Aprobación de una solicitud
- **GIVEN** la aprobación de una solicitud publica `RolAsignado` de `event_owner`, `RolRevocado` de `customer`, ambos con `solicitud_id`, y `SolicitudRolAprobada`
- **WHEN** se procesan los tres
- **THEN** solo `SolicitudRolAprobada` genera una notificación

#### Scenario: Revocación de customer sin solicitud
- **WHEN** se procesa un `RolRevocado` de `customer` sin `solicitud_id`
- **THEN** se confirma sin notificación

### Requirement: Aviso del estado de la cuenta
`UsuarioDesactivado` y `UsuarioReactivado` (versión 1) SHALL generar un aviso `cuenta-estado` para su
`user_id`, con `estado` `desactivada` o `reactivada`. El de reactivación SHALL enlazar al login.

#### Scenario: Cuenta desactivada
- **WHEN** se procesa un `UsuarioDesactivado`
- **THEN** se registra una notificación `cuenta-estado` con `estado` `desactivada` y se entrega aunque la cuenta esté desactivada

#### Scenario: Cuenta reactivada
- **WHEN** se procesa un `UsuarioReactivado`
- **THEN** se registra una notificación `cuenta-estado` con `estado` `reactivada` y el mail enlaza al login

### Requirement: Nombres legibles de los roles
Los avisos SHALL mostrar los roles con un nombre legible: `admin` → "administrador", `event_owner` →
"organizador de eventos", `customer` → "cliente" e `identity:admin` → "administrador de usuarios". Un
rol que no está en la tabla SHALL mostrarse tal cual.

#### Scenario: Rol conocido
- **WHEN** se genera un aviso de `event_owner`
- **THEN** el parámetro `rol` es "organizador de eventos"

#### Scenario: Rol desconocido
- **WHEN** se genera un aviso de `catalog:reader`
- **THEN** el parámetro `rol` es `catalog:reader`

### Requirement: Datos incompletos o versión nueva de un evento de identity
Un evento de identity con regla al que le falta `user_id` (o `rol` en los eventos de roles y
solicitudes) SHALL confirmarse sin notificación y registrar `evento_invalido`. Una versión distinta de
la 1 SHALL confirmarse sin notificación y registrar `version_no_soportada`.

#### Scenario: Sin user_id
- **WHEN** llega un `RolAsignado` sin `user_id`
- **THEN** se confirma sin notificación y el log registra `evento_invalido`

#### Scenario: Versión 2
- **WHEN** llega un `UsuarioRegistrado` con `version` 2
- **THEN** se confirma sin notificación y el log registra `version_no_soportada`
