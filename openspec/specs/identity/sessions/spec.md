# identity/sessions Specification

## Purpose

Define cómo un usuario inicia y mantiene una sesión en la Ticketera: login, emisión de access y
refresh tokens en cookies compartidas, renovación con rotación y detección de reuso, logout,
protección del login contra fuerza bruta y publicación de la clave pública para que los demás
servicios validen los tokens.

## Requirements

### Requirement: Login por API
`POST /api/v1/auth/login` con email y contraseña SHALL, si las credenciales son de una cuenta
activa, responder 200 con el access token, su tipo (`Bearer`) y su vigencia en segundos, y
setear las cookies `access_token` y `refresh_token`. El email se compara normalizado.

#### Scenario: Credenciales correctas
- **GIVEN** una cuenta activa `ana@example.com` con contraseña `secreta123`
- **WHEN** se envía `POST /api/v1/auth/login` con `ANA@example.com` y `secreta123`
- **THEN** se responde 200 con `access_token`, `token_type="Bearer"` y `expires_in=900`, y con las cookies `access_token` y `refresh_token`

#### Scenario: Token con los roles de la cuenta
- **GIVEN** una cuenta con roles `customer` y `event_owner`
- **WHEN** inicia sesión
- **THEN** el access token tiene `sub` igual a su id, `roles` con esos dos roles, `iss="identity"` y `exp` 15 minutos después de `iat`

### Requirement: Error de login indistinguible
Un login con email inexistente, con contraseña incorrecta o de una cuenta inactiva SHALL
responder 401 con el mismo cuerpo, sin setear cookies, de modo que la respuesta no revele si el
email está registrado.

#### Scenario: Contraseña incorrecta
- **WHEN** se inicia sesión con un email registrado y una contraseña incorrecta
- **THEN** se responde 401 con el detalle `Email o contraseña incorrectos`

#### Scenario: Email inexistente
- **WHEN** se inicia sesión con un email no registrado
- **THEN** se responde 401 con el mismo detalle que para una contraseña incorrecta

#### Scenario: Cuenta inactiva
- **GIVEN** una cuenta desactivada
- **WHEN** inicia sesión con su contraseña correcta
- **THEN** se responde 401 con el mismo detalle que para una contraseña incorrecta

### Requirement: Login desde la interfaz
`POST /api/v1/auth/login/form` SHALL recibir un formulario HTML (email, contraseña y `next`
opcional). Con credenciales correctas SHALL setear las cookies y redirigir con 303 a `next` si es un
destino permitido y, si falta o no lo es, a la URL de inicio de los roles de la cuenta
(`platform/navigation`). Con credenciales incorrectas SHALL redirigir con 303 al login de la interfaz
con un indicador de error y el mismo `next`, sin setear cookies.

#### Scenario: Login exitoso desde la interfaz
- **GIVEN** la página de login abierta con `next=http://localhost:3002/mis-eventos`
- **WHEN** se envía el formulario con credenciales correctas
- **THEN** se responde 303 a `http://localhost:3002/mis-eventos` con las cookies `access_token` y `refresh_token`

#### Scenario: Login sin destino de un administrador
- **WHEN** una cuenta con los roles `admin` y `customer` envía el formulario sin `next`
- **THEN** se responde 303 a `http://localhost:3001/admin/usuarios` con las cookies

#### Scenario: Login sin destino de un cliente
- **WHEN** una cuenta con solo `customer` envía el formulario sin `next`
- **THEN** se responde 303 a `http://localhost:3003/mis-entradas` con las cookies

#### Scenario: Login sin destino de un event owner
- **GIVEN** `TICKETERA_MENU_MIS_EVENTOS=true`
- **WHEN** una cuenta con los roles `event_owner` y `customer` envía el formulario sin `next`
- **THEN** se responde 303 a `http://localhost:3002/owner/events` con las cookies

#### Scenario: Login con un destino externo
- **WHEN** un cliente envía el formulario con credenciales correctas y `next=https://evil.example/robar`
- **THEN** se responde 303 a su URL de inicio y no a `evil.example`

#### Scenario: Login fallido desde la interfaz
- **WHEN** se envía el formulario con una contraseña incorrecta y un `next`
- **THEN** se responde 303 a `<identity_ui>/login?error=credenciales&next=<mismo next>`, sin cookies

#### Scenario: Formulario enviado dos veces
- **WHEN** se envía dos veces el mismo formulario con credenciales correctas y sin `next`
- **THEN** las dos respuestas son 303 a la misma URL de inicio, cada una con su propia sesión

#### Scenario: Formulario enviado desde otro sitio
- **WHEN** llega `POST /api/v1/auth/login/form` con `Origin: https://evil.example`
- **THEN** se responde 403 y no se setea ninguna cookie

### Requirement: Atributos de las cookies
La cookie `access_token` SHALL emitirse con `HttpOnly`, `SameSite=Lax`, `Path=/` y una vigencia
igual a la del token. La cookie `refresh_token` SHALL emitirse con `HttpOnly`, `SameSite=Lax`,
`Path=/api/v1/auth` y una vigencia de 7 días. Las dos SHALL llevar `Secure` cuando está
configurado (desactivado por defecto para uso local).

#### Scenario: Cookies emitidas en el login
- **WHEN** un login es exitoso
- **THEN** `access_token` tiene `HttpOnly`, `SameSite=Lax`, `Path=/` y `Max-Age=900`, y `refresh_token` tiene `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth` y `Max-Age=604800`

### Requirement: Refresh token opaco y revocable
El refresh token SHALL ser un valor aleatorio opaco de al menos 256 bits, sin información del
usuario. Identity SHALL guardar solo su hash, el usuario, la familia (la sesión a la que
pertenece), su vencimiento y si fue rotado o revocado.

#### Scenario: Refresh token guardado como hash
- **WHEN** se emite un refresh token
- **THEN** la base guarda su hash y no el valor, y el valor no aparece en ningún log

### Requirement: Renovación por redirección
`GET /api/v1/auth/refresh?next=<url>` SHALL, con un refresh token válido en la cookie, rotarlo,
emitir un access token nuevo con los roles actuales, setear las dos cookies y redirigir con 302 a
`next` con `auth_refreshed=1`, o a la URL de inicio de esos roles si `next` falta o no está permitido.
Sin un refresh token válido SHALL redirigir con 302 al login con `sesion=requerida` y el `next`
permitido.

#### Scenario: Renovación exitosa
- **GIVEN** un refresh token válido en la cookie
- **WHEN** se abre `GET /api/v1/auth/refresh?next=http://localhost:3002/mis-eventos`
- **THEN** se responde 302 a `http://localhost:3002/mis-eventos?auth_refreshed=1` con cookies nuevas, y el refresh token anterior queda rotado

#### Scenario: Roles actualizados al renovar
- **GIVEN** a un usuario se le asignó `event_owner` después de iniciar sesión
- **WHEN** renueva su sesión
- **THEN** el nuevo access token incluye `event_owner`

#### Scenario: Renovación sin destino permitido
- **GIVEN** un refresh token válido de una cuenta con solo `customer`
- **WHEN** se abre `GET /api/v1/auth/refresh` sin `next`
- **THEN** se responde 302 a `http://localhost:3003/mis-entradas?auth_refreshed=1` con cookies nuevas

#### Scenario: Sin refresh token
- **WHEN** se abre `GET /api/v1/auth/refresh?next=http://localhost:3002/x` sin la cookie `refresh_token`
- **THEN** se responde 302 a `<identity_ui>/login?next=http%3A%2F%2Flocalhost%3A3002%2Fx&sesion=requerida`

#### Scenario: Sin refresh token y con un destino externo
- **WHEN** se abre `GET /api/v1/auth/refresh?next=https://evil.example` sin la cookie `refresh_token`
- **THEN** se responde 302 a `<identity_ui>/login?sesion=requerida`

#### Scenario: Refresh token vencido o de una cuenta inactiva
- **GIVEN** un refresh token vencido, revocado o de una cuenta desactivada
- **WHEN** se usa para renovar
- **THEN** se redirige al login sin emitir tokens y se borra la cookie `refresh_token`

### Requirement: Renovación por API
`POST /api/v1/auth/refresh` SHALL, con un refresh token válido en la cookie, rotarlo y
responder 200 con el access token nuevo, igual que el login por API. Sin un refresh token válido
SHALL responder 401.

#### Scenario: Renovación por API exitosa
- **GIVEN** un cliente con la cookie `refresh_token` válida
- **WHEN** envía `POST /api/v1/auth/refresh`
- **THEN** se responde 200 con un `access_token` nuevo y cookies nuevas

#### Scenario: Renovación por API sin refresh token
- **WHEN** se envía `POST /api/v1/auth/refresh` sin la cookie
- **THEN** se responde 401

### Requirement: Destino de redirección permitido
El parámetro `next` de login, renovación y logout SHALL aceptarse solo si es una URL absoluta
con un origen de la lista de orígenes permitidos. Si falta o no es válido, el login y la renovación
SHALL usar la URL de inicio de los roles de la cuenta (`platform/navigation`); el logout, con un `next`
no válido, SHALL usar la entrada única.

#### Scenario: Destino externo
- **WHEN** un cliente renueva la sesión con `next=https://evil.example/robar`
- **THEN** se redirige a `http://localhost:3003/mis-entradas?auth_refreshed=1` y no a `evil.example`

#### Scenario: Destino con esquema peligroso
- **WHEN** un cliente inicia sesión con `next=javascript:alert(1)`
- **THEN** se redirige a `http://localhost:3003/mis-entradas`

### Requirement: Detección de reuso del refresh token
Si se presenta un refresh token que ya fue rotado y pasó el período de gracia, identity SHALL
tratarlo como robado: SHALL revocar todos los refresh tokens de su familia, rechazar la
renovación y registrar el evento en el log.

#### Scenario: Token robado usado después del dueño
- **GIVEN** un refresh token se rotó hace más que el período de gracia
- **WHEN** alguien lo vuelve a presentar
- **THEN** la renovación se rechaza y el refresh token vigente de esa familia también queda revocado

### Requirement: Renovaciones concurrentes
Las renovaciones con un mismo refresh token SHALL procesarse de a una. Si el token se rotó hace
menos que el período de gracia (30 s por defecto), SHALL emitirse solo un access token nuevo,
sin rotar ni setear el refresh token, y sin considerarlo reuso.

#### Scenario: Dos pestañas renuevan a la vez
- **GIVEN** un refresh token válido
- **WHEN** llegan a la vez dos `GET /api/v1/auth/refresh` con ese token
- **THEN** los dos redirigen con un access token válido, se crea un solo refresh token nuevo y la familia no se revoca

#### Scenario: Renovación repetida fuera de la gracia
- **GIVEN** un refresh token rotado hace 5 minutos
- **WHEN** se lo vuelve a presentar
- **THEN** se aplica la detección de reuso

### Requirement: Logout
`POST /api/v1/auth/logout` SHALL revocar la familia del refresh token de la cookie (si hay uno) y
borrar las dos cookies. Sin `next` SHALL responder 204. Con `next` SHALL redirigir con 303 al
destino si es permitido y, si no, a la entrada única. SHALL responder igual aunque no haya sesión, y
SHALL rechazar con 403 un `Origin` no permitido.

#### Scenario: Logout con sesión
- **GIVEN** un usuario con sesión abierta
- **WHEN** envía `POST /api/v1/auth/logout`
- **THEN** se responde 204, las cookies quedan borradas y su refresh token ya no permite renovar

#### Scenario: Logout sin sesión
- **WHEN** se envía `POST /api/v1/auth/logout` sin cookies
- **THEN** se responde 204

#### Scenario: Logout desde la interfaz
- **WHEN** se envía el formulario de logout con `next=http://localhost:3002/events`
- **THEN** se responde 303 a `http://localhost:3002/events` con las cookies borradas

#### Scenario: Logout con un destino externo
- **WHEN** se envía el formulario de logout con `next=https://evil.example`
- **THEN** se responde 303 a `http://localhost:3002/events` con las cookies borradas

#### Scenario: Logout repetido
- **GIVEN** un logout ya hecho con `next=http://localhost:3002/events`
- **WHEN** se vuelve a enviar el mismo formulario
- **THEN** se responde igual: 303 a `http://localhost:3002/events`

### Requirement: Límite de intentos de login
Identity SHALL limitar los intentos de login por IP y los intentos fallidos por email. Al
superar el límite SHALL responder 429 con `Retry-After`, sin verificar la contraseña. El límite
MUST NOT bloquear la cuenta: vence solo, y no impide renovar sesiones ya abiertas. Los valores
por defecto son 30 intentos por IP por minuto y 5 fallos por email en 15 minutos, y SHALL poder
cambiarse por configuración, nunca apagarse.

#### Scenario: Demasiados fallos para un email
- **GIVEN** 5 logins fallidos para `ana@example.com` en los últimos 15 minutos
- **WHEN** se intenta otro login para ese email, aun con la contraseña correcta
- **THEN** se responde 429 con `Retry-After`

#### Scenario: Demasiados intentos desde una IP
- **GIVEN** 30 intentos de login desde una IP en el último minuto
- **WHEN** llega otro intento desde esa IP
- **THEN** se responde 429 con `Retry-After`

#### Scenario: El límite vence
- **GIVEN** un email limitado por intentos fallidos
- **WHEN** pasa la ventana de 15 minutos
- **THEN** el login con la contraseña correcta responde 200

#### Scenario: Redis no disponible
- **GIVEN** Redis no responde
- **WHEN** se inicia sesión con credenciales correctas
- **THEN** se responde 200 y se registra una advertencia de que el límite no se aplicó

#### Scenario: Límite por IP configurado más alto
- **GIVEN** identity arrancado con `LOGIN_INTENTOS_POR_IP=1000`
- **AND** 500 intentos de login desde una IP en el último minuto
- **WHEN** llega otro intento con credenciales correctas desde esa IP
- **THEN** se responde 200

#### Scenario: Límite por IP configurado más bajo
- **GIVEN** identity arrancado con `LOGIN_INTENTOS_POR_IP=3` y `LOGIN_VENTANA_IP_SEGUNDOS=60`
- **AND** 3 intentos de login desde una IP en el último minuto
- **WHEN** llega otro intento desde esa IP
- **THEN** se responde 429 con un `Retry-After` de 60 segundos o menos

#### Scenario: Fallos por email configurados
- **GIVEN** identity arrancado con `LOGIN_FALLOS_POR_EMAIL=2` y `LOGIN_VENTANA_EMAIL_SEGUNDOS=300`
- **AND** 2 logins fallidos para `ana@example.com`
- **WHEN** se intenta otro login para ese email, aun con la contraseña correcta
- **THEN** se responde 429 con un `Retry-After` de 300 segundos o menos

#### Scenario: Muchos logins simultáneos desde una IP
- **GIVEN** identity arrancado con `LOGIN_INTENTOS_POR_IP=100`
- **WHEN** llegan 150 intentos de login al mismo tiempo desde una IP
- **THEN** exactamente 100 se procesan y los otros 50 responden 429

### Requirement: Publicación de la clave pública
`GET /api/v1/auth/jwks` SHALL ser público y devolver la clave pública de firma en formato JWKS
(`kty`, `kid`, `use="sig"`, `alg="RS256"`, `n`, `e`), y nunca partes de la clave privada. El
`kid` SHALL coincidir con el header de los tokens emitidos.

#### Scenario: Consulta del JWKS
- **WHEN** se envía `GET /api/v1/auth/jwks` sin token
- **THEN** se responde 200 con una clave RSA cuyo `kid` es el de los access tokens emitidos, y sin los campos `d`, `p` ni `q`

#### Scenario: Token verificable con el JWKS
- **WHEN** un servicio valida con `ticketera-auth`, usando ese JWKS, un access token recién emitido
- **THEN** el token se acepta con el `user_id` y los roles de la cuenta

### Requirement: Clave de firma persistente
Si no existe una clave de firma, identity SHALL generar un par RSA de 2048 bits al arrancar y
guardarlo en la ruta configurada. En los arranques siguientes SHALL reutilizarlo, de modo que
los tokens emitidos antes de un reinicio sigan siendo válidos.

#### Scenario: Reinicio de identity
- **GIVEN** un access token emitido y vigente
- **WHEN** identity se reinicia
- **THEN** el JWKS publica el mismo `kid` y el token sigue siendo aceptado

### Requirement: Página de login con sesión vigente
La página `/login` abierta con un access token vigente de usuario en la cookie SHALL redirigir a `next`
si es un destino permitido y, si no, a la URL de inicio de los roles del token. SHALL mostrar el
formulario, sin redirigir, si el token falta, venció o es de servicio, o si la URL trae
`sesion=requerida`, `error` o `registrado`.

#### Scenario: Login abierto con sesión
- **GIVEN** un administrador con sesión
- **WHEN** abre `http://localhost:3001/login`
- **THEN** llega a `http://localhost:3001/admin/usuarios`

#### Scenario: Con destino permitido
- **GIVEN** un cliente con sesión
- **WHEN** abre `/login` con `next` de un evento de sales
- **THEN** llega al evento

#### Scenario: Con destino externo
- **GIVEN** un cliente con sesión
- **WHEN** abre `/login?next=https://evil.example`
- **THEN** llega a `http://localhost:3003/mis-entradas`

#### Scenario: Página que no aceptó la sesión
- **GIVEN** un usuario con un access token vigente
- **WHEN** llega a `/login` con `next` de una página y `sesion=requerida`
- **THEN** ve el formulario y, al ingresar, vuelve a la página

#### Scenario: Sesión vencida
- **GIVEN** un access token vencido en la cookie
- **WHEN** se abre `/login`
- **THEN** se muestra el formulario

#### Scenario: Cuenta recién creada con otra sesión abierta
- **GIVEN** un usuario con sesión que acaba de registrar otra cuenta
- **WHEN** llega a `/login?registrado=1`
- **THEN** ve el formulario y el aviso de cuenta creada

### Requirement: Configuración del límite de login validada
Identity SHALL leer `LOGIN_INTENTOS_POR_IP`, `LOGIN_VENTANA_IP_SEGUNDOS`, `LOGIN_FALLOS_POR_EMAIL` y `LOGIN_VENTANA_EMAIL_SEGUNDOS`; sin definir valen 30, 60, 5 y 900. Un valor que no sea un entero positivo SHALL impedir el arranque, con un error que nombra la variable.

#### Scenario: Sin variables
- **GIVEN** ninguna de las cuatro variables definida
- **WHEN** arranca identity
- **THEN** el límite es de 30 intentos por IP por minuto y 5 fallos por email en 15 minutos

#### Scenario: Valor cero para apagarlo
- **GIVEN** `LOGIN_INTENTOS_POR_IP=0`
- **WHEN** arranca identity
- **THEN** no arranca y el error menciona `LOGIN_INTENTOS_POR_IP` y que debe ser un entero positivo

#### Scenario: Valor no numérico
- **GIVEN** `LOGIN_VENTANA_EMAIL_SEGUNDOS=quince`
- **WHEN** arranca identity
- **THEN** no arranca y el error menciona `LOGIN_VENTANA_EMAIL_SEGUNDOS`
