# Spec: compra de entradas sin iniciar sesión

Status: done

Etapa II. Surge de una entrevista con `/grilling` del 2026-12-10. La decisión de fondo está en
[ADR-0002](../../docs/adr/0002-comprador-invitado-sin-cuenta.md) y los términos, en
[`GLOSSARY.md`](../../GLOSSARY.md).

## Problem Statement

Hoy para comprar una entrada hay que tener cuenta e iniciar sesión antes de reservar: sales exige el
rol `customer` en `POST /api/v1/reservations` y en el checkout, y payments exige sesión en
`/checkout/{intento_id}`. Quien llega desde la landing a un evento tiene que registrarse antes de
saber si quedan lugares, y en una venta disputada pierde los asientos mientras completa el
registro. Además, ningún comprador recibe un mail con su compra.

## Solution

Cualquier persona, sin sesión, ve los eventos y reserva como **comprador invitado**. Recién al pagar
completa un formulario con sus datos, verifica su email con un código y paga. Al aprobarse el pago
recibe un mail con un **código de compra** y un link para volver a ver sus entradas. El invitado no
tiene cuenta: sus datos viven en la orden de sales e identity no cambia. La compra con sesión sigue
igual que hoy, y suma el mail de confirmación.

## User Stories

1. Como visitante sin cuenta, quiero reservar entradas desde la página del evento sin iniciar sesión, para asegurar los lugares antes de registrar nada.
2. Como comprador invitado, quiero completar mis datos (nombre, apellido, email y, si quiero, teléfono) recién al pagar, para no perder tiempo mientras se agotan los asientos.
3. Como comprador invitado, quiero recibir un código en mi email y escribirlo antes de pagar, para confirmar que escribí bien mi email y que las entradas me van a llegar.
4. Como comprador invitado, quiero pedir que me reenvíen el código si no me llegó, para no tener que empezar de nuevo.
5. Como comprador invitado, quiero pagar en el mismo checkout de payments que un usuario con cuenta, sin iniciar sesión.
6. Como comprador invitado, quiero recibir un mail con mi código de compra y un link a mis entradas, para mostrarlas el día del evento.
7. Como comprador invitado, quiero ingresar mi email y mi código de compra en "Ver mi compra", para ver mis entradas desde otro dispositivo.
8. Como cliente con cuenta, quiero seguir comprando como hoy, sin formulario ni código, y recibir también el mail de confirmación.
9. Como admin o event owner con sesión, no quiero poder comprar entradas, como hoy.
10. Como integrante del equipo, quiero que un script no pueda acaparar asientos con reservas anónimas, para que la venta sin sesión no se convierta en un ataque gratis.
11. Como integrante del equipo, quiero apagar la verificación por email fuera de producción, para que el stress test mida reservas, pagos y concurrencia sin depender de los mails.

## Implementation Decisions

Numeradas como las preguntas de la entrevista.

- **Comprador invitado sin cuenta (Q1).** El invitado no tiene cuenta en identity ni se crea una
  implícita. Sales guarda sus datos en la orden y `usuario_id` pasa a ser opcional en la reserva,
  la orden y el ticket.
- **Token de invitado (Q5).** En la primera reserva sin sesión, sales emite un token aleatorio y
  opaco en una cookie `HttpOnly`, `Secure` y `SameSite=Lax`, con la vigencia de la reserva y la
  orden, y guarda solo su hash. Los clientes de API lo mandan en el header `X-Guest-Token`. Un mismo
  navegador reusa su token. La idempotencia pasa a ser por `(dueño, clave)`, donde el dueño es el
  usuario o el token de invitado.
- **Formulario después de reservar (Q5 y Q7).** Se reserva sin datos. Antes de pagar, el invitado
  carga nombre, apellido y email (dos veces), obligatorios, y teléfono, opcional. Sin DNI. Los
  datos se guardan en la orden (`comprador_nombre`, `comprador_apellido`, `comprador_email`,
  `comprador_telefono`). Con sesión no hay formulario: se usan el nombre y el email de la cuenta.
- **Código de verificación (Q3).** Después del formulario y antes de crear el intento de pago, sales
  genera un código de 6 dígitos, guarda su hash y lo manda por email. Vale 10 minutos, nunca más allá
  del vencimiento de la reserva. Admite 5 intentos fallidos y un reenvío cada 60 segundos. Verifica
  el email solo para esa orden. Con sesión no se pide.
- **Vigencia de la reserva.** Sigue en 10 minutos. Una reserva en proceso de pago no vence por
  tiempo, como hoy.
- **Límites de la reserva anónima (Q6).** Solo para invitados y configurables por variables de
  entorno:
  1. hasta 2 reservas pendientes por token (409 `TOO_MANY_ACTIVE_RESERVATIONS`);
  2. hasta 10 reservas nuevas por IP cada 10 minutos (429 con `Retry-After`), con un rate limiter en
     Redis como el de identity;
  3. hasta 5 tokens nuevos por IP por hora;
  4. el tope existente de 10 entradas por reserva.

  Los rechazos quedan en el registro de intentos de reserva. Si Redis no está, se aplica solo el
  límite por token. Sin captcha.
- **Checkout de payments (Q8).** Para un invitado, sales manda `cliente_id` `invitado:<orden_id>`.
  Payments emite un **token de checkout** aleatorio, guarda su hash y devuelve
  `checkout_url` `/checkout/<intento_id>?t=<token>`, válido hasta `vence_en`. Un intento de invitado
  exige el `t` correcto. Sin él, la página muestra "Pago no encontrado". Un intento de usuario sigue
  exigiendo sesión y dueño.
- **Código de compra (Q4 y Q12).** Al aprobarse el pago de un invitado, sales genera un código de
  compra de 10 caracteres sin ambiguos (por ejemplo `K7QF-M2XP-9R`) y guarda su hash. El link del
  mail es `/mi-compra?orden=<orden_id>&codigo=<código>` y abre la misma vista que "Ver mi compra"
  con email y código. No vence. Admite 5 intentos fallidos cada 15 minutos por IP y por email, con un
  mensaje de error único. El parámetro `codigo` no se registra en la bitácora de solicitudes.
- **Mails por envío directo (Q9).** Sales pide a notifications (`POST /api/v1/envios`, token de
  servicio) el mail del código de verificación y el de compra confirmada, con los códigos como
  parámetros secretos. Si hay teléfono, también un SMS con el código de compra. La confirmación se
  manda a todos los compradores, con o sin sesión, con idempotencia por `orden_id` y reintento desde
  el outbox de sales si notifications no responde. El código de verificación sí falla en el momento
  ("No pudimos enviar el código, probá de nuevo"). Plantillas nuevas: `verificacion-email` y
  `compra-confirmada` (email y SMS).
- **Quién compra (Q10).** Sin sesión todos son compradores. Con sesión rige la restricción actual
  (un admin o un event owner recibe 403), y si hay sesión nunca se pasa al modo invitado.
- **Dueño fijo (Q11).** El dueño de una reserva se fija al crearla. Una reserva de invitado se sigue
  pagando como invitado aunque después se inicie sesión, salvo que la sesión sea de un admin o de un
  owner, que no pueden pagar. Una reserva de usuario necesita su sesión; si vence, se vuelve al login
  con `next`.
- **Stress test (Q13).** `SALES_VERIFICACION_EMAIL=false` apaga el código de verificación. Se acepta
  solo fuera de producción y se registra al arrancar. El checkout del stress test corre con el flag
  apagado, y un escenario chico aparte prueba la verificación leyendo el código de Mailpit.

## Changes de OpenSpec (Q14)

Un issue por change en `issues/`. El 1 y el 2 son independientes; el 3 y el 4 van después.

1. [Plantillas de compra en notifications](issues/01-notifications-plantillas-compra.md)
2. [Checkout de invitado en payments](issues/02-payments-checkout-invitado.md)
3. [Reserva de invitado en sales](issues/03-sales-reserva-invitado.md)
4. [Checkout de invitado en sales](issues/04-sales-checkout-invitado.md)

## Testing Decisions

- Unidad en cada servicio: emisión y validación de los tokens y códigos (hash, vigencia, intentos,
  reenvío), límites, autorización por dueño (usuario o token) y la regla de admin y owner.
- Integración en sales: dos reservas concurrentes de invitados distintos sobre el mismo asiento
  (una sola gana), idempotencia por `(dueño, clave)` y vencimiento de la reserva de invitado.
- De punta a punta, en local con Mailpit: reservar sin sesión, completar el formulario, verificar
  el código, pagar en el simulador de payments, recibir el mail y abrir "Ver mi compra".
- El stress test usa el flujo de invitado con `SALES_VERIFICACION_EMAIL=false`.

## Out of Scope

Para la Etapa III o más adelante:

- Vincular las compras como invitado a una cuenta con el mismo email. Requiere que identity
  verifique emails al registrar, cosa que hoy no hace.
- Recuperar el acceso pidiendo un código nuevo por email, si se perdió el mail.
- Tickets nominativos y DNI del comprador.
- Captcha u otra protección contra bots además de los límites.
- Adoptar una reserva de invitado en la cuenta al iniciar sesión.

## Further Notes

- La transferencia de entradas ([entradas-de-cortesia](../entradas-de-cortesia/spec.md)) tiene que
  contemplar tickets sin `usuario_id`.
- Las recomendaciones de la Etapa II pueden usar el email verificado de las compras como invitado
  como historial; se decide en su propia spec.
- El simulador de carga ([simulador-stress](../simulador-stress/spec.md)) puede reservar y comprar
  sin crear usuarios.

## Comments
- 2026-12-10: spec creada a partir de la entrevista con `/grilling`. Estado `ready-for-agent`.
- 2026-12-15 (cierre de la Etapa II): los cuatro issues están hechos.
