## MODIFIED Requirements

### Requirement: Integridad de los tickets en la base
La base SHALL rechazar dos tickets con el mismo código, dos tickets del mismo asiento (aunque uno
esté `CANCELADO` o `DEVUELTO`), un ticket con estado desconocido, un precio pagado negativo y un
ticket con usuario e invitado o sin ninguno de los dos.

#### Scenario: Asiento vendido dos veces
- **GIVEN** un ticket del asiento A1
- **WHEN** se intenta insertar otro ticket del asiento A1
- **THEN** la base lo rechaza

#### Scenario: Código duplicado
- **WHEN** se intenta insertar un ticket con un `codigo_ticket` existente
- **THEN** la base lo rechaza

#### Scenario: Ticket con dos dueños o sin dueño
- **WHEN** se intenta insertar un ticket con `usuario_id` e `invitado_id`, o sin ninguno de los dos
- **THEN** la base lo rechaza

### Requirement: Tickets de una orden
`GET /api/v1/orders/{order_id}/tickets` SHALL responder 200 al dueño de la orden, por sesión o por
token de invitado, o a un `admin` con sus tickets (código, estado, evento, sector, fila y número si
es numerado, precio pagado y fecha). Una orden inexistente o ajena SHALL responder 404
`ORDER_NOT_FOUND`; sin sesión ni token de invitado, 401, y un token de servicio, 403.

#### Scenario: Orden pagada
- **WHEN** el dueño consulta los tickets de su orden `PAGADA` de 5 entradas
- **THEN** responde 200 con los 5 tickets

#### Scenario: Orden pagada de un invitado
- **GIVEN** la orden `PAGADA` de 2 entradas del token T1
- **WHEN** se consultan sus tickets con T1, sin sesión
- **THEN** responde 200 con los 2 tickets

#### Scenario: Orden pendiente
- **WHEN** el dueño consulta los tickets de su orden `PENDIENTE`
- **THEN** responde 200 con una lista vacía

#### Scenario: Orden ajena
- **WHEN** otro `customer` u otro token de invitado consulta los tickets de esa orden
- **THEN** responde 404 `ORDER_NOT_FOUND`

#### Scenario: Administrador
- **WHEN** un `admin` consulta los tickets de la orden de otro usuario o de un invitado
- **THEN** responde 200 con sus tickets

### Requirement: Detalle de un ticket por la API
`POST /api/v1/tickets/consulta`, con `{"codigo_ticket": "<uuid>"}` en el cuerpo, SHALL responder 200
al dueño del ticket, por sesión o por token de invitado, o a un `admin` con su código, estado, orden,
evento (nombre, inicio y fin), sector, fila y número si es numerado, precio pagado y fecha de emisión,
sin el id interno y con `Cache-Control: no-store`. Es una consulta sin efectos: no exige
`Idempotency-Key`.

#### Scenario: Ticket numerado del dueño
- **GIVEN** un `customer` con el ticket de A1 de "Platea" de un evento, pagado a 15000.00
- **WHEN** consulta `POST /api/v1/tickets/consulta` con el código de ese ticket
- **THEN** responde 200 con estado `VALIDO`, el evento, "Platea", fila "A", número 1, precio
  `"15000.00"` y el id de su orden

#### Scenario: Ticket de un invitado
- **GIVEN** un ticket de la orden del token T1
- **WHEN** se consulta su código con T1, sin sesión
- **THEN** responde 200 con el ticket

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

### Requirement: Ticket ajeno o inexistente
Un código de ticket inexistente o de otro dueño SHALL responder 404 `TICKET_NOT_FOUND`, con la misma
respuesta en los dos casos y sin el código, sin revelar si el código existe. Un cuerpo sin
`codigo_ticket` o con un valor que no es UUID SHALL responder 422; sin sesión ni token de invitado,
401, y un token de servicio, 403.

#### Scenario: Ticket de otro cliente
- **GIVEN** un ticket del usuario U1
- **WHEN** el usuario U2, con rol `customer`, consulta su código
- **THEN** responde 404 `TICKET_NOT_FOUND`, igual que para un código inexistente

#### Scenario: Ticket de otro invitado
- **GIVEN** un ticket del token T1
- **WHEN** se consulta su código con el token T2
- **THEN** responde 404 `TICKET_NOT_FOUND`

#### Scenario: Código inexistente
- **WHEN** se consulta un UUID que no es el código de ningún ticket
- **THEN** responde 404 `TICKET_NOT_FOUND`

#### Scenario: Cuerpo inválido
- **WHEN** se consulta con `{"codigo_ticket": "abc"}` o sin `codigo_ticket`
- **THEN** responde 422

#### Scenario: Sin sesión o token de servicio
- **WHEN** se consulta un ticket sin sesión ni token de invitado, o con un token de servicio
- **THEN** responde 401 o 403 respectivamente

### Requirement: Página del detalle de un ticket
La página `/entradas` SHALL mostrar, para la entrada elegida en "Mis entradas" o en la compra, a su
dueño, por sesión o por la cookie de invitado, o a un `admin` el evento con su fecha y hora, el
sector, el lugar (fila y asiento, o "General"), el estado, el precio pagado y el código, con links a
la compra y, con sesión, a "Mis entradas". El código no SHALL aparecer en la URL. Una entrada ajena o
inexistente SHALL mostrar "Entrada no encontrada".

#### Scenario: Entrada numerada
- **GIVEN** el dueño en `/mis-entradas`
- **WHEN** elige su entrada de A1
- **THEN** el navegador va a `http://localhost:3003/entradas`, sin el código en la URL, y ve el
  evento, "Platea", "Fila A, asiento 1", "Válida", el precio y el código, con los links "Ver la
  compra" y "Mis entradas"

#### Scenario: Entrada de un invitado
- **GIVEN** un invitado sin sesión en la página de su compra confirmada
- **WHEN** elige una de sus entradas
- **THEN** ve el detalle con el link "Ver la compra" y sin "Mis entradas"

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
- **WHEN** un visitante sin sesión ni cookie de invitado abre `/entradas`
- **THEN** la página lo lleva al login de identity

#### Scenario: Base no disponible
- **GIVEN** la base de sales no responde
- **WHEN** el dueño elige una entrada
- **THEN** ve un aviso de que la entrada no se pudo consultar, sin error
