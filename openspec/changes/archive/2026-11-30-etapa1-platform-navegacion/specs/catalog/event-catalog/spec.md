# Spec Delta

## MODIFIED Requirements

### Requirement: Encabezado y representación segura
El encabezado de `/events` SHALL tener el logo con link a la entrada única (`platform/navigation`), "Mis
reservas" para un `customer` con reservas pendientes y, al final, el menú de usuario compartido
(`platform/user-menu`). MUST NOT mostrar links ni botones de sesión propios, "Inicio", "Configuración"
ni "Mis entradas", ni consultar las entradas del usuario a sales. Los datos del evento SHALL renderizarse
como texto escapado, sin interpretar HTML ni scripts.

#### Scenario: Encabezado con sesión válida
- **GIVEN** un navegador con un access token válido
- **WHEN** se abre la página
- **THEN** el encabezado muestra el menú de usuario con sesión, sin "Mi cuenta", "Cerrar sesión", "Inicio", "Configuración" ni "Mis entradas" fuera del menú

#### Scenario: Encabezado de un cliente con reservas pendientes
- **GIVEN** un `customer` con una reserva pendiente
- **WHEN** se abre la página
- **THEN** el encabezado muestra "Mis reservas"

#### Scenario: Encabezado de un visitante
- **GIVEN** un navegador sin sesión
- **WHEN** se abre la página
- **THEN** el encabezado muestra el ícono que lleva al login, sin "Ingresar" ni "Registrarse" propios

#### Scenario: Sales no disponible
- **GIVEN** sales detenido y un `customer` con sesión
- **WHEN** se abre la página
- **THEN** se muestra el catálogo con el encabezado, sin "Mis reservas"

#### Scenario: Contenido hostil en un evento
- **GIVEN** un evento publicado cuyo `nombre` contiene `<script>alert(1)</script>`
- **WHEN** se abre la página
- **THEN** el texto aparece escapado como contenido visible, no hay elemento `script` inyectado y no se ejecuta código
