# Spec Delta

## MODIFIED Requirements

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
