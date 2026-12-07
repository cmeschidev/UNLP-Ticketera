# identity/user-accounts Specification

## Purpose

Define el ciclo de vida de una cuenta de usuario de la Ticketera en el servicio `identity`:
registro, credenciales, consulta, desactivación y reactivación, el admin inicial y los usuarios
demo para probar el sistema.

## Requirements

### Requirement: Registro de clientes
`POST /api/v1/auth/register` SHALL crear una cuenta activa con el email, el nombre y la
contraseña recibidos y el rol `customer`. SHALL responder 201 con el id, el email, el nombre, los
roles y la fecha de alta, y nunca con la contraseña ni su hash. El endpoint es público.

#### Scenario: Registro exitoso
- **GIVEN** no existe una cuenta con el email `ana@example.com`
- **WHEN** se envía `POST /api/v1/auth/register` con ese email, nombre `Ana` y una contraseña válida
- **THEN** se responde 201 con un id nuevo, el email, el nombre y los roles `["customer"]`, sin campos de contraseña

#### Scenario: Datos inválidos
- **WHEN** se envía `POST /api/v1/auth/register` con un email mal formado o sin nombre
- **THEN** se responde 422 indicando los campos inválidos y no se crea ninguna cuenta

### Requirement: Email único sin distinguir mayúsculas
El email SHALL guardarse normalizado (sin espacios al principio ni al final y en minúsculas) y
SHALL ser único. La unicidad SHALL garantizarla la base de datos, aun con registros
concurrentes.

#### Scenario: Email repetido con otras mayúsculas
- **GIVEN** existe una cuenta con `ana@example.com`
- **WHEN** se registra `Ana@Example.COM`
- **THEN** se responde 409 y no se crea una segunda cuenta

#### Scenario: Registros concurrentes con el mismo email
- **GIVEN** no existe una cuenta con `bob@example.com`
- **WHEN** llegan a la vez 10 registros con ese email
- **THEN** exactamente uno responde 201, los demás responden 409, y existe una sola cuenta

#### Scenario: Registro repetido
- **GIVEN** un registro de `carla@example.com` respondió 201
- **WHEN** el cliente repite el mismo request
- **THEN** se responde 409 y la cuenta original no cambia

### Requirement: Política de contraseña
La contraseña SHALL tener entre 8 y 128 caracteres. SHALL guardarse solo como hash Argon2id y
MUST NOT guardarse, devolverse ni loguearse en texto plano.

#### Scenario: Contraseña corta
- **WHEN** se registra una cuenta con una contraseña de 7 caracteres
- **THEN** se responde 422 y no se crea ninguna cuenta

#### Scenario: Contraseña guardada como hash
- **WHEN** se registra una cuenta con la contraseña `secreta123`
- **THEN** la base guarda un hash Argon2id que no contiene `secreta123`, y ningún log del request contiene ese valor

### Requirement: Consulta de la propia cuenta
`GET /api/v1/users/me` SHALL devolver la cuenta del usuario del access token (id, email,
nombre, roles, activo y fecha de alta). Sin token SHALL responder 401.

#### Scenario: Usuario autenticado
- **GIVEN** un usuario con un access token válido
- **WHEN** envía `GET /api/v1/users/me`
- **THEN** se responde 200 con los datos de su cuenta

#### Scenario: Sin autenticación
- **WHEN** se envía `GET /api/v1/users/me` sin token
- **THEN** se responde 401

### Requirement: Consulta de usuarios por un admin
`GET /api/v1/users` SHALL devolver una página de cuentas, filtrable por email (parcial) y por
rol, ordenada por fecha de alta. `GET /api/v1/users/{id}` SHALL devolver una cuenta. Ambos
endpoints SHALL exigir el rol `admin` o `identity:admin`.

#### Scenario: Listado filtrado por rol
- **GIVEN** existen cuentas con y sin el rol `event_owner`
- **WHEN** un admin envía `GET /api/v1/users?role=event_owner`
- **THEN** se responde 200 solo con las cuentas que tienen ese rol, con la información de paginación

#### Scenario: Usuario inexistente
- **WHEN** un admin envía `GET /api/v1/users/{id}` con un id que no existe
- **THEN** se responde 404

#### Scenario: Usuario sin rol admin
- **WHEN** un usuario con rol `customer` envía `GET /api/v1/users`
- **THEN** se responde 403

#### Scenario: Administrador de identity
- **WHEN** un `identity:admin` envía `GET /api/v1/users`
- **THEN** se responde 200 con el listado

### Requirement: Desactivación de usuarios
`POST /api/v1/users/{id}/deactivate` SHALL marcar la cuenta como inactiva y revocar al momento
todos sus refresh tokens. SHALL exigir el rol `admin` y SHALL ser idempotente. Un admin MUST NOT
poder desactivar su propia cuenta. Las solicitudes de roles pendientes de la cuenta SHALL pasar a
`rechazada` en la misma transacción, con ese admin como autor de la decisión.

#### Scenario: Desactivar un usuario activo
- **GIVEN** un usuario activo con una sesión abierta
- **WHEN** un admin envía `POST /api/v1/users/{id}/deactivate`
- **THEN** se responde 200 con `activo=false`, sus refresh tokens quedan revocados y se publica `UsuarioDesactivado`

#### Scenario: Desactivar dos veces
- **GIVEN** un usuario ya inactivo
- **WHEN** un admin repite `POST /api/v1/users/{id}/deactivate`
- **THEN** se responde 200 con `activo=false` y no se publica otro evento

#### Scenario: Admin intenta desactivarse
- **WHEN** un admin envía `POST /api/v1/users/{id}/deactivate` con su propio id
- **THEN** se responde 409 y su cuenta sigue activa

#### Scenario: Desactivar con solicitudes pendientes
- **GIVEN** un usuario con una solicitud pendiente de `event_owner`
- **WHEN** un admin lo desactiva
- **THEN** la solicitud queda `rechazada` y se publican `UsuarioDesactivado` y `SolicitudRolRechazada`

#### Scenario: Reactivar después
- **GIVEN** una solicitud rechazada al desactivar la cuenta
- **WHEN** un admin reactiva la cuenta
- **THEN** la solicitud sigue `rechazada`

#### Scenario: Aprobación y desactivación a la vez
- **WHEN** un admin aprueba la solicitud y otro desactiva la cuenta a la vez
- **THEN** la solicitud queda `aprobada` o `rechazada` según cuál se confirmó primero, y nunca pendiente

#### Scenario: Administrador de identity
- **WHEN** un `identity:admin` sin `admin` desactiva o reactiva una cuenta
- **THEN** se responde 403 y la cuenta no cambia

### Requirement: Reactivación de usuarios
`POST /api/v1/users/{id}/activate` SHALL volver a activar una cuenta inactiva. SHALL exigir el
rol `admin` y SHALL ser idempotente. La cuenta reactivada conserva sus roles y necesita iniciar
sesión de nuevo.

#### Scenario: Reactivar un usuario
- **GIVEN** un usuario inactivo
- **WHEN** un admin envía `POST /api/v1/users/{id}/activate`
- **THEN** se responde 200 con `activo=true`, se publica `UsuarioReactivado` y el usuario puede volver a iniciar sesión

#### Scenario: Reactivar un usuario activo
- **WHEN** un admin envía `POST /api/v1/users/{id}/activate` a una cuenta activa
- **THEN** se responde 200 sin cambios y no se publica ningún evento

### Requirement: Admin inicial
Al arrancar, identity SHALL asegurar que existe una cuenta con el email y la contraseña de las
variables del admin inicial, con el rol `admin`. Si la cuenta ya existe, SHALL asegurar que tenga
el rol `admin` y no tenga `customer`, sin cambiar su contraseña. Las variables SHALL tener valores
por defecto para uso local.

#### Scenario: Primer arranque
- **GIVEN** una base vacía
- **WHEN** identity arranca sin variables definidas
- **THEN** existe una cuenta activa con el email de admin por defecto y solo el rol `admin`, y con esas credenciales se puede iniciar sesión

#### Scenario: Arranques siguientes
- **GIVEN** el admin inicial ya existe y cambió de contraseña
- **WHEN** identity vuelve a arrancar
- **THEN** sigue existiendo una sola cuenta con ese email y su contraseña no cambia

#### Scenario: Varias réplicas arrancando a la vez
- **WHEN** dos instancias de identity arrancan a la vez sobre una base vacía
- **THEN** existe una sola cuenta de admin inicial y ninguna de las dos instancias falla

### Requirement: Usuarios demo
Cuando los datos demo están activados (lo están por defecto), identity SHALL asegurar al
arrancar, de forma idempotente, que exista un usuario demo con solo el rol `event_owner` y
otro con solo el rol `customer`, con credenciales documentadas en el README. Al crearlos SHALL
usar ids fijos: `00000000-0000-4000-8000-000000000101` para el event owner y
`00000000-0000-4000-8000-000000000102` para el cliente. SHALL NOT cambiar el id de un usuario demo
que ya existe.

#### Scenario: Arranque con datos demo
- **WHEN** identity arranca con los datos demo activados
- **THEN** se puede iniciar sesión con las credenciales demo de event owner y de cliente, y cada token tiene los roles esperados

#### Scenario: Ids fijos de los usuarios demo
- **GIVEN** una base sin usuarios demo
- **WHEN** identity arranca con los datos demo activados
- **THEN** el token del event owner demo tiene `sub` `00000000-0000-4000-8000-000000000101` y el del cliente demo `00000000-0000-4000-8000-000000000102`

#### Scenario: Usuario demo anterior a los ids fijos
- **GIVEN** una base donde el event owner demo ya existe con otro id
- **WHEN** identity arranca con los datos demo activados
- **THEN** el usuario conserva su id, no se crea otro y el log registra `usuario_demo_con_id_distinto`

#### Scenario: Datos demo desactivados
- **WHEN** identity arranca con los datos demo desactivados
- **THEN** no se crean los usuarios demo, pero sí el admin inicial

### Requirement: Destino conservado en el registro
Los links entre las páginas de login y de registro SHALL conservar `next`, en los dos sentidos. Al
crear la cuenta, la página de registro SHALL llevar al login con el aviso de cuenta creada y el mismo
`next`, codificado. `next` MUST NOT usarse como destino sin la validación del login.

#### Scenario: Registro desde un evento
- **GIVEN** un visitante que llegó al login con `next` de un evento de sales
- **WHEN** elige "Registrate", crea la cuenta e ingresa
- **THEN** vuelve al evento

#### Scenario: Registro sin destino
- **GIVEN** un visitante que abre `/registro` sin `next`
- **WHEN** crea la cuenta e ingresa
- **THEN** llega a `/mis-entradas` de sales

#### Scenario: Vuelta al login sin registrarse
- **GIVEN** un visitante en `/registro` con `next` de un evento
- **WHEN** elige "Iniciá sesión"
- **THEN** llega al login con el mismo `next`

#### Scenario: Destino externo
- **GIVEN** un visitante en `/registro?next=https://evil.example`
- **WHEN** crea la cuenta e ingresa
- **THEN** llega a `/mis-entradas` de sales y no a `evil.example`
