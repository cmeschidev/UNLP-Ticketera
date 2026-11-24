# platform/user-menu Specification

## Purpose
Menú de usuario compartido por las interfaces Reflex de tiketeAR: un ícono en el header de cada
servicio que permite iniciar sesión, llegar a las páginas propias del rol, a la administración de
cada microservicio, al perfil y cerrar sesión, con el mismo comportamiento en todos los servicios.

## Requirements

### Requirement: Menú de usuario en el header de cada servicio
Cada servicio con interfaz SHALL mostrar el menú de usuario compartido como último elemento de su
header, en todas sus páginas que tienen header. Cada servicio SHALL conservar sus propios elementos
del header (logo, links, buscador) y MUST NOT mostrar además links o botones de sesión propios
("Mi cuenta", "Cerrar sesión", "Ingresar", "Registrarse").

#### Scenario: Header de sales con sus links y el menú
- **GIVEN** la página de un evento en sales, cuyo header tiene el logo y el link "Mis entradas"
- **WHEN** se abre la página
- **THEN** el header muestra el logo, "Mis entradas" y, al final, el ícono del menú de usuario

#### Scenario: Sin links de sesión duplicados
- **WHEN** se abre cualquier página con header de identity, catalog, sales, payments o notifications
- **THEN** el header no muestra los links "Mi cuenta", "Ingresar" ni "Registrarse" ni el botón "Cerrar sesión" fuera del menú

### Requirement: Ícono del menú
El menú SHALL mostrarse como un ícono de persona con el nombre accesible "Cuenta". Con una sesión
válida, el ícono SHALL mostrarse con el color de acento de la marca; sin sesión, con el color
neutro del header.

#### Scenario: Visitante
- **GIVEN** una página abierta sin sesión
- **WHEN** se dibuja el header
- **THEN** el ícono de persona aparece con el color neutro y el nombre accesible "Cuenta"

#### Scenario: Con sesión
- **GIVEN** una página abierta con una sesión válida
- **WHEN** se dibuja el header
- **THEN** el ícono de persona aparece con el color de acento

### Requirement: Login desde el menú
Sin sesión, al activar el ícono SHALL desplegarse un formulario con email y contraseña que se envía
de forma nativa a `POST /api/v1/auth/login/form` de identity, con `next` igual a la URL completa de
la página actual, y debajo un link "Registrarse" a la página de registro de identity.

#### Scenario: Login correcto vuelve a la página
- **GIVEN** un visitante en la página de un evento en sales
- **WHEN** abre el menú, ingresa credenciales correctas y envía el formulario
- **THEN** identity setea las cookies de sesión y lo redirige a la misma página del evento, donde el menú aparece con sesión

#### Scenario: Credenciales incorrectas
- **GIVEN** un visitante en el catálogo
- **WHEN** envía desde el menú una contraseña incorrecta
- **THEN** identity lo lleva a su página de login con el mensaje de error, sin setear cookies

#### Scenario: Envío repetido
- **GIVEN** un visitante que envía el formulario del menú
- **WHEN** lo envía dos veces seguidas con las mismas credenciales correctas
- **THEN** termina con una sola sesión válida en la página de origen, sin error

#### Scenario: Registrarse
- **WHEN** un visitante abre el menú y elige "Registrarse"
- **THEN** llega a la página de registro de identity

### Requirement: Sesión del menú sin redirección
El menú SHALL decidir si hay sesión validando el access token de la cookie con las claves de
identity, en cualquier página, incluidas las públicas. Sin cookie, con un token inválido, vencido o
de servicio, o si las claves de identity no están disponibles, el menú SHALL mostrarse como
visitante, sin redirigir y sin impedir que la página se muestre.

#### Scenario: Página pública con sesión
- **GIVEN** un cliente con sesión válida
- **WHEN** abre el listado público de eventos de catalog
- **THEN** el menú aparece con sesión y la página no lo redirige

#### Scenario: Token vencido en una página pública
- **GIVEN** una cookie con un access token vencido
- **WHEN** se abre una página pública
- **THEN** el menú aparece como visitante y la página se muestra sin redirigir

#### Scenario: Identity no disponible
- **GIVEN** que el servicio nunca pudo obtener las claves de identity
- **WHEN** se abre una página pública con una cookie de sesión
- **THEN** el menú aparece como visitante y el resto de la página funciona

#### Scenario: Token de servicio en la cookie
- **GIVEN** una cookie `access_token` con un token de servicio válido
- **WHEN** se abre una página con el menú
- **THEN** el menú aparece como visitante

### Requirement: Usuario conectado en el menú
Con sesión, el menú SHALL mostrar primero la línea "Sesión iniciada como <email>" con el email del
token. Si el token no trae email, SHALL omitir esa línea y mostrar el resto del menú.

#### Scenario: Token con email
- **GIVEN** un usuario con sesión cuyo token trae el email `cliente@ticketera.local`
- **WHEN** abre el menú
- **THEN** la primera línea dice "Sesión iniciada como cliente@ticketera.local"

#### Scenario: Token sin email
- **GIVEN** un usuario con sesión cuyo token no trae email
- **WHEN** abre el menú
- **THEN** el menú no muestra la línea del email y sí el resto de sus entradas

### Requirement: Entradas por rol
Con sesión, el menú SHALL mostrar después del email las entradas de los roles del usuario:
`customer` → "Mis entradas" (sales); `event_owner` → "Mis eventos" (catalog) y "Mi saldo"
(payments). Un usuario con varios roles SHALL ver las entradas de todos, cada una una sola vez.

#### Scenario: Cliente
- **GIVEN** un usuario con el rol `customer`
- **WHEN** abre el menú
- **THEN** ve "Mis entradas", que lleva a la página de sus entradas en sales

#### Scenario: Event owner
- **GIVEN** un usuario con los roles `event_owner` y `customer`, con la página de gestión de eventos disponible
- **WHEN** abre el menú
- **THEN** ve "Mis entradas", "Mis eventos" y "Mi saldo", cada una una vez

#### Scenario: Usuario sin roles de negocio
- **GIVEN** un usuario con sesión sin los roles `customer` ni `event_owner`
- **WHEN** abre el menú
- **THEN** no ve entradas por rol

### Requirement: Sección Servicios para administradores
Con sesión, un usuario con el rol `admin` SHALL ver una sección "Servicios" con una entrada por
microservicio con interfaz. Un usuario con uno o más roles `<servicio>:admin` sin `admin` SHALL ver
solo las entradas de esos servicios. Un usuario sin esos roles MUST NOT ver la sección. La sección
MUST NOT incluir herramientas de desarrollo como Mailpit.

#### Scenario: Administrador
- **GIVEN** un usuario con el rol `admin`
- **WHEN** abre el menú
- **THEN** la sección "Servicios" tiene las entradas Identity, Catálogo, Ventas, Pagos y Notificaciones, y no tiene Mailpit

#### Scenario: Administrador de un servicio
- **GIVEN** un usuario con el rol `sales:admin` y sin `admin`
- **WHEN** abre el menú
- **THEN** la sección "Servicios" tiene solo la entrada Ventas

#### Scenario: Cliente sin administración
- **GIVEN** un usuario con solo el rol `customer`
- **WHEN** abre el menú
- **THEN** no ve la sección "Servicios"

### Requirement: Destinos de la sección Servicios
Cada entrada de "Servicios" SHALL llevar a la página de administración de su servicio o, si el
servicio no tiene una, a su página de inicio: Identity → administración de usuarios; Catálogo →
inicio; Ventas → inicio; Pagos → simulador y liquidaciones; Notificaciones → envíos; Dashboard →
inicio.

#### Scenario: Administración de usuarios
- **GIVEN** un administrador con el menú abierto en catalog
- **WHEN** elige "Identity"
- **THEN** llega a la página de administración de usuarios de identity

#### Scenario: Envíos de notificaciones
- **GIVEN** un administrador con el menú abierto en sales
- **WHEN** elige "Notificaciones"
- **THEN** llega a la página de envíos de notifications

### Requirement: Perfil y cierre de sesión
Con sesión, el menú SHALL terminar con "Perfil", que lleva a la página de cuenta de identity, y
"Cerrar sesión", que envía de forma nativa `POST /api/v1/auth/logout` a identity con `next` en su
página de login, como hasta ahora.

#### Scenario: Perfil
- **GIVEN** un usuario con sesión en payments
- **WHEN** elige "Perfil"
- **THEN** llega a la página de cuenta de identity

#### Scenario: Cerrar sesión
- **GIVEN** un usuario con sesión en notifications
- **WHEN** elige "Cerrar sesión"
- **THEN** identity revoca su sesión, borra las cookies y lo lleva a su página de login

#### Scenario: Orden del menú
- **GIVEN** un administrador que también es event owner, con email en el token
- **WHEN** abre el menú
- **THEN** ve, en este orden: la línea del email, las entradas por rol, la sección "Servicios", "Perfil" y "Cerrar sesión"

### Requirement: Entradas de páginas no disponibles
Las entradas "Mis eventos" y "Dashboard" SHALL mostrarse solo cuando su página está marcada como
disponible en la configuración. Por defecto, mientras esas páginas no existan, MUST NOT mostrarse.

#### Scenario: Gestión de eventos todavía no disponible
- **GIVEN** la configuración por defecto, sin la página de gestión de eventos marcada como disponible
- **WHEN** un event owner abre el menú
- **THEN** ve "Mi saldo" y no ve "Mis eventos"

#### Scenario: Dashboard habilitado
- **GIVEN** el dashboard marcado como disponible en la configuración
- **WHEN** un administrador abre el menú
- **THEN** la sección "Servicios" incluye "Dashboard"

### Requirement: URLs de las interfaces por configuración
La URL de la interfaz de cada servicio que usa el menú SHALL configurarse con una variable de
entorno por servicio, `TICKETERA_<SERVICIO>_UI_URL`, con valor por defecto
`http://localhost:300N` según el número de orden del servicio. Todos los destinos del menú SHALL
armarse a partir de esas URLs.

#### Scenario: Valores por defecto
- **GIVEN** un servicio sin ninguna variable `TICKETERA_*_UI_URL` definida
- **WHEN** un administrador abre el menú
- **THEN** la entrada Ventas lleva a `http://localhost:3003` y la entrada Identity a `http://localhost:3001/admin/usuarios`

#### Scenario: URL configurada
- **GIVEN** `TICKETERA_SALES_UI_URL` igual a `https://ventas.ejemplo.test`
- **WHEN** un cliente abre el menú
- **THEN** "Mis entradas" lleva a `https://ventas.ejemplo.test/mis-entradas`

### Requirement: Uso con teclado y cierre del desplegable
El desplegable SHALL abrirse con click o con Enter o Espacio sobre el ícono, recorrerse con el
teclado y cerrarse con Escape o con un click fuera de él. Al cerrarse, el foco SHALL volver al
ícono.

#### Scenario: Teclado
- **GIVEN** el foco en el ícono del menú
- **WHEN** se presiona Enter, se recorren las entradas con el teclado y se presiona Escape
- **THEN** el menú se abre, permite llegar a cada entrada, se cierra y el foco vuelve al ícono

#### Scenario: Click afuera
- **GIVEN** el menú abierto
- **WHEN** se hace click en otra parte de la página
- **THEN** el menú se cierra

### Requirement: El menú no expone credenciales
El menú MUST NOT mostrar, guardar en el estado de la página ni registrar en logs el access token,
el refresh token ni el valor de las cookies. Solo SHALL usar del token el email, los roles y si la
sesión es válida.

#### Scenario: Estado de la página sin token
- **GIVEN** un usuario con sesión
- **WHEN** se inspecciona el estado que la página envía al navegador
- **THEN** contiene el email y los roles, y no contiene el token ni el valor de la cookie
