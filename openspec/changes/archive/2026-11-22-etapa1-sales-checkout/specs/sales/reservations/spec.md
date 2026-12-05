# Spec Delta

## MODIFIED Requirements

### Requirement: Consultar una reserva
`GET /api/v1/reservations/{reservation_id}` SHALL responder 200 con el estado, los ítems, el
total, `vence_en` y el `orden_id` de la reserva (nulo si todavía no tiene orden) a su dueño o a un
`admin`. Una reserva inexistente o de otro usuario SHALL responder 404 `RESERVATION_NOT_FOUND`,
sin revelar si existe; un anónimo, 401, y un token de servicio, 403.

#### Scenario: Dueño de la reserva
- **WHEN** el dueño consulta su reserva
- **THEN** responde 200 con su estado, ítems, total y `vence_en`

#### Scenario: Reserva con orden
- **GIVEN** una reserva `PROCESANDO_PAGO` con su orden
- **WHEN** el dueño la consulta
- **THEN** responde 200 con estado `PROCESANDO_PAGO` y el `orden_id` de su orden

#### Scenario: Reserva sin orden
- **WHEN** el dueño consulta una reserva `PENDIENTE`
- **THEN** responde 200 con `orden_id` nulo

#### Scenario: Administrador
- **WHEN** un `admin` consulta la reserva de otro usuario
- **THEN** responde 200

#### Scenario: Otro cliente
- **WHEN** otro `customer` consulta esa reserva
- **THEN** responde 404 `RESERVATION_NOT_FOUND`, igual que una reserva inexistente

#### Scenario: Reserva inexistente
- **WHEN** se consulta la reserva 999999
- **THEN** responde 404 `RESERVATION_NOT_FOUND`

### Requirement: Página de la reserva
La página `/reservas/{reserva_id}` SHALL exigir sesión y mostrar a su dueño (o a un `admin`) el
evento, los ítems con su precio, el total, el estado y el tiempo restante hasta `vence_en`. Para
una reserva `PENDIENTE` vigente SHALL ofrecer "Pagar", que inicia el checkout y lleva al checkout
de payments. A otro usuario SHALL mostrarle "Reserva no encontrada".

#### Scenario: Reserva vigente
- **WHEN** el dueño abre la página de su reserva `PENDIENTE`
- **THEN** ve los ítems, el total, el tiempo restante y el botón "Pagar" habilitado

#### Scenario: Pagar
- **WHEN** el dueño presiona "Pagar"
- **THEN** sales crea la orden y el navegador va a la `checkout_url` de payments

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
