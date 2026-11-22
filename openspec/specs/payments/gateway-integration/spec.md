# payments/gateway-integration Specification

## Purpose

Define cómo payments cobra a través de gateways de pago: los gateways simulados que reemplazan a
Mercado Pago y MODO en la Etapa I, cómo se confirman los pagos por webhook y por consulta, y cómo
payments tolera que un gateway falle.

## Requirements

### Requirement: Gateways simulados disponibles
payments SHALL ofrecer los gateways `mercadopago` ("Mercado Pago (simulado)") y `modo` ("MODO
(simulado)"). Ninguno SHALL conectarse a un servicio externo real ni usar marcas, logos o
colores de las empresas reales.

#### Scenario: Gateways del checkout
- **WHEN** se abre un checkout
- **THEN** los medios ofrecidos son "Mercado Pago (simulado)" y "MODO (simulado)"

### Requirement: Página de pago del gateway simulado
Cada gateway simulado SHALL tener una página de pago con el monto y los botones "Aprobar",
"Rechazar", "Dejar pendiente" y "Abandonar". Salvo "Abandonar", cada acción SHALL notificar a
payments por webhook y devolver al cliente a la página de resultado del checkout.

#### Scenario: Aprobar
- **GIVEN** un cobro iniciado en Mercado Pago (simulado)
- **WHEN** el cliente pulsa "Aprobar"
- **THEN** el gateway marca el cobro aprobado, envía el webhook y redirige a la página de resultado

#### Scenario: Abandonar
- **GIVEN** un cobro iniciado
- **WHEN** el cliente pulsa "Abandonar"
- **THEN** vuelve al checkout sin webhook y el cobro queda abandonado para el gateway

#### Scenario: Acción repetida
- **GIVEN** un cobro ya aprobado
- **WHEN** se pulsa otra vez cualquier botón de su página
- **THEN** el estado del cobro no cambia

### Requirement: Montos de prueba deterministas
Para pruebas automáticas, un cobro cuyo monto termina en `.13` SHALL rechazarse y uno que termina
en `.99` SHALL quedar pendiente cuando se resuelve sin la página (aprobación automática del
modo de prueba). El resto SHALL aprobarse.

#### Scenario: Monto que se rechaza
- **GIVEN** el modo de aprobación automática
- **WHEN** se cobra 1000.13
- **THEN** el cobro se rechaza

### Requirement: Webhook firmado
`POST /api/v1/webhooks/{gateway}` SHALL aceptar una notificación solo si su firma HMAC-SHA256
sobre el cuerpo crudo coincide con el secreto de ese gateway. Una firma inválida o ausente SHALL
responder 401 sin cambiar nada.

#### Scenario: Firma válida
- **GIVEN** un webhook de Mercado Pago (simulado) firmado con su secreto
- **WHEN** llega
- **THEN** responde 200 y se procesa

#### Scenario: Firma inválida
- **WHEN** llega un webhook con una firma calculada con otro secreto
- **THEN** responde 401 y ningún intento cambia de estado

#### Scenario: Gateway desconocido
- **WHEN** llega un webhook a `/api/v1/webhooks/otro`
- **THEN** responde 404

### Requirement: El webhook se confirma contra el gateway
Un webhook válido SHALL tratarse solo como aviso: payments SHALL consultar el estado del cobro a la
API del gateway y transicionar el intento según esa respuesta, no según el cuerpo del webhook.

#### Scenario: Webhook que contradice al gateway
- **GIVEN** un cobro que el gateway informa rechazado
- **WHEN** llega un webhook válido que dice aprobado
- **THEN** el intento vuelve a `pendiente` como rechazado y no se aprueba

### Requirement: Webhooks duplicados y desordenados
Procesar varias veces el mismo webhook, o webhooks en desorden, SHALL dejar el intento en el
estado que informa el gateway, con una sola transición y un solo evento.

#### Scenario: Webhook repetido
- **GIVEN** un intento aprobado por un webhook
- **WHEN** el gateway reenvía el mismo webhook
- **THEN** responde 200 y no hay transición ni evento nuevo

#### Scenario: Webhooks simultáneos
- **WHEN** llegan a la vez 3 copias del webhook de aprobación de un cobro
- **THEN** el intento queda `aprobado` una sola vez y se publica un solo `payments.pago.aprobado`

#### Scenario: Cobro desconocido
- **WHEN** llega un webhook válido de un cobro que payments no conoce
- **THEN** responde 200, no cambia nada y lo registra como advertencia

### Requirement: Conciliación de cobros sin respuesta
payments SHALL consultar periódicamente al gateway los cobros `en_gateway` sin novedades hace más
de 2 minutos y transicionar sus intentos según el estado informado, para no depender de que el
webhook llegue.

#### Scenario: Webhook perdido
- **GIVEN** un cobro aprobado en el gateway cuyo webhook se perdió
- **WHEN** corre la conciliación
- **THEN** el intento queda `aprobado` y se publica `payments.pago.aprobado`

### Requirement: Timeouts y reintentos hacia el gateway
Cada llamada a un gateway SHALL tener timeout. Las consultas de estado SHALL reintentarse con
backoff exponencial hasta 3 veces. Iniciar un cobro SHALL reintentarse solo enviando la misma
clave de idempotencia, de modo que el gateway no cree dos cobros.

#### Scenario: Error transitorio en la consulta
- **GIVEN** un gateway que falla la primera consulta y responde la segunda
- **WHEN** payments consulta un cobro
- **THEN** obtiene el estado sin error visible

#### Scenario: Reintento al iniciar el cobro
- **GIVEN** un gateway que crea el cobro pero su respuesta se pierde por timeout
- **WHEN** payments reintenta
- **THEN** el gateway devuelve el mismo cobro y existe uno solo

### Requirement: Circuit breaker por gateway
Tras 5 fallas seguidas de un gateway, su circuito SHALL abrirse durante 30 segundos: las llamadas
fallan enseguida sin contactarlo y el checkout lo muestra no disponible. Luego SHALL permitir una
llamada de prueba y cerrarse si funciona. El estado SHALL ser común a todos los procesos de
payments.

#### Scenario: Gateway caído
- **GIVEN** Mercado Pago (simulado) respondiendo 503
- **WHEN** fallan 5 llamadas seguidas
- **THEN** el circuito se abre y la llamada siguiente falla sin request al gateway

#### Scenario: Recuperación
- **GIVEN** el circuito abierto hace más de 30 segundos y el gateway ya responde
- **WHEN** se hace una llamada
- **THEN** la llamada sale, funciona y el circuito se cierra

#### Scenario: Otro gateway no se afecta
- **GIVEN** el circuito de Mercado Pago (simulado) abierto
- **WHEN** se inicia un cobro con MODO (simulado)
- **THEN** el cobro se inicia normalmente

### Requirement: Fallas inyectables en los gateways simulados
Cada gateway simulado SHALL permitir configurar, por variables de entorno al arrancar y en caliente
desde el simulador: estar caído (503), una latencia en milisegundos, una tasa de error (500) y
perder los webhooks. La configuración SHALL ser común a todos los procesos.

#### Scenario: Latencia mayor que el timeout
- **GIVEN** Mercado Pago (simulado) con 8000 ms de latencia
- **WHEN** payments consulta un cobro
- **THEN** la llamada termina por timeout y cuenta como falla para el circuito

#### Scenario: Webhooks perdidos
- **GIVEN** MODO (simulado) configurado para perder webhooks
- **WHEN** el cliente aprueba un pago
- **THEN** no llega el webhook y el intento se aprueba en la siguiente conciliación
