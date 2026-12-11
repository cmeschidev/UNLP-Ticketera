# Spec Delta

## MODIFIED Requirements

### Requirement: Plantillas del sistema precargadas
Al migrar, la base SHALL quedar con las plantillas `cortesia-emitida`, `completar-registro`,
`verificacion-email` y `compra-confirmada` marcadas como del sistema, con el contenido que tenían en
el código. `completar-registro` suma una variante `sms`. La carga MUST ser idempotente y MUST NOT
pisar cambios del admin.

#### Scenario: Base nueva
- **GIVEN** una base sin migrar
- **WHEN** el servicio arranca y aplica las migraciones
- **THEN** existen las cuatro plantillas del sistema en la versión 1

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

## ADDED Requirements

### Requirement: Plantilla de verificación de email
La plantilla del sistema `verificacion-email` SHALL tener solo variante `email` y declarar las
variables `codigo` (requerida y secreta), `vigencia_minutos` (requerida) y `nombre` (opcional). El
mail SHALL mostrar el código y cuántos minutos vale, y aclarar que se ignore si la persona no está
comprando.

#### Scenario: Envío del código
- **GIVEN** un token de servicio con el rol `notifications:send`
- **WHEN** pide `verificacion-email` por canal `email` a `ana@example.com` con `codigo` `482913`, `vigencia_minutos` `10` y `nombre` `Ana`
- **THEN** responde 202, y el mail que llega a la bandeja saluda a Ana, muestra `482913` y dice que vale 10 minutos

#### Scenario: Código fuera del registro
- **GIVEN** un envío de `verificacion-email` con `codigo` `482913`
- **WHEN** se consulta el registro del envío por la API o en la base
- **THEN** `482913` no aparece en ningún campo y `codigo` figura como redactado

#### Scenario: Sin código
- **WHEN** se pide `verificacion-email` sin el parámetro `codigo`
- **THEN** responde 422 nombrando `codigo`, sin encolar nada

#### Scenario: Pedido por SMS
- **WHEN** se pide `verificacion-email` por canal `sms`
- **THEN** responde 422 indicando que la plantilla no tiene variante para el canal

### Requirement: Plantilla de compra confirmada
La plantilla del sistema `compra-confirmada` SHALL tener variantes `email` y `sms` y declarar
`evento_nombre`, `inicio_evento`, `cantidad_entradas` y `link` (secreta), requeridas, y `nombre`,
`entradas` (lista de objetos con `sector` y `asiento` opcional) y `codigo_compra` (secreta),
opcionales. El código de compra SHALL mostrarse solo cuando viene.

#### Scenario: Compra de un comprador invitado
- **GIVEN** un token de servicio con el rol `notifications:send`
- **WHEN** pide `compra-confirmada` por `email` con `evento_nombre` "Recital X", `inicio_evento` "sáb 21/12 21:00", `cantidad_entradas` 2, dos `entradas`, `link` y `codigo_compra` `K7QF-M2XP-9R`
- **THEN** el mail muestra el evento, la fecha, las dos entradas con su sector y asiento, el código `K7QF-M2XP-9R` y un botón al `link`

#### Scenario: Compra de un cliente con cuenta
- **WHEN** se pide `compra-confirmada` por `email` sin `codigo_compra`
- **THEN** el mail muestra el evento, las entradas y el link, y no incluye ninguna línea de código de compra

#### Scenario: SMS de la compra
- **WHEN** se pide `compra-confirmada` por `sms` a `+5492215550101` con `codigo_compra` y `link`
- **THEN** el SMS que llega a la bandeja del gateway simulado empieza con `tiketeAR: `, nombra el evento, incluye el código y el link, y no supera los 480 caracteres

#### Scenario: Secretos fuera del registro
- **GIVEN** un envío de `compra-confirmada` con `link` y `codigo_compra`
- **WHEN** se consulta el registro del envío por la API o en la base
- **THEN** ni el link ni el código aparecen en ningún campo, y los dos figuran como redactados

#### Scenario: Reintento con la misma clave
- **GIVEN** un envío de `compra-confirmada` aceptado con la `Idempotency-Key` `orden-123-email`
- **WHEN** el mismo cliente repite el pedido con esa clave y el mismo cuerpo
- **THEN** responde 202 con el mismo `envio_id` y llega un solo mail

#### Scenario: Falta un dato requerido
- **WHEN** se pide `compra-confirmada` sin `link`
- **THEN** responde 422 nombrando `link`, sin encolar nada
