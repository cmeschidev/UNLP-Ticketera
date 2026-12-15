# notifications/templates Specification

## Purpose
Define las plantillas de notificaciones que el admin administra sin desplegar. Cada plantilla declara
sus variables, tiene una variante por canal (email y SMS) y se renderiza de forma segura con los
parámetros de cada envío.

## Requirements

### Requirement: Plantilla con variables y variantes por canal
Una plantilla SHALL tener un nombre único en kebab-case, una descripción, las variables que acepta
(cada una requerida u opcional, y secreta o no) y al menos una variante de canal:
- `email`, con asunto, cuerpo HTML y cuerpo de texto;
- `sms`, con texto.

Cada variante MUST usar solo variables declaradas. Una plantilla activa SHALL poder usarse en
cualquier canal para el que tenga variante.

#### Scenario: Plantilla con dos canales
- **GIVEN** la plantilla `completar-registro` con variante `email` y variante `sms`, y la variable secreta `link`
- **WHEN** se piden envíos de esa plantilla por `email` y por `sms`
- **THEN** cada envío usa la variante de su canal

#### Scenario: Canal sin variante
- **GIVEN** la plantilla `cortesia-emitida` solo con variante `email`
- **WHEN** se pide un envío de esa plantilla por `sms`
- **THEN** el pedido se rechaza con 422 indicando que la plantilla no tiene variante para el canal

### Requirement: Renderizado con parámetros
Al renderizar, cada variable SHALL reemplazarse por el valor que trae el diccionario de parámetros del
envío. Los valores pueden ser texto, números, booleanos, listas u objetos JSON. El cuerpo HTML MUST
escapar los valores y SHALL quedar dentro del layout común de tiketeAR. El texto y el SMS MUST NOT
escaparse. Un parámetro requerido ausente o un parámetro no declarado MUST rechazarse.

#### Scenario: Valor con HTML
- **GIVEN** una plantilla de email que muestra `nombre`
- **WHEN** se envía con `nombre` = `<b>Ana</b>`
- **THEN** el HTML muestra el texto literal `<b>Ana</b>` escapado, y el cuerpo de texto lo muestra sin cambios

#### Scenario: Lista en los parámetros
- **GIVEN** una plantilla que recorre la variable `entradas`
- **WHEN** se envía con `entradas` = una lista de tres objetos
- **THEN** el mensaje incluye las tres entradas

#### Scenario: Parámetro requerido ausente
- **WHEN** se pide un envío sin un parámetro que la plantilla declara requerido
- **THEN** el pedido se rechaza con 422 nombrando el parámetro faltante

#### Scenario: Parámetro no declarado
- **WHEN** se pide un envío con un parámetro que la plantilla no declara
- **THEN** el pedido se rechaza con 422 nombrando el parámetro desconocido

### Requirement: Renderizado seguro
Las plantillas SHALL renderizarse en un entorno restringido: una plantilla MUST NOT poder acceder a
atributos internos de Python, archivos, variables de entorno ni otros objetos que no sean sus
parámetros. Un SMS renderizado MUST NOT superar los 480 caracteres.

#### Scenario: Plantilla que intenta escapar del sandbox
- **WHEN** un admin guarda una plantilla que accede a `__class__` o a atributos internos
- **THEN** se rechaza con 422 por expresión no permitida, o el render falla sin exponer datos

#### Scenario: SMS demasiado largo
- **WHEN** se pide un SMS cuyo texto renderizado supera los 480 caracteres
- **THEN** el pedido se rechaza con 422 indicando el largo

### Requirement: Consulta de plantillas
`GET /api/v1/plantillas` SHALL listar las plantillas con nombre, descripción, canales, estado
(activa o no), si es del sistema y versión. `GET /api/v1/plantillas/{nombre}` SHALL devolver la
plantilla completa con sus variables y variantes. Ambos endpoints son solo para el rol `admin`.

#### Scenario: Admin lista las plantillas
- **GIVEN** un admin autenticado
- **WHEN** consulta `GET /api/v1/plantillas`
- **THEN** recibe 200 con `cortesia-emitida` y `completar-registro`, marcadas como del sistema

#### Scenario: Plantilla inexistente
- **WHEN** un admin consulta `GET /api/v1/plantillas/no-existe`
- **THEN** responde 404

#### Scenario: Usuario sin rol admin
- **WHEN** un `customer` o un token de servicio consulta `GET /api/v1/plantillas`
- **THEN** responde 403

### Requirement: Alta de plantillas
`POST /api/v1/plantillas` SHALL crear una plantilla activa en la versión 1 y responder 201, solo
para el rol `admin`. La plantilla MUST validarse antes de guardarse: nombre en kebab-case y único,
al menos una variante, sintaxis correcta y solo variables declaradas. Si no es válida responde 422;
si el nombre ya existe, 409.

#### Scenario: Alta de una plantilla de SMS
- **GIVEN** un admin autenticado
- **WHEN** crea `recordatorio-evento` con las variables `evento_nombre` y `inicio_evento` y una variante `sms`
- **THEN** responde 201 con la plantilla en la versión 1 y queda disponible para envíos por `sms`

#### Scenario: Variante con una variable no declarada
- **WHEN** un admin crea una plantilla cuyo HTML usa `{{ apellido }}` sin declararla
- **THEN** responde 422 nombrando `apellido`

#### Scenario: Sintaxis inválida
- **WHEN** un admin crea una plantilla con `{{ nombre` sin cerrar
- **THEN** responde 422 indicando la variante y el error de sintaxis

#### Scenario: Nombre repetido
- **WHEN** un admin crea una plantilla con un nombre que ya existe
- **THEN** responde 409

#### Scenario: Altas simultáneas con el mismo nombre
- **WHEN** llegan a la vez dos altas con el nombre `promo-verano`
- **THEN** una responde 201, la otra 409, y existe una sola plantilla con ese nombre

### Requirement: Modificación con control de versión
`PUT /api/v1/plantillas/{nombre}` SHALL reemplazar la descripción, las variables y las variantes,
solo para el rol `admin`. El cuerpo MUST incluir la `version` que el admin leyó. Si no coincide con
la actual responde 409; si coincide, guarda e incrementa la versión. Las validaciones del alta valen
también acá. En una plantilla del sistema MUST NOT quitarse variables ni variantes que usan las reglas.

#### Scenario: Modificación exitosa
- **GIVEN** `recordatorio-evento` en la versión 1
- **WHEN** un admin la modifica enviando `version` 1
- **THEN** responde 200 con la versión 2, y los envíos siguientes usan el texto nuevo

#### Scenario: Versión desactualizada
- **GIVEN** `recordatorio-evento` en la versión 2
- **WHEN** un admin envía una modificación con `version` 1
- **THEN** responde 409 sin cambiar la plantilla

#### Scenario: Modificaciones simultáneas
- **WHEN** dos admins modifican a la vez `recordatorio-evento` con la misma `version`
- **THEN** una responde 200 y la otra 409, y la versión sube una sola vez

#### Scenario: Plantilla del sistema sin la variante que usa una regla
- **WHEN** un admin modifica `cortesia-emitida` quitando su variante `email`
- **THEN** responde 409 porque la regla del evento `sales.cortesia.emitida` la usa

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

### Requirement: Vista previa
`POST /api/v1/plantillas/{nombre}/vista-previa` SHALL renderizar la variante del canal indicado con
los parámetros del cuerpo, sin encolar ni enviar nada, y devolver asunto, HTML y texto (email) o el
texto (SMS). Es solo para el rol `admin`. Con parámetros inválidos responde 422.

#### Scenario: Vista previa de un email
- **WHEN** un admin pide la vista previa de `cortesia-emitida` por `email` con sus tres parámetros
- **THEN** responde 200 con el asunto y el HTML renderizados, y no se registra ningún envío

#### Scenario: Vista previa con un parámetro faltante
- **WHEN** un admin pide la vista previa sin `link_registro`
- **THEN** responde 422 nombrando el parámetro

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

### Requirement: Logo de tiketeAR en los mails
El HTML de todo mail SHALL ir dentro del layout común de tiketeAR, con el logo de tiketeAR en el
encabezado. El logo MUST viajar como imagen PNG adjunta en línea en el mismo mail, sin depender de una
URL externa, y llevar `alt="tiketeAR"`. El texto de cada SMS SHALL empezar con `tiketeAR: `.

#### Scenario: Mail con el logo
- **GIVEN** el sistema levantado con `docker compose up`
- **WHEN** se entrega cualquier mail
- **THEN** en la bandeja de Mailpit el mail muestra el logo de tiketeAR en el encabezado, y el mensaje incluye la imagen como parte en línea referenciada desde el HTML

#### Scenario: Cliente que bloquea imágenes
- **WHEN** el cliente de correo no muestra imágenes
- **THEN** el encabezado muestra el texto alternativo `tiketeAR`

#### Scenario: Prefijo del SMS
- **WHEN** se entrega un SMS de cualquier plantilla
- **THEN** el texto recibido empieza con `tiketeAR: `

### Requirement: Editor de plantillas
La interfaz de notifications SHALL ofrecer al rol `admin` un editor de plantillas: la lista en
`/plantillas`, el alta en `/plantillas/nueva` y la edición en `/plantillas/{nombre}`. Permite editar
descripción, variables y variantes por canal con vista previa, guardar con control de versión y
activar o desactivar. Aplica las mismas validaciones que la API. Sin el rol `admin` MUST mostrar
"sin permiso".

#### Scenario: Crear una plantilla desde el editor
- **GIVEN** un admin con sesión en `http://localhost:3005/plantillas`
- **WHEN** crea `recordatorio-evento` con una variable y una variante `sms`, y guarda
- **THEN** la plantilla aparece en la lista en la versión 1

#### Scenario: Vista previa con el logo
- **WHEN** un admin edita una variante `email` y carga parámetros de ejemplo
- **THEN** la vista previa muestra el HTML renderizado dentro del layout, con el logo de tiketeAR, sin ejecutar scripts

#### Scenario: Error de validación en el editor
- **WHEN** un admin guarda una variante que usa una variable no declarada
- **THEN** el editor muestra el error junto a esa variante y no guarda

#### Scenario: Conflicto de versión
- **GIVEN** dos admins editando la misma plantilla
- **WHEN** el segundo guarda después del primero
- **THEN** el editor avisa que la plantilla cambió, no pisa los cambios del primero y conserva lo que escribió el segundo

#### Scenario: Plantilla del sistema
- **WHEN** un admin abre `completar-registro`
- **THEN** puede editarla, pero la acción de desactivar no está disponible

#### Scenario: Usuario sin permiso
- **WHEN** un `customer` abre `/plantillas`
- **THEN** la página muestra "sin permiso" y no lista plantillas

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
