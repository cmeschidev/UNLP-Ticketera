# notifications/direct-send Specification

## Purpose

Define el envío directo que otro servicio le pide a notifications con un token de servicio, para los
mensajes transaccionales que llevan un secreto (por ejemplo, el link de un solo uso para completar el
registro) y que por eso no pueden viajar en los eventos de dominio.

## Requirements

### Requirement: Endpoint de envío directo
`POST /api/v1/envios` SHALL aceptar solo tokens de servicio con el rol `notifications:send` y el
header `Idempotency-Key`, con un cuerpo `{"plantilla", "destinatario": {"user_id", "email"},
"parametros"}`. SHALL enviar el mail en el momento y responder 201 con
`{"envio_id", "estado": "enviada", "enviada_en"}` cuando el servidor de mail lo aceptó.

#### Scenario: Envío del link de registro
- **GIVEN** un token de servicio del cliente `identity` con el rol `notifications:send`
- **WHEN** hace `POST /api/v1/envios` con la plantilla `completar-registro`, el `user_id` y el email del destinatario y el parámetro `link`
- **THEN** responde 201 con `estado` `enviada`, y el mail con el link llega a la bandeja del destinatario

#### Scenario: Sin token o con token de usuario
- **WHEN** se llama sin `Authorization` o con un access token de usuario (aunque sea admin)
- **THEN** responde 401 sin token y 403 con un token de usuario, sin enviar nada

#### Scenario: Token de servicio sin el rol
- **WHEN** lo llama un servicio cuyo token no tiene `notifications:send`
- **THEN** responde 403 sin enviar nada

#### Scenario: Plantilla desconocida o parámetros faltantes
- **WHEN** el cuerpo indica una plantilla que no admite envío directo, o falta un parámetro que la plantilla requiere
- **THEN** responde 422 indicando el problema, sin enviar nada

#### Scenario: Falta Idempotency-Key
- **WHEN** se llama sin el header `Idempotency-Key`
- **THEN** responde 400 sin enviar nada

### Requirement: Envío directo idempotente
La misma `Idempotency-Key` del mismo cliente con el mismo cuerpo SHALL devolver la respuesta original
sin volver a enviar el mail; con otro cuerpo MUST responder 409. Dos pedidos simultáneos con la misma
clave MUST producir un solo envío.

#### Scenario: Reintento del cliente
- **GIVEN** un envío directo ya aceptado con la clave `k-1`
- **WHEN** el mismo cliente repite el pedido con `k-1` y el mismo cuerpo
- **THEN** responde 201 con el mismo `envio_id` y no se envía otro mail

#### Scenario: Misma clave, otro cuerpo
- **WHEN** el cliente reusa `k-1` con otro destinatario
- **THEN** responde 409 sin enviar nada

#### Scenario: Pedidos simultáneos
- **WHEN** llegan a la vez dos pedidos con `k-2` y el mismo cuerpo
- **THEN** se envía un solo mail y los dos reciben el mismo `envio_id`

### Requirement: Falla del envío directo
Si el servidor de mail no acepta el mensaje o no responde dentro del timeout, el endpoint SHALL
responder 503 sin reintentar por su cuenta, para que el servicio que lo pidió informe a la persona
que reintente. Un nuevo pedido con otra clave SHALL volver a intentar el envío.

#### Scenario: Servidor de mail caído
- **GIVEN** el servidor de mail no responde
- **WHEN** identity pide un envío directo
- **THEN** responde 503 en menos de 5 segundos y el envío queda registrado como `fallida`

### Requirement: Secretos fuera del registro
Los parámetros que una plantilla declara secretos (como `link` en `completar-registro`) MUST NOT
guardarse en claro en la base, en el log ni en la bitácora HTTP: el registro del envío guarda solo los
parámetros no secretos.

#### Scenario: Link de un solo uso
- **GIVEN** un envío directo de `completar-registro` con un `link` que contiene un token
- **WHEN** se consulta el registro del envío por la API o en la base
- **THEN** el token no aparece en ningún campo y el parámetro figura como redactado
