# Proposal

## Why

Desde `etapa2-sales-reserva-invitado` un comprador sin cuenta puede reservar, pero no pagar: la página
de su reserva muestra "El pago sin cuenta todavía no está disponible". Payments ya acepta intentos de
invitados con token de checkout (`etapa2-payments-checkout-invitado`) y notifications ya tiene la
plantilla `verificacion-email` (`etapa2-notifications-plantillas-compra`). Falta la pieza de sales:
pedir los datos del comprador, verificar su email y pagar sin sesión.

Corresponde a la Etapa II y cubre el requerimiento de compra de entradas de `docs/requerimientos.pdf`
para clientes sin cuenta (ADR-0002). Es la parte 04a del issue 04 de `.scratch/compra-sin-sesion/`.
El código de compra, `/mi-compra` y los mails de compra confirmada quedan para la parte 04b
(`etapa2-sales-compra-confirmada`).

## What Changes

- **Datos del comprador.** Antes de pagar, el invitado carga nombre, apellido, email (dos veces en la
  página) y, si quiere, teléfono. Sales los guarda con la reserva y los copia a la orden
  (`comprador_nombre`, `comprador_apellido`, `comprador_email`, `comprador_telefono`). Con sesión no
  hay formulario.
- **Código de verificación por email.** Al guardar los datos, sales genera un código de 6 dígitos,
  guarda solo su hash y lo manda con la plantilla `verificacion-email` por envío directo de
  notifications. El código:
  - vale 10 minutos, nunca más allá del vencimiento de la reserva;
  - admite 5 intentos fallidos;
  - se puede reenviar cada 60 segundos.

  Sin email verificado, el checkout de un invitado responde 409 y no crea orden ni intento.
- **Endpoints nuevos** de la reserva:
  - `PUT /api/v1/reservations/{id}/comprador`: guarda los datos y manda el código;
  - `POST /api/v1/reservations/{id}/comprador/codigo`: reenvía el código;
  - `POST /api/v1/reservations/{id}/comprador/verificacion`: verifica el código.

  Se autorizan con el token de invitado.
- **Checkout sin sesión.** `POST /api/v1/reservations/{id}/checkout` acepta al dueño por token de
  invitado.
  - La orden y el ticket tienen `usuario_id` opcional y un `invitado_id`.
  - El intento de pago se crea con `cliente_id` `invitado:<orden_id>`, y la `checkout_url` que
    devuelve payments ya lleva el token de checkout.
  - Una reserva de invitado no se puede pagar con una sesión de `admin` o `event_owner` (403).
  - Con una sesión de `customer`, la reserva se sigue pagando como invitado: el dueño se fija al
    reservar.
- **El invitado ve su compra con su token.**
  - `GET /api/v1/orders/{id}`, `GET /api/v1/orders/{id}/tickets` y `POST /api/v1/tickets/consulta`
    aceptan al dueño por `X-Guest-Token` o por la cookie `tiketear_invitado`.
  - Las páginas `/compra/{orden_id}` y `/entradas` lo reconocen por la cookie.
  - Sin sesión ni token válido, la página de la compra sigue llevando al login.
- **Página de la reserva.** Para una reserva de invitado `PENDIENTE` muestra el formulario, después
  el código y, verificado, "Pagar". Desaparece el aviso de pago no disponible.
- **Configuración.**
  - `SALES_VERIFICACION_EMAIL` (`true` por omisión) apaga el código para el stress test.
  - `SALES_ENTORNO` (`desarrollo` | `produccion`): con `produccion` y la verificación apagada, sales no
    arranca. Con la verificación apagada, el arranque deja un aviso en el log.
  - `SALES_VERIFICACION_SECRET` es la clave del hash del código. En `produccion` no se acepta el
    valor de desarrollo.
  - El cliente de servicio `sales` suma el rol `notifications:send` en `docker-compose.yml`.
- **BREAKING (contrato interno):** `OrdenCreada` y `CompraConfirmada` pueden llevar `usuario_id` nulo
  y agregan `invitado: true|false`. Hoy nadie los consume.
- **Bitácora.** Se restauran en `docs/bitacora.md` las entradas de `etapa2-catalog-contrato-eventos`
  y `etapa2-identity-customer-minimo`, que se perdieron al resolver los conflictos de `dev`.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `sales/guest-buyer`: datos del comprador invitado y verificación de su email con un código, el
  interruptor `SALES_VERIFICACION_EMAIL` y la entrega del código por notifications.
- `sales/checkout`: checkout del dueño por token de invitado, la verificación exigida, el intento de
  pago de invitado, quién no puede pagar una reserva de invitado, la orden de un invitado en la
  consulta, la página de la compra, los eventos de dominio y la integridad de las órdenes.
- `sales/tickets`: tickets y detalle de un ticket para el invitado por su token, la página del
  detalle y la integridad de los tickets sin usuario.
- `sales/reservations`: la página de la reserva de un invitado ofrece el formulario, el código y
  "Pagar".

## Impact

- **Sales:**
  - dominio: comprador, verificación, orden y ticket con dueño invitado;
  - casos de uso: checkout, verificación y consultas;
  - repositorio SQL y migración Alembic:
    - orden y ticket con `usuario_id` opcional e `invitado_id`;
    - datos del comprador en la orden;
    - tabla nueva `verificacion_comprador`;
  - cliente HTTP de notifications;
  - API, páginas `/reservas/{id}`, `/compra/{id}` y `/entradas`;
  - settings y README.
- **Notifications:** sin cambios de código. Sales usa `POST /api/v1/envios` con la plantilla
  `verificacion-email`.
- **Payments:** sin cambios. Sales usa el intento de invitado que ya existe.
- **docker-compose.yml:**
  - `SERVICE_CLIENT_SALES_ROLES` suma `notifications:send`;
  - sales recibe `NOTIFICATIONS_API_URL`, `SALES_VERIFICACION_EMAIL`, `SALES_VERIFICACION_SECRET` y
    `SALES_ENTORNO`.
- **Documentación:** `docs/bitacora.md` (las dos entradas perdidas) y el README de sales.
- **Rama:** `feature/sales/etapa2-sales-checkout-invitado` sale de `dev`; su PR a `service/sales`
  también la sincroniza con `dev`.
- **Rollback:** revertir el commit del change y bajar la migración nueva.
  - El downgrade borra `verificacion_comprador` y los datos del comprador.
  - Antes de volver `usuario_id` a NOT NULL, falla si hay órdenes o tickets de invitados: hay que
    borrarlos o mantener la migración.
  - Con `SALES_VERIFICACION_EMAIL=false`, el resto del checkout de invitado sigue funcionando sin
    notifications.
