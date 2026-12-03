# platform/user-menu Specification

## Purpose
Menú de usuario compartido por las interfaces Reflex de tiketeAR: un ícono en el header de cada
servicio que lleva a iniciar sesión y permite llegar a la administración de
cada microservicio, al perfil y cerrar sesión, con el mismo comportamiento en todos los servicios.

## Requirements

### Requirement: Menú de usuario en el header de cada servicio
Cada servicio con interfaz SHALL mostrar el menú de usuario compartido como último elemento del
header de todas sus páginas, y conservar sus propios elementos y el logo con link a la entrada
(`platform/navigation`). MUST NOT mostrar links o botones de sesión propios ("Mi cuenta", "Cerrar
sesión", "Iniciar sesión", "Ingresar", "Registrarse") ni "Inicio", "Configuración" o "Mis entradas".

#### Scenario: Header de sales con sus links y el menú
- **GIVEN** un cliente con una reserva pendiente en la página de un evento en sales
- **WHEN** se abre la página
- **THEN** el header muestra el logo, "Mis reservas" y, al final, el ícono del menú de usuario, sin "Inicio" ni "Mis entradas"

#### Scenario: Header del catálogo de un administrador
- **GIVEN** un administrador en `/events` de catalog
- **WHEN** se abre la página
- **THEN** el header no muestra "Inicio" ni "Configuración"

#### Scenario: Sin links de sesión duplicados
- **WHEN** se abre cualquier página con header de identity, catalog, sales, payments o notifications
- **THEN** el header no muestra los links "Mi cuenta", "Ingresar" ni "Registrarse" ni el botón "Cerrar sesión" fuera del menú

### Requirement: Ícono del menú
El menú SHALL mostrarse como un ícono de persona. Con una sesión válida, el ícono SHALL tener el
nombre accesible "Cuenta" y el color de acento de la marca; sin sesión, el nombre accesible "Iniciar
sesión" y el color neutro del header.

#### Scenario: Visitante
- **GIVEN** una página abierta sin sesión
- **WHEN** se dibuja el header
- **THEN** el ícono de persona aparece con el color neutro y el nombre accesible "Iniciar sesión"

#### Scenario: Con sesión
- **GIVEN** una página abierta con una sesión válida
- **WHEN** se dibuja el header
- **THEN** el ícono de persona aparece con el color de acento y el nombre accesible "Cuenta"

### Requirement: Login desde el menú
Sin sesión, el ícono SHALL llevar al login de identity con `next` igual a la URL completa de la página,
salvo en `/events` de catalog y en la `/` de cualquier servicio, donde lo omite. En el login y el
registro conserva el `next` que la página traía, y si la sesión no se resolvió va al login sin `next`.
El menú MUST NOT mostrar un formulario de login propio.

#### Scenario: Login correcto vuelve a la página
- **GIVEN** un visitante en la página de un evento en sales
- **WHEN** activa el ícono e ingresa credenciales correctas en la página de login
- **THEN** identity setea las cookies de sesión y lo redirige a la misma página del evento, donde el menú aparece con sesión

#### Scenario: Login desde el catálogo
- **GIVEN** un visitante en `/events` de catalog, con o sin parámetros en la URL
- **WHEN** activa el ícono e ingresa con una cuenta `customer`
- **THEN** llega a su URL de inicio, `/mis-entradas` de sales

#### Scenario: Credenciales incorrectas
- **GIVEN** un visitante que llegó al login de identity desde un evento de sales
- **WHEN** ingresa una contraseña incorrecta
- **THEN** sigue en la página de login con el mensaje de error, sin cookies, y al ingresar bien vuelve al evento

#### Scenario: Ícono en la página de login
- **GIVEN** un visitante en la página de login de identity, abierta con `next` de un evento
- **WHEN** activa el ícono e ingresa credenciales correctas
- **THEN** vuelve al evento y no a la página de login

#### Scenario: Sin sesión resuelta
- **GIVEN** una página cuyo estado no llegó a cargar
- **WHEN** un visitante activa el ícono
- **THEN** llega a la página de login de identity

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

### Requirement: Contenido del menú
Con sesión, el menú SHALL contener, en este orden: "Servicios" para administradores; "Mis eventos"
(`/owner/events` de catalog) para un `event_owner` si `TICKETERA_MENU_MIS_EVENTOS` está activada; "Mis
entradas" (`/mis-entradas` de sales) para un `customer`; "Perfil" y "Cerrar
sesión". Lo decide con los roles del token y la configuración, sin consultar otros servicios, y MUST NOT
incluir "Mis reservas" ni "Mi saldo".

#### Scenario: Cliente
- **GIVEN** un usuario con el rol `customer`
- **WHEN** abre el menú
- **THEN** las entradas son "Mis entradas", "Perfil" y "Cerrar sesión"

#### Scenario: Event owner
- **GIVEN** `TICKETERA_MENU_MIS_EVENTOS=true` y un usuario con el rol `event_owner`
- **WHEN** abre el menú
- **THEN** las entradas son "Mis eventos", "Perfil" y "Cerrar sesión", sin "Mis entradas"

#### Scenario: Event owner sin la página disponible
- **GIVEN** la configuración por defecto y un usuario con el rol `event_owner`
- **WHEN** abre el menú
- **THEN** las únicas entradas son "Perfil" y "Cerrar sesión"

#### Scenario: Administrador con otros roles
- **GIVEN** `TICKETERA_MENU_MIS_EVENTOS=true` y un usuario con los roles `admin` y `event_owner`
- **WHEN** abre el menú
- **THEN** ve "Servicios", "Mis eventos", "Perfil" y "Cerrar sesión", sin "Mis entradas"

#### Scenario: Administrador de un servicio que es cliente
- **GIVEN** un usuario con los roles `identity:admin` y `customer`
- **WHEN** abre el menú
- **THEN** ve "Servicios" con Usuarios, "Mis entradas", "Perfil" y "Cerrar sesión"

### Requirement: Sección Servicios para administradores
Con sesión, un usuario con el rol `admin` SHALL ver una sección "Servicios" con una entrada por
microservicio con página de destino. Un usuario con uno o más roles `<servicio>:admin` sin `admin` SHALL
ver solo las entradas de esos servicios cuya página acepta su rol: Usuarios (la administración
de identity) para `identity:admin` y Catálogo para `catalog:admin`. Todas las etiquetas SHALL estar en
español. Un usuario sin entradas MUST NOT ver la sección. La sección MUST NOT
incluir Ventas mientras sales no tenga una página de administración, ni herramientas como Mailpit.

#### Scenario: Administrador
- **GIVEN** un usuario con el rol `admin`
- **WHEN** abre el menú
- **THEN** la sección "Servicios" tiene las entradas Usuarios, Catálogo, Pagos y Notificaciones, y no tiene Ventas ni Mailpit

#### Scenario: Administrador de un servicio
- **GIVEN** un usuario con el rol `identity:admin` y sin `admin`
- **WHEN** abre el menú
- **THEN** la sección "Servicios" tiene solo la entrada Usuarios

#### Scenario: Administrador de un servicio sin entrada
- **GIVEN** un usuario con los roles `sales:admin`, `payments:admin` y `notifications:admin`, y sin `admin`
- **WHEN** abre el menú
- **THEN** no ve la sección "Servicios"

#### Scenario: Cliente sin administración
- **GIVEN** un usuario con solo el rol `customer`
- **WHEN** abre el menú
- **THEN** no ve la sección "Servicios"

### Requirement: Destinos de la sección Servicios
Cada entrada de "Servicios" SHALL llevar a la página de administración de su servicio o, en el caso de
Catálogo, a la entrada única: Usuarios → administración de usuarios de identity; Catálogo → `/events`; Pagos →
simulador y liquidaciones; Notificaciones → envíos; Dashboard → inicio.

#### Scenario: Administración de usuarios
- **GIVEN** un administrador con el menú abierto en catalog
- **WHEN** elige "Usuarios"
- **THEN** llega a la página de administración de usuarios de identity

#### Scenario: Envíos de notificaciones
- **GIVEN** un administrador con el menú abierto en sales
- **WHEN** elige "Notificaciones"
- **THEN** llega a la página de envíos de notifications

#### Scenario: Catálogo
- **GIVEN** un administrador con el menú abierto en payments
- **WHEN** elige "Catálogo"
- **THEN** llega a `/events` de catalog

### Requirement: Perfil y cierre de sesión
Con sesión, el menú SHALL terminar con "Perfil", que lleva a la página de cuenta de identity, y
"Cerrar sesión", que envía de forma nativa `POST /api/v1/auth/logout` a identity con `next` en la entrada
única.

#### Scenario: Perfil
- **GIVEN** un usuario con sesión en payments
- **WHEN** elige "Perfil"
- **THEN** llega a la página de cuenta de identity

#### Scenario: Cerrar sesión
- **GIVEN** un usuario con sesión en notifications
- **WHEN** elige "Cerrar sesión"
- **THEN** identity revoca su sesión, borra las cookies y lo lleva a `/events` de catalog, donde el menú aparece como visitante

#### Scenario: Orden del menú
- **GIVEN** `TICKETERA_MENU_MIS_EVENTOS=true` y un administrador que también es event owner
- **WHEN** abre el menú
- **THEN** ve, en este orden: la sección "Servicios", "Mis eventos", "Perfil" y "Cerrar sesión"

### Requirement: Entradas de páginas no disponibles
Las entradas "Dashboard" y "Mis eventos" SHALL mostrarse solo cuando su página está marcada como
disponible en la configuración. Por defecto, mientras esas páginas no existan, MUST NOT mostrarse.

#### Scenario: Dashboard todavía no disponible
- **GIVEN** la configuración por defecto
- **WHEN** un administrador abre el menú
- **THEN** la sección "Servicios" no incluye "Dashboard"

#### Scenario: Dashboard habilitado
- **GIVEN** el dashboard marcado como disponible en la configuración
- **WHEN** un administrador abre el menú
- **THEN** la sección "Servicios" incluye "Dashboard"

#### Scenario: Mis eventos todavía no disponible
- **GIVEN** la configuración por defecto
- **WHEN** un event owner abre el menú
- **THEN** no ve "Mis eventos"

### Requirement: URLs de las interfaces por configuración
La URL de la interfaz de cada servicio que usa el menú SHALL configurarse con una variable de
entorno por servicio, `TICKETERA_<SERVICIO>_UI_URL`, con valor por defecto
`http://localhost:300N` según el número de orden del servicio. Todos los destinos del menú SHALL
armarse a partir de esas URLs.

#### Scenario: Valores por defecto
- **GIVEN** un servicio sin ninguna variable `TICKETERA_*_UI_URL` definida
- **WHEN** un administrador abre el menú
- **THEN** la entrada Pagos lleva a `http://localhost:3004/simulador` y la entrada Usuarios a `http://localhost:3001/admin/usuarios`

#### Scenario: URL configurada
- **GIVEN** `TICKETERA_PAYMENTS_UI_URL` igual a `https://pagos.ejemplo.test`
- **WHEN** un administrador abre el menú
- **THEN** la entrada Pagos lleva a `https://pagos.ejemplo.test/simulador`

### Requirement: Uso con teclado y cierre del desplegable
Con sesión, el desplegable SHALL abrirse con click o con Enter o Espacio sobre el ícono, recorrerse con el
teclado y cerrarse con Escape o con un click fuera de él. Al cerrarse, el foco SHALL volver al
ícono.

#### Scenario: Teclado
- **GIVEN** un usuario con sesión y el foco en el ícono del menú
- **WHEN** se presiona Enter, se recorren las entradas con el teclado y se presiona Escape
- **THEN** el menú se abre, permite llegar a cada entrada, se cierra y el foco vuelve al ícono

#### Scenario: Click afuera
- **GIVEN** el menú abierto
- **WHEN** se hace click en otra parte de la página
- **THEN** el menú se cierra

### Requirement: El menú no expone credenciales
El menú MUST NOT mostrar, guardar en el estado de la página ni registrar en logs el access token,
el refresh token ni el valor de las cookies. Solo SHALL usar del token los roles y si la sesión es válida.

#### Scenario: Estado de la página sin token
- **GIVEN** un usuario con sesión
- **WHEN** se inspecciona el estado que la página envía al navegador
- **THEN** contiene los roles, y no contiene el token ni el valor de la cookie
