# payments/checkout Specification

## Purpose

Define las páginas de payments donde el cliente paga una orden de sales: ver qué paga, elegir el
medio de pago, reintentar si falla y volver a sales, con la misma estética que el resto de
tiketeAR.

## Requirements

### Requirement: Página de checkout
`/checkout/{intento_id}` SHALL mostrar, con el encabezado y el fondo comunes de tiketeAR, el nombre
del evento, la descripción, el monto total y los medios de pago, y SHALL exigir sesión de
identity.

#### Scenario: Cliente abre su checkout
- **GIVEN** un intento `pendiente` del cliente 42 por 15000.00 ARS para "Recital X"
- **WHEN** el cliente 42 abre su `checkout_url`
- **THEN** ve "Recital X", $ 15.000,00 y los medios Mercado Pago (simulado) y MODO (simulado)

#### Scenario: Sin sesión
- **WHEN** se abre un checkout sin sesión
- **THEN** se redirige al login de identity con `next` igual al checkout

### Requirement: Checkout solo del cliente de la orden
Solo el usuario cuyo id es el `cliente_id` del intento SHALL poder ver y pagar ese checkout. Otro
usuario SHALL ver el aviso de acceso no autorizado.

#### Scenario: Otro cliente
- **GIVEN** un intento del cliente 42
- **WHEN** lo abre el cliente 77
- **THEN** ve el aviso de acceso no autorizado y no ve el monto ni puede pagar

### Requirement: Checkout de un intento que no se puede pagar
Un checkout de un intento `aprobado` o `vencido` SHALL mostrar su estado y el botón para volver a
sales, sin medios de pago. Un `intento_id` inexistente SHALL mostrar "Pago no encontrado".

#### Scenario: Intento ya aprobado
- **GIVEN** un intento aprobado
- **WHEN** el cliente abre su checkout
- **THEN** ve "Pago aprobado" y el botón "Volver a la tienda"

#### Scenario: Intento vencido
- **GIVEN** un intento vencido
- **WHEN** el cliente abre su checkout
- **THEN** ve "El tiempo para pagar venció" y el botón "Volver a la tienda"

### Requirement: Elección del medio de pago
Al elegir un medio de pago disponible, payments SHALL iniciar el cobro en ese gateway, pasar el
intento a `en_gateway` y redirigir al cliente a la página de pago del gateway.

#### Scenario: Pago con Mercado Pago (simulado)
- **GIVEN** un checkout `pendiente`
- **WHEN** el cliente elige Mercado Pago (simulado)
- **THEN** se lo redirige a la página de pago de ese gateway y el intento queda `en_gateway`

#### Scenario: Doble clic
- **GIVEN** un checkout `pendiente`
- **WHEN** el cliente elige el mismo medio dos veces seguidas
- **THEN** se inicia un solo cobro y las dos acciones redirigen a la misma página de pago

### Requirement: Medio de pago no disponible
Un gateway con el circuito abierto SHALL mostrarse deshabilitado como "No disponible por el
momento". Si ningún gateway está disponible, el checkout SHALL avisarlo y el intento seguirá
`pendiente` hasta que un gateway vuelva o el intento venza.

#### Scenario: Mercado Pago caído
- **GIVEN** el circuito de Mercado Pago (simulado) abierto
- **WHEN** el cliente abre el checkout
- **THEN** Mercado Pago (simulado) aparece deshabilitado y MODO (simulado) se puede elegir

#### Scenario: Falla al iniciar el cobro
- **GIVEN** un gateway que falla al iniciar el cobro después de los reintentos
- **WHEN** el cliente lo elige
- **THEN** el checkout muestra "No pudimos conectar con el medio de pago, probá otro" y el
  intento sigue `pendiente`

### Requirement: Página de resultado
Al volver del gateway, `/checkout/{intento_id}/resultado` SHALL mostrar el estado del intento y
actualizarlo sin recargar mientras siga en proceso. Si se rechazó, SHALL ofrecer volver al
checkout para reintentar.

#### Scenario: Pago aprobado
- **GIVEN** el cliente aprobó el pago en el gateway
- **WHEN** vuelve a la página de resultado
- **THEN** ve "Pago aprobado" y el botón "Volver a la tienda"

#### Scenario: Pago pendiente que se aprueba después
- **GIVEN** un pago que el gateway dejó pendiente
- **WHEN** el cliente espera en la página de resultado y el gateway lo aprueba
- **THEN** la página pasa a "Pago aprobado" sin que el cliente recargue

#### Scenario: Pago rechazado
- **GIVEN** el cliente rechazó el pago en el gateway
- **WHEN** vuelve a la página de resultado
- **THEN** ve "El pago fue rechazado" y el botón "Elegir otro medio de pago"

### Requirement: Regreso a sales
El botón "Volver a la tienda" SHALL llevar a la `return_url` del intento con `intento_id` y
`estado` como parámetros de query. Un intento aprobado SHALL redirigir solo a los 5 segundos.

#### Scenario: Regreso tras aprobar
- **GIVEN** un intento aprobado con `return_url` `http://localhost:3003/compra/orden-123`
- **WHEN** pasan 5 segundos en la página de resultado
- **THEN** el cliente llega a `http://localhost:3003/compra/orden-123?intento_id=<id>&estado=aprobado`
