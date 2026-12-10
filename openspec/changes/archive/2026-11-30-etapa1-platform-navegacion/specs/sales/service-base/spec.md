# Spec Delta

## REMOVED Requirements

### Requirement: Página inicial con sesión
**Reason**: La `/` era una página de prueba que mostraba la sesión. Ahora redirige a la entrada única de tiketeAR.
**Migration**: El comportamiento de la `/` lo define `platform/navigation` (Raíz de cada servicio). La sesión de un usuario se sigue pudiendo comprobar con `GET /api/v1/sesion`.

## MODIFIED Requirements

### Requirement: Encabezado de las páginas de sales
Las páginas de evento, reserva, compra, entrada, mis entradas y mis reservas SHALL mostrar el mismo
encabezado: el logo con link a `/events` de catalog; "Mis reservas", solo para un `customer` con
reservas pendientes o en proceso de pago; y el menú de usuario al final, que ofrece "Mis entradas". El
encabezado MUST NOT mostrar "Inicio" ni "Mis entradas", y no consulta los tickets del usuario.

#### Scenario: Visitante sin sesión
- **GIVEN** un visitante sin sesión
- **WHEN** abre `http://localhost:3003/eventos/e-1`
- **THEN** el encabezado muestra el logo y el menú de usuario, sin "Inicio", "Mis reservas" ni
  "Mis entradas"

#### Scenario: Logo hacia el catálogo
- **GIVEN** cualquier página de sales con encabezado
- **WHEN** se elige el logo
- **THEN** lleva a `/events` de la interfaz de catalog

#### Scenario: Cliente con reservas pendientes y entradas
- **GIVEN** un `customer` con una reserva pendiente y tickets comprados
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra, en este orden, el logo, "Mis reservas" y el menú de usuario, sin
  "Inicio" ni "Mis entradas"

#### Scenario: Cliente sin reservas ni entradas
- **GIVEN** un `customer` sin reservas pendientes
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra solo el logo y el menú de usuario

#### Scenario: Usuario sin rol customer
- **GIVEN** un usuario con sesión y solo los roles `event_owner` o `admin`
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra el logo y el menú de usuario, sin "Mis reservas" ni "Mis entradas"
