# Spec Delta

## MODIFIED Requirements

### Requirement: Endpoint de envío directo
`POST /api/v1/envios` SHALL aceptar solo tokens de servicio con el rol `notifications:send` y el
header `Idempotency-Key`. El cuerpo es `{"plantilla", "canal", "destinatario", "parametros"}`:
- `canal` es `email` o `sms`;
- `destinatario` trae `user_id` opcional y el `email` o el `telefono` que pide el canal.

SHALL validar el pedido renderizando la plantilla, encolarlo y responder 202 con
`{"envio_id", "estado": "pendiente", "creada_en"}`, sin esperar la entrega.

#### Scenario: Envío del link de registro
- **GIVEN** un token de servicio del cliente `identity` con el rol `notifications:send`
- **WHEN** hace `POST /api/v1/envios` con la plantilla `completar-registro`, canal `email`, el `user_id` y el email del destinatario y el parámetro `link`
- **THEN** responde 202 con `estado` `pendiente`, y poco después el mail con el link llega a la bandeja del destinatario y el envío queda `enviada`

#### Scenario: Envío por SMS
- **GIVEN** un token de servicio con el rol `notifications:send`
- **WHEN** pide `completar-registro` por canal `sms` con `telefono` `+5492215550101` y el parámetro `link`
- **THEN** responde 202 y el SMS llega a la bandeja del gateway simulado

#### Scenario: Sin token o con token de usuario
- **WHEN** se llama sin `Authorization` o con un access token de usuario (aunque sea admin)
- **THEN** responde 401 sin token y 403 con un token de usuario, sin encolar nada

#### Scenario: Token de servicio sin el rol
- **WHEN** lo llama un servicio cuyo token no tiene `notifications:send`
- **THEN** responde 403 sin encolar nada

#### Scenario: Plantilla desconocida o parámetros faltantes
- **WHEN** el cuerpo indica una plantilla que no existe o está inactiva, un canal sin variante en la plantilla, o falta un parámetro que la plantilla requiere
- **THEN** responde 422 indicando el problema, sin encolar nada

#### Scenario: Destinatario que no corresponde al canal
- **WHEN** se pide canal `sms` sin `telefono`, o canal `email` sin `email` o con un email inválido
- **THEN** responde 422 nombrando el campo, sin encolar nada

#### Scenario: Falta Idempotency-Key
- **WHEN** se llama sin el header `Idempotency-Key`
- **THEN** responde 400 sin encolar nada

#### Scenario: Canal caído al pedir
- **GIVEN** el servidor de mail detenido
- **WHEN** un servicio pide un envío directo válido por email
- **THEN** responde 202 igual, y el envío queda `pendiente` hasta que el servidor vuelve

### Requirement: Envío directo idempotente
La misma `Idempotency-Key` del mismo cliente con el mismo cuerpo SHALL devolver la respuesta original
sin encolar otro envío. Con otro cuerpo MUST responder 409. Dos pedidos simultáneos con la misma clave
MUST producir un solo envío.

#### Scenario: Reintento del cliente
- **GIVEN** un envío directo ya aceptado con la clave `k-1`
- **WHEN** el mismo cliente repite el pedido con `k-1` y el mismo cuerpo
- **THEN** responde 202 con el mismo `envio_id`, y se entrega un solo mensaje

#### Scenario: Misma clave, otro cuerpo
- **WHEN** el cliente reusa `k-1` con otro destinatario
- **THEN** responde 409 sin encolar nada

#### Scenario: Pedidos simultáneos
- **WHEN** llegan a la vez dos pedidos con `k-2` y el mismo cuerpo
- **THEN** se encola un solo envío y los dos reciben el mismo `envio_id`

### Requirement: Secretos fuera del registro
Los parámetros que la plantilla declara secretos (como `link` en `completar-registro`) MUST NOT
guardarse en claro en la base, en el log ni en la bitácora HTTP. Mientras el envío está pendiente
SHALL guardarse cifrados con la clave del servicio. Al quedar `enviada` o `fallida`, el valor cifrado
MUST borrarse. El registro muestra esos parámetros como `[redactado]`.

#### Scenario: Link de un solo uso
- **GIVEN** un envío directo de `completar-registro` con un `link` que contiene un token
- **WHEN** se consulta el registro del envío por la API o en la base
- **THEN** el token no aparece en ningún campo y el parámetro figura como redactado

#### Scenario: Secreto borrado al terminar
- **GIVEN** un envío con un parámetro secreto que queda `enviada` o `fallida`
- **WHEN** se lee su fila en la base
- **THEN** el campo de secretos cifrados está vacío

#### Scenario: Clave de cifrado incorrecta
- **GIVEN** un envío pendiente cifrado con una clave que el servicio ya no tiene
- **WHEN** se intenta entregar
- **THEN** queda `fallida` con el motivo `secreto_ilegible`, sin reintentos y sin exponer el valor

## REMOVED Requirements

### Requirement: Falla del envío directo
**Reason**: el envío directo ahora se encola. Una falla del canal ya no se informa con 503 a quien lo
pidió: se reintenta con backoff como cualquier envío y, si agota los intentos, queda `fallida` en el
registro.

**Migration**: quien pide un envío trata el 202 como aceptado. Para conocer el resultado, el admin
consulta `GET /api/v1/envios/{envio_id}`. Hoy ningún servicio llama al endpoint, así que no hay
clientes que migrar.
