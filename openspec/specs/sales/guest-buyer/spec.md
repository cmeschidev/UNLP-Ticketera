# sales/guest-buyer Specification

## Purpose

Define cómo sales identifica a un comprador sin cuenta (ADR-0002) con un token de invitado opaco,
cómo se lo entrega al navegador sin exponerlo a JavaScript y qué límites acotan las reservas que
puede hacer sin sesión.

## Requirements

### Requirement: Token de invitado
Sales SHALL identificar a un comprador sin sesión con un token de invitado aleatorio y opaco (128
bits o más), del que guarda solo el hash, vigente `INVITADO_TOKEN_TTL_HORAS` (24) desde su emisión.
Lo SHALL recibir en la cookie `tiketear_invitado` o en el header `X-Guest-Token`, y el header manda.
Un token desconocido o vencido SHALL tratarse como ausente, y el token no SHALL quedar en ningún
registro.

#### Scenario: Token emitido en la primera reserva
- **GIVEN** un visitante sin sesión ni token
- **WHEN** reserva por la API
- **THEN** la respuesta trae un token nuevo en el header `X-Guest-Token` y en una cookie
  `tiketear_invitado` `HttpOnly` y `SameSite=Lax`, con la vigencia del token, y la base guarda solo su hash

#### Scenario: Token reusado
- **GIVEN** un invitado con un token vigente
- **WHEN** vuelve a reservar mandando su token
- **THEN** la reserva queda a nombre del mismo token y la respuesta no emite uno nuevo

#### Scenario: Token vencido
- **GIVEN** un token emitido hace más de `INVITADO_TOKEN_TTL_HORAS`
- **WHEN** el invitado reserva con ese token
- **THEN** sales emite un token nuevo y la reserva queda a nombre del nuevo

#### Scenario: Token desconocido
- **WHEN** un pedido sin sesión manda un `X-Guest-Token` que sales nunca emitió
- **THEN** se trata como un pedido sin token: si reserva, se emite uno nuevo

#### Scenario: Secure según el entorno
- **GIVEN** `COOKIE_SECURE=true`
- **WHEN** sales emite un token
- **THEN** la cookie lleva el atributo `Secure`

#### Scenario: El token no queda en los registros
- **WHEN** un invitado reserva con su token
- **THEN** ni el registro de pedidos ni el registro de intentos contienen el token

### Requirement: Entrega del token a la página
`GET /api/v1/invitado/sesion?token=<token>&next=<ruta>` SHALL guardar la cookie `tiketear_invitado`
con un token emitido hace menos de 2 minutos y redirigir con 303 a `next` en la interfaz de sales. Con
un token desconocido, vencido o emitido hace más de 2 minutos SHALL redirigir sin guardar la cookie.
`next` SHALL ser una ruta relativa de sales (empieza con `/` y no con `//`); otro valor SHALL
reemplazarse por `/`.

#### Scenario: Entrega correcta
- **GIVEN** un token emitido hace 10 segundos
- **WHEN** el navegador abre `/api/v1/invitado/sesion?token=<token>&next=/reservas/42`
- **THEN** responde 303 a `/reservas/42` de la interfaz de sales con la cookie `tiketear_invitado`

#### Scenario: Token viejo
- **GIVEN** un token emitido hace 5 minutos
- **WHEN** se abre el endpoint con ese token
- **THEN** responde 303 a `next` sin guardar ninguna cookie

#### Scenario: Redirección externa
- **WHEN** se abre el endpoint con `next=https://otro.sitio/` o `next=//otro.sitio/`
- **THEN** responde 303 a `/` de la interfaz de sales

### Requirement: Reservas activas por invitado
Un token de invitado SHALL tener hasta `INVITADO_MAX_RESERVAS_ACTIVAS` (2) reservas activas
(`PENDIENTE` vigentes o `PROCESANDO_PAGO`); por encima, sales SHALL responder 409
`TOO_MANY_ACTIVE_RESERVATIONS`, también con pedidos simultáneos y aunque Redis no responda. Un
reintento idempotente de una reserva ya creada no SHALL rechazarse. Un usuario con sesión no tiene
este límite. El rechazo SHALL quedar en el registro de intentos.

#### Scenario: Tercera reserva activa
- **GIVEN** un token con 2 reservas `PENDIENTE` vigentes
- **WHEN** reserva otra vez con una clave nueva
- **THEN** responde 409 `TOO_MANY_ACTIVE_RESERVATIONS`, no se aparta inventario y queda un intento
  `RECHAZADO` con ese código

#### Scenario: Reserva vencida no cuenta
- **GIVEN** un token con 2 reservas, una de ellas con `vence_en` ya pasado
- **WHEN** reserva otra vez
- **THEN** responde 201

#### Scenario: Reservas activas simultáneas
- **GIVEN** un token con 1 reserva activa
- **WHEN** manda 3 reservas simultáneas con claves distintas y asientos distintos
- **THEN** una sola responde 201 y las otras responden 409 `TOO_MANY_ACTIVE_RESERVATIONS`

#### Scenario: Reintento idempotente al límite
- **GIVEN** un token con 2 reservas activas, una creada con la clave K1
- **WHEN** repite la solicitud con K1 y el mismo cuerpo
- **THEN** responde 200 con la reserva original

#### Scenario: Redis caído
- **GIVEN** Redis no responde
- **WHEN** un invitado con 1 reserva activa reserva otra vez
- **THEN** responde 201, y una tercera reserva activa responde 409 `TOO_MANY_ACTIVE_RESERVATIONS`

#### Scenario: Un usuario con sesión no tiene este límite
- **GIVEN** un `customer` con sesión y 2 reservas activas
- **WHEN** reserva otra vez
- **THEN** responde 201

### Requirement: Límites por IP de los invitados
Sales SHALL limitar por IP, solo a los invitados: `INVITADO_RESERVAS_POR_IP` (10) reservas nuevas
cada `INVITADO_RESERVAS_VENTANA_MINUTOS` (10) minutos y `INVITADO_TOKENS_POR_IP` (5) tokens nuevos
cada `INVITADO_TOKENS_VENTANA_MINUTOS` (60). Por encima SHALL responder 429 `TOO_MANY_REQUESTS` con
`Retry-After` en segundos y registrar el intento. Si Redis no responde, estos límites no se aplican.

#### Scenario: Demasiadas reservas desde una IP
- **GIVEN** 10 reservas de invitados desde la misma IP en los últimos 10 minutos
- **WHEN** un invitado reserva desde esa IP
- **THEN** responde 429 `TOO_MANY_REQUESTS` con `Retry-After` y no se reserva nada

#### Scenario: Demasiados tokens desde una IP
- **GIVEN** 5 tokens emitidos para la misma IP en la última hora
- **WHEN** un visitante sin token reserva desde esa IP
- **THEN** responde 429 `TOO_MANY_REQUESTS` con `Retry-After`, no se emite un token y no se reserva nada

#### Scenario: Redis caído sin límites por IP
- **GIVEN** Redis no responde y ya hubo 10 reservas de invitados desde la misma IP
- **WHEN** otro invitado reserva desde esa IP
- **THEN** responde 201
