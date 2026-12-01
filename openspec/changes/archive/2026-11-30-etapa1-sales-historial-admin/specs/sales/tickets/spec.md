# Spec Delta

## MODIFIED Requirements

### Requirement: Mis entradas por la API
`GET /api/v1/tickets` SHALL exigir el rol `customer` o el rol `admin` y responder 200 con los tickets
del usuario autenticado, de todas sus compras, del más reciente al más antiguo, con el nombre y la
fecha del evento. Nunca SHALL incluir tickets de otro usuario.

#### Scenario: Cliente con dos compras
- **GIVEN** un `customer` con una compra de 2 entradas y otra de 3
- **WHEN** consulta `GET /api/v1/tickets`
- **THEN** responde 200 con sus 5 tickets, los de la compra más reciente primero

#### Scenario: Cliente sin compras
- **WHEN** un `customer` sin compras consulta sus tickets
- **THEN** responde 200 con una lista vacía

#### Scenario: Admin con entradas compradas antes
- **GIVEN** un usuario con solo el rol `admin` y 2 tickets de una compra que hizo cuando tenía `customer`
- **WHEN** consulta `GET /api/v1/tickets`
- **THEN** responde 200 con esos 2 tickets

#### Scenario: Admin sin compras
- **GIVEN** un usuario con solo el rol `admin` que nunca compró
- **WHEN** consulta sus tickets
- **THEN** responde 200 con una lista vacía

#### Scenario: Tickets de otros usuarios
- **GIVEN** tickets de los usuarios U1 y U2
- **WHEN** U1 consulta sus tickets, con `customer` o con `admin`
- **THEN** la respuesta solo tiene los de U1

#### Scenario: Sin sesión o sin rol
- **WHEN** se consulta sin token, o con un token de servicio o de un usuario sin `customer` ni `admin`
- **THEN** responde 401 o 403 respectivamente

#### Scenario: Sin caché compartida
- **WHEN** se consultan los tickets
- **THEN** la respuesta tiene `Cache-Control: no-store`

### Requirement: Página de mis entradas
La página `/mis-entradas` SHALL exigir sesión y mostrar los tickets del usuario agrupados por
evento, con el sector, la fila y el número (o "General"), el estado y el código, cada uno con un
acceso a su detalle en `/entradas`. Sin tickets SHALL mostrar "Todavía no tenés entradas", con un
link al catálogo de eventos de catalog solo si el usuario puede comprar: tiene el rol `customer` y
no tiene `admin`.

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

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión abre `/mis-entradas`
- **THEN** la página lo lleva al login de identity
