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

### Requirement: Tickets en la página de la compra
Con la compra confirmada, la página `/compra/{orden_id}` SHALL listar sus tickets como talones
compactos, con el sector, la fila y el número (o "General"), el precio pagado, el estado y el código,
cada uno con un acceso a su detalle en `/entradas`. Debajo SHALL ofrecer "Ver mis entradas" como
acción principal (o "Ver mi compra" a un invitado) y un link para seguir explorando el catálogo.

#### Scenario: Compra confirmada
- **WHEN** el dueño abre la compra `PAGADA` de A1 y 3 entradas de "Campo"
- **THEN** ve 4 tickets, cada uno con su código y "Válida", y el botón "Ver mis entradas"

#### Scenario: Detalle desde la compra
- **WHEN** el dueño abre la compra `PAGADA` y elige uno de sus tickets
- **THEN** llega a `/entradas` con el detalle de ese ticket, sin el código en la URL

#### Scenario: Compra confirmada de un invitado
- **WHEN** un invitado abre su compra `PAGADA` con su cookie
- **THEN** ve sus tickets y el botón "Ver mi compra", sin "Ver mis entradas"

#### Scenario: Seguir explorando
- **WHEN** el dueño abre su compra `PAGADA`
- **THEN** ve el link "Seguir explorando eventos" al catálogo de catalog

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
La página `/entradas` SHALL mostrar la entrada elegida a su dueño, por sesión o por la cookie de
invitado, o a un `admin`: un banner del evento con su imagen, fecha, hora, lugar y el estado de la
entrada, y la entrada como un ticket con el sector, la ubicación ("Fila D · Asiento 6" o "General"),
el precio pagado y el código. El código no SHALL aparecer en la URL. Una entrada ajena o
inexistente SHALL mostrar "Entrada no encontrada".

#### Scenario: Entrada numerada
- **GIVEN** el dueño en `/mis-entradas`
- **WHEN** elige su entrada de la fila D, asiento 6, de "Obra de teatro"
- **THEN** el navegador va a `http://localhost:3003/entradas`, sin el código en la URL
- **AND** ve el banner con "Obra de teatro", "Mar 22/12/2026 · 21:00 h", el lugar y el chip "Válida"
- **AND** ve "Platea numerada", "Fila D · Asiento 6", el precio, el código, el botón "Ver la compra"
  y el link "Ver mis entradas"

#### Scenario: Entrada de un invitado
- **GIVEN** un invitado sin sesión en la página de su compra confirmada
- **WHEN** elige una de sus entradas
- **THEN** ve el detalle con el botón "Ver la compra" y sin "Ver mis entradas"

#### Scenario: Entrada general
- **WHEN** el dueño elige una entrada de "Campo"
- **THEN** ve "Campo" y "General" como ubicación

#### Scenario: Evento sin imagen
- **GIVEN** un evento sin `imagen_hero` en catalog
- **WHEN** el dueño abre una de sus entradas
- **THEN** el banner muestra la inicial del nombre del evento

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

### Requirement: Copiar el código de un ticket
El detalle de una entrada válida SHALL ofrecer un botón "Copiar" que copie el código al
portapapeles y muestre "Copiado" por unos segundos.

#### Scenario: Copiar el código
- **GIVEN** el dueño en el detalle de una entrada válida
- **WHEN** toca "Copiar"
- **THEN** el código queda en el portapapeles y el botón dice "Copiado" por unos segundos

#### Scenario: Copiar dos veces
- **GIVEN** el dueño acaba de copiar el código
- **WHEN** vuelve a tocar el botón antes de que vuelva a decir "Copiar"
- **THEN** el código se copia de nuevo y el botón sigue diciendo "Copiado"

### Requirement: Detalle de un ticket que ya no es válido
El detalle de una entrada cancelada o devuelta SHALL mostrar el chip "Cancelada" en gris o
"Devuelta" en naranja, el banner atenuado, el ticket apagado con el código tachado, sin "Copiar", y
el texto "Esta entrada ya no es válida para ingresar.".

#### Scenario: Entrada cancelada
- **GIVEN** una entrada en estado `CANCELADO`
- **WHEN** su dueño abre el detalle
- **THEN** ve el chip "Cancelada", el código tachado, "Esta entrada ya no es válida para ingresar."
  y no ve "Copiar"

#### Scenario: Entrada devuelta
- **GIVEN** una entrada en estado `DEVUELTO`
- **WHEN** su dueño abre el detalle
- **THEN** ve el chip "Devuelta" y no ve "Copiar"
