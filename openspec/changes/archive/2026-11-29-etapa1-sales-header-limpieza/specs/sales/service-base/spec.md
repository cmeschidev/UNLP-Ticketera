# Spec Delta

## ADDED Requirements

### Requirement: Encabezado de las páginas de sales
Las páginas de evento, reserva, compra, entrada, mis entradas y mis reservas SHALL mostrar el mismo
encabezado: el logo, que lleva a `/events` de catalog; "Mis reservas", solo para un `customer` con
reservas pendientes o en proceso de pago; "Mis entradas", solo para un `customer` con tickets; y el menú de usuario como
último elemento. El encabezado MUST NOT mostrar un link "Inicio", porque repite lo que hace el logo.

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
- **THEN** el encabezado muestra, en este orden, el logo, "Mis reservas", "Mis entradas" y el menú
  de usuario, sin "Inicio"

#### Scenario: Cliente sin reservas ni entradas
- **GIVEN** un `customer` sin reservas pendientes ni tickets
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra solo el logo y el menú de usuario

#### Scenario: Usuario sin rol customer
- **GIVEN** un usuario con sesión y solo los roles `event_owner` o `admin`
- **WHEN** abre una página de sales con encabezado
- **THEN** el encabezado muestra el logo y el menú de usuario, sin "Mis reservas" ni "Mis entradas"
