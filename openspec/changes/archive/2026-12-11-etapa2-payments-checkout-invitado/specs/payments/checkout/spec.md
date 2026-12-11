# Spec Delta

## MODIFIED Requirements

### Requirement: Página de checkout
`/checkout/{intento_id}` SHALL mostrar, con el encabezado y el fondo comunes de tiketeAR, el nombre
del evento, la descripción, el monto total y los medios de pago. Para un intento de usuario SHALL
exigir sesión de identity; para un intento de un comprador invitado SHALL exigir el token de
checkout en lugar de la sesión.

#### Scenario: Cliente abre su checkout
- **GIVEN** un intento `pendiente` del cliente 42 por 15000.00 ARS para "Recital X"
- **WHEN** el cliente 42 abre su `checkout_url`
- **THEN** ve "Recital X", $ 15.000,00 y los medios Mercado Pago (simulado) y MODO (simulado)

#### Scenario: Sin sesión
- **WHEN** se abre sin sesión el checkout de un intento de usuario
- **THEN** se redirige al login de identity con `next` igual al checkout

#### Scenario: Invitado sin sesión
- **GIVEN** un intento `pendiente` de `invitado:orden-123` por 15000.00 ARS para "Recital X"
- **WHEN** se abre su `checkout_url` sin sesión
- **THEN** se ve "Recital X", $ 15.000,00 y los medios de pago, sin pasar por el login

### Requirement: Checkout solo del cliente de la orden
Solo el usuario cuyo id es el `cliente_id` del intento SHALL poder ver y pagar el checkout de un
intento de usuario. Otro usuario SHALL ver el aviso de acceso no autorizado. El checkout de un
intento de un comprador invitado SHALL poder verlo y pagarlo quien tenga su token de checkout, con
sesión o sin ella.

#### Scenario: Otro cliente
- **GIVEN** un intento del cliente 42
- **WHEN** lo abre el cliente 77
- **THEN** ve el aviso de acceso no autorizado y no ve el monto ni puede pagar

#### Scenario: Link del invitado abierto con sesión
- **GIVEN** un intento de `invitado:orden-123`
- **WHEN** el cliente 77, con sesión, abre su `checkout_url` con el token
- **THEN** ve el checkout y puede pagarlo

## ADDED Requirements

### Requirement: Token de checkout de un comprador invitado
El checkout y la página de resultado de un intento de invitado SHALL exigir el token correcto.
Sin token, con uno incorrecto o con el de otro intento SHALL mostrar "Pago no encontrado", igual que
un intento inexistente, sin el monto ni los medios de pago.

#### Scenario: Sin token
- **GIVEN** un intento de `invitado:orden-123`
- **WHEN** se abre `/checkout/<intento_id>` sin el parámetro `token`
- **THEN** se ve "Pago no encontrado" y no se redirige al login

#### Scenario: Token incorrecto o de otro intento
- **GIVEN** dos intentos de invitado A y B
- **WHEN** se abre el checkout de A con el token de B
- **THEN** se ve "Pago no encontrado"

#### Scenario: Elegir medio de pago sin token válido
- **GIVEN** un intento de invitado `pendiente`
- **WHEN** alguien sin el token correcto intenta iniciar un cobro de ese intento
- **THEN** no se inicia ningún cobro y el intento sigue `pendiente`

#### Scenario: Resultado sin token
- **GIVEN** un intento de invitado con un cobro iniciado
- **WHEN** se abre `/checkout/<intento_id>/resultado` sin el token
- **THEN** se ve "Pago no encontrado"

### Requirement: Recorrido del invitado por el gateway
El regreso del gateway a la página de resultado y el botón "Elegir otro medio de pago" de un
intento de invitado SHALL conservar el token de checkout, para que el invitado termine el pago sin
volver a abrir el link.

#### Scenario: Pago aprobado de un invitado
- **GIVEN** un invitado en su checkout con el token
- **WHEN** elige Mercado Pago (simulado), aprueba el pago y vuelve del gateway
- **THEN** ve "Pago aprobado" en la página de resultado y a los 5 segundos llega a la `return_url` con `intento_id` y `estado` `aprobado`

#### Scenario: Reintento tras un rechazo
- **GIVEN** un invitado cuyo pago fue rechazado en el gateway
- **WHEN** toca "Elegir otro medio de pago"
- **THEN** vuelve a su checkout con el token y puede elegir otro medio

#### Scenario: Doble clic del invitado
- **GIVEN** un checkout de invitado `pendiente`
- **WHEN** el invitado elige el mismo medio dos veces seguidas
- **THEN** se inicia un solo cobro y las dos acciones redirigen a la misma página de pago
