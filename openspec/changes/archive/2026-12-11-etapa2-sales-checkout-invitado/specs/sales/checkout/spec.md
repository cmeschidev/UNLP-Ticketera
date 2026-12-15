## ADDED Requirements

### Requirement: Checkout de un invitado
El checkout de una reserva de invitado SHALL reconocer al dueño por su token (`X-Guest-Token` o la
cookie `tiketear_invitado`) y exigir el email verificado; sin él SHALL responder 409
`BUYER_NOT_VERIFIED` sin crear orden. La orden SHALL guardar los datos del comprador y el intento
SHALL pedirse con `cliente_id` `invitado:<orden_id>`. Una sesión de `admin` o `event_owner` SHALL
recibir 403; con otra sesión, la reserva se paga como invitado.

#### Scenario: Checkout de un invitado verificado
- **GIVEN** una reserva `PENDIENTE` vigente del token T1, con el email "ana@example.com" verificado
- **WHEN** se llama al checkout con T1 y `Idempotency-Key` K2, sin sesión
- **THEN** responde 201 con una orden `PENDIENTE` y la `checkout_url` de payments con su token de
  checkout, la orden guarda nombre, apellido, email y teléfono del comprador y no tiene `usuario_id`

#### Scenario: Intento de invitado en payments
- **WHEN** se crea la orden de un invitado
- **THEN** sales pide a payments un intento con `cliente_id` `invitado:<orden_id>` y la misma
  `return_url` `http://localhost:3003/compra/{orden_id}`

#### Scenario: Email sin verificar
- **GIVEN** una reserva de invitado con datos guardados y el código sin verificar
- **WHEN** se llama al checkout con su token
- **THEN** responde 409 `BUYER_NOT_VERIFIED`, no hay orden y la reserva sigue `PENDIENTE`

#### Scenario: Sin datos del comprador
- **WHEN** se llama al checkout de una reserva de invitado que no tiene datos guardados
- **THEN** responde 409 `BUYER_NOT_VERIFIED`

#### Scenario: Token ajeno
- **WHEN** se llama al checkout de una reserva de invitado con el token vigente de otro invitado
- **THEN** responde 404 `RESERVATION_NOT_FOUND` y la reserva no cambia

#### Scenario: Sin sesión ni token
- **WHEN** se llama al checkout sin sesión y sin token de invitado, o con un token vencido o desconocido
- **THEN** responde 401 y la reserva no cambia

#### Scenario: Sesión de admin sobre una reserva de invitado
- **GIVEN** un navegador con la cookie del token dueño y una sesión de `admin` o de `event_owner`
- **WHEN** llama al checkout de esa reserva
- **THEN** responde 403 y la reserva no cambia

#### Scenario: Sesión de customer sobre una reserva de invitado
- **GIVEN** un navegador con la cookie del token dueño y una sesión de `customer` que inició después
  de reservar
- **WHEN** llama al checkout de esa reserva con el email verificado
- **THEN** responde 201 con una orden de invitado, sin `usuario_id`, y el intento con `cliente_id`
  `invitado:<orden_id>`

#### Scenario: Checkouts simultáneos de un invitado
- **WHEN** el invitado envía 5 checkouts simultáneos de su reserva verificada
- **THEN** existe una sola orden con un solo intento, y todas las respuestas son 201 o 200 con esa
  orden

#### Scenario: Misma clave en dos reservas del invitado
- **GIVEN** una orden creada con K2 para la reserva R1 del token T1
- **WHEN** el invitado llama al checkout de su reserva R2 con K2
- **THEN** responde 409 `IDEMPOTENCY_KEY_REUSED`

## MODIFIED Requirements

### Requirement: Iniciar el pago de una reserva
`POST /api/v1/reservations/{reservation_id}/checkout` SHALL aceptar al dueño de una reserva de usuario
por su sesión, con el rol `customer` y sin `admin` ni `event_owner`, y al de una reserva de invitado
por su token. Para una reserva `PENDIENTE` vigente SHALL crear su orden en `PENDIENTE` por el total
en `ARS`, pasar la reserva a `PROCESANDO_PAGO`, crear el intento en payments y responder 201 con la
orden y su `checkout_url`.

#### Scenario: Checkout de una reserva vigente
- **GIVEN** una reserva `PENDIENTE` vigente de A1 y 3 entradas de "Campo" por `"39000.00"`
- **WHEN** su dueño llama al checkout con `Idempotency-Key` K2
- **THEN** responde 201 con una orden `PENDIENTE` de `monto_total` `"39000.00"`, `moneda` `ARS` y
  una `checkout_url` de payments, y la reserva queda `PROCESANDO_PAGO`

#### Scenario: Intento creado en payments
- **WHEN** se crea la orden
- **THEN** sales pide a payments un intento con su token de servicio, `Idempotency-Key` K2, el id
  de la orden, el cliente, el monto, el evento y su owner, una descripción de los ítems,
  `return_url` `http://localhost:3003/compra/{orden_id}` y `vence_en` igual al de la reserva

#### Scenario: Sin sesión
- **WHEN** se llama al checkout de una reserva de usuario con solo un token de invitado
- **THEN** responde 404 `RESERVATION_NOT_FOUND` y la reserva no cambia

#### Scenario: Token de servicio o usuario sin customer
- **WHEN** se llama al checkout de una reserva de usuario con un token de servicio o de un usuario
  sin el rol `customer`
- **THEN** responde 403 y la reserva no cambia

#### Scenario: Un admin no paga
- **WHEN** se llama al checkout con un token de un usuario con `admin`, tenga o no `customer`
- **THEN** responde 403 y la reserva no cambia

#### Scenario: Un event owner no paga
- **GIVEN** una reserva `PENDIENTE` vigente de un usuario que ahora tiene `event_owner`, con o sin `customer`
- **WHEN** ese usuario llama al checkout
- **THEN** responde 403 y la reserva no cambia

#### Scenario: Reserva de otro usuario
- **WHEN** otro `customer` llama al checkout de esa reserva
- **THEN** responde 404 `RESERVATION_NOT_FOUND`, igual que para una reserva inexistente, y la
  reserva no cambia

#### Scenario: Id no numérico
- **WHEN** se llama a `POST /api/v1/reservations/abc/checkout`
- **THEN** responde 422

### Requirement: Consultar una orden
`GET /api/v1/orders/{order_id}` SHALL responder 200 al dueño, por sesión o por token de invitado, o a
un `admin` con el id de la orden, su reserva, evento, estado, monto, moneda, `checkout_url` y fechas
de creación y de pago. Una orden inexistente o ajena SHALL responder 404 `ORDER_NOT_FOUND` sin revelar
si existe; sin sesión ni token de invitado, 401, y un token de servicio, 403.

#### Scenario: Dueño de la orden
- **WHEN** el dueño consulta su orden `PAGADA`
- **THEN** responde 200 con estado `PAGADA` y `pagada_en`

#### Scenario: Invitado dueño de la orden
- **WHEN** el invitado consulta su orden con su token, sin sesión
- **THEN** responde 200 con la orden

#### Scenario: Administrador
- **WHEN** un `admin` consulta la orden de otro usuario o de un invitado
- **THEN** responde 200

#### Scenario: Orden ajena o inexistente
- **WHEN** otro `customer` o otro token de invitado consulta la orden, o se consulta la orden 999999
- **THEN** responde 404 `ORDER_NOT_FOUND` en todos los casos

#### Scenario: Sin sesión o token de servicio
- **WHEN** se consulta una orden sin sesión ni token de invitado, o con un token de servicio
- **THEN** responde 401 o 403 respectivamente

#### Scenario: Consulta sin efectos
- **GIVEN** una orden `PENDIENTE` cuyo intento ya está `aprobado`
- **WHEN** se consulta la orden por la API
- **THEN** responde la orden tal como está en sales, sin consultar a payments

### Requirement: Eventos de dominio de la compra
Sales SHALL registrar en el outbox, en la misma transacción que el cambio de estado, `OrdenCreada`
(orden, reserva, monto y moneda) al crear la orden, `CompraConfirmada` (orden, usuario, evento y
códigos de los tickets) al confirmar la compra y `ReservaVencida` al vencer el pago. En una compra
de invitado `usuario_id` SHALL ser nulo e `invitado` SHALL ser `true`; los datos del comprador no
SHALL ir en los eventos.

#### Scenario: Orden creada
- **WHEN** se crea una orden
- **THEN** el outbox tiene un `OrdenCreada` con su id, sin `publicado_en`

#### Scenario: Orden de un invitado
- **WHEN** se crea la orden de un invitado
- **THEN** su `OrdenCreada` tiene `usuario_id` nulo, `invitado` `true` y ni el nombre ni el email del
  comprador

#### Scenario: Checkout repetido
- **WHEN** un checkout repetido devuelve la orden existente
- **THEN** no se agrega otro `OrdenCreada`

#### Scenario: Compra confirmada
- **WHEN** se aplica un intento `aprobado`
- **THEN** el outbox tiene un solo `CompraConfirmada` con los códigos de todos los tickets

#### Scenario: Pago vencido
- **WHEN** se aplica un intento `vencido`
- **THEN** el outbox tiene un solo `ReservaVencida` de esa reserva

### Requirement: Integridad de las órdenes en la base
La base SHALL rechazar una segunda orden para la misma reserva, dos órdenes del mismo dueño con la
misma clave, dos órdenes con el mismo intento, una orden con usuario e invitado o sin ninguno, una
orden de invitado sin nombre, apellido o email del comprador, una orden con estado desconocido, monto
menor o igual a 0 o moneda distinta de `ARS`, y una orden `PAGADA` sin fecha de pago (o con ella en
otro estado).

#### Scenario: Segunda orden de una reserva
- **GIVEN** una orden para la reserva R1
- **WHEN** se intenta insertar otra orden para R1
- **THEN** la base la rechaza

#### Scenario: Orden pagada sin fecha
- **WHEN** se intenta pasar una orden a `PAGADA` sin `pagada_en`
- **THEN** la base lo rechaza

#### Scenario: Orden con dos dueños o sin dueño
- **WHEN** se intenta insertar una orden con `usuario_id` e `invitado_id`, o sin ninguno de los dos
- **THEN** la base la rechaza

#### Scenario: Orden de invitado sin email
- **WHEN** se intenta insertar una orden de invitado sin `comprador_email`
- **THEN** la base la rechaza

### Requirement: Página de la compra
La página `/compra/{orden_id}` SHALL mostrar a su dueño, por sesión o por la cookie de invitado, o a
un `admin`, el evento, los ítems, el total y el estado de la compra. Con la orden `PENDIENTE` SHALL
consultar el resultado a payments al abrirse y ofrecer actualizarlo. A quien no es el dueño SHALL
mostrarle "Compra no encontrada" con sesión, o llevarlo al login sin sesión.

#### Scenario: Regreso con el pago aprobado
- **GIVEN** un intento aprobado en payments
- **WHEN** el cliente vuelve a `/compra/{orden_id}?intento_id=...&estado=aprobado`
- **THEN** la página muestra "Compra confirmada" y sus tickets, sin esperar a la tarea periódica

#### Scenario: Regreso de un invitado
- **GIVEN** un invitado sin sesión que pagó con un intento aprobado
- **WHEN** vuelve de payments a `/compra/{orden_id}` con su cookie de invitado
- **THEN** la página muestra "Compra confirmada" y sus tickets

#### Scenario: Estado de la URL no confiable
- **GIVEN** un intento `pendiente` en payments
- **WHEN** se abre `/compra/{orden_id}?estado=aprobado`
- **THEN** la página muestra "Estamos procesando tu pago" y no emite tickets

#### Scenario: Pago vencido
- **WHEN** el dueño abre la compra de una orden `VENCIDA`
- **THEN** ve "El pago venció" y un link para volver al evento

#### Scenario: Payments no disponible
- **GIVEN** una orden `PENDIENTE` y payments sin responder
- **WHEN** el dueño abre la página
- **THEN** ve "Estamos procesando tu pago" y el botón "Actualizar", sin error

#### Scenario: Compra ajena o inexistente
- **WHEN** otro `customer` abre la compra de una orden ajena, o se abre `/compra/abc`
- **THEN** la página muestra "Compra no encontrada"

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión, y sin la cookie de invitado dueña, abre `/compra/{orden_id}`
- **THEN** la página lo lleva al login de identity y, al volver, está en la misma compra
