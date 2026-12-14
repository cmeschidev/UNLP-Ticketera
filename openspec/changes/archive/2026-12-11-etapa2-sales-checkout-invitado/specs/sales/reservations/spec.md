## MODIFIED Requirements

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
