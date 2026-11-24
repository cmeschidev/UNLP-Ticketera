# Spec Delta

## MODIFIED Requirements

### Requirement: Encabezado y representación segura
El encabezado de `/events` SHALL terminar con el menú de usuario compartido (`platform/user-menu`) y
MUST NOT mostrar links ni botones de sesión propios. Los datos del evento SHALL renderizarse como
texto escapado, sin interpretar HTML ni scripts.

#### Scenario: Encabezado con sesión válida
- **GIVEN** un navegador con un access token válido
- **WHEN** se abre la página
- **THEN** el encabezado muestra el menú de usuario con sesión, sin "Mi cuenta" ni "Cerrar sesión" fuera del menú

#### Scenario: Encabezado de un visitante
- **GIVEN** un navegador sin sesión
- **WHEN** se abre la página
- **THEN** el encabezado muestra el ícono que lleva al login, sin "Ingresar" ni "Registrarse" propios

#### Scenario: Contenido hostil en un evento
- **GIVEN** un evento publicado cuyo `nombre` contiene `<script>alert(1)</script>`
- **WHEN** se abre la página
- **THEN** el texto aparece escapado como contenido visible, no hay elemento `script` inyectado y no se ejecuta código
