## MODIFIED Requirements

### Requirement: Plantillas del sistema precargadas
Al migrar, la base SHALL quedar con las plantillas `cortesia-emitida`, `completar-registro`,
`verificacion-email` y `compra-confirmada`, y las de identity (`bienvenida`, `recuperar-contrasena`,
`contrasena-restablecida`, `solicitud-rol-nueva`, `solicitud-rol-aprobada`, `solicitud-rol-rechazada`,
`rol-actualizado` y `cuenta-estado`), marcadas como del sistema. `completar-registro` suma una variante
`sms`. La carga MUST ser idempotente y MUST NOT pisar cambios del admin.

#### Scenario: Base nueva
- **GIVEN** una base sin migrar
- **WHEN** el servicio arranca y aplica las migraciones
- **THEN** existen las doce plantillas del sistema en la versión 1

#### Scenario: Plantilla del sistema ya modificada
- **GIVEN** `cortesia-emitida` modificada por un admin a la versión 3
- **WHEN** el servicio se reinicia
- **THEN** la plantilla conserva la versión 3 y su contenido

#### Scenario: Base migrada antes de las plantillas de compra
- **GIVEN** una base con `cortesia-emitida` y `completar-registro`, sin `verificacion-email` ni `compra-confirmada`
- **WHEN** el servicio arranca y aplica las migraciones
- **THEN** se agregan `verificacion-email` y `compra-confirmada` en la versión 1, y las otras dos plantillas no cambian

#### Scenario: Plantilla de compra con el mismo nombre creada por un admin
- **GIVEN** un admin ya creó una plantilla llamada `compra-confirmada`
- **WHEN** se aplican las migraciones
- **THEN** la plantilla del admin conserva su versión y su contenido

#### Scenario: Base migrada antes de las plantillas de identity
- **GIVEN** una base con las cuatro plantillas del sistema anteriores y sin las de identity
- **WHEN** el servicio arranca y aplica las migraciones
- **THEN** se agregan las ocho plantillas de identity en la versión 1 y las otras cuatro no cambian

#### Scenario: Plantilla de identity creada antes por un admin
- **GIVEN** un admin ya creó a mano una plantilla llamada `recuperar-contrasena`
- **WHEN** se aplican las migraciones
- **THEN** la plantilla del admin conserva su versión, su contenido y su marca de no ser del sistema

### Requirement: Desactivación de plantillas
`DELETE /api/v1/plantillas/{nombre}` SHALL desactivar la plantilla sin borrarla (responde 204), solo
para el rol `admin`. Una plantilla inactiva MUST NOT aceptar envíos nuevos. Las plantillas del
sistema que piden otros servicios por envío directo (`completar-registro`, `verificacion-email`,
`compra-confirmada` y `recuperar-contrasena`) MUST NOT desactivarse (409); las que solo usan las reglas
de eventos sí. `PUT` con `activa: true` SHALL reactivarla.

#### Scenario: Desactivar una plantilla
- **GIVEN** `recordatorio-evento` activa
- **WHEN** un admin la desactiva
- **THEN** responde 204 y un pedido de envío con esa plantilla responde 422 por plantilla inactiva

#### Scenario: Plantilla del sistema
- **WHEN** un admin intenta desactivar `completar-registro`
- **THEN** responde 409 y la plantilla sigue activa

#### Scenario: Aviso del sistema desactivable
- **WHEN** un admin desactiva `bienvenida`
- **THEN** responde 204 y los registros nuevos de personas se confirman sin aviso de bienvenida

#### Scenario: Plantilla de envío directo del sistema
- **WHEN** un admin intenta desactivar `recuperar-contrasena`
- **THEN** responde 409 y la plantilla sigue activa

## ADDED Requirements

### Requirement: Plantilla de recuperación de contraseña
La plantilla del sistema `recuperar-contrasena` SHALL tener solo variante `email` y declarar `link`
(requerida y secreta), `vigencia_minutos` (requerida) y `nombre` (opcional). El mail SHALL tener un
botón al link, decir cuántos minutos vale y pedir que se ignore si la persona no lo pidió.

#### Scenario: Envío del link
- **GIVEN** un token de servicio con el rol `notifications:send`
- **WHEN** pide `recuperar-contrasena` por `email` a `ana@example.com` con `link`, `vigencia_minutos` `30` y `nombre` `Ana`
- **THEN** responde 202, y el mail saluda a Ana, enlaza al link, dice que vale 30 minutos y que se ignore si no lo pidió

#### Scenario: Link fuera del registro
- **GIVEN** un envío de `recuperar-contrasena`
- **WHEN** se consulta el registro del envío por la API o en la base
- **THEN** el link no aparece en ningún campo y `link` figura como redactado

#### Scenario: Sin link
- **WHEN** se pide `recuperar-contrasena` sin `link`
- **THEN** responde 422 nombrando `link`, sin encolar nada

### Requirement: Plantillas de los avisos de cuenta
Las plantillas del sistema de los avisos de cuenta SHALL tener solo variante `email`, con estas
variables requeridas: `bienvenida` (`nombre`, `link_eventos`), `contrasena-restablecida`
(`link_login`), `solicitud-rol-aprobada` (`rol`, `link_login`), `solicitud-rol-rechazada` (`rol`),
`rol-actualizado` (`accion`, `rol`) y `cuenta-estado` (`estado`, `link_login`).

#### Scenario: Rol asignado o revocado
- **WHEN** se renderiza `rol-actualizado` con `accion` `asignado` y después con `revocado`, con `rol` "organizador de eventos"
- **THEN** el primer mail dice que ahora tiene el rol y el segundo que ya no lo tiene

#### Scenario: Cuenta desactivada o reactivada
- **WHEN** se renderiza `cuenta-estado` con `estado` `desactivada` y después con `reactivada`
- **THEN** el primer mail dice que la cuenta se desactivó, sin link, y el segundo que puede volver a iniciar sesión, con el link al login

### Requirement: Plantilla de solicitud de rol nueva
La plantilla del sistema `solicitud-rol-nueva` SHALL tener solo variante `email` y declarar como
requeridas `solicitante_nombre`, `solicitante_email` (secreta), `rol`, `servicio` y
`link_solicitudes`. El email de quien pide MUST NOT quedar legible en el registro de envíos.

#### Scenario: Aviso a un admin
- **WHEN** se entrega `solicitud-rol-nueva` con `solicitante_nombre` `Ana`, `solicitante_email` `ana@example.com`, `rol` "organizador de eventos", `servicio` `catalog` y el link
- **THEN** el mail menciona a Ana, su email, el rol y el servicio, y tiene un botón a la página de solicitudes

#### Scenario: Email de quien pide fuera del registro
- **GIVEN** un aviso `solicitud-rol-nueva` registrado
- **WHEN** se consulta el registro del envío por la API o en la base
- **THEN** `ana@example.com` no aparece en ningún campo y `solicitante_email` figura como redactado
