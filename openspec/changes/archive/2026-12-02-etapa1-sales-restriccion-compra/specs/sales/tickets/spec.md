# Spec Delta

## MODIFIED Requirements

### Requirement: Página de mis entradas
La página `/mis-entradas` SHALL exigir sesión y mostrar los tickets del usuario agrupados por
evento, con el sector, la fila y el número (o "General"), el estado y el código, cada uno con un
acceso a su detalle en `/entradas`. Sin tickets SHALL mostrar "Todavía no tenés entradas", con un
link al catálogo de eventos de catalog solo si el usuario puede comprar: tiene el rol `customer` y
no tiene `admin` ni `event_owner`.

#### Scenario: Cliente con tickets
- **GIVEN** un `customer` con 4 tickets de un evento
- **WHEN** abre `http://localhost:3003/mis-entradas`
- **THEN** ve ese evento con sus 4 tickets

#### Scenario: Detalle desde mis entradas
- **GIVEN** un `customer` con tickets
- **WHEN** elige uno en `/mis-entradas`
- **THEN** llega a `/entradas` con el detalle de ese ticket, sin el código en la URL

#### Scenario: Cliente sin tickets
- **WHEN** un `customer` sin compras abre la página
- **THEN** ve "Todavía no tenés entradas" con el link al catálogo de eventos

#### Scenario: Admin con entradas compradas antes
- **GIVEN** un usuario con solo el rol `admin` y tickets de una compra anterior
- **WHEN** abre `/mis-entradas`
- **THEN** ve sus tickets agrupados por evento, con acceso al detalle de cada uno

#### Scenario: Admin sin tickets
- **GIVEN** un usuario con el rol `admin`, tenga o no `customer`, que nunca compró
- **WHEN** abre la página
- **THEN** ve "Todavía no tenés entradas", sin el link al catálogo

#### Scenario: Event owner sin tickets
- **GIVEN** un usuario con `event_owner` y `customer` que nunca compró
- **WHEN** abre la página
- **THEN** ve "Todavía no tenés entradas", sin el link al catálogo

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión abre `/mis-entradas`
- **THEN** la página lo lleva al login de identity
