## MODIFIED Requirements

### Requirement: Crear una reserva
`POST /api/v1/reservations` SHALL recibir el `evento_id` y sus ítems (asientos numerados y
cantidades de sectores generales) y fijar el dueño de la reserva: con access token, su usuario, que
SHALL ser `customer` sin `admin` ni `event_owner`; sin access token, un comprador invitado (ver
`sales/guest-buyer`). Un access token inválido SHALL responder 401, sin pasar a invitado. Si todo está
disponible SHALL responder 201 con la reserva `PENDIENTE`, sus ítems con precio, el total y `vence_en`.

#### Scenario: Asientos numerados y entradas generales
- **GIVEN** un evento a la venta, con "Platea" numerada a 15000.00 y "Campo" general a 8000.00
  con 200 disponibles
- **WHEN** un `customer` reserva los asientos A1 y A2 de "Platea" y 3 entradas de "Campo"
- **THEN** responde 201 con la reserva `PENDIENTE`, 3 ítems (A1, A2 y "Campo" × 3), el total
  `"54000.00"` (2 × 15000 + 3 × 8000) y `vence_en` 10 minutos después de su creación

#### Scenario: Inventario apartado
- **GIVEN** la reserva anterior confirmada en la base
- **WHEN** se consulta la disponibilidad del evento
- **THEN** A1 y A2 están `RESERVADO` y "Campo" informa 197 disponibles

#### Scenario: Sin sesión
- **WHEN** un visitante sin access token reserva A1
- **THEN** responde 201 con la reserva `PENDIENTE` a nombre de un comprador invitado y la respuesta
  trae su token de invitado

#### Scenario: Token de sesión inválido
- **WHEN** se reserva con un access token vencido o mal firmado
- **THEN** responde 401 y no se reserva nada ni se emite un token de invitado

#### Scenario: Usuario sin rol customer
- **GIVEN** un usuario autenticado sin el rol `customer`, o un token de servicio
- **WHEN** intenta reservar
- **THEN** responde 403 y no se reserva nada

#### Scenario: Un admin no reserva
- **GIVEN** un usuario con el rol `admin`, tenga o no `customer`
- **WHEN** intenta reservar, aunque también mande un token de invitado
- **THEN** responde 403 y no se reserva nada

#### Scenario: Un event owner no reserva
- **GIVEN** un usuario con el rol `event_owner`, tenga o no `customer`
- **WHEN** intenta reservar
- **THEN** responde 403 y no se reserva nada

#### Scenario: Sesión e invitado a la vez
- **GIVEN** un `customer` con sesión que además tiene una cookie de invitado
- **WHEN** reserva
- **THEN** la reserva queda a nombre del usuario, no del token de invitado

#### Scenario: Invitados distintos por el mismo asiento
- **WHEN** dos invitados con tokens distintos reservan A1 al mismo tiempo
- **THEN** uno responde 201 y el otro 409 `SEATS_NOT_AVAILABLE`, y A1 queda apartado una sola vez

### Requirement: Reintentos idempotentes
Para un mismo dueño (usuario o token de invitado), la misma `Idempotency-Key` con la misma solicitud
SHALL devolver la reserva original con 200, sin crear otra ni volver a tocar el inventario, aunque la
reserva ya haya vencido. La misma clave con otra solicitud SHALL responder 409
`IDEMPOTENCY_KEY_REUSED`. La clave de un dueño no afecta a otro.

#### Scenario: Reintento con la misma clave
- **GIVEN** una reserva creada con la clave K1
- **WHEN** el mismo usuario repite la solicitud con K1 y el mismo cuerpo
- **THEN** responde 200 con la misma reserva y el inventario no cambia

#### Scenario: Mismo contenido en otro orden
- **GIVEN** una reserva creada con K1 para los asientos A1 y A2
- **WHEN** se repite con K1 pidiendo A2 y A1
- **THEN** responde 200 con la misma reserva

#### Scenario: Misma clave con otro contenido
- **GIVEN** una reserva creada con K1 para el asiento A1
- **WHEN** el mismo usuario envía K1 pidiendo el asiento A3
- **THEN** responde 409 `IDEMPOTENCY_KEY_REUSED` y A3 sigue `DISPONIBLE`

#### Scenario: Reintentos simultáneos con la misma clave
- **WHEN** el mismo usuario envía 5 solicitudes simultáneas idénticas con K1
- **THEN** una responde 201, las otras cuatro responden 200 con la misma reserva, y existe una
  sola reserva con los asientos apartados una vez

#### Scenario: Reintentos simultáneos de un invitado
- **WHEN** un invitado envía 5 solicitudes simultáneas idénticas con K1 y el mismo token
- **THEN** una responde 201, las otras cuatro responden 200 con la misma reserva, y existe una sola
  reserva

#### Scenario: Misma clave en otro usuario
- **GIVEN** una reserva del usuario U1 creada con K1
- **WHEN** el usuario U2 reserva otros asientos con K1
- **THEN** responde 201 con una reserva nueva de U2

#### Scenario: Misma clave en un invitado y un usuario
- **GIVEN** una reserva de un invitado creada con K1
- **WHEN** un `customer` con sesión reserva otros asientos con K1
- **THEN** responde 201 con una reserva nueva del usuario

#### Scenario: Reintento después de un rechazo
- **GIVEN** una solicitud con K1 rechazada con 409 porque A1 estaba reservado
- **WHEN** A1 se libera y el usuario repite la solicitud con K1
- **THEN** la solicitud se vuelve a evaluar y responde 201

### Requirement: Consultar una reserva
`GET /api/v1/reservations/{reservation_id}` SHALL responder 200 con el estado, los ítems, el
total, `vence_en` y el `orden_id` de la reserva (nulo si todavía no tiene orden) a su dueño, por
sesión o por su token de invitado, o a un `admin`. Una reserva inexistente o de otro dueño SHALL
responder 404 `RESERVATION_NOT_FOUND`, sin revelar si existe. Sin access token ni token de invitado
SHALL responder 401, y con un token de servicio, 403.

#### Scenario: Dueño de la reserva
- **WHEN** el dueño consulta su reserva
- **THEN** responde 200 con su estado, ítems, total y `vence_en`

#### Scenario: Invitado dueño
- **WHEN** un invitado consulta su reserva con su token de invitado y sin sesión
- **THEN** responde 200

#### Scenario: Reserva con orden
- **GIVEN** una reserva `PROCESANDO_PAGO` con su orden
- **WHEN** el dueño la consulta
- **THEN** responde 200 con estado `PROCESANDO_PAGO` y el `orden_id` de su orden

#### Scenario: Reserva sin orden
- **WHEN** el dueño consulta una reserva `PENDIENTE`
- **THEN** responde 200 con `orden_id` nulo

#### Scenario: Administrador
- **WHEN** un `admin` consulta la reserva de otro usuario o de un invitado
- **THEN** responde 200

#### Scenario: Otro cliente
- **WHEN** otro `customer` consulta esa reserva
- **THEN** responde 404 `RESERVATION_NOT_FOUND`, igual que una reserva inexistente

#### Scenario: Otro invitado
- **WHEN** un invitado consulta con su token la reserva de otro invitado o de un usuario
- **THEN** responde 404 `RESERVATION_NOT_FOUND`

#### Scenario: Usuario con la reserva de su navegador como invitado
- **GIVEN** una reserva creada como invitado con el token T, y después se inicia sesión en ese navegador
- **WHEN** se consulta con la sesión y el token T
- **THEN** responde 200

#### Scenario: Sin credenciales
- **WHEN** se consulta sin access token ni token de invitado
- **THEN** responde 401

#### Scenario: Reserva inexistente
- **WHEN** se consulta la reserva 999999
- **THEN** responde 404 `RESERVATION_NOT_FOUND`

### Requirement: Registro de intentos de reserva
Sales SHALL registrar cada solicitud de reserva con clave válida, de un usuario o de un invitado, con
su resultado (`EXITO`, `REPETIDA`, `RECHAZADO` o `ERROR`), el código del rechazo, la duración y su
dueño (el usuario, el token de invitado, o ninguno si el pedido se rechazó antes de emitir un token),
aun cuando la reserva se revierte. El registro no SHALL contener datos sensibles, ni el token de
invitado ni la IP, y su falla no SHALL revertir una reserva confirmada.

#### Scenario: Rechazo registrado
- **WHEN** una solicitud responde 409 `SEATS_NOT_AVAILABLE`
- **THEN** queda un intento `RECHAZADO` con ese código, la clave y el usuario, y no hay reserva

#### Scenario: Rechazo de un invitado por límite
- **WHEN** un invitado recibe 429 `TOO_MANY_REQUESTS`
- **THEN** queda un intento `RECHAZADO` con ese código y la clave, sin el token ni la IP

#### Scenario: Reintento registrado
- **WHEN** un reintento con la misma clave devuelve la reserva original
- **THEN** queda un intento `REPETIDA` asociado a esa reserva, además del `EXITO` original

#### Scenario: Falla del registro
- **GIVEN** el registro del intento falla
- **WHEN** la reserva ya se confirmó
- **THEN** la respuesta sigue siendo 201 y la reserva existe

### Requirement: Eventos de dominio de las reservas
Sales SHALL registrar `ReservaCreada` (reserva, evento, usuario o `invitado: true`, ítems y
vencimiento) al crear una reserva y `ReservaVencida` (reserva y evento) al vencerla, en la misma
transacción que el cambio de estado, con un id único, tipo, versión, fecha, `request_id` y sin datos
sensibles: el token de invitado nunca va en un evento. En la Etapa I los eventos no se publican.

#### Scenario: Reserva creada
- **WHEN** se crea una reserva
- **THEN** el outbox tiene un `ReservaCreada` con su id, sin `publicado_en`

#### Scenario: Reserva de un invitado
- **WHEN** un invitado crea una reserva
- **THEN** el `ReservaCreada` tiene `usuario_id` nulo, `invitado: true` y no contiene el token

#### Scenario: Reserva rechazada
- **WHEN** una reserva se rechaza por falta de disponibilidad
- **THEN** el outbox no tiene ningún evento nuevo

#### Scenario: Reintento idempotente
- **WHEN** un reintento con la misma clave devuelve la reserva original
- **THEN** no se agrega otro `ReservaCreada`

#### Scenario: Reserva vencida
- **WHEN** la tarea vence una reserva
- **THEN** el outbox tiene un `ReservaVencida` de esa reserva, uno solo

### Requirement: Integridad de las reservas en la base
La base SHALL rechazar una reserva con un estado desconocido, una reserva sin dueño o con dos dueños
(usuario y token de invitado a la vez), dos reservas del mismo dueño con la misma clave, un ítem con
cantidad menor que 1, un ítem con asiento y cantidad distinta de 1, el mismo asiento dos veces en una
reserva, y un asiento `RESERVADO` que apunta a una reserva inexistente.

#### Scenario: Clave duplicada
- **GIVEN** una reserva del usuario U1 con la clave K1
- **WHEN** se intenta insertar otra reserva de U1 con K1
- **THEN** la base la rechaza

#### Scenario: Clave duplicada de un invitado
- **GIVEN** una reserva del token de invitado T con la clave K1
- **WHEN** se intenta insertar otra reserva de T con K1
- **THEN** la base la rechaza

#### Scenario: Reserva sin dueño o con dos dueños
- **WHEN** se intenta insertar una reserva sin usuario ni token de invitado, o con los dos
- **THEN** la base la rechaza

#### Scenario: Asiento con reserva inexistente
- **WHEN** se intenta pasar un asiento a `RESERVADO` con un `reserva_id` que no existe
- **THEN** la base lo rechaza

### Requirement: Reserva desde la página del evento
La página `/eventos/{evento_id}` SHALL permitir elegir asientos `DISPONIBLE` y cantidades de sectores
generales y reservarlos, con sesión de `customer` o como invitado con la cookie de su token (o uno
nuevo), e ir a `/reservas/{reserva_id}`. Un rechazo SHALL mostrarse sin perder el resto de la
selección. Con sesión sin `customer`, o con `admin` o `event_owner`, SHALL mostrar "Tu usuario no
puede comprar entradas." sin reservar.

#### Scenario: Reserva exitosa
- **GIVEN** un `customer` con sesión en la página de un evento a la venta
- **WHEN** elige A1 y 2 entradas de "Campo" y presiona "Reservar"
- **THEN** se crea la reserva y la página pasa a `/reservas/{reserva_id}`

#### Scenario: Doble clic
- **WHEN** el `customer` presiona "Reservar" dos veces seguidas con la misma selección
- **THEN** se crea una sola reserva

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión ni cookie de invitado elige A1 y presiona "Reservar"
- **THEN** se crea la reserva a nombre de un token de invitado nuevo, el navegador guarda la cookie
  `tiketear_invitado` y la página pasa a `/reservas/{reserva_id}`, sin pasar por el login

#### Scenario: Invitado con cookie
- **GIVEN** un visitante sin sesión con una cookie de invitado vigente
- **WHEN** reserva desde la página de un evento
- **THEN** la reserva queda a nombre de ese token y la página pasa a `/reservas/{reserva_id}`

#### Scenario: Invitado al límite de reservas activas
- **GIVEN** un invitado con 2 reservas activas
- **WHEN** presiona "Reservar"
- **THEN** la página muestra que ya tiene 2 reservas sin pagar y no se crea ninguna reserva

#### Scenario: Asiento tomado por otro
- **GIVEN** A1 fue reservado por otro cliente después de cargar la página
- **WHEN** el `customer` reserva A1 y A2
- **THEN** la página informa que A1 ya no está disponible, actualiza el plano y mantiene A2
  seleccionado

#### Scenario: Un admin no reserva desde la página
- **GIVEN** un usuario con `admin` y `customer` en la página de un evento a la venta
- **WHEN** elige A1 y presiona "Reservar"
- **THEN** la página muestra "Tu usuario no puede comprar entradas." y no se crea ninguna reserva

#### Scenario: Un event owner no reserva desde la página
- **GIVEN** un usuario con `event_owner` y `customer` en la página de un evento a la venta
- **WHEN** elige A1 y presiona "Reservar"
- **THEN** la página muestra "Tu usuario no puede comprar entradas." y no se crea ninguna reserva

### Requirement: Página de la reserva
La página `/reservas/{reserva_id}` SHALL mostrar a su dueño, por sesión o por la cookie de invitado,
o a un `admin`, el evento, los ítems con su precio, el total, el estado y el tiempo restante hasta
`vence_en`. Para una reserva de usuario `PENDIENTE` vigente SHALL ofrecer "Pagar", que lleva al
checkout de payments; para una de invitado, todavía no. A quien no es el dueño SHALL mostrarle
"Reserva no encontrada" con sesión, o llevarlo al login sin sesión.

#### Scenario: Reserva vigente
- **WHEN** el dueño abre la página de su reserva `PENDIENTE`
- **THEN** ve los ítems, el total, el tiempo restante y el botón "Pagar" habilitado

#### Scenario: Reserva vigente de un invitado
- **WHEN** un invitado abre sin sesión la página de su reserva `PENDIENTE`, con su cookie
- **THEN** ve los ítems, el total y el tiempo restante, y un aviso de que el pago sin cuenta todavía
  no está disponible, sin "Pagar"

#### Scenario: Pagar
- **WHEN** el dueño presiona "Pagar"
- **THEN** sales crea la orden y el navegador va a la `checkout_url` de payments

#### Scenario: Un admin no paga desde la página
- **GIVEN** el dueño de una reserva `PENDIENTE` vigente que ahora tiene `admin`, con o sin `customer`
- **WHEN** presiona "Pagar"
- **THEN** la página muestra "Tu usuario no puede comprar entradas." y no se crea ninguna orden

#### Scenario: Un event owner no paga desde la página
- **GIVEN** el dueño de una reserva `PENDIENTE` vigente que ahora tiene `event_owner`, con o sin `customer`
- **WHEN** presiona "Pagar"
- **THEN** la página muestra "Tu usuario no puede comprar entradas." y no se crea ninguna orden

#### Scenario: Doble clic en Pagar
- **WHEN** el dueño presiona "Pagar" dos veces seguidas
- **THEN** existe una sola orden y un solo intento de pago

#### Scenario: Payments no disponible
- **GIVEN** payments no responde
- **WHEN** el dueño presiona "Pagar"
- **THEN** la página muestra "El servicio de pagos no está disponible, intentá de nuevo" y
  "Pagar" sigue disponible

#### Scenario: Pago en curso
- **WHEN** el dueño abre una reserva `PROCESANDO_PAGO`
- **THEN** ve "Pago en curso", un botón "Continuar el pago" que lleva a la misma `checkout_url` y
  un link a la compra

#### Scenario: Reserva confirmada
- **WHEN** el dueño abre una reserva `CONFIRMADA`
- **THEN** ve "Compra confirmada" y un link a la compra con sus tickets

#### Scenario: Reserva vencida
- **WHEN** el dueño abre una reserva cuyo `vence_en` pasó sin iniciar el pago
- **THEN** ve el estado "Vencida", sin "Pagar", y un link para volver al evento

#### Scenario: Reserva ajena o inexistente
- **WHEN** otro `customer` abre `/reservas/{id}` de una reserva ajena, o se abre `/reservas/abc`
- **THEN** la página muestra "Reserva no encontrada"

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión, y sin la cookie de invitado dueña, abre `/reservas/{id}`
- **THEN** la página lo lleva al login de identity
