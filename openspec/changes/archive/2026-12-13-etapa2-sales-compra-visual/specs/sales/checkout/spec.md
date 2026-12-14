## MODIFIED Requirements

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
