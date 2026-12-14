# identity/password-recovery Specification

## Purpose
Permite que una persona que olvidó su contraseña la cambie con un link de un solo uso que recibe por
email, sin revelar si una cuenta existe, con límites contra el abuso y cerrando las sesiones abiertas
al restablecerla.

## Requirements

### Requirement: Pedido del link de recuperación
`POST /api/v1/auth/password-reset`, público, SHALL recibir un email y responder 202 con el mismo cuerpo
exista o no la cuenta, esté activa o no, salvo el límite por IP. Si la cuenta existe y está activa,
SHALL pedir a notificaciones el envío de la plantilla `recuperar-contrasena` por email, con un link de
recuperación como parámetro secreto. Para una cuenta inexistente o desactivada SHALL NOT crear token
ni pedir ningún envío.

#### Scenario: Cuenta activa
- **GIVEN** una cuenta activa con el email `ana@example.com`
- **WHEN** se envía `POST /api/v1/auth/password-reset` con ese email
- **THEN** se responde 202, la cuenta tiene un token vigente por 30 minutos y notificaciones recibió un pedido de `recuperar-contrasena` para `ana@example.com` con el link como parámetro

#### Scenario: Cuenta inexistente
- **GIVEN** no existe una cuenta con el email `nadie@example.com`
- **WHEN** se pide el link para ese email
- **THEN** se responde 202 con el mismo cuerpo que para una cuenta activa y no se pide ningún envío

#### Scenario: Cuenta desactivada
- **GIVEN** una cuenta desactivada
- **WHEN** se pide el link para su email
- **THEN** se responde 202 con el mismo cuerpo y no se crea token ni se pide ningún envío

#### Scenario: Email mal formado
- **WHEN** se pide el link con un email mal formado
- **THEN** se responde 202 con el mismo cuerpo y no se pide ningún envío

### Requirement: Token de recuperación
El link SHALL llevar un token aleatorio de un solo uso que vence a los 30 minutos. Identity SHALL
guardar solo su hash y, al crear uno, SHALL anular el token anterior de la misma cuenta. Ni el token ni
el link SHALL aparecer en logs ni en eventos.

#### Scenario: Pedido repetido
- **GIVEN** una cuenta con un token vigente
- **WHEN** se pide el link otra vez, fuera del límite por email
- **THEN** el token anterior deja de servir y solo funciona el del último mail

#### Scenario: Token que no queda guardado en claro
- **WHEN** se pide el link para una cuenta activa
- **THEN** la base guarda solo el hash del token y ni el token ni el link aparecen en los logs ni en los eventos

### Requirement: Límites del pedido de recuperación
Identity SHALL limitar los pedidos del link a 10 por minuto por IP; al superarlo SHALL responder 429
con `Retry-After`. Por email SHALL aceptar como máximo un envío cada 60 segundos y cinco por hora; un
pedido que supera el límite por email SHALL responder el mismo 202 sin crear token ni pedir el envío.
Si el almacenamiento de los límites no responde, SHALL atender el pedido sin límites y registrar una
advertencia.

#### Scenario: Límite por IP
- **GIVEN** 10 pedidos desde la misma IP en el último minuto
- **WHEN** llega el undécimo
- **THEN** se responde 429 con `Retry-After`

#### Scenario: Dos pedidos seguidos del mismo email
- **GIVEN** se mandó un link a `ana@example.com` hace 20 segundos
- **WHEN** se pide otro para el mismo email
- **THEN** se responde 202 y no se crea token ni se pide un envío nuevo, y el token anterior sigue vigente

#### Scenario: Seis pedidos en una hora
- **GIVEN** se mandaron cinco links a la misma cuenta en la última hora, separados por más de 60 segundos
- **WHEN** se pide el sexto
- **THEN** se responde 202 sin mandar nada

#### Scenario: Pedidos concurrentes del mismo email
- **WHEN** llegan a la vez dos pedidos para el mismo email
- **THEN** se pide un solo envío y la cuenta queda con un solo token vigente

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** se pide el link para una cuenta activa
- **THEN** se responde 202, se manda el link y el log registra que no se aplicó el límite

### Requirement: Falla del envío de recuperación
El pedido a notificaciones SHALL tener un timeout de 3 segundos y un reintento con la misma clave de
idempotencia. Si el reintento también falla, identity SHALL anular el token recién creado, no contar
el pedido en el límite por email, registrar un error sin el token ni el email y responder el mismo
202.

#### Scenario: Notificaciones caído
- **GIVEN** notificaciones no responde
- **WHEN** se pide el link para una cuenta activa
- **THEN** se responde 202, no queda ningún token vigente para la cuenta y el log registra el error

#### Scenario: Nuevo pedido tras la falla
- **GIVEN** un pedido para `ana@example.com` que falló porque notificaciones no respondía
- **WHEN** notificaciones vuelve y se pide el link otra vez a los 10 segundos
- **THEN** se crea el token y se pide el envío

#### Scenario: Falla transitoria
- **GIVEN** notificaciones responde 503 al primer intento y 202 al segundo
- **WHEN** se pide el link
- **THEN** el token queda vigente y notificaciones recibió los dos intentos con la misma clave de idempotencia

### Requirement: Restablecimiento de la contraseña
`POST /api/v1/auth/password-reset/confirm`, público, SHALL recibir el token y la contraseña nueva,
validada con la misma política que el registro. Con un token vigente y sin usar de una cuenta activa
SHALL, en una sola transacción, cambiar la contraseña, marcar el token como usado, revocar todas las
sesiones de la cuenta y registrar `ContrasenaRestablecida`, y responder 204.

#### Scenario: Restablecer
- **GIVEN** una cuenta con dos sesiones abiertas y un token vigente
- **WHEN** se confirma con el token y una contraseña válida
- **THEN** se responde 204, se puede iniciar sesión con la contraseña nueva y no con la vieja, los refresh tokens de las dos sesiones ya no renuevan y se publica `ContrasenaRestablecida`

#### Scenario: Confirmaciones concurrentes
- **WHEN** llegan a la vez dos confirmaciones con el mismo token
- **THEN** una responde 204, la otra 400, y se publica un solo `ContrasenaRestablecida`

### Requirement: Rechazo del restablecimiento
Un token inexistente, usado o vencido, o de una cuenta desactivada, SHALL responder 400 con un único
mensaje que no distingue el caso, sin cambiar la contraseña. Una contraseña que no cumple la política
SHALL responder 422 con el error del campo, sin consumir el token.

#### Scenario: Token ya usado
- **GIVEN** un token con el que ya se restableció la contraseña
- **WHEN** se confirma otra vez con ese token
- **THEN** se responde 400 y la contraseña no cambia

#### Scenario: Token vencido
- **GIVEN** un token pedido hace 31 minutos
- **WHEN** se confirma con ese token
- **THEN** se responde 400 con el mismo mensaje que para un token inexistente

#### Scenario: Contraseña inválida
- **WHEN** se confirma con un token vigente y una contraseña que no cumple la política
- **THEN** se responde 422 con el error del campo y el token sigue vigente

#### Scenario: Cuenta desactivada después del pedido
- **GIVEN** un token vigente de una cuenta que un admin desactivó después del pedido
- **WHEN** se confirma con ese token
- **THEN** se responde 400 y la contraseña no cambia

### Requirement: Páginas de recuperación
La página de login de identity SHALL mostrar el link "¿Olvidaste tu contraseña?" a una página donde se
escribe el email; al enviarlo SHALL mostrar siempre el mismo mensaje, salvo el aviso de demasiados
pedidos. `/restablecer?token=...` SHALL pedir la contraseña nueva y su confirmación. Si el token no
sirve, SHALL mostrar el error y un link para pedir otro. Al restablecer, SHALL redirigir al login con
el aviso "Contraseña actualizada. Iniciá sesión." sin iniciar sesión.

#### Scenario: Link en el login
- **WHEN** se abre la página de login
- **THEN** se ve el link "¿Olvidaste tu contraseña?"

#### Scenario: Pedido desde la página
- **WHEN** se escribe un email en la página de recuperación y se envía
- **THEN** se ve el mismo mensaje exista o no la cuenta

#### Scenario: Restablecer desde la página
- **GIVEN** un link vigente
- **WHEN** se abre, se escribe dos veces la misma contraseña válida y se envía
- **THEN** se llega al login con el aviso de contraseña actualizada y sin sesión iniciada

#### Scenario: Confirmación distinta
- **WHEN** las dos contraseñas no coinciden
- **THEN** la página muestra el error y no envía el pedido

#### Scenario: Link vencido
- **WHEN** se abre un link vencido y se envía la contraseña nueva
- **THEN** la página muestra que el link no sirve y ofrece pedir otro
