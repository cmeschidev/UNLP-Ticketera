# Design

## Context

Ver proposal.md (Why). Estado actual relevante:

- **La reserva ya tiene dueño usuario o invitado** (`etapa2-sales-reserva-invitado`):
  - `ReservaRow.usuario_id` / `invitado_id`, con `ck_reserva_un_dueno`;
  - `Dueño` en `domain/invitados.py`;
  - `invitado_vigente(repo, token, ahora)` para resolver un token;
  - `Solicitante` en `presentation/api/reservas.py` (sesión opcional + token de invitado).

  La orden y el ticket, en cambio, todavía exigen `usuario_id` (NOT NULL, `uq_orden_usuario_clave`,
  `ix_sales_ticket_usuario`).
- **Checkout** (`IniciarCheckout`):
  1. transacción A: bloquea la reserva, crea la orden y pasa la reserva a `PROCESANDO_PAGO`;
  2. `CompletarIntento` crea el intento en payments fuera de la transacción;
  3. transacción B: vincula el intento.

  `PedidoDeIntento.para` arma `cliente_id=str(orden.usuario_id)`.
- **Payments** ya reconoce un intento de invitado por el prefijo `invitado:` del `cliente_id` y
  devuelve una `checkout_url` con su token de checkout (HMAC, `?token=`). Sales no tiene que hacer
  nada más que usar esa URL.
- **Notifications** expone `POST /api/v1/envios`: rol `notifications:send`, `Idempotency-Key`
  obligatorio, 202. La plantilla `verificacion-email` recibe `codigo` (secreto), `vigencia_minutos` y
  `nombre` (opcional).
- **Tokens de invitado:** sales nunca los borra (no hay limpieza de `token_invitado`), así que se
  puede referenciar la fila por FK desde la orden y el ticket.

## Goals / Non-Goals

**Goals:**

- Que un invitado pase de la reserva al pago y vea su compra y sus entradas con su token, sin sesión.
- Que el código de verificación no se pueda adivinar ni filtrar: hash con clave, intentos acotados
  bajo lock, nunca en logs.
- Que el stress test pueda apagar la verificación sin abrir esa puerta en producción.

**Non-Goals:**

- Código de compra, `/mi-compra`, mail y SMS de compra confirmada y enmascarar `codigo` en la
  bitácora de solicitudes: van en 04b (`etapa2-sales-compra-confirmada`).
- Datos del comprador para órdenes de usuarios con sesión: quedan nulos. 04b decide cómo obtener
  nombre y email de la cuenta para el mail.
- Recuperar el acceso de un invitado cuyo token venció (24 h): lo resuelve el código de compra de 04b.
- Cambios en payments o en notifications.

## Decisions

### D1. Dueño de la orden y del ticket: `usuario_id` o `invitado_id`

Orden y ticket copian el modelo de la reserva:

- `usuario_id` pasa a ser nullable;
- se suma `invitado_id` (FK a `token_invitado`);
- un check `num_nonnulls(usuario_id, invitado_id) = 1`.

La idempotencia del checkout pasa a ser por dueño:

- `uq_orden_usuario_clave` sigue igual, porque los NULL no chocan en Postgres;
- se suma `uq_orden_invitado_clave (invitado_id, clave_idempotencia)`.

El dominio `Orden` y `Ticket` reciben un `Dueño` en vez de `usuario_id`. `Orden.para` lo copia de la
reserva: el dueño queda fijo desde la reserva.

- *Alternativa:* tickets sin dueño propio, autorizados siempre por la orden. Se descarta porque "Mis
  entradas" y la consulta por código ya filtran por el dueño del ticket. Mantener la misma forma
  evita un join y deja listo el reclamo de compras de 04b o de la Etapa III.

### D2. Datos del comprador y verificación en una tabla por reserva

Tabla nueva `sales.verificacion_comprador`, una fila por reserva:

| Columna | Tipo | Nota |
| --- | --- | --- |
| `reserva_id` | PK, FK | |
| `nombre`, `apellido` | `varchar(100)` | |
| `email` | `varchar(320)` | |
| `telefono` | `varchar(32)` | nullable |
| `hash_codigo` | `char(64)` | nullable |
| `codigo_vence_en` | | |
| `intentos_fallidos` | `smallint` | check 0..5 |
| `enviado_en` | | nullable |
| `verificado_en` | | nullable |
| `actualizado_en` | | |

Al crear la orden, el checkout copia nombre, apellido, email y teléfono a las columnas nuevas
`comprador_*` de la orden. Un check exige nombre, apellido y email cuando `invitado_id` no es nulo.

- *Por qué en la reserva y no en la orden:* crear la orden pasa la reserva a `PROCESANDO_PAGO`, que
  no vence por tiempo. Crear la orden al cargar el formulario retendría asientos indefinidamente para
  quien nunca verifica.
- *Por qué una tabla aparte:* la verificación es un estado transitorio con secreto y contadores.
  Separada, la orden guarda solo el resultado y la reserva no se ensucia.

### D3. Código: 6 dígitos con `secrets`, HMAC-SHA256 con clave

El código se genera con `secrets.randbelow(10**6)`, rellenado con ceros a 6 dígitos.

- Se guarda `hmac_sha256(SALES_VERIFICACION_SECRET, f"{reserva_id}:{codigo}")` y se compara con
  `hmac.compare_digest`.
- Un sha256 sin clave de un espacio de 10⁶ se invierte en milisegundos con la base filtrada; con
  clave, no.
- Vigencia: `min(ahora + 10 min, reserva.vence_en)`.
- Un código nuevo reemplaza al anterior y pone los intentos en 0.
- Un `PUT` con los mismos datos no reenvía; con datos distintos borra `verificado_en` y manda un
  código nuevo.
- `SALES_VERIFICACION_SECRET` tiene un valor de desarrollo por omisión. Con
  `SALES_ENTORNO=produccion`, ese valor es un error de configuración.

### D4. Concurrencia e idempotencia de la verificación

Las tres operaciones (guardar datos, reenviar, verificar) toman `SELECT ... FOR UPDATE` de la fila de
la reserva: el mismo lock que el checkout. Así se serializan entre sí y con el checkout. Esto
garantiza:

- 10 intentos simultáneos cuentan como máximo 5 errores;
- tres reenvíos simultáneos producen un solo envío;
- un checkout no ve una verificación a medias.

El envío por notifications ocurre fuera de la transacción (no se retiene el lock durante una
llamada HTTP):

```
invitado        sales API                 base (lock reserva)        notifications
   |  PUT comprador  |                           |                          |
   |---------------->| tx1: FOR UPDATE reserva   |                          |
   |                 |   chequea 60 s            |                          |
   |                 |   guarda datos, hash,     |                          |
   |                 |   enviado_en = ahora      |                          |
   |                 |-------- commit ---------->|                          |
   |                 | POST /api/v1/envios  (Idempotency-Key = K(reserva, enviado_en))
   |                 |----------------------------------------------------->|
   |                 |<----------------------- 202 ----------------------------|
   |<----- 200 ------|                           |                          |
   |                 |                           |                          |
   |  (si notifications falla)                   |                          |
   |                 | tx2: enviado_en = NULL,   |                          |
   |                 |   hash_codigo = NULL      |                          |
   |<----- 503 ------|                           |                          |
```

- *Reservar el turno:* `enviado_en` se fija en tx1, antes de enviar, para que un reenvío concurrente
  vea el turno tomado (429).
- *Si el envío falla,* tx2 lo libera: se puede pedir otro código enseguida y el código no enviado no
  sirve.
- *Idempotency-Key:* `uuid5(NS_SALES, f"verificacion:{reserva_id}:{enviado_en.isoformat()}")`. Un
  reintento interno del mismo envío no duplica el mail.
- *Verificar:* compara bajo lock, incrementa `intentos_fallidos` o fija `verificado_en`, y commitea.
  Un código correcto sobre una verificación ya hecha responde 200 sin cambios.

### D5. Cliente de notifications

`infrastructure/notifications_client.py` sigue el patrón de `payments_client`:

- httpx síncrono, timeout de 3 s;
- un reintento ante timeout o 5xx con la misma clave;
- reusa `TokenDeServicio`, con renovación ante 401.

Cualquier fallo (red, 5xx, 401/403 persistente, token no disponible) se traduce a
`NotificacionesNoDisponibles`, que la API responde como 503 `NOTIFICATIONS_UNAVAILABLE`. Un 4xx de
contrato (422 de plantilla) se registra como error y también responde 503: el invitado no puede hacer
nada distinto.

El cuerpo del envío:

```json
{"plantilla": "verificacion-email", "canal": "email",
 "destinatario": {"email": "<email>"},
 "parametros": {"codigo": "123456", "vigencia_minutos": 10, "nombre": "Ana"}}
```

`vigencia_minutos` es el redondeo hacia arriba del tiempo hasta `codigo_vence_en`. El `user_id` no se
manda: el invitado no tiene cuenta.

Sales necesita el rol `notifications:send` en su cliente de servicio. Se suma en
`SERVICE_CLIENT_SALES_ROLES` de `docker-compose.yml`, y hay que recrear identity para que tome el
rol.

### D6. Interruptor y entorno

`settings.py` suma:

- `verificacion_email: bool` (`SALES_VERIFICACION_EMAIL`, por omisión `true`);
- `entorno: Literal["desarrollo", "produccion"]` (`SALES_ENTORNO`, por omisión `desarrollo`);
- `verificacion_secret` (`SALES_VERIFICACION_SECRET`).

`Settings.desde_env` lanza `SettingsError` en dos casos, y sales no arranca:

- `produccion` con la verificación apagada;
- `produccion` con el secreto por omisión.

Con la verificación apagada, el arranque registra `log.warning("verificacion_email_desactivada")`.
Apagada, el `PUT` guarda los datos y fija `verificado_en` sin código ni envío. El checkout exige
`verificado_en` siempre, así hay una sola regla.

- *Alternativa:* que el checkout saltee la verificación con el flag apagado. Se descarta porque
  habría dos caminos y el de producción no lo cubriría el stress test.

### D7. Autorización

Todos los endpoints usan el `Solicitante` de la API de reservas: sesión opcional más token de
invitado (header o cookie, y el header manda). Ningún endpoint nuevo exige rol.

| Endpoint | Quién | Errores |
| --- | --- | --- |
| `PUT /api/v1/reservations/{id}/comprador` | token dueño | 401, 404 `RESERVATION_NOT_FOUND`, 409 `RESERVATION_NOT_PAYABLE`, 422, 429 `VERIFICATION_RESEND_TOO_SOON`, 503 `NOTIFICATIONS_UNAVAILABLE` |
| `POST /api/v1/reservations/{id}/comprador/codigo` | token dueño | 401, 404, 409 `RESERVATION_NOT_PAYABLE` \| `BUYER_DATA_REQUIRED`, 429, 503 |
| `POST /api/v1/reservations/{id}/comprador/verificacion` | token dueño | 401, 404, 409 `RESERVATION_NOT_PAYABLE` \| `BUYER_DATA_REQUIRED` \| `VERIFICATION_CODE_EXPIRED` \| `VERIFICATION_ATTEMPTS_EXCEEDED`, 422 `VERIFICATION_CODE_INVALID` (con `intentos_restantes`) o de validación |
| `POST /api/v1/reservations/{id}/checkout` | sesión `customer` (reserva de usuario) o token dueño (reserva de invitado) | los actuales, más 409 `BUYER_NOT_VERIFIED` |
| `GET /api/v1/orders/{id}`, `GET /api/v1/orders/{id}/tickets` | dueño por sesión o token, o `admin` | 401, 403 (servicio), 404 `ORDER_NOT_FOUND` |
| `POST /api/v1/tickets/consulta` | dueño por sesión o token, o `admin` | 401, 403 (servicio), 404 `TICKET_NOT_FOUND`, 422 |

Esquemas:

- `CompradorIn {nombre, apellido, email, telefono?}`.
- `CompradorOut {nombre, apellido, email, telefono, verificacion: "PENDIENTE"|"VERIFICADA",
  codigo_vence_en?, reenvio_desde?}`. `reenvio_desde` es el instante a partir del cual se puede
  reenviar.
- `VerificacionIn {codigo: str (6 dígitos)}`.
- El reenvío responde 202 con `CompradorOut`.

La doble entrada del email es solo de la página: la API recibe un email.

Reglas del checkout:

1. Sin sesión y sin token vigente: 401.
2. Reserva de usuario: rige la regla actual. Requiere sesión de `customer` sin `admin` ni
   `event_owner`, y que sea el dueño. Con solo un token: 404.
3. Reserva de invitado:
   - una sesión con `admin` o `event_owner` responde 403, aunque el token sea el dueño;
   - si el token no es el dueño: 404;
   - si la verificación no tiene `verificado_en`: 409 `BUYER_NOT_VERIFIED`.

El 403 se evalúa antes que el dueño para no revelar nada distinto a un admin.

### D8. Intento de pago del invitado

`PedidoDeIntento.para` usa `cliente_id = f"invitado:{orden.id}"` cuando la orden es de invitado. El
`return_url` es el mismo. La `checkout_url` que devuelve payments ya trae `?token=` y se guarda tal
cual en la orden.

Ese token de checkout es tan sensible como el de invitado: solo se devuelve al dueño o a un `admin`,
como hoy.

### D9. Lecturas y páginas

- **Casos de uso.** `ConsultarOrden`, `ConsultarTickets` y `ActualizarCompra` reciben
  `token_invitado` y resuelven la visibilidad con una función común, `es_dueño(repo, recurso,
  usuario_id, token, ahora)`, igual a la de `ConsultarReserva`.
- **`/compra/{id}`.** Primero intenta la cookie `tiketear_invitado` (`router.headers.cookie`). Si la
  orden es de ese token, la muestra sin resolver la sesión. Si no, sigue el flujo actual (sesión o
  login).
- **`/entradas`.** Igual: el código elegido viaja en el estado, y la cookie autoriza. Para un
  invitado oculta el link "Mis entradas".
- **`/reservas/{id}`.** Para una reserva de invitado `PENDIENTE` muestra tres pasos según
  `CompradorOut`: formulario → código → "Pagar".
  - Los handlers llaman a los casos de uso con el token de la cookie, como ya hace la página.
  - "Reenviar el código" se habilita con `reenvio_desde`.
  - Se borra `AVISO_PAGO_INVITADO`.

### D10. Eventos de dominio

`orden_creada` y `compra_confirmada` usan `usuario_id: str | None` y suman `invitado: bool`. Nunca
llevan datos del comprador: el outbox no es un lugar para datos personales, y 04b los lee de la
orden.

### D11. Migración

Una revisión Alembic sobre la última de sales:

1. `orden`:
   - `usuario_id` nullable;
   - `invitado_id` con FK y check de un dueño;
   - `uq_orden_invitado_clave`;
   - `comprador_nombre|apellido|email|telefono`;
   - `ck_orden_comprador_invitado`;
   - índice `ix_sales_orden_invitado`.
2. `ticket`: `usuario_id` nullable, `invitado_id` con FK, check de un dueño e índice.
3. Tabla `verificacion_comprador`.

El downgrade elimina la tabla y las columnas. Antes de volver `usuario_id` a NOT NULL, verifica que no
haya órdenes ni tickets de invitado y, si los hay, falla con un mensaje claro.

### D12. Docker compose

No hay contenedores nuevos. Cambia el entorno:

- identity: `SERVICE_CLIENT_SALES_ROLES` pasa a
  `payments:client,catalog:reader,notifications:send`;
- sales suma:
  - `NOTIFICATIONS_API_URL=http://notifications:8005`;
  - `SALES_VERIFICACION_EMAIL=${SALES_VERIFICACION_EMAIL:-true}`;
  - `SALES_ENTORNO=${SALES_ENTORNO:-desarrollo}`;
  - `SALES_VERIFICACION_SECRET`.

Mailpit y notifications ya están en el compose. El README de sales documenta:

- el recorrido del invitado;
- cómo leer el código en Mailpit (`http://localhost:8025`);
- el flag para el stress test.

### D13. Bitácora y rama

La rama sale de `dev` (que ya tiene la reserva de invitado y payments/notifications de invitado). Su
PR a `service/sales` también lleva `dev` a esa rama.

La entrada de este change en `docs/bitacora.md` se escribe al archivar. En el mismo commit se
restauran, en su lugar cronológico (2026-12-11), las entradas de `etapa2-catalog-contrato-eventos` y
`etapa2-identity-customer-minimo`, tomadas de los commits `ee510dc` y `0f8bbdb`. Esas entradas se
perdieron al resolver los conflictos de `dev`; los archivos de archive sí llegaron.

## Risks / Trade-offs

- **El token de invitado vence a las 24 h y con él el acceso a la compra.**
  - Mitigación: aceptado para 04a; 04b agrega el código de compra y `/mi-compra`.
  - El README lo aclara.
- **Notifications caído bloquea el pago de invitados.**
  - Mitigación: 503 con mensaje claro y reintento inmediato.
  - En un apuro operativo, `SALES_VERIFICACION_EMAIL=false` fuera de producción.
- **Fuerza bruta del código.**
  - Mitigación: 5 intentos por código y un código nuevo cada 60 s. Dentro de los 10 min de la
    reserva son como máximo unos 50 intentos sobre 10⁶ combinaciones (≈ 0,005 %).
  - Sin límite por IP en 04a. Si hace falta, se reutiliza `LimitadorDeInvitados`.
- **Spam de mails a terceros:** un invitado puede mandar códigos a cualquier email.
  - Mitigación: 1 cada 60 s por reserva y 2 reservas activas por token.
  - A eso se suman los límites por IP de reservas y tokens ya existentes.
- **Downgrade bloqueado con compras de invitados:** es explícito y documentado; preferible a
  borrarlas en silencio.
- **El rol nuevo requiere recrear identity:** si no, el envío falla con 403 y el invitado ve 503.
  - Mitigación: el README y el último task lo verifican con `docker compose up --build`.

## Migration Plan

1. Desplegar la migración de sales: solo agrega columnas nullables, una tabla y checks compatibles
   con los datos actuales.
2. Recrear identity con el rol nuevo del cliente `sales`.
3. Desplegar sales con `NOTIFICATIONS_API_URL` y, en producción, `SALES_ENTORNO=produccion` y un
   secreto propio.

Rollback: revertir el commit y bajar la migración (ver D11). Con compras de invitado, la migración se
mantiene.
