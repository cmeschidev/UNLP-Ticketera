# Spec Delta

## MODIFIED Requirements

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

### Requirement: Renovación por redirección
`GET /api/v1/auth/refresh?next=<url>` SHALL, con un refresh token válido en la cookie, rotarlo,
emitir un access token nuevo con los roles actuales de la cuenta, setear las dos cookies y
redirigir con 302 a `next` agregando `auth_refreshed=1`; si `next` falta o no es un destino permitido,
SHALL redirigir a la URL de inicio de los roles actuales, también con `auth_refreshed=1`. Sin un refresh
token válido SHALL redirigir con 302 al login de la interfaz con `sesion=requerida` y el mismo `next`,
si es un destino permitido.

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

## ADDED Requirements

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
