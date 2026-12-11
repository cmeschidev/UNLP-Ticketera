# sales/reservations Specification

## Purpose

Define cómo un cliente aparta por un tiempo limitado entradas numeradas y generales de un evento
en sales, de forma atómica e idempotente, sin sobreventa, y cómo esas reservas vencen y liberan
el inventario.

## Requirements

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

### Requirement: Clave de idempotencia obligatoria
`POST /api/v1/reservations` SHALL exigir el header `Idempotency-Key` con un UUID generado por el
cliente para cada intento lógico de reserva. Sin el header SHALL responder 400
`IDEMPOTENCY_KEY_REQUIRED`, y con un valor que no es UUID, 400 `IDEMPOTENCY_KEY_INVALID`.

#### Scenario: Falta la clave
- **WHEN** un `customer` reserva sin `Idempotency-Key`
- **THEN** responde 400 `IDEMPOTENCY_KEY_REQUIRED` y no se reserva nada

#### Scenario: Clave que no es UUID
- **WHEN** un `customer` reserva con `Idempotency-Key: abc`
- **THEN** responde 400 `IDEMPOTENCY_KEY_INVALID`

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

### Requirement: Reserva atómica
Una reserva SHALL apartar todos sus ítems o ninguno. Si algún asiento no está `DISPONIBLE`
SHALL responder 409 `SEATS_NOT_AVAILABLE` con los ids de esos asientos, y si un sector general no
tiene cupo suficiente, 409 `INSUFFICIENT_CAPACITY`. En ambos casos no SHALL quedar ningún cambio
en el inventario ni ninguna reserva.

#### Scenario: Un asiento ocupado
- **GIVEN** el asiento A2 `RESERVADO` por otra reserva vigente
- **WHEN** un `customer` reserva A1, A2 y 3 entradas de "Campo"
- **THEN** responde 409 `SEATS_NOT_AVAILABLE` informando A2, A1 sigue `DISPONIBLE` y "Campo"
  conserva sus disponibles

#### Scenario: Asiento vendido
- **GIVEN** el asiento A1 `VENDIDO`
- **WHEN** un `customer` lo reserva
- **THEN** responde 409 `SEATS_NOT_AVAILABLE`

#### Scenario: Cupo general insuficiente
- **GIVEN** "Campo" con 2 disponibles
- **WHEN** un `customer` reserva 3 entradas de "Campo" y el asiento A1
- **THEN** responde 409 `INSUFFICIENT_CAPACITY`, "Campo" sigue con 2 disponibles y A1 sigue
  `DISPONIBLE`

### Requirement: Sin sobreventa ante reservas concurrentes
Ante solicitudes simultáneas de distintos usuarios por los mismos lugares, sales SHALL apartar
cada asiento a lo sumo una vez y nunca más entradas generales que el cupo del sector, aunque
Redis no responda.

#### Scenario: Mismo asiento en simultáneo
- **WHEN** 10 clientes distintos reservan el asiento A1 al mismo tiempo
- **THEN** exactamente una solicitud responde 201 y las demás 409, y A1 queda `RESERVADO` por esa
  única reserva

#### Scenario: Último cupo general en simultáneo
- **GIVEN** "Campo" con 5 disponibles
- **WHEN** 10 clientes reservan 1 entrada de "Campo" al mismo tiempo
- **THEN** exactamente 5 responden 201, las demás 409 `INSUFFICIENT_CAPACITY` y "Campo" queda con
  0 disponibles

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** 10 clientes reservan el asiento A1 al mismo tiempo
- **THEN** exactamente una responde 201 y las demás 409, sin errores 5xx

#### Scenario: Asiento en disputa
- **GIVEN** otra solicitud está reservando el asiento A1 en este momento
- **WHEN** un `customer` pide A1
- **THEN** responde 409 `SEATS_NOT_AVAILABLE` sin esperar a que la otra termine

### Requirement: Reservas simultáneas de un sector general
Una reserva de un sector general que está siendo reservado por otra solicitud SHALL decidirse por
la cantidad disponible y no por la disputa: SHALL rechazarse con 409 `INSUFFICIENT_CAPACITY` solo
si no alcanza el cupo. Una espera prolongada por la otra solicitud no SHALL producir un error:
la solicitud SHALL continuar y resolverse según el cupo real.

#### Scenario: Cupo suficiente en disputa
- **GIVEN** "Campo" con 100 disponibles y otra solicitud reservando 2 entradas de "Campo"
- **WHEN** un `customer` reserva 3 entradas de "Campo"
- **THEN** responde 201 y "Campo" queda con 95 disponibles cuando terminan las dos

#### Scenario: Cupo insuficiente
- **GIVEN** "Campo" con 2 disponibles
- **WHEN** un `customer` reserva 3 entradas de "Campo"
- **THEN** responde 409 `INSUFFICIENT_CAPACITY` sin esperar a otras solicitudes del sector

#### Scenario: Sector ocupado demasiado tiempo
- **GIVEN** "Campo" con 100 disponibles y el sector retenido por otra solicitud más allá de la
  espera máxima
- **WHEN** un `customer` reserva 3 entradas de "Campo"
- **THEN** la solicitud sigue sin error por la espera, responde 201 y "Campo" nunca queda con más
  entradas reservadas que su capacidad

### Requirement: Validación de la solicitud
Sales SHALL rechazar con 422 `INVALID_ITEMS`, antes de tocar el inventario, una solicitud sin
ítems, con ítems repetidos, con un sector o asiento que no pertenece al evento, con un asiento de
un sector general o una cantidad en un sector numerado, o con cantidades menores que 1. Más de
`RESERVA_MAX_ENTRADAS` entradas (10 por defecto) por reserva, y por lo tanto por compra, SHALL
responder 422 `TOO_MANY_TICKETS`.

#### Scenario: Asiento repetido
- **WHEN** un `customer` pide dos veces el asiento A1 en la misma solicitud
- **THEN** responde 422 `INVALID_ITEMS`

#### Scenario: Asiento de otro evento
- **WHEN** un `customer` pide en un evento un asiento que pertenece a otro evento
- **THEN** responde 422 `INVALID_ITEMS`

#### Scenario: Cantidad en un sector numerado
- **WHEN** un `customer` pide 2 entradas de "Platea" sin indicar asientos
- **THEN** responde 422 `INVALID_ITEMS`

#### Scenario: Demasiadas entradas
- **WHEN** un `customer` pide 11 entradas en total
- **THEN** responde 422 `TOO_MANY_TICKETS`

#### Scenario: Cuerpo inválido
- **WHEN** un `customer` envía un `evento_id` con formato inválido o sin `items`
- **THEN** responde 422

#### Scenario: Ids de catalog como strings
- **GIVEN** el evento `e-1` de catalog, con el sector numerado `s-1` y el general `s-2`
- **WHEN** un `customer` reserva con `"evento_id": "e-1"` y los ítems
  `{"sector_evento_id": "s-1", "asiento_evento_id": "<id de un asiento de s-1>"}` y
  `{"sector_evento_id": "s-2", "cantidad": 3}`
- **THEN** responde 201 y la reserva devuelve esos ids como strings

#### Scenario: Ids enviados como números
- **WHEN** un `customer` envía `"evento_id": 900001` o un `sector_evento_id` numérico
- **THEN** responde 422 sin tocar el inventario

#### Scenario: Reintento idéntico con ids de texto
- **GIVEN** una reserva creada con la clave K1 y los ids como strings
- **WHEN** el mismo `customer` repite la solicitud con K1 y el mismo cuerpo
- **THEN** responde 200 con la misma reserva, sin reservar de nuevo

### Requirement: Solo eventos a la venta
Sales SHALL reservar solo entradas de eventos `HABILITADO` dentro de su ventana de ventas efectiva
`[ventas_desde, ventas_hasta)`, con el cierre fijo una hora antes del inicio (sin campo en catalog).
Un evento desconocido SHALL responder 404 `EVENT_NOT_FOUND`, y uno que no está a la venta, 409
`EVENT_NOT_ON_SALE`.

#### Scenario: Evento inexistente
- **WHEN** un `customer` reserva en el evento 999999
- **THEN** responde 404 `EVENT_NOT_FOUND`

#### Scenario: Evento cancelado
- **GIVEN** un evento `CANCELADO`
- **WHEN** un `customer` reserva en él
- **THEN** responde 409 `EVENT_NOT_ON_SALE`

#### Scenario: Venta cerrada
- **WHEN** un `customer` reserva exactamente en `ventas_hasta`
- **THEN** responde 409 `EVENT_NOT_ON_SALE`

#### Scenario: Cierre fijo una hora antes del inicio
- **GIVEN** un evento que empieza a las 20:00, con la venta abierta desde antes
- **WHEN** un `customer` reserva a las 19:00
- **THEN** responde 409 `EVENT_NOT_ON_SALE` y no se crea ninguna reserva

#### Scenario: Un minuto antes del cierre fijo
- **GIVEN** un evento que empieza a las 20:00, con la venta abierta desde antes
- **WHEN** un `customer` reserva a las 18:59
- **THEN** responde 201 con la reserva creada

#### Scenario: Invitado en el cierre fijo
- **GIVEN** un evento que empieza a las 20:00, con la venta abierta desde antes
- **WHEN** un visitante sin sesión reserva a las 19:30
- **THEN** responde 409 `EVENT_NOT_ON_SALE`, sin crear la reserva ni emitir token de invitado

#### Scenario: Cancelación durante una reserva
- **GIVEN** una sincronización que cancela el evento y una reserva del mismo evento en curso
- **WHEN** las dos terminan
- **THEN** la reserva se creó antes de la cancelación o fue rechazada con 409 `EVENT_NOT_ON_SALE`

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

### Requirement: Vigencia de la reserva
Una reserva `PENDIENTE` SHALL estar vigente hasta `vence_en`, `RESERVA_TTL_MINUTOS` (10 por
defecto) después de crearse. Desde `vence_en`, sales SHALL informarla como `VENCIDA` aunque la
tarea de vencimiento todavía no haya corrido.

#### Scenario: Reserva vigente
- **GIVEN** una reserva creada hace 9 minutos
- **WHEN** su dueño la consulta
- **THEN** su estado es `PENDIENTE`

#### Scenario: Vencida antes de que corra la tarea
- **GIVEN** una reserva `PENDIENTE` cuyo `vence_en` ya pasó y que la tarea todavía no procesó
- **WHEN** su dueño la consulta
- **THEN** su estado es `VENCIDA`

### Requirement: Vencimiento automático
Una tarea periódica SHALL pasar a `VENCIDA` cada reserva `PENDIENTE` vencida y, en la misma
transacción, liberar sus asientos (a `DISPONIBLE`) y descontar sus entradas generales de la
cantidad reservada. Cada reserva SHALL vencerse una sola vez, aunque corran varias réplicas.

#### Scenario: Liberación al vencer
- **GIVEN** una reserva `PENDIENTE` de A1 y 3 entradas de "Campo" cuyo `vence_en` pasó
- **WHEN** corre la tarea de vencimiento
- **THEN** la reserva queda `VENCIDA`, A1 vuelve a `DISPONIBLE` y "Campo" recupera 3 disponibles

#### Scenario: Dos ejecuciones simultáneas
- **GIVEN** una reserva vencida
- **WHEN** dos ejecuciones de la tarea la procesan al mismo tiempo
- **THEN** la reserva se vence una sola vez y "Campo" recupera sus entradas una sola vez

#### Scenario: Base caída
- **GIVEN** la base no responde durante un ciclo de la tarea
- **WHEN** la base vuelve
- **THEN** la tarea sigue corriendo y vence las reservas pendientes en un ciclo posterior

### Requirement: Inventario retenido hasta que vence la tarea
Los asientos y el cupo general de una reserva vencida SHALL seguir apartados, y no SHALL poder
reservarse ni comprarse, hasta que la tarea de vencimiento la procese. Reservar no SHALL liberar
reservas vencidas.

#### Scenario: Asiento de una reserva vencida no procesada
- **GIVEN** A1 `RESERVADO` por una reserva `PENDIENTE` vencida que la tarea todavía no procesó
- **WHEN** otro `customer` reserva A1
- **THEN** responde 409 `SEATS_NOT_AVAILABLE` y la disponibilidad sigue informando A1 `RESERVADO`

#### Scenario: Después de la tarea
- **GIVEN** la misma situación
- **WHEN** corre la tarea de vencimiento y el `customer` vuelve a reservar A1
- **THEN** responde 201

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
`vence_en`. Para una reserva `PENDIENTE` vigente SHALL ofrecer "Pagar", que lleva al checkout de
payments; a un invitado, después de cargar sus datos y verificar su email. A quien no es el dueño
SHALL mostrarle "Reserva no encontrada" con sesión, o llevarlo al login sin sesión.

#### Scenario: Reserva vigente
- **WHEN** el dueño abre la página de su reserva `PENDIENTE`
- **THEN** ve los ítems, el total, el tiempo restante y el botón "Pagar" habilitado

#### Scenario: Reserva vigente de un invitado
- **WHEN** un invitado abre sin sesión la página de su reserva `PENDIENTE`, con su cookie
- **THEN** ve los ítems, el total, el tiempo restante y el formulario con nombre, apellido, email,
  la repetición del email y teléfono opcional, sin "Pagar"

#### Scenario: Emails distintos
- **WHEN** el invitado escribe dos emails distintos y presiona "Continuar"
- **THEN** la página muestra "Los emails no coinciden" y no se envía ningún código

#### Scenario: Código enviado
- **WHEN** el invitado completa el formulario y presiona "Continuar"
- **THEN** la página pide el código enviado a su email, con "Reenviar el código" habilitado a los
  60 segundos

#### Scenario: Código verificado
- **WHEN** el invitado escribe el código correcto
- **THEN** la página muestra su email como verificado y el botón "Pagar" habilitado

#### Scenario: Código erróneo
- **WHEN** el invitado escribe un código equivocado
- **THEN** la página muestra "El código no es correcto" con los intentos restantes

#### Scenario: Envío del código fallido
- **GIVEN** notifications no responde
- **WHEN** el invitado presiona "Continuar"
- **THEN** la página muestra "No pudimos enviar el código, probá de nuevo"

#### Scenario: Verificación apagada
- **GIVEN** `SALES_VERIFICACION_EMAIL=false`
- **WHEN** el invitado completa el formulario y presiona "Continuar"
- **THEN** la página muestra "Pagar" habilitado sin pedir ningún código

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
