# sales/checkout Specification

## Purpose

Define cómo un cliente paga una reserva de sales: la orden de compra, el inicio idempotente del
pago con payments, la aplicación una sola vez del resultado del intento de pago y la consulta del
estado de la compra.

## Requirements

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

### Requirement: Clave de idempotencia del checkout
El checkout SHALL exigir el header `Idempotency-Key` con un UUID generado por el cliente. Sin el
header SHALL responder 400 `IDEMPOTENCY_KEY_REQUIRED` y con un valor que no es UUID, 400
`IDEMPOTENCY_KEY_INVALID`. La misma clave que el usuario ya usó para el checkout de otra reserva
SHALL responder 409 `IDEMPOTENCY_KEY_REUSED`.

#### Scenario: Falta la clave
- **WHEN** el dueño llama al checkout sin `Idempotency-Key`
- **THEN** responde 400 `IDEMPOTENCY_KEY_REQUIRED` y la reserva sigue `PENDIENTE`

#### Scenario: Clave que no es UUID
- **WHEN** el dueño llama al checkout con `Idempotency-Key: abc`
- **THEN** responde 400 `IDEMPOTENCY_KEY_INVALID`

#### Scenario: Misma clave para otra reserva
- **GIVEN** una orden creada con K2 para la reserva R1
- **WHEN** el mismo usuario llama al checkout de su reserva R2 con K2
- **THEN** responde 409 `IDEMPOTENCY_KEY_REUSED` y R2 sigue `PENDIENTE`

### Requirement: Una orden y un intento de pago por reserva
Una reserva SHALL tener como máximo una orden y una orden como máximo un intento de pago. Repetir
el checkout de una reserva que ya tiene orden, con cualquier clave, SHALL responder 200 con la
misma orden y su `checkout_url`, sin crear otra orden ni otro intento.

#### Scenario: Reintento con la misma clave
- **GIVEN** el checkout de la reserva R1 hecho con K2
- **WHEN** el dueño lo repite con K2
- **THEN** responde 200 con la misma orden y `checkout_url`, y payments recibió un solo intento

#### Scenario: Reintento con otra clave
- **GIVEN** el checkout de la reserva R1 hecho con K2
- **WHEN** el dueño lo repite con otra clave K3
- **THEN** responde 200 con la misma orden

#### Scenario: Checkouts simultáneos
- **WHEN** el dueño envía 5 checkouts simultáneos de la misma reserva
- **THEN** existe una sola orden con un solo intento de pago, y todas las respuestas son 201 o 200
  con esa orden

#### Scenario: Reserva en proceso de pago
- **GIVEN** una reserva `PROCESANDO_PAGO` con su intento de pago creado y su `vence_en` ya pasado
- **WHEN** su dueño repite el checkout
- **THEN** responde 200 con la orden existente y su `checkout_url`

### Requirement: Solo reservas pagables
El checkout de una reserva sin orden SHALL responder 409 `RESERVATION_NOT_PAYABLE` si la reserva
no está `PENDIENTE` o ya venció, aunque la tarea de vencimiento no la haya procesado, y 409
`EVENT_NOT_ON_SALE` si el evento ya no está `HABILITADO`. En ambos casos no SHALL crearse orden.

#### Scenario: Reserva vencida
- **GIVEN** una reserva `PENDIENTE` cuyo `vence_en` pasó
- **WHEN** su dueño llama al checkout
- **THEN** responde 409 `RESERVATION_NOT_PAYABLE` y no hay orden

#### Scenario: Reserva vigente tras el cierre de la venta
- **GIVEN** una reserva `PENDIENTE` vigente, creada antes del cierre fijo (una hora antes del
  inicio), de un evento `HABILITADO`, y un checkout durante esa última hora previa al inicio
- **WHEN** su dueño llama al checkout
- **THEN** responde 200 y crea la orden, igual que antes del cierre: el cierre detiene reservas
  nuevas, no las ya creadas

#### Scenario: Reserva ya vencida por la tarea
- **GIVEN** una reserva `VENCIDA`
- **WHEN** su dueño llama al checkout
- **THEN** responde 409 `RESERVATION_NOT_PAYABLE`

#### Scenario: Evento cancelado después de reservar
- **GIVEN** una reserva `PENDIENTE` vigente de un evento que pasó a `CANCELADO`
- **WHEN** su dueño llama al checkout
- **THEN** responde 409 `EVENT_NOT_ON_SALE` y la reserva sigue `PENDIENTE`

#### Scenario: Checkout y vencimiento simultáneos
- **GIVEN** una reserva `PENDIENTE` que vence en este momento
- **WHEN** el checkout y la tarea de vencimiento la procesan a la vez
- **THEN** la reserva termina `PROCESANDO_PAGO` con su orden, o `VENCIDA` sin orden, nunca las dos

### Requirement: Payments no disponible al iniciar el pago
Si payments no responde dentro del timeout, responde 5xx después de los reintentos, su circuito
está abierto o no se obtiene el token de servicio, el checkout SHALL responder 503
`PAYMENTS_UNAVAILABLE` con `Retry-After`, conservando la orden y la reserva `PROCESANDO_PAGO`. Un
checkout posterior SHALL completar el intento con la misma clave.

#### Scenario: Payments caído
- **GIVEN** payments no responde
- **WHEN** el dueño llama al checkout de una reserva vigente
- **THEN** responde 503 `PAYMENTS_UNAVAILABLE`, la orden existe sin `checkout_url` y la reserva
  queda `PROCESANDO_PAGO`

#### Scenario: Reintento cuando payments vuelve
- **GIVEN** la situación anterior y payments disponible otra vez
- **WHEN** el dueño repite el checkout antes de `vence_en`
- **THEN** responde 200 con la misma orden y su `checkout_url`, y payments tiene un solo intento

#### Scenario: Respuesta perdida
- **GIVEN** payments creó el intento pero su respuesta no llegó a sales
- **WHEN** el dueño repite el checkout
- **THEN** payments devuelve el mismo intento y sales guarda su `checkout_url` sin crear otro

#### Scenario: Error transitorio
- **GIVEN** payments responde 503 una vez y después 201
- **WHEN** el dueño llama al checkout
- **THEN** sales reintenta y responde 201

### Requirement: Payments rechaza el intento
Si payments rechaza la creación del intento con un 4xx, el checkout SHALL responder 502
`PAYMENTS_REJECTED` sin reintentar, y la orden SHALL quedar sin intento.

#### Scenario: Datos rechazados por payments
- **GIVEN** payments responde 422 al crear el intento
- **WHEN** el dueño llama al checkout
- **THEN** responde 502 `PAYMENTS_REJECTED` y sales no reintenta la creación en esa solicitud

### Requirement: Orden sin intento vencida
Una orden que llega al `vence_en` de su reserva sin intento de pago SHALL vencerse: la reserva y la
orden pasan a `VENCIDA` y se libera su inventario. A partir de ese momento el checkout de esa
reserva SHALL responder 409 `RESERVATION_NOT_PAYABLE` sin llamar a payments.

#### Scenario: Payments caído hasta el vencimiento
- **GIVEN** una orden sin intento por una caída de payments y su `vence_en` pasado
- **WHEN** corre la tarea de consulta de pagos
- **THEN** la reserva y la orden quedan `VENCIDA` y sus asientos vuelven a `DISPONIBLE`

#### Scenario: Checkout después del vencimiento
- **GIVEN** la situación anterior
- **WHEN** el dueño repite el checkout
- **THEN** responde 409 `RESERVATION_NOT_PAYABLE` y sales no llama a payments

### Requirement: Resultado del pago consultado a payments
Sales SHALL obtener el estado del intento de cada orden `PENDIENTE` consultando a payments, desde
la página de regreso y desde una tarea periódica (`PAGOS_CONSULTA_INTERVALO_SEGUNDOS`, 15 por
defecto). Con el intento `pendiente` o `en_gateway` la orden no SHALL cambiar. Si payments no
responde, la orden SHALL quedar igual hasta la próxima consulta.

#### Scenario: Pago todavía en curso
- **GIVEN** una orden cuyo intento está `en_gateway`
- **WHEN** corre la tarea de consulta
- **THEN** la orden sigue `PENDIENTE` y la reserva `PROCESANDO_PAGO`

#### Scenario: Cliente que no vuelve del checkout
- **GIVEN** un intento aprobado cuyo cliente cerró el navegador antes de volver a sales
- **WHEN** corre la tarea de consulta
- **THEN** la orden queda `PAGADA` y los tickets se emiten

#### Scenario: Payments caído durante la consulta
- **GIVEN** payments no responde
- **WHEN** corre la tarea de consulta
- **THEN** las órdenes no cambian, la tarea sigue corriendo y las resuelve en un ciclo posterior

#### Scenario: Orden sin intento todavía vigente
- **GIVEN** una orden sin intento por una caída de payments y su reserva vigente
- **WHEN** corre la tarea de consulta con payments disponible
- **THEN** sales crea el intento con la clave de la orden y guarda su `checkout_url`

### Requirement: Pago aprobado
Cuando el intento de una orden `PENDIENTE` está `aprobado` y su monto coincide con el de la orden,
sales SHALL, en una sola transacción, pasar la orden a `PAGADA` con la fecha de aprobación, la
reserva a `CONFIRMADA`, sus asientos a `VENDIDO`, mover sus entradas de reservadas a vendidas,
emitir los tickets, asignar el código de compra si la orden es de un invitado y registrar los envíos
de confirmación.

#### Scenario: Compra confirmada
- **GIVEN** una orden `PENDIENTE` de A1 y 3 entradas de "Campo" con su intento `aprobado`
- **WHEN** sales consulta el intento
- **THEN** la orden queda `PAGADA`, la reserva `CONFIRMADA`, A1 `VENDIDO`, "Campo" con 3 entradas
  vendidas más y 3 reservadas menos, y existen 4 tickets `VALIDO`

#### Scenario: Disponibilidad después de la compra
- **GIVEN** la compra anterior confirmada
- **WHEN** se consulta la disponibilidad del evento
- **THEN** A1 figura `VENDIDO` y los disponibles de "Campo" no cambiaron respecto de la reserva

#### Scenario: Compra de un invitado confirmada
- **GIVEN** la orden `PENDIENTE` de un invitado con su intento `aprobado`
- **WHEN** sales consulta el intento
- **THEN** en la misma transacción la orden queda `PAGADA` con su código de compra y con su envío de
  confirmación pendiente

#### Scenario: Monto distinto
- **GIVEN** un intento `aprobado` cuyo monto no coincide con el de la orden
- **WHEN** sales lo consulta
- **THEN** no se emiten tickets, la orden sigue `PENDIENTE`, no hay código de compra ni envíos, y
  queda un registro de anomalía con la orden y el intento

### Requirement: Pago vencido
Cuando el intento de una orden `PENDIENTE` está `vencido`, sales SHALL, en una sola transacción,
pasar la reserva y la orden a `VENCIDA` y liberar sus asientos y su cupo general.

#### Scenario: Intento vencido
- **GIVEN** una orden `PENDIENTE` de A1 y 3 entradas de "Campo" con su intento `vencido`
- **WHEN** sales lo consulta
- **THEN** la reserva y la orden quedan `VENCIDA`, A1 vuelve a `DISPONIBLE`, "Campo" recupera 3
  disponibles y no hay tickets

#### Scenario: Pago rechazado y reintentado
- **GIVEN** un intento cuyo primer pago se rechazó y volvió a `pendiente`
- **WHEN** sales lo consulta
- **THEN** la orden sigue `PENDIENTE` y la reserva `PROCESANDO_PAGO`

### Requirement: Resultado aplicado una sola vez
Aplicar el resultado de un intento SHALL ser idempotente: una orden ya `PAGADA` o `VENCIDA` no
SHALL cambiar ni emitir tickets otra vez, aunque la página de regreso y la tarea periódica (o
varias réplicas) consulten el mismo intento al mismo tiempo.

#### Scenario: Consultas repetidas
- **GIVEN** una orden ya `PAGADA` con 4 tickets
- **WHEN** sales vuelve a consultar su intento `aprobado`
- **THEN** la orden sigue `PAGADA` con los mismos 4 tickets

#### Scenario: Página y tarea simultáneas
- **GIVEN** una orden `PENDIENTE` con su intento `aprobado`
- **WHEN** la página de regreso y la tarea de consulta lo aplican al mismo tiempo
- **THEN** la orden queda `PAGADA` una sola vez y hay exactamente un ticket por entrada

### Requirement: Reservas en proceso de pago no vencen por tiempo
La tarea de vencimiento de reservas no SHALL vencer reservas `PROCESANDO_PAGO`: solo el resultado
del intento de pago, o la falta de intento al llegar `vence_en`, SHALL resolverlas.

#### Scenario: Pago en curso pasado el vencimiento
- **GIVEN** una reserva `PROCESANDO_PAGO` cuyo `vence_en` pasó y su intento sigue `en_gateway`
- **WHEN** corre la tarea de vencimiento de reservas
- **THEN** la reserva sigue `PROCESANDO_PAGO` y sus asientos `RESERVADO`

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
un `admin`, un banner del evento con su imagen (o la inicial), fecha, hora y lugar, un chip con el
estado de la compra, la cantidad de entradas y el total. Con la orden `PENDIENTE` SHALL consultar el
resultado a payments al abrirse y ofrecer actualizarlo. A quien no es el dueño SHALL mostrarle
"Compra no encontrada" con sesión, o llevarlo al login sin sesión.

#### Scenario: Regreso con el pago aprobado
- **GIVEN** un intento aprobado en payments
- **WHEN** el cliente vuelve a `/compra/{orden_id}?intento_id=...&estado=aprobado`
- **THEN** la página muestra el chip "Compra confirmada" y sus tickets, sin esperar a la tarea periódica

#### Scenario: Banner del evento
- **GIVEN** una compra de "Obra de teatro", el martes 02/02/2027 a las 19:30 en "Sala Municipal", con `imagen_hero`
- **WHEN** el dueño abre la compra
- **THEN** ve la imagen del evento con "Obra de teatro" y "Mar 02/02/2027 · 19:30 h · Sala Municipal" encima

#### Scenario: Resumen de la compra
- **WHEN** el dueño abre la compra #7 de 2 entradas por $ 180,00
- **THEN** ve "2 entradas · Total $ 180,00" y "Compra #7" como dato secundario

#### Scenario: Regreso de un invitado
- **GIVEN** un invitado sin sesión que pagó con un intento aprobado
- **WHEN** vuelve de payments a `/compra/{orden_id}` con su cookie de invitado
- **THEN** la página muestra el chip "Compra confirmada" y sus tickets

#### Scenario: Estado de la URL no confiable
- **GIVEN** un intento `pendiente` en payments
- **WHEN** se abre `/compra/{orden_id}?estado=aprobado`
- **THEN** la página muestra el chip "Procesando tu pago" y no emite tickets

#### Scenario: Pago vencido
- **WHEN** el dueño abre la compra de una orden `VENCIDA`
- **THEN** ve el chip "El pago venció", que las butacas se liberaron y el botón "Volver al evento"

#### Scenario: Compra cancelada
- **WHEN** el dueño abre la compra de una orden `CANCELADA`
- **THEN** ve el chip "Compra cancelada"

#### Scenario: Payments no disponible
- **GIVEN** una orden `PENDIENTE` y payments sin responder
- **WHEN** el dueño abre la página
- **THEN** ve el chip "Procesando tu pago" y el botón "Actualizar", sin error

#### Scenario: Compra ajena o inexistente
- **WHEN** otro `customer` abre la compra de una orden ajena, o se abre `/compra/abc`
- **THEN** la página muestra "Compra no encontrada"

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión, y sin la cookie de invitado dueña, abre `/compra/{orden_id}`
- **THEN** la página lo lleva al login de identity y, al volver, está en la misma compra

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

### Requirement: Integridad del código de compra y de los envíos
La base SHALL rechazar dos órdenes con el mismo hash de código de compra y una orden de usuario con
código de compra. Un envío de confirmación SHALL ser único por orden y canal, con canal `email` o
`sms`.

#### Scenario: Código de compra repetido
- **GIVEN** una orden con un hash de código de compra
- **WHEN** se intenta guardar otra orden con el mismo hash
- **THEN** la base lo rechaza

#### Scenario: Código de compra en la orden de un usuario
- **WHEN** se intenta guardar un código de compra en la orden de un usuario
- **THEN** la base lo rechaza

#### Scenario: Envío repetido
- **GIVEN** un envío por email de la orden 55
- **WHEN** se intenta insertar otro envío por email de la orden 55
- **THEN** la base lo rechaza

#### Scenario: Canal desconocido
- **WHEN** se intenta insertar un envío por un canal distinto de `email` y `sms`
- **THEN** la base lo rechaza

### Requirement: Aviso del código de compra en la página de la compra
Con la compra de un invitado confirmada, la página `/compra/{orden_id}` SHALL avisar a qué email se
mandó el código de compra y ofrecer el link a "Ver mi compra". A un cliente con cuenta no SHALL
mostrarle ese aviso.

#### Scenario: Regreso de un invitado
- **GIVEN** un invitado sin sesión, con el email "ana@example.com", que pagó con un intento aprobado
- **WHEN** vuelve de payments a `/compra/{orden_id}` con su cookie de invitado
- **THEN** la página muestra "Compra confirmada", sus tickets y "Te mandamos a ana@example.com tu
  código de compra para volver a ver tus entradas desde cualquier dispositivo", con un link a
  `/mi-compra`

#### Scenario: Compra pendiente de un invitado
- **WHEN** el invitado abre su compra todavía `PENDIENTE`
- **THEN** no ve el aviso del código de compra

#### Scenario: Compra de un cliente con cuenta
- **WHEN** un `customer` abre su compra confirmada
- **THEN** no ve el aviso del código de compra
