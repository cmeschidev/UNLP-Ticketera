# notifications/sms Specification

## Purpose
Define el canal SMS de notifications y el gateway SMS simulado que lo reemplaza en el entorno local,
con una bandeja web para ver los mensajes y fallas inyectables para probar la resiliencia.

## Requirements

### Requirement: Entrega por SMS
El servicio SHALL entregar las notificaciones de canal `sms` al teléfono del pedido a través de un
gateway SMS configurable por HTTP, con el texto de la variante `sms` de la plantilla. El teléfono
MUST estar en formato E.164 (`+` y de 8 a 15 dígitos). La llamada al gateway SHALL tener timeout y
circuit breaker.

#### Scenario: SMS entregado
- **GIVEN** un envío pendiente de `completar-registro` por `sms` al `+5492215550101`
- **WHEN** se entrega
- **THEN** el gateway recibe un mensaje para `+5492215550101` con el texto renderizado y el envío queda `enviada`

#### Scenario: Teléfono inválido
- **WHEN** se pide un envío por `sms` con el teléfono `221-555-0101`
- **THEN** el pedido se rechaza con 422 indicando el formato esperado

#### Scenario: Gateway rechaza el número
- **WHEN** el gateway responde que el número no existe (4xx)
- **THEN** el envío queda `fallida` con el motivo `destinatario_rechazado`, sin reintentos

#### Scenario: Gateway caído
- **GIVEN** el gateway responde 503 o no responde dentro del timeout
- **WHEN** se intenta entregar un SMS
- **THEN** el envío se reintenta con backoff, como cualquier falla transitoria

### Requirement: Gateway SMS simulado
Con `NOTIFICATIONS_SMS_SIMULADOR` habilitado, que es el valor por defecto del compose,
`notifications` SHALL exponer un gateway SMS simulado bajo `/fake-sms/api`.
- `POST /fake-sms/api/mensajes` recibe `{"para", "texto"}` y responde 202 con `mensaje_id`.
- La bandeja de mensajes recibidos se puede consultar y vaciar.
- Admite fallas inyectables: caído (503), latencia y tasa de error (500).

Deshabilitado, la ruta MUST responder 404.

#### Scenario: Mensaje recibido por el simulador
- **WHEN** el canal SMS envía un mensaje al simulador
- **THEN** responde 202 y el mensaje aparece en la bandeja con destinatario, texto y fecha

#### Scenario: Simulador caído
- **GIVEN** el simulador configurado como caído
- **WHEN** el canal SMS intenta enviar
- **THEN** recibe 503 y el envío queda pendiente para reintentar

#### Scenario: Simulador deshabilitado
- **GIVEN** `NOTIFICATIONS_SMS_SIMULADOR=false`
- **WHEN** se llama `POST /fake-sms/api/mensajes`
- **THEN** responde 404

### Requirement: Bandeja SMS en el navegador
La página `/fake-sms` de la interfaz de notifications SHALL mostrar los SMS recibidos por el simulador
(destinatario, texto y fecha, del más reciente al más antiguo). También SHALL permitir vaciar la
bandeja y configurar las fallas. Es una herramienta de desarrollo: no requiere sesión, igual que la
bandeja de Mailpit. Los mensajes MUST NOT conservarse entre reinicios del sistema.

#### Scenario: Ver un SMS en la bandeja
- **GIVEN** el sistema levantado con `docker compose up`
- **WHEN** se entrega un SMS y se abre `http://localhost:3005/fake-sms`
- **THEN** la bandeja muestra el mensaje con su destinatario y su texto
