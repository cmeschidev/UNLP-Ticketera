## ADDED Requirements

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

## MODIFIED Requirements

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
