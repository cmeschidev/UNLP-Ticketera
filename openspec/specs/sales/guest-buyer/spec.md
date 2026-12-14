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

### Requirement: Datos del comprador invitado
`PUT /api/v1/reservations/{reservation_id}/comprador` SHALL guardar, para el invitado dueño de una
reserva `PENDIENTE` vigente sin orden, nombre y apellido (1 a 100 caracteres), email válido y
teléfono opcional E.164, y responder 200 con los datos y el estado de la verificación. Este endpoint,
el reenvío y la verificación SHALL responder 422 a un cuerpo inválido, 401 sin token vigente, 404
`RESERVATION_NOT_FOUND` a una reserva ajena y 409 `RESERVATION_NOT_PAYABLE` a una no pagable.

#### Scenario: Datos guardados
- **GIVEN** una reserva `PENDIENTE` vigente del invitado con token T1
- **WHEN** manda con T1 nombre "Ana", apellido "Pérez", email "ana@example.com" y sin teléfono
- **THEN** responde 200 con esos datos, `telefono` nulo y la verificación `PENDIENTE`, y se envía un
  código a "ana@example.com"

#### Scenario: Email inválido
- **WHEN** el invitado manda email "ana@" o un teléfono "221-555"
- **THEN** responde 422 y no se guarda nada ni se envía código

#### Scenario: Token ajeno o reserva de usuario
- **WHEN** se mandan los datos de una reserva con el token de otro invitado, o de una reserva de usuario
- **THEN** responde 404 `RESERVATION_NOT_FOUND`

#### Scenario: Sin token
- **WHEN** se mandan los datos sin token de invitado o con uno vencido
- **THEN** responde 401

#### Scenario: Reserva vencida o con orden
- **WHEN** el invitado manda sus datos para una reserva vencida o que ya tiene orden
- **THEN** responde 409 `RESERVATION_NOT_PAYABLE` y no se envía código

### Requirement: Código de verificación del email
Al guardar datos nuevos, con la verificación encendida, sales SHALL generar un código de 6 dígitos,
guardar solo su hash y enviarlo al email con la plantilla `verificacion-email` de notifications. El
código SHALL valer 10 minutos sin pasar el `vence_en` de la reserva, y uno nuevo SHALL invalidar el
anterior. Si notifications no acepta el envío, SHALL responder 503 `NOTIFICATIONS_UNAVAILABLE` y
permitir pedir otro código enseguida.

#### Scenario: Vigencia acotada por la reserva
- **GIVEN** una reserva que vence en 4 minutos
- **WHEN** el invitado guarda sus datos
- **THEN** el código vence junto con la reserva, en 4 minutos

#### Scenario: Notifications no disponible
- **GIVEN** notifications no responde
- **WHEN** el invitado guarda sus datos
- **THEN** responde 503 `NOTIFICATIONS_UNAVAILABLE`, los datos quedan guardados y el invitado puede
  pedir el código sin esperar

#### Scenario: Mismos datos otra vez
- **GIVEN** datos ya guardados con un código enviado hace 20 segundos
- **WHEN** el invitado repite el `PUT` con los mismos datos
- **THEN** responde 200 sin enviar otro código

#### Scenario: Cambio de datos después de verificar
- **GIVEN** el email ya verificado
- **WHEN** el invitado guarda otro email
- **THEN** la verificación vuelve a `PENDIENTE` y se envía un código al email nuevo

#### Scenario: El código no queda en los registros
- **WHEN** se envía o se verifica un código
- **THEN** ni la base de sales, ni el registro de pedidos, ni los logs contienen el código en claro

### Requirement: Reenvío del código
`POST /api/v1/reservations/{reservation_id}/comprador/codigo` SHALL enviar un código nuevo al email
guardado, con los intentos en cero. Entre dos envíos SHALL pasar al menos 60 segundos; antes,
SHALL responder 429 `VERIFICATION_RESEND_TOO_SOON` con `Retry-After` en segundos, también para un
`PUT` con datos nuevos. Sin datos guardados SHALL responder 409 `BUYER_DATA_REQUIRED`.

#### Scenario: Reenvío permitido
- **GIVEN** un código enviado hace 61 segundos
- **WHEN** el invitado pide otro
- **THEN** responde 202, llega un código nuevo y el anterior deja de valer

#### Scenario: Reenvío demasiado pronto
- **GIVEN** un código enviado hace 20 segundos
- **WHEN** el invitado pide otro
- **THEN** responde 429 `VERIFICATION_RESEND_TOO_SOON` con `Retry-After: 40` y no se envía nada

#### Scenario: Reenvíos simultáneos
- **GIVEN** un código enviado hace 61 segundos
- **WHEN** el invitado pide 3 reenvíos simultáneos
- **THEN** uno responde 202, los otros 429, y se envía un solo código

### Requirement: Verificación del código
`POST /api/v1/reservations/{reservation_id}/comprador/verificacion` con `{"codigo": "<6 dígitos>"}`
SHALL marcar el email como verificado si el código es el vigente. Un código erróneo SHALL responder
422 `VERIFICATION_CODE_INVALID` con los intentos restantes; uno vencido, 409
`VERIFICATION_CODE_EXPIRED`; después de 5 errores, 409 `VERIFICATION_ATTEMPTS_EXCEEDED` hasta pedir
otro código. Repetir un código ya verificado SHALL responder 200.

#### Scenario: Código correcto
- **WHEN** el invitado manda el código vigente
- **THEN** responde 200 con la verificación `VERIFICADA`

#### Scenario: Código erróneo
- **WHEN** el invitado manda un código equivocado por primera vez
- **THEN** responde 422 `VERIFICATION_CODE_INVALID` con 4 intentos restantes

#### Scenario: Intentos agotados
- **GIVEN** 5 códigos erróneos
- **WHEN** el invitado manda el código correcto
- **THEN** responde 409 `VERIFICATION_ATTEMPTS_EXCEEDED` y la verificación sigue `PENDIENTE`

#### Scenario: Intentos simultáneos
- **WHEN** se mandan 10 códigos erróneos simultáneos
- **THEN** se cuentan como máximo 5 errores y el resto responde 409 `VERIFICATION_ATTEMPTS_EXCEEDED`

#### Scenario: Código vencido
- **GIVEN** un código enviado hace 11 minutos
- **WHEN** el invitado lo manda
- **THEN** responde 409 `VERIFICATION_CODE_EXPIRED`

### Requirement: Verificación del email apagada
Con `SALES_VERIFICACION_EMAIL=false`, guardar los datos SHALL dejar la verificación `VERIFICADA` sin
enviar ningún código, y el arranque de sales SHALL registrar un aviso. Con
`SALES_ENTORNO=produccion` y la verificación apagada, sales SHALL negarse a arrancar.

#### Scenario: Stress test sin mails
- **GIVEN** `SALES_VERIFICACION_EMAIL=false`
- **WHEN** el invitado guarda sus datos
- **THEN** responde 200 con la verificación `VERIFICADA` y notifications no recibe ningún pedido

#### Scenario: Producción con la verificación apagada
- **GIVEN** `SALES_ENTORNO=produccion` y `SALES_VERIFICACION_EMAIL=false`
- **WHEN** arranca sales
- **THEN** el arranque falla con un error de configuración

### Requirement: Código de compra
Al aprobarse el pago de una orden de invitado, sales SHALL asignarle un código de compra de 10
caracteres de un alfabeto sin caracteres ambiguos (sin `0`, `O`, `1`, `I` ni `L`), que se muestra en
grupos de 4, 4 y 2 (`K7QF-M2XP-9R`), y guardar solo su hash. El código SHALL ser siempre el mismo
para esa orden, no vencer y no mostrarse en ninguna página: llega solo por la confirmación. Las
órdenes de usuarios no SHALL tener código de compra.

#### Scenario: Código al confirmar la compra
- **GIVEN** la orden `PENDIENTE` de un invitado con su intento `aprobado`
- **WHEN** sales aplica el resultado
- **THEN** la orden queda `PAGADA` con el hash de un código de compra, y la base no guarda el código
  en claro

#### Scenario: Orden de un usuario
- **WHEN** se aprueba el pago de la orden de un `customer`
- **THEN** la orden queda sin código de compra

#### Scenario: Resultado aplicado dos veces
- **WHEN** el mismo pago aprobado se aplica desde la tarea periódica y desde la página a la vez
- **THEN** la orden tiene un solo código de compra, el mismo que llega por mail

### Requirement: Ver mi compra por la API
`POST /api/v1/orders/consulta` SHALL recibir el código de compra junto con el email del comprador o
con el id de la orden, sin sesión ni token de invitado, y responder 200 con la orden y sus tickets.
El código SHALL compararse sin distinguir mayúsculas ni guiones, y el email sin distinguir
mayúsculas. Cualquier combinación que no corresponda a una orden pagada de invitado SHALL responder
404 `PURCHASE_NOT_FOUND`, con el mismo mensaje en todos los casos.

#### Scenario: Email y código
- **GIVEN** la orden 55 de "ana@example.com" pagada, con el código `K7QF-M2XP-9R`
- **WHEN** se llama con `{"email": "Ana@Example.com", "codigo": "k7qfm2xp9r"}`
- **THEN** responde 200 con la orden 55 `PAGADA` y sus tickets

#### Scenario: Orden y código
- **WHEN** se llama con `{"orden_id": 55, "codigo": "K7QF-M2XP-9R"}`
- **THEN** responde 200 con la orden 55 y sus tickets

#### Scenario: Código equivocado
- **WHEN** se llama con el email de la orden 55 y otro código
- **THEN** responde 404 `PURCHASE_NOT_FOUND`

#### Scenario: Email de otro comprador
- **WHEN** se llama con el código de la orden 55 y otro email
- **THEN** responde 404 `PURCHASE_NOT_FOUND`, con el mismo mensaje que un código equivocado

#### Scenario: Orden sin código
- **WHEN** se llama con el id de la orden de un `customer` o de una orden de invitado sin pagar
- **THEN** responde 404 `PURCHASE_NOT_FOUND`

#### Scenario: Solicitud incompleta
- **WHEN** se llama sin código, sin email ni id de orden, o con los dos
- **THEN** responde 422

#### Scenario: Consultas repetidas
- **WHEN** se repite la misma consulta correcta varias veces
- **THEN** todas responden 200 con la misma orden y sus tickets

### Requirement: Límites de "Ver mi compra"
Sales SHALL contar los intentos fallidos de "Ver mi compra" por IP y por email, en ventanas de
`SALES_MI_COMPRA_VENTANA_MINUTOS` (15). Al llegar a `SALES_MI_COMPRA_INTENTOS` (5) en una ventana,
SHALL responder 429 `TOO_MANY_ATTEMPTS` con `Retry-After`, aunque el código sea correcto. Si Redis no
responde, SHALL dejar pasar las consultas y registrar un aviso en el log.

#### Scenario: Quinto intento fallido
- **GIVEN** 5 intentos fallidos desde la misma IP en los últimos 15 minutos
- **WHEN** esa IP consulta con el email y el código correctos
- **THEN** responde 429 `TOO_MANY_ATTEMPTS` con `Retry-After`

#### Scenario: Mismo email desde varias IP
- **GIVEN** 5 intentos fallidos con "ana@example.com" desde IP distintas
- **WHEN** se consulta con "ana@example.com" desde otra IP
- **THEN** responde 429 `TOO_MANY_ATTEMPTS`

#### Scenario: Intentos correctos
- **WHEN** una IP hace 10 consultas correctas seguidas
- **THEN** todas responden 200

#### Scenario: Intentos fallidos simultáneos
- **WHEN** una IP envía 10 consultas fallidas simultáneas
- **THEN** a lo sumo 5 responden 404 y las demás 429

### Requirement: Página "Ver mi compra"
La página `/mi-compra` SHALL pedir el email y el código de compra y, si son correctos, mostrar el
evento, el estado de la compra y sus entradas con su sector, asiento y código público. Con
`?orden=<id>&codigo=<código>` en la URL SHALL consultar la compra al abrirse y sacar el código de la
URL. Un error SHALL mostrar "No encontramos una compra con esos datos", y un límite alcanzado,
"Demasiados intentos, probá de nuevo en unos minutos". La página no SHALL exigir sesión.

#### Scenario: Link del mail
- **WHEN** el invitado abre el link `/mi-compra?orden=55&codigo=K7QF-M2XP-9R` del mail
- **THEN** ve su compra y sus entradas, y la URL queda en `/mi-compra`

#### Scenario: Email y código a mano
- **WHEN** el invitado escribe su email y su código y presiona "Ver mi compra"
- **THEN** ve su compra y sus entradas

#### Scenario: Datos incorrectos
- **WHEN** escribe un código equivocado
- **THEN** ve "No encontramos una compra con esos datos"

#### Scenario: Otro dispositivo
- **GIVEN** un navegador sin la cookie de invitado ni sesión
- **WHEN** abre el link del mail
- **THEN** ve la compra igual
