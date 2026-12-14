## MODIFIED Requirements

### Requirement: Página de mis entradas
La página `/mis-entradas` SHALL exigir sesión y mostrar los tickets del usuario agrupados por
evento, con su imagen (o la inicial del nombre si no tiene), fecha, hora y lugar. Cada ticket SHALL mostrar el sector, la fila y el número (o "General"), el estado y el
código, con un acceso a su detalle en `/entradas`. Sin tickets SHALL mostrar "Todavía no tenés
entradas", con el link al catálogo de eventos de catalog solo para quien puede comprar (rol
`customer` sin `admin` ni `event_owner`).

#### Scenario: Cliente con tickets
- **GIVEN** un `customer` con 4 tickets de un evento
- **WHEN** abre `http://localhost:3003/mis-entradas`
- **THEN** ve ese evento destacado con sus 4 tickets

#### Scenario: Evento con imagen y lugar
- **GIVEN** un evento con `imagen_tile` `eventos/recital.webp` y lugar "Teatro Argentino"
- **WHEN** aparece en la lista de próximos
- **THEN** muestra la imagen servida por catalog en `/eventos/recital.webp` y el lugar "Teatro Argentino"

#### Scenario: Evento sin imagen
- **GIVEN** un evento "Obra de teatro" sin imágenes en catalog
- **WHEN** aparece en la página
- **THEN** muestra la letra "O" en el lugar de la imagen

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

## ADDED Requirements

### Requirement: Próximo evento y pasados en mis entradas
En `/mis-entradas`, el próximo evento no terminado SHALL ir destacado arriba, con una cuenta
regresiva en días de calendario de Argentina ("Hoy", "Mañana", "Faltan N días") y sus entradas
desplegadas. Los demás eventos no terminados SHALL ir debajo, en "Próximos", ordenados por inicio
ascendente. Los terminados SHALL ir al final, en "Pasados", atenuados, con "Finalizado" y ordenados
por inicio descendente.

#### Scenario: Próximo, próximos y pasados
- **GIVEN** un `customer` con entradas para un evento dentro de 8 días, otro dentro de 28 días y otro que ya terminó
- **WHEN** abre `/mis-entradas`
- **THEN** ve destacado el de 8 días con "Faltan 8 días", debajo el de 28 días en "Próximos" y al final el terminado en "Pasados" con "Finalizado"

#### Scenario: Evento hoy y mañana
- **GIVEN** un evento que empieza hoy a las 21:00 en hora de Argentina y otro que empieza mañana
- **WHEN** el cliente abre la página
- **THEN** el de hoy muestra "Hoy" y el de mañana, "Mañana"
