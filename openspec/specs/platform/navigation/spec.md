# platform/navigation Specification

## Purpose
Navegación común a las interfaces de tiketeAR: cuál es la entrada a toda la aplicación, adónde llevan el
logo y la raíz de cada servicio, y a qué página llega cada persona al iniciar sesión según sus roles.

## Requirements

### Requirement: Entrada única
La entrada a toda la aplicación SHALL ser la página pública `/events` de catalog, con la URL que resulta
de la configuración de la interfaz de catalog.

#### Scenario: URL configurada
- **GIVEN** `TICKETERA_CATALOG_UI_URL` igual a `https://eventos.ejemplo.test`
- **WHEN** una persona usa el logo de cualquier servicio
- **THEN** llega a `https://eventos.ejemplo.test/events`

### Requirement: Logo con link a la entrada
En todas las páginas con header de identity, catalog, sales, payments y notifications, el logo SHALL ser
un link a la entrada única, con nombre accesible, con sesión y sin ella. El destino SHALL tomarse de la
configuración del servicio en ejecución, sin recompilar la interfaz.

#### Scenario: Logo desde otro servicio
- **GIVEN** un administrador en `/simulador` de payments
- **WHEN** activa el logo
- **THEN** llega a `/events` de catalog

#### Scenario: Logo sin sesión
- **GIVEN** un visitante en la página de login de identity
- **WHEN** activa el logo
- **THEN** llega a `/events` de catalog

#### Scenario: Estado de la página sin cargar
- **GIVEN** una página cuyo estado no llegó a cargar
- **WHEN** se activa el logo
- **THEN** lleva a la URL de la entrada configurada al compilar la interfaz

### Requirement: Raíz de cada servicio
La `/` de las interfaces de identity, catalog, sales, payments y notifications SHALL redirigir a la
entrada única sin pedir sesión, y SHALL ofrecer un link a la entrada por si la redirección no llega a
ejecutarse. MUST NOT mostrar datos de la sesión.

#### Scenario: Raíz sin sesión
- **WHEN** un visitante abre `http://localhost:3004/`
- **THEN** llega a `http://localhost:3002/events` sin pasar por identity

#### Scenario: Raíz con sesión
- **GIVEN** un usuario con sesión
- **WHEN** abre `http://localhost:3001/`
- **THEN** llega a `http://localhost:3002/events`

#### Scenario: Identity no disponible
- **GIVEN** identity detenido
- **WHEN** se abre `http://localhost:3003/`
- **THEN** se llega a `http://localhost:3002/events`

### Requirement: URL de inicio según los roles
Cada persona con sesión SHALL tener una URL de inicio, la primera que corresponda a sus roles:
1. `admin`: `/admin/usuarios` de identity.
2. `identity:admin`: `/admin/usuarios` de identity.
3. `event_owner`: `/owner/events` de catalog.
4. `customer`: `/mis-entradas` de sales.
5. Cualquier otro caso: la entrada única.

Las URLs SHALL armarse con la configuración de cada interfaz, y ningún servicio SHALL definir otra regla
de destino por rol.

#### Scenario: Administrador con otros roles
- **GIVEN** un usuario con los roles `admin`, `event_owner` y `customer`
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3001/admin/usuarios`

#### Scenario: Cliente
- **GIVEN** un usuario con solo el rol `customer`
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3003/mis-entradas`

#### Scenario: Sin roles con destino
- **GIVEN** un usuario con solo el rol `sales:admin`, o sin roles
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3002/events`

### Requirement: URL de inicio de los administradores de un servicio
Un rol `<servicio>:admin` SHALL determinar la URL de inicio solo si su servicio tiene una página de
administración que acepta ese rol. `catalog:admin`, `sales:admin`, `payments:admin`,
`notifications:admin` y `dashboard:admin` MUST NOT determinarla.

#### Scenario: Administrador de identity
- **GIVEN** un usuario con los roles `identity:admin` y `customer`
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3001/admin/usuarios`

#### Scenario: Servicio sin página que acepte el rol
- **GIVEN** un usuario con los roles `payments:admin` y `customer`
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3003/mis-entradas`

#### Scenario: Varios roles sin página
- **GIVEN** un usuario con los roles `notifications:admin`, `sales:admin` y `event_owner`, y `TICKETERA_MENU_MIS_EVENTOS=true`
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3002/owner/events`

### Requirement: Página de eventos del owner por configuración
La página `/owner/events` SHALL considerarse disponible solo si `TICKETERA_MENU_MIS_EVENTOS` está
activada; por defecto está desactivada. Desactivada, la URL de inicio del `event_owner` SHALL ser la
entrada única, aunque también tenga `customer`.

#### Scenario: Página todavía no disponible
- **GIVEN** la configuración por defecto y un usuario con los roles `event_owner` y `customer`
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3002/events`

#### Scenario: Página disponible
- **GIVEN** `TICKETERA_MENU_MIS_EVENTOS=true` y un usuario con los roles `event_owner` y `customer`
- **WHEN** se calcula su URL de inicio
- **THEN** es `http://localhost:3002/owner/events`

#### Scenario: Valor inválido
- **GIVEN** `TICKETERA_MENU_MIS_EVENTOS=quizas`
- **WHEN** se lee la configuración
- **THEN** falla con un mensaje que nombra la variable
