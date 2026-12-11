## ADDED Requirements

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
