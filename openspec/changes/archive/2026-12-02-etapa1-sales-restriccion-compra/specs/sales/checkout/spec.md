# Spec Delta

## MODIFIED Requirements

### Requirement: Iniciar el pago de una reserva
`POST /api/v1/reservations/{reservation_id}/checkout` SHALL exigir el rol `customer`, que el
usuario no tenga el rol `admin` ni el rol `event_owner` y que sea el dueño de la reserva. Para una reserva `PENDIENTE`
vigente SHALL crear su orden en `PENDIENTE` por el total de la reserva en `ARS`, pasar la reserva a
`PROCESANDO_PAGO`, crear el intento de pago en payments y responder 201 con la orden y su
`checkout_url`.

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
- **WHEN** se llama al checkout sin token
- **THEN** responde 401 y la reserva no cambia

#### Scenario: Token de servicio o usuario sin customer
- **WHEN** se llama al checkout con un token de servicio o de un usuario sin el rol `customer`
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
