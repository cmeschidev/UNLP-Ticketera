# sales/tickets Specification

## Purpose

Define las entradas (tickets) que sales emite al confirmarse una compra: una por entrada, con un
código público imposible de adivinar, sin duplicados ni asientos vendidos dos veces, y cómo el
cliente las consulta por API y en "mis entradas".

## Requirements

### Requirement: Un ticket por entrada
Al confirmarse una compra, sales SHALL emitir un ticket `VALIDO` por cada asiento numerado y
tantos tickets como la cantidad de cada ítem general, con el evento, el sector, el asiento (si lo
hay), el dueño de la orden y el precio unitario histórico de la reserva como precio pagado.

#### Scenario: Compra mixta
- **GIVEN** una orden de A1 y A2 de "Platea" a 15000.00 y 3 entradas de "Campo" a 8000.00
- **WHEN** se confirma la compra
- **THEN** se emiten 5 tickets `VALIDO`: dos con su asiento y precio `"15000.00"` y tres de
  "Campo" sin asiento y precio `"8000.00"`

#### Scenario: Sin pago confirmado
- **GIVEN** una orden `PENDIENTE` o `VENCIDA`
- **WHEN** se consultan sus tickets
- **THEN** la orden no tiene tickets

### Requirement: Código público del ticket
Cada ticket SHALL tener un código público único, generado al azar (UUID v4) y no secuencial, que
es su único identificador expuesto: el id interno no SHALL aparecer en ninguna respuesta.

#### Scenario: Códigos distintos
- **WHEN** se emiten los 5 tickets de una compra
- **THEN** cada uno tiene un `codigo_ticket` UUID versión 4 distinto

#### Scenario: Sin id interno
- **WHEN** se consultan los tickets por la API
- **THEN** ninguna respuesta incluye el id interno del ticket

### Requirement: Integridad de los tickets en la base
La base SHALL rechazar dos tickets con el mismo código, dos tickets del mismo asiento (aunque uno
esté `CANCELADO` o `DEVUELTO`), un ticket con estado desconocido y un precio pagado negativo.

#### Scenario: Asiento vendido dos veces
- **GIVEN** un ticket del asiento A1
- **WHEN** se intenta insertar otro ticket del asiento A1
- **THEN** la base lo rechaza

#### Scenario: Código duplicado
- **WHEN** se intenta insertar un ticket con un `codigo_ticket` existente
- **THEN** la base lo rechaza

### Requirement: Tickets de una orden
`GET /api/v1/orders/{order_id}/tickets` SHALL responder 200 al dueño de la orden o a un `admin`
con sus tickets (código, estado, evento, sector, fila y número si es numerado, precio pagado y
fecha). Una orden inexistente o ajena SHALL responder 404 `ORDER_NOT_FOUND`; un anónimo, 401, y un
token de servicio, 403.

#### Scenario: Orden pagada
- **WHEN** el dueño consulta los tickets de su orden `PAGADA` de 5 entradas
- **THEN** responde 200 con los 5 tickets

#### Scenario: Orden pendiente
- **WHEN** el dueño consulta los tickets de su orden `PENDIENTE`
- **THEN** responde 200 con una lista vacía

#### Scenario: Orden ajena
- **WHEN** otro `customer` consulta los tickets de esa orden
- **THEN** responde 404 `ORDER_NOT_FOUND`

#### Scenario: Administrador
- **WHEN** un `admin` consulta los tickets de la orden de otro usuario
- **THEN** responde 200 con sus tickets

### Requirement: Mis entradas por la API
`GET /api/v1/tickets` SHALL exigir el rol `customer` y responder 200 con los tickets del usuario
autenticado, de todas sus compras, del más reciente al más antiguo, con el nombre y la fecha del
evento. Nunca SHALL incluir tickets de otro usuario.

#### Scenario: Cliente con dos compras
- **GIVEN** un `customer` con una compra de 2 entradas y otra de 3
- **WHEN** consulta `GET /api/v1/tickets`
- **THEN** responde 200 con sus 5 tickets, los de la compra más reciente primero

#### Scenario: Cliente sin compras
- **WHEN** un `customer` sin compras consulta sus tickets
- **THEN** responde 200 con una lista vacía

#### Scenario: Tickets de otros usuarios
- **GIVEN** tickets de los usuarios U1 y U2
- **WHEN** U1 consulta sus tickets
- **THEN** la respuesta solo tiene los de U1

#### Scenario: Sin sesión o sin rol
- **WHEN** se consulta sin token, o con un token de servicio o de un usuario sin `customer`
- **THEN** responde 401 o 403 respectivamente

#### Scenario: Sin caché compartida
- **WHEN** se consultan los tickets
- **THEN** la respuesta tiene `Cache-Control: no-store`

### Requirement: Tickets en la página de la compra
Con la compra confirmada, la página `/compra/{orden_id}` SHALL listar sus tickets con el sector, la
fila y el número (o "General"), el precio pagado y el código del ticket, y un link a
`/mis-entradas`.

#### Scenario: Compra confirmada
- **WHEN** el dueño abre la compra `PAGADA` de A1 y 3 entradas de "Campo"
- **THEN** ve 4 tickets, cada uno con su código, y el link a "Mis entradas"

### Requirement: Página de mis entradas
La página `/mis-entradas` SHALL exigir sesión y mostrar los tickets del usuario agrupados por
evento, con el sector, la fila y el número (o "General"), el estado y el código. Sin tickets SHALL
mostrar "Todavía no tenés entradas" con un link al evento demo.

#### Scenario: Cliente con tickets
- **GIVEN** un `customer` con 4 tickets del evento demo
- **WHEN** abre `http://localhost:3003/mis-entradas`
- **THEN** ve el evento demo con sus 4 tickets

#### Scenario: Cliente sin tickets
- **WHEN** un `customer` sin compras abre la página
- **THEN** ve "Todavía no tenés entradas"

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión abre `/mis-entradas`
- **THEN** la página lo lleva al login de identity
