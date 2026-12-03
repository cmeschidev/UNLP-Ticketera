# Spec Delta

## MODIFIED Requirements

### Requirement: Crear una reserva
`POST /api/v1/reservations` SHALL exigir un usuario con el rol `customer` y sin los roles
`admin` ni `event_owner`, y recibir el `evento_id` y sus ítems: asientos numerados (sector y asiento) y cantidades
de sectores generales.
Si todo está disponible SHALL responder 201 con la reserva en estado `PENDIENTE`, sus ítems con
el precio unitario vigente, el total y `vence_en`.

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
- **WHEN** se llama sin token
- **THEN** responde 401 y no se reserva nada

#### Scenario: Usuario sin rol customer
- **GIVEN** un usuario autenticado sin el rol `customer`, o un token de servicio
- **WHEN** intenta reservar
- **THEN** responde 403 y no se reserva nada

#### Scenario: Un admin no reserva
- **GIVEN** un usuario con el rol `admin`, tenga o no `customer`
- **WHEN** intenta reservar
- **THEN** responde 403 y no se reserva nada

#### Scenario: Un event owner no reserva
- **GIVEN** un usuario con el rol `event_owner`, tenga o no `customer`
- **WHEN** intenta reservar
- **THEN** responde 403 y no se reserva nada

### Requirement: Reserva desde la página del evento
Con sesión de `customer`, la página `/eventos/{evento_id}` SHALL permitir elegir asientos
`DISPONIBLE` y cantidades de sectores generales y reservarlos; al lograrlo SHALL ir a
`/reservas/{reserva_id}`. Sin sesión, reservar SHALL llevar al login y volver al evento. Un
rechazo SHALL mostrarse sin perder el resto de la selección. A un usuario sin `customer`, o con
`admin` o `event_owner`, reservar SHALL mostrarle "Tu usuario no puede comprar entradas." sin reservar nada.

#### Scenario: Reserva exitosa
- **GIVEN** un `customer` con sesión en la página de un evento a la venta
- **WHEN** elige A1 y 2 entradas de "Campo" y presiona "Reservar"
- **THEN** se crea la reserva y la página pasa a `/reservas/{reserva_id}`

#### Scenario: Doble clic
- **WHEN** el `customer` presiona "Reservar" dos veces seguidas con la misma selección
- **THEN** se crea una sola reserva

#### Scenario: Sin sesión
- **WHEN** un visitante sin sesión elige asientos y presiona "Reservar"
- **THEN** la página lo lleva al login de identity y, al volver, está en la página del evento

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
La página `/reservas/{reserva_id}` SHALL exigir sesión y mostrar a su dueño (o a un `admin`) el
evento, los ítems con su precio, el total, el estado y el tiempo restante hasta `vence_en`. Para
una reserva `PENDIENTE` vigente SHALL ofrecer "Pagar", que inicia el checkout y lleva al checkout
de payments. A otro usuario SHALL mostrarle "Reserva no encontrada". Si quien presiona "Pagar" tiene `admin` o `event_owner`, SHALL
mostrar "Tu usuario no puede comprar entradas." sin iniciar el checkout.

#### Scenario: Reserva vigente
- **WHEN** el dueño abre la página de su reserva `PENDIENTE`
- **THEN** ve los ítems, el total, el tiempo restante y el botón "Pagar" habilitado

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
- **WHEN** un visitante sin sesión abre `/reservas/{id}`
- **THEN** la página lo lleva al login de identity
