# Proposal

## Why

Hoy reservar exige una sesión de `customer`: quien llega a un evento sin cuenta va al login antes de
saber si quedan lugares y, en una venta disputada, pierde los asientos mientras se registra. La compra
sin sesión (`.scratch/compra-sin-sesion/`, ADR-0002) empieza por la reserva: un **comprador invitado**
reserva sin cuenta y recién al pagar carga sus datos. Esta es la primera pieza de sales y la que
necesita el stress test, que así reserva sin crear usuarios.

Corresponde a la Etapa II (issue 03 de `compra-sin-sesion`) y cubre los requerimientos de compra de
entradas de `docs/requerimientos.pdf` para clientes sin cuenta. El pago del invitado (formulario,
código de verificación y checkout) es el issue 04, en otro change.

## What Changes

- `POST /api/v1/reservations` acepta pedidos sin sesión. Sales identifica al invitado con un **token
  de invitado** aleatorio y opaco: lo emite en la primera reserva, guarda solo su hash y lo devuelve
  en la cookie `tiketear_invitado` (`HttpOnly`, `SameSite=Lax`, `Secure` según configuración) y en el
  header `X-Guest-Token`. Los clientes de API lo mandan en `X-Guest-Token`; un navegador reusa su
  cookie.
- La reserva tiene un **dueño**: un usuario o un token de invitado, fijo desde la creación.
  `usuario_id` pasa a ser opcional en la reserva y en el registro de intentos. La idempotencia pasa a
  ser por `(dueño, clave)`.
- Con sesión se usa siempre la sesión, con las reglas actuales (un `admin` o un `event_owner` recibe
  403). Un token de sesión inválido sigue respondiendo 401: nunca se pasa al modo invitado.
- `GET /api/v1/reservations/{id}` y la página `/reservas/{id}` aceptan al dueño por sesión o por token
  de invitado. Una reserva de otro dueño responde 404 o "Reserva no encontrada", como hoy.
- **Límites de la reserva anónima**, solo para invitados y configurables: 2 reservas activas por token
  (409 `TOO_MANY_ACTIVE_RESERVATIONS`), 10 reservas nuevas por IP cada 10 minutos y 5 tokens nuevos
  por IP por hora (429 `TOO_MANY_REQUESTS` con `Retry-After`), además del tope existente de 10
  entradas por reserva. Los límites por IP usan Redis; sin Redis se aplica solo el límite por token.
  Los rechazos quedan en el registro de intentos.
- El botón "Reservar" de `/eventos/{id}` deja de llevar al login: sin sesión reserva como invitado y
  va a `/reservas/{id}`. Como la página corre sobre el websocket de Reflex y no puede escribir una
  cookie `HttpOnly`, la primera vez pasa por `GET /api/v1/invitado/sesion`, que guarda la cookie y
  vuelve a la reserva.
- Mientras no esté el issue 04, la página de una reserva de invitado no ofrece "Pagar": muestra que el
  pago sin cuenta todavía no está disponible.
- **BREAKING (contrato interno):** el evento de dominio `ReservaCreada` puede llevar `usuario_id` nulo
  e informa `invitado: true`. Hoy nadie lo consume (los eventos de reservas no se publican).

## Capabilities

### New Capabilities

- `sales/guest-buyer`: el comprador invitado en sales: emisión, vigencia y validación del token de
  invitado, su entrega por cookie y header, y los límites de la actividad anónima. El issue 04 la va a
  extender con el formulario y el código de verificación.

### Modified Capabilities

- `sales/reservations`: crear y consultar una reserva sin sesión, dueño de la reserva (usuario o
  invitado), idempotencia por dueño, registro de intentos e integridad en la base, y las páginas del
  evento y de la reserva para el invitado.

## Impact

- **Código de sales:** dominio de reservas (dueño), casos de uso de reservar y consultar, repositorio
  SQL, API de reservas, endpoint nuevo `GET /api/v1/invitado/sesion`, rate limiter en Redis, páginas
  `evento.py` y `reserva.py`, `settings.py` y el contenedor.
- **Base de sales:** migración nueva con la tabla `token_invitado`, `reserva.invitado_id`,
  `reserva.usuario_id` opcional con un `CHECK` de un solo dueño, unicidad `(invitado_id, clave)` y
  `intento_reserva.usuario_id` opcional más `intento_reserva.invitado_id`.
- **Configuración:** variables nuevas `INVITADO_TOKEN_TTL_HORAS`, `INVITADO_MAX_RESERVAS_ACTIVAS`,
  `INVITADO_RESERVAS_POR_IP`, `INVITADO_RESERVAS_VENTANA_MINUTOS`, `INVITADO_TOKENS_POR_IP`,
  `INVITADO_TOKENS_VENTANA_MINUTOS`, `COOKIE_SECURE` y `COOKIE_DOMAIN` en `docker-compose.yml` y
  `.env.example`.
- **Sin cambios** en identity, catalog, payments ni notifications. La orden y los tickets siguen
  exigiendo usuario: pasan a admitir invitados en el issue 04.
- **Rollback:** revertir el código y bajar la migración. El `downgrade` se niega a correr si quedan
  reservas de invitados, para no borrar inventario apartado ni compras: primero hay que esperar a que
  venzan y eliminarlas. Sin reservas de invitados no pierde datos.
