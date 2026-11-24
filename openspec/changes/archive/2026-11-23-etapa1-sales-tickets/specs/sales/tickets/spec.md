# Spec Delta

## ADDED Requirements

### Requirement: Detalle de un ticket por la API
`POST /api/v1/tickets/consulta`, con `{"codigo_ticket": "<uuid>"}` en el cuerpo, SHALL responder 200
al dueño del ticket o a un `admin` con su código, estado, orden, evento (nombre, inicio y fin),
sector, fila y número si es numerado, precio pagado y fecha de emisión, sin el id interno y con
`Cache-Control: no-store`. Es una consulta sin efectos: no exige `Idempotency-Key`.

#### Scenario: Ticket numerado del dueño
- **GIVEN** un `customer` con el ticket de A1 de "Platea" del evento demo, pagado a 15000.00
- **WHEN** consulta `POST /api/v1/tickets/consulta` con el código de ese ticket
- **THEN** responde 200 con estado `VALIDO`, el evento demo, "Platea", fila "A", número 1, precio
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

### Requirement: Ticket ajeno o inexistente
Un código de ticket inexistente o de otro usuario SHALL responder 404 `TICKET_NOT_FOUND`, con la misma
respuesta en los dos casos y sin el código, sin revelar si el código existe. Un cuerpo sin
`codigo_ticket` o con un valor que no es UUID SHALL responder 422; un anónimo, 401, y un token de
servicio, 403.

#### Scenario: Ticket de otro cliente
- **GIVEN** un ticket del usuario U1
- **WHEN** el usuario U2, con rol `customer`, consulta su código
- **THEN** responde 404 `TICKET_NOT_FOUND`, igual que para un código inexistente

#### Scenario: Código inexistente
- **WHEN** se consulta un UUID que no es el código de ningún ticket
- **THEN** responde 404 `TICKET_NOT_FOUND`

#### Scenario: Cuerpo inválido
- **WHEN** se consulta con `{"codigo_ticket": "abc"}` o sin `codigo_ticket`
- **THEN** responde 422

#### Scenario: Sin sesión o token de servicio
- **WHEN** se consulta un ticket sin token o con un token de servicio
- **THEN** responde 401 o 403 respectivamente

### Requirement: El código no queda en la bitácora de solicitudes
El código del ticket SHALL viajar solo en el cuerpo de la consulta: la entrada de la bitácora de
solicitudes SHALL tener el path `/api/v1/tickets/consulta`, sin el código en el path ni en la query,
y quedar asociada al `user_id` de quien consulta.

#### Scenario: Consulta registrada
- **WHEN** el dueño consulta su ticket por la API
- **THEN** la entrada de la bitácora tiene el path `/api/v1/tickets/consulta`, el `user_id` del
  dueño y no contiene el código del ticket

#### Scenario: Consulta rechazada
- **WHEN** otro usuario consulta un código ajeno
- **THEN** la entrada de la bitácora registra el 404 y tampoco contiene el código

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
  evento demo, "Platea", "Fila A, asiento 1", "Válida", el precio y el código, con los links "Ver la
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

## MODIFIED Requirements

### Requirement: Tickets en la página de la compra
Con la compra confirmada, la página `/compra/{orden_id}` SHALL listar sus tickets con el sector, la
fila y el número (o "General"), el precio pagado y el código del ticket, cada uno con un acceso a su
detalle en `/entradas`, y un link a `/mis-entradas`.

#### Scenario: Compra confirmada
- **WHEN** el dueño abre la compra `PAGADA` de A1 y 3 entradas de "Campo"
- **THEN** ve 4 tickets, cada uno con su código, y el link a "Mis entradas"

#### Scenario: Detalle desde la compra
- **WHEN** el dueño abre la compra `PAGADA` y elige uno de sus tickets
- **THEN** llega a `/entradas` con el detalle de ese ticket, sin el código en la URL

### Requirement: Página de mis entradas
La página `/mis-entradas` SHALL exigir sesión y mostrar los tickets del usuario agrupados por
evento, con el sector, la fila y el número (o "General"), el estado y el código, cada uno con un
acceso a su detalle en `/entradas`. Sin tickets SHALL mostrar "Todavía no tenés entradas" con un
link al evento demo.

#### Scenario: Cliente con tickets
- **GIVEN** un `customer` con 4 tickets del evento demo
- **WHEN** abre `http://localhost:3003/mis-entradas`
- **THEN** ve el evento demo con sus 4 tickets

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
