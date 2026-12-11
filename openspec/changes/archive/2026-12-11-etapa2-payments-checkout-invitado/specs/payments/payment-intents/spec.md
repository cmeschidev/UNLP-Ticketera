# Spec Delta

## ADDED Requirements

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
