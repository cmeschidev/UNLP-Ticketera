# sales/purchase-confirmation Specification

## Purpose

Define cómo sales avisa a cada comprador, con cuenta o sin ella, que su compra quedó confirmada: un
mail con la plantilla `compra-confirmada` de notifications y, para un invitado con teléfono, un SMS.
El aviso se encola junto con el pago y se reintenta sin bloquear la compra.

## Requirements

### Requirement: Envíos encolados con el pago
Al aprobarse el pago de una orden, sales SHALL registrar en la misma transacción un envío de
confirmación por email para el email del comprador de la orden y, si la orden tiene teléfono, otro
por SMS. Una orden sin email del comprador SHALL quedar sin envíos, con un aviso en el log. Una
orden SHALL tener a lo sumo un envío por canal.

#### Scenario: Compra de un invitado con teléfono
- **GIVEN** la orden de un invitado con email "ana@example.com" y teléfono "+5492215550101"
- **WHEN** se aprueba su pago
- **THEN** quedan pendientes un envío por email y uno por SMS para esa orden

#### Scenario: Compra de un cliente con cuenta
- **GIVEN** la orden de un `customer` con el email de su cuenta guardado
- **WHEN** se aprueba su pago
- **THEN** queda pendiente un envío por email y ninguno por SMS

#### Scenario: Orden sin email del comprador
- **GIVEN** la orden de un `customer` cuyo checkout no obtuvo el email de identity
- **WHEN** se aprueba su pago
- **THEN** la compra se confirma igual, no quedan envíos y el log registra
  `confirmacion_sin_email` con el id de la orden, sin datos personales

#### Scenario: Resultado aplicado dos veces
- **GIVEN** una orden cuyo pago aprobado ya se aplicó
- **WHEN** la tarea periódica y la página de la compra aplican el mismo resultado a la vez
- **THEN** existe un solo envío por canal para esa orden

### Requirement: Entrega de los envíos
Una tarea periódica de sales SHALL mandar cada envío pendiente a notifications
(`POST /api/v1/envios`, plantilla `compra-confirmada`) con su token de servicio y
`Idempotency-Key` `<orden_id>-<canal>`, y marcarlo enviado cuando notifications lo acepta. Si
notifications no responde o falla, SHALL reintentarlo con una espera creciente de hasta 10 minutos, y
después de 20 intentos SHALL marcarlo fallido con un error en el log. Un envío nunca SHALL
deshacer ni demorar la confirmación de la compra.

#### Scenario: Envío aceptado
- **GIVEN** un envío por email pendiente de la orden 55
- **WHEN** corre la tarea y notifications responde 202
- **THEN** el envío queda enviado y notifications recibió `Idempotency-Key` `55-email`

#### Scenario: Notifications no disponible
- **GIVEN** un envío pendiente y notifications sin responder
- **WHEN** corre la tarea
- **THEN** el envío sigue pendiente con un intento más y no se vuelve a probar antes de su próximo
  intento

#### Scenario: Reintento después de una respuesta perdida
- **GIVEN** notifications aceptó el envío de la orden 55 pero su respuesta no llegó a sales
- **WHEN** la tarea lo reintenta
- **THEN** manda la misma `Idempotency-Key` `55-email` y el comprador recibe un solo mail

#### Scenario: Envío agotado
- **GIVEN** un envío que falló 20 veces
- **WHEN** vuelve a fallar
- **THEN** queda fallido, la tarea no lo reintenta más y el log registra
  `confirmacion_fallida` con la orden y el canal

#### Scenario: Dos instancias de sales
- **WHEN** dos instancias de sales corren la tarea a la vez sobre los mismos envíos pendientes
- **THEN** cada envío se manda desde una sola de ellas

### Requirement: Contenido de la confirmación
Cada envío SHALL llevar las variables de la plantilla `compra-confirmada`: nombre del evento, fecha y
hora de inicio formateadas, cantidad de entradas, sector y asiento de cada entrada (sin asiento en un
sector general), el nombre del comprador si lo hay y el link a la compra.

#### Scenario: Entradas de un sector general
- **GIVEN** una orden con 3 entradas de "Campo", un sector general
- **WHEN** se manda su envío
- **THEN** los parámetros llevan `cantidad_entradas` 3 y tres entradas de "Campo" sin asiento

### Requirement: Link de la confirmación
El link de un invitado SHALL ser `<SALES_UI_URL>/mi-compra?orden=<orden_id>&codigo=<código>` y
llevar el código también como `codigo_compra`. El de un cliente con cuenta SHALL ser
`<SALES_UI_URL>/compra/<orden_id>`, sin código. El link y el código SHALL viajar como parámetros
secretos de la plantilla.

#### Scenario: Mail de un invitado
- **GIVEN** la orden 55 de un invitado con 2 entradas, en A1 y A2 de "Platea"
- **WHEN** se manda su envío por email
- **THEN** los parámetros llevan `cantidad_entradas` 2, las entradas `Platea A1` y `Platea A2`,
  `codigo_compra` con su código y el link a `/mi-compra?orden=55&codigo=<código>`

#### Scenario: Mail de un cliente con cuenta
- **GIVEN** la orden 56 de un `customer`
- **WHEN** se manda su envío por email
- **THEN** el link es `/compra/56` y los parámetros no llevan `codigo_compra`

#### Scenario: Mismo código en el mail y en el SMS
- **GIVEN** una orden de invitado con envío por email y por SMS
- **WHEN** se mandan los dos, aunque sea en intentos distintos
- **THEN** los dos llevan el mismo código de compra, el que valida "Ver mi compra"

#### Scenario: El código no queda en los registros
- **WHEN** se manda un envío de confirmación
- **THEN** ni la base de sales, ni el registro de pedidos, ni los logs de sales contienen el código
  de compra ni el link en claro

### Requirement: Email del cliente con cuenta
En el checkout con sesión de un `customer`, sales SHALL obtener su nombre y su email de identity con
el mismo token de la sesión y guardarlos en la orden como datos del comprador. Si identity no
responde o rechaza el token, el checkout SHALL seguir sin esos datos.

#### Scenario: Checkout con sesión
- **GIVEN** la sesión de un `customer` "Juan Pérez" con email "juan@example.com"
- **WHEN** llama al checkout de su reserva
- **THEN** responde 201 y la orden guarda "juan@example.com" como email del comprador

#### Scenario: Identity no disponible
- **GIVEN** identity sin responder
- **WHEN** un `customer` llama al checkout de su reserva
- **THEN** responde 201 como siempre y la orden queda sin datos del comprador

#### Scenario: Reintento idempotente del checkout
- **GIVEN** una orden ya creada con la clave K2
- **WHEN** el `customer` repite el checkout con K2
- **THEN** responde 200 con la misma orden y sus datos del comprador no cambian
