# payments/payment-intents Specification

## Purpose

Define el contrato entre sales y payments para cobrar una orden: cómo sales crea y consulta un
intento de pago, sus estados y vencimiento, y los eventos con los que payments avisa que la orden
se pagó o que el intento venció.

## Requirements

### Requirement: Creación de un intento de pago
`POST /api/v1/intentos-de-pago` SHALL crear un intento con `orden_id`, `cliente_id`, `monto`
(decimal con 2 decimales, mayor que 0), `moneda` (`ARS`), `evento_id`, `owner_id`,
`evento_nombre`, `fin_evento`, `descripcion`, `return_url` y `vence_en` opcional, y responder 201
con `intento_id`, `estado` `pendiente`, `checkout_url` y `vence_en`.

#### Scenario: Intento creado
- **GIVEN** un token de servicio con `payments:client`
- **WHEN** crea un intento para la orden `orden-123` por 15000.00 ARS con `Idempotency-Key` `k1`
- **THEN** responde 201 con un `intento_id`, `estado` `pendiente` y `checkout_url`
  `http://localhost:3004/checkout/<intento_id>`

#### Scenario: Vencimiento por defecto
- **GIVEN** un pedido sin `vence_en`
- **WHEN** se crea el intento
- **THEN** `vence_en` es 15 minutos después de la creación

#### Scenario: Monto inválido
- **WHEN** se pide un intento con `monto` 0, negativo, con 3 decimales o con moneda `USD`
- **THEN** responde 422 y no se crea nada

### Requirement: Autorización de la creación
Crear y consultar intentos SHALL requerir un token de servicio con el rol `payments:client`. Sin
token SHALL responder 401, y con un token de usuario o sin ese rol, 403.

#### Scenario: Token de usuario
- **GIVEN** un token de un usuario `admin`
- **WHEN** intenta crear un intento
- **THEN** responde 403

#### Scenario: Sin token
- **WHEN** se intenta crear un intento sin token
- **THEN** responde 401

### Requirement: URL de regreso permitida
La `return_url` SHALL tener un origen de `PAYMENTS_RETURN_URL_ORIGINS` (por defecto las interfaces
del compose local). Otro origen SHALL responder 422.

#### Scenario: Origen ajeno
- **WHEN** se pide un intento con `return_url` `https://evil.example/ok`
- **THEN** responde 422 y no se crea nada

#### Scenario: Origen de sales
- **WHEN** se pide un intento con `return_url` `http://localhost:3003/compra/orden-123`
- **THEN** se crea el intento

### Requirement: Idempotencia de la creación
La creación SHALL exigir `Idempotency-Key`; sin él responde 400. La misma clave con el mismo cuerpo
SHALL devolver la respuesta original sin crear otro intento; con otro cuerpo, 409. Una `orden_id`
SHALL tener un solo intento: otra clave para la misma orden responde 409.

#### Scenario: Sin clave
- **WHEN** se crea un intento sin `Idempotency-Key`
- **THEN** responde 400

#### Scenario: Reintento con la misma clave
- **GIVEN** un intento creado con la clave `k1`
- **WHEN** se repite el pedido con `k1` y el mismo cuerpo
- **THEN** responde 201 con el mismo `intento_id` y existe un solo intento

#### Scenario: Misma clave, otro cuerpo
- **GIVEN** un intento creado con la clave `k1` por 15000.00
- **WHEN** se pide con `k1` por 9000.00
- **THEN** responde 409

#### Scenario: Otra clave para la misma orden
- **GIVEN** un intento para `orden-123`
- **WHEN** se pide otro para `orden-123` con la clave `k2`
- **THEN** responde 409

#### Scenario: Pedidos simultáneos
- **WHEN** llegan a la vez 5 pedidos con la clave `k1` y el mismo cuerpo
- **THEN** existe un solo intento y las 5 respuestas tienen el mismo `intento_id`

### Requirement: Consulta de un intento
`GET /api/v1/intentos-de-pago/{intento_id}` SHALL devolver `intento_id`, `orden_id`, `estado`,
`monto`, `moneda`, `gateway` del pago aprobado (si lo hay), `vence_en` y `aprobado_en`. Un
intento inexistente responde 404.

#### Scenario: Intento aprobado
- **GIVEN** un intento aprobado con Mercado Pago (simulado)
- **WHEN** sales lo consulta
- **THEN** responde 200 con `estado` `aprobado`, `gateway` `mercadopago` y `aprobado_en`

#### Scenario: Intento inexistente
- **WHEN** se consulta un `intento_id` que no existe
- **THEN** responde 404

### Requirement: Estados del intento
Un intento SHALL estar en `pendiente`, `en_gateway`, `aprobado` o `vencido`. Un pago rechazado o
abandonado en el gateway SHALL devolverlo a `pendiente` para que el cliente reintente. `aprobado`
y `vencido` SHALL ser finales y excluyentes: un intento nunca pasa por los dos.

#### Scenario: Rechazo y reintento
- **GIVEN** un intento cuyo pago con MODO (simulado) se rechazó
- **WHEN** se consulta
- **THEN** está `pendiente` y el cliente puede elegir otro medio de pago

#### Scenario: Aprobación y vencimiento simultáneos
- **GIVEN** un intento `en_gateway` que llega a `vence_en`
- **WHEN** el vencimiento y la confirmación del pago ocurren a la vez
- **THEN** el intento termina en un solo estado final y se publica un solo evento

### Requirement: Vencimiento de intentos
Un intento `pendiente` cuyo `vence_en` pasó SHALL pasar a `vencido`. Uno `en_gateway` vencido SHALL
consultarse al gateway antes: si el pago se aprobó, se aprueba; si se rechazó o abandonó, vence; si
sigue pendiente, espera hasta 30 minutos después de `vence_en` y luego vence.

#### Scenario: Intento sin pagar
- **GIVEN** un intento `pendiente` con `vence_en` hace 1 minuto
- **WHEN** corre el vencimiento
- **THEN** el intento queda `vencido`

#### Scenario: Pago aprobado justo a tiempo
- **GIVEN** un intento `en_gateway` vencido cuyo pago el gateway informa aprobado
- **WHEN** corre el vencimiento
- **THEN** el intento queda `aprobado`, no `vencido`

### Requirement: Evento de pago aprobado
Cuando un intento queda `aprobado`, payments SHALL publicar `payments.pago.aprobado` en el stream
`payments.pago` con el envoltorio estándar y `data` con `intento_id`, `orden_id`, `monto`,
`moneda`, `gateway` y `aprobado_en`, si y solo si la aprobación quedó confirmada en la base.

#### Scenario: Pago aprobado
- **GIVEN** un intento de 15000.00 ARS para `orden-123`
- **WHEN** se aprueba con Mercado Pago (simulado)
- **THEN** el stream recibe `payments.pago.aprobado` con `orden_id` `orden-123`, `monto`
  `15000.00` y `gateway` `mercadopago`

#### Scenario: Redis caído al aprobar
- **GIVEN** Redis no responde
- **WHEN** se aprueba un intento
- **THEN** la aprobación se confirma y el evento se publica cuando Redis vuelve

#### Scenario: Confirmación duplicada
- **GIVEN** un intento ya aprobado
- **WHEN** llega otra confirmación del mismo pago
- **THEN** no se publica otro `payments.pago.aprobado`

### Requirement: Evento de intento vencido
Cuando un intento queda `vencido`, payments SHALL publicar `payments.pago.vencido` en el stream
`payments.pago` con `data` con `intento_id` y `orden_id`.

#### Scenario: Intento vencido
- **GIVEN** un intento `pendiente` para `orden-123`
- **WHEN** vence
- **THEN** el stream recibe `payments.pago.vencido` con `orden_id` `orden-123`

### Requirement: Intento de un comprador invitado
Un intento cuyo `cliente_id` empieza con `invitado:` SHALL ser de un comprador invitado. Su
`checkout_url`, al crearlo y al consultarlo, SHALL llevar el token de checkout en el parámetro
`token`. El token SHALL ser siempre el mismo para ese intento y MUST NOT guardarse en la base. Un
intento de usuario SHALL seguir con la `checkout_url` sin token.

#### Scenario: Intento de invitado creado
- **GIVEN** un token de servicio con `payments:client`
- **WHEN** crea un intento con `cliente_id` `invitado:orden-123` para la orden `orden-123`
- **THEN** responde 201 con `checkout_url` `http://localhost:3004/checkout/<intento_id>?token=<token>`

#### Scenario: Intento de usuario
- **WHEN** se crea un intento con `cliente_id` `42`
- **THEN** su `checkout_url` es `http://localhost:3004/checkout/<intento_id>`, sin token

#### Scenario: Consulta del intento
- **GIVEN** un intento de invitado creado
- **WHEN** sales lo consulta con `GET /api/v1/intentos-de-pago/{intento_id}`
- **THEN** la `checkout_url` trae el mismo token que en la creación

#### Scenario: Reintento con la misma clave
- **GIVEN** un intento de invitado creado con la `Idempotency-Key` `k1`
- **WHEN** se repite el pedido con `k1` y el mismo cuerpo
- **THEN** responde 201 con el mismo `intento_id` y la misma `checkout_url`, token incluido

#### Scenario: Pedidos simultáneos de un invitado
- **WHEN** llegan a la vez 5 pedidos con la clave `k1`, el mismo cuerpo y `cliente_id` `invitado:orden-123`
- **THEN** existe un solo intento y las 5 respuestas tienen el mismo `intento_id` y la misma `checkout_url`

#### Scenario: Token fuera de la base y de los logs
- **GIVEN** un intento de invitado creado y consultado
- **WHEN** se revisan sus filas en la base (intento, idempotencia y bitácora), el log del servicio y la bitácora de solicitudes
- **THEN** el token no aparece en ningún lado

#### Scenario: Cliente de invitado vacío
- **WHEN** se pide un intento con `cliente_id` `invitado:`
- **THEN** responde 422 nombrando `cliente_id` y no se crea nada

### Requirement: Tope del stream de pagos
Payments SHALL publicar en el stream `payments.pago` con un tope aproximado de 10.000 mensajes
(`MAXLEN ~`). La fuente durable de cada evento SHALL seguir siendo el outbox de la base.

#### Scenario: Publicación con tope
- **WHEN** el relay del outbox publica un evento
- **THEN** lo agrega a `payments.pago` con un tope aproximado de 10.000 mensajes

#### Scenario: Eventos viejos recortados
- **GIVEN** el stream ya tiene más de 10.000 mensajes
- **WHEN** se publican más eventos
- **THEN** Redis descarta los más viejos y el outbox de la base los conserva
