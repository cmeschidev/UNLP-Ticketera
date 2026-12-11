# Proposal

## Why

Desde `etapa2-sales-checkout-invitado` (04a) un invitado puede pagar sin cuenta, pero solo ve su
compra mientras su navegador conserve la cookie del token, que vence a las 24 h. Si cierra la ventana
sin guardar la URL, cambia de dispositivo o pierde la cookie, no tiene cómo volver a sus entradas.
Además, ningún comprador, con cuenta o sin ella, recibe un mail con su compra.

Corresponde a la Etapa II y completa el requerimiento de compra de entradas de
`docs/requerimientos.pdf` para clientes sin cuenta (ADR-0002). Es la parte 04b del issue 04 de
`.scratch/compra-sin-sesion/`: el código de compra, "Ver mi compra" (`/mi-compra`) y el mail y el
SMS de compra confirmada.

## What Changes

- **Código de compra.** Al aprobarse el pago de un invitado, sales le asigna un código de compra de
  10 caracteres sin ambiguos (`K7QF-M2XP-9R`), guarda solo su hash en la orden y no lo muestra en la
  web: llega por mail y, si hay teléfono, por SMS. No vence.
- **Mail de compra confirmada para todos los compradores.**
  - Al aprobarse el pago, sales encola en la misma transacción el envío del mail con la plantilla
    `compra-confirmada` de notifications. Si el invitado cargó teléfono, también el SMS.
  - Una tarea periódica manda los envíos pendientes por envío directo, con `Idempotency-Key`
    `<orden_id>-<canal>`, y reintenta con espera creciente si notifications no responde. Un envío
    nunca bloquea la confirmación de la compra.
  - El link del mail lleva a `/mi-compra?orden=…&codigo=…` para un invitado y a `/compra/{orden_id}`
    para un cliente con cuenta.
- **Email del cliente con cuenta.** El token de sesión no trae email ni nombre: en el checkout con
  sesión, sales los pide a identity (`GET /api/v1/users/me` con el mismo token) y los guarda en la
  orden. Si identity no responde, el checkout sigue y esa compra no tiene mail.
- **"Ver mi compra".**
  - `POST /api/v1/orders/consulta` recibe el email y el código, o el id de la orden y el código, y
    devuelve la orden y sus tickets, sin sesión ni token de invitado.
  - Responde 404 `PURCHASE_NOT_FOUND` con un mensaje único para cualquier combinación incorrecta.
  - Después de 5 intentos fallidos en 15 minutos por IP o por email responde 429 con `Retry-After`.
  - La página `/mi-compra` pide email y código, o los toma del link del mail, y muestra la compra y
    sus entradas. Después de leer el código del link, lo saca de la URL.
  - El código de compra no aparece en ningún log ni en la bitácora de solicitudes de sales.
- **Página de la compra.** Con la compra de un invitado confirmada, avisa que el código de compra
  llega por mail y ofrece el link a "Ver mi compra".
- **Configuración.**
  - `SALES_COMPRA_SECRET`: la clave con la que se derivan y se hashean los códigos de compra. En
    `produccion` no se acepta el valor de desarrollo.
  - `SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS` (5): cada cuánto corre la tarea de envíos.
  - `SALES_MI_COMPRA_INTENTOS` (5) y `SALES_MI_COMPRA_VENTANA_MINUTOS` (15).
  - `IDENTITY_API_URL`: la API interna de identity para `/users/me`.

## Capabilities

### New Capabilities

- `sales/purchase-confirmation`: el mail y el SMS de compra confirmada. Cubre el encolado junto con
  el pago, la tarea de envío, los reintentos, la idempotencia, las variables de la plantilla y los
  datos del comprador con cuenta.

### Modified Capabilities

- `sales/guest-buyer`: el código de compra del invitado, "Ver mi compra" por la API y por la página,
  sus límites y que el código no quede en los registros.
- `sales/checkout`:
  - el pago aprobado asigna el código de compra y encola los envíos;
  - la base protege el código y los envíos (requisito nuevo);
  - la página de la compra avisa al invitado del código (requisito nuevo).

## Impact

- **Sales:**
  - dominio: código de compra y envíos de confirmación;
  - casos de uso: pago aprobado, envío de confirmaciones y consulta por código;
  - repositorio SQL y migración Alembic:
    - `orden.codigo_compra_hash`;
    - tabla nueva `envio_confirmacion`;
  - clientes HTTP de notifications (`compra-confirmada`) e identity (`/users/me`);
  - una tarea periódica nueva;
  - API `POST /api/v1/orders/consulta`;
  - páginas `/mi-compra` (nueva) y `/compra/{id}`;
  - settings y README.
- **Notifications:** sin cambios de código. Sales usa la plantilla `compra-confirmada`, ya
  existente, con las variables del design D3 de `etapa2-notifications-plantillas-compra`.
- **Identity:** sin cambios. Sales usa `GET /api/v1/users/me` con el token del cliente.
- **Platform (`ticketera-logging`):** sin cambios. El código viaja en el cuerpo de un `POST` y en la
  URL de una página de Reflex, que la bitácora de solicitudes de sales no registra (design D6).
- **docker-compose.yml:** sales recibe `SALES_COMPRA_SECRET` e `IDENTITY_API_URL`.
- **Rama:** `feature/sales/etapa2-sales-compra-confirmada` sale del commit de 04a (`cf3a0a9`), que
  todavía no está en `service/sales`. Su PR va después del de 04a.
- **Rollback:** revertir el commit del change y bajar la migración nueva.
  - El downgrade borra `envio_confirmacion` y `orden.codigo_compra_hash`.
  - Los invitados pierden el acceso por código a sus compras. Siguen viéndolas con la cookie del
    token mientras esté vigente, como en 04a.
  - Los mails ya enviados conservan un link a `/mi-compra`, que deja de existir.
