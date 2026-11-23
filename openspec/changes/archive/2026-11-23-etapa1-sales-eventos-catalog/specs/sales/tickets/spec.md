# Spec Delta

## MODIFIED Requirements

### Requirement: Detalle de un ticket por la API
`POST /api/v1/tickets/consulta`, con `{"codigo_ticket": "<uuid>"}` en el cuerpo, SHALL responder 200
al dueño del ticket o a un `admin` con su código, estado, orden, evento (nombre, inicio y fin),
sector, fila y número si es numerado, precio pagado y fecha de emisión, sin el id interno y con
`Cache-Control: no-store`. Es una consulta sin efectos: no exige `Idempotency-Key`.

#### Scenario: Ticket numerado del dueño
- **GIVEN** un `customer` con el ticket de A1 de "Platea" de un evento, pagado a 15000.00
- **WHEN** consulta `POST /api/v1/tickets/consulta` con el código de ese ticket
- **THEN** responde 200 con estado `VALIDO`, el evento, "Platea", fila "A", número 1, precio
  `"15000.00"` y el id de su orden

#### Scenario: Ticket general
- **WHEN** el dueño consulta un ticket de "Campo"
- **THEN** responde 200 con sector "Campo" y `asiento_evento_id`, `fila` y `numero` nulos

#### Scenario: Administrador
- **WHEN** un `admin` consulta el ticket de otro usuario
- **THEN** responde 200

#### Scenario: Sin id interno ni caché
- **WHEN** el dueño consulta su ticket
- **THEN** la respuesta no incluye el id interno del ticket y tiene `Cache-Control: no-store`

#### Scenario: Consultas repetidas
- **WHEN** el dueño repite la misma consulta
- **THEN** cada respuesta es igual y el ticket no cambia

### Requirement: Página de mis entradas
La página `/mis-entradas` SHALL exigir sesión y mostrar los tickets del usuario agrupados por
evento, con el sector, la fila y el número (o "General"), el estado y el código, cada uno con un
acceso a su detalle en `/entradas`. Sin tickets SHALL mostrar "Todavía no tenés entradas" con un
link al catálogo de eventos de catalog.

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
- **THEN** ve "Todavía no tenés entradas"

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión abre `/mis-entradas`
- **THEN** la página lo lleva al login de identity

### Requirement: Página del detalle de un ticket
La página `/entradas` SHALL exigir sesión y mostrar, para la entrada elegida en "Mis entradas" o en
la compra, a su dueño (o a un `admin`) el evento con su fecha y hora, el sector, el lugar (fila y
asiento, o "General"), el estado, el precio pagado y el código, con links a la compra y a "Mis
entradas". El código no SHALL aparecer en la URL. Una entrada ajena o inexistente SHALL mostrar
"Entrada no encontrada".

#### Scenario: Entrada numerada
- **GIVEN** el dueño en `/mis-entradas`
- **WHEN** elige su entrada de A1
- **THEN** el navegador va a `http://localhost:3003/entradas`, sin el código en la URL, y ve el
  evento, "Platea", "Fila A, asiento 1", "Válida", el precio y el código, con los links "Ver la
  compra" y "Mis entradas"

#### Scenario: Entrada general
- **WHEN** el dueño elige una entrada de "Campo"
- **THEN** ve "Campo" y "General" como lugar

#### Scenario: Entrada ajena o inexistente
- **GIVEN** un código que no es del usuario o que no existe
- **WHEN** se abre su detalle
- **THEN** la página muestra "Entrada no encontrada"

#### Scenario: Sin entrada elegida
- **WHEN** se abre `/entradas` directamente, sin haber elegido una entrada
- **THEN** la página lleva a `/mis-entradas`

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión abre `/entradas`
- **THEN** la página lo lleva al login de identity

#### Scenario: Base no disponible
- **GIVEN** la base de sales no responde
- **WHEN** el dueño elige una entrada
- **THEN** ve un aviso de que la entrada no se pudo consultar, sin error
