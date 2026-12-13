# Design

## Context

Ver `proposal.md` para la motivación. Lo que ya existe y condiciona el diseño:

- **Aprobación del pago.** `ActualizarCompra` aplica el pago aprobado en una transacción con locks
  sobre la reserva y la orden. La llaman la tarea periódica `consulta_pagos` y la página
  `/compra/{id}`, a veces a la vez. Al final registra `CompraConfirmada` en el outbox.
- **Outbox.** El outbox de sales solo registra eventos. `publicado_en` queda nulo hasta el relay de
  la Etapa III, así que no sirve para reintentar envíos.
- **Datos del comprador.** La orden de un invitado tiene nombre, apellido, email y teléfono (04a).
  La de un `customer` los tiene nulos, y el `Principal` del JWT trae solo `user_id` y roles.
- **Notifications.** Sales ya usa el envío directo para `verificacion-email` con `NotificacionesHttp`:
  token de servicio con `notifications:send`, `Idempotency-Key` y un reintento.
- **Plantilla.** `compra-confirmada` existe en notifications con las variables del design D3 de
  `etapa2-notifications-plantillas-compra`. `link` y `codigo_compra` son secretas.
- **Limitador.** `LimitadorRedis` hace ventanas fijas en Redis con `INCR` y `EXPIRE NX` para los
  límites por IP de los invitados.
- **Tickets.** Los tickets guardan una foto del evento: nombre, inicio, sector, fila y número.

## Goals / Non-Goals

**Goals:**

- Que la confirmación llegue aunque notifications esté caído un rato, sin mandar dos mails y sin
  demorar la compra.
- Que el código de compra no se pueda adivinar ni quede en claro en la base, los logs o el outbox.
- Que "Ver mi compra" no sirva para averiguar qué emails compraron.

**Non-Goals:**

- Pedir un código nuevo por email si se perdió el mail. Queda fuera de alcance en la spec de
  `compra-sin-sesion`.
- Vincular las compras de invitado a una cuenta.
- Un link "Ver mi compra" en el header común. Por ahora se llega desde el mail y desde
  `/compra/{id}`.
- Cambios en notifications, identity, payments o `ticketera-logging`.
- Mails para las compras pagadas antes de esta migración.

## Decisions

### D1. Código de compra derivado de la orden con HMAC

`codigo = alfabeto(HMAC-SHA256(SALES_COMPRA_SECRET, "codigo-compra:" + orden_id))[:10]`

- El alfabeto tiene 31 símbolos, `23456789ABCDEFGHJKMNPQRSTUVWXYZ`, sin `0`, `O`, `1`, `I` ni `L`.
  Diez símbolos dan unos 49 bits (31¹⁰ ≈ 8·10¹⁴).
- La orden guarda `codigo_compra_hash = HMAC-SHA256(SALES_COMPRA_SECRET, "hash:" + codigo)` en hex,
  con índice único. La consulta por email y código busca por ese hash y compara el email.
- El código se recalcula cada vez que hace falta: en cada intento de envío y al validar el link.
  Nunca se guarda en claro.

**Por qué:** el mail y el SMS se mandan desde una tarea, en intentos que pueden separarse por
minutos. Con un código aleatorio, la tarea necesitaría el código en claro, y solo hay dos maneras de
tenerlo:
- Guardarlo cifrado. Suma una dependencia y una clave más.
- Regenerarlo en cada intento. Rompe la idempotencia: notifications deduplica por `Idempotency-Key`
  y podría entregar el mail con un código viejo cuyo hash ya se pisó.

Derivarlo de la orden da siempre el mismo código, no guarda nada en claro y hace que el mail y el
SMS coincidan.

**Alternativas descartadas:**
- Código aleatorio cifrado con Fernet en la fila del envío y borrado al enviarse.
- Generar el código en la tarea antes de enviar.

**Riesgo:** quien conozca `SALES_COMPRA_SECRET` puede calcular el código de cualquier orden. Se trata
como la clave de la verificación: en `produccion` no se acepta el valor de desarrollo, y se rota
solo con una migración de los hashes, que queda fuera de este change.

### D2. Envíos de confirmación: una tabla propia, encolada junto con el pago

La tabla nueva `envio_confirmacion` tiene estas columnas:
- `orden_id`: FK a la orden;
- `canal`: `email` o `sms`, con check; la PK es `(orden_id, canal)`;
- `estado`: `PENDIENTE`, `ENVIADO` o `FALLIDO`;
- `intentos`;
- `proximo_intento_en`;
- `enviado_en`;
- `ultimo_error`: tipo de error, sin datos personales;
- `creado_en`.

Tiene un índice parcial `(proximo_intento_en) WHERE estado = 'PENDIENTE'`.

`ActualizarCompra`, en la misma transacción del pago aprobado:
1. Si la orden es de invitado, guarda `codigo_compra_hash`.
2. Inserta los envíos con `ON CONFLICT DO NOTHING`.

Ya trabaja con la orden bloqueada y solo aplica el resultado si la orden sigue `PENDIENTE`, así que
dos aplicaciones simultáneas producen un solo código y un solo envío por canal. La fila no guarda ni
el email ni el código: la tarea los lee de la orden y recalcula el código.

**Por qué no el outbox:** el outbox es la cola de eventos de dominio para el relay de la Etapa III,
con su propio `publicado_en`. Usarlo para mails mezclaría dos consumidores sobre una misma marca.

### D3. Tarea `confirmaciones`

Es una `TareaPeriodica` nueva, cada `SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS` (5), que procesa hasta
20 envíos por vuelta:

1. **Reclamar**, en una transacción corta: `SELECT … WHERE estado='PENDIENTE' AND
   proximo_intento_en <= now() ORDER BY proximo_intento_en LIMIT 20 FOR UPDATE SKIP LOCKED`, y a cada
   uno le pone `proximo_intento_en = now() + 60 s` como lease. Otra instancia de sales no toma los
   mismos envíos.
2. **Armar y enviar**, sin transacción: lee la orden y sus tickets, arma los parámetros (D4) y llama
   a notifications con `Idempotency-Key` `<orden_id>-<canal>`.
3. **Registrar:**
   - Con 202, el envío queda `ENVIADO` y se guarda `enviado_en`.
   - Con un error, suma un intento y queda `proximo_intento_en = now() + min(5 s · 2^intentos,
     10 min)`. Al vigésimo intento fallido pasa a `FALLIDO` y el log registra `confirmacion_fallida`.
   - Un 4xx de contrato, como un 422 por una variable rechazada, cuenta como un fallo más. Así un
     admin que rompe la plantilla puede corregirla antes de agotar los intentos.

Si sales se cae entre el envío y el registro, el lease vence y el envío se repite con la misma clave.
Notifications lo deduplica.

```mermaid
sequenceDiagram
    participant P as payments
    participant S as sales (ActualizarCompra)
    participant DB as Postgres (sales)
    participant T as sales (tarea confirmaciones)
    participant N as notifications
    S->>P: GET intento (aprobado)
    S->>DB: TX: orden PAGADA + tickets + codigo_compra_hash + envio_confirmacion(email[, sms])
    loop cada 5 s
        T->>DB: TX corta: reclama pendientes (FOR UPDATE SKIP LOCKED, lease 60 s)
        T->>DB: lee orden y tickets
        T->>N: POST /api/v1/envios compra-confirmada (Idempotency-Key 55-email)
        alt 202
            T->>DB: ENVIADO
        else error o timeout
            T->>DB: intentos+1, próximo intento con backoff
        end
    end
```

### D4. Parámetros de `compra-confirmada`

| Variable | Origen |
|---|---|
| `evento_nombre` | `ticket.evento_nombre` del primer ticket |
| `inicio_evento` | `ticket.evento_inicia_en` en `America/Argentina/Buenos_Aires`, como "sábado 21 de diciembre, 20:00" |
| `cantidad_entradas` | cantidad de tickets de la orden |
| `entradas` | `[{"sector": sector_nombre, "asiento": "F12"}]` (fila y número; la plantilla muestra ", asiento F12"); sin `asiento` en un sector general |
| `nombre` | `orden.comprador_nombre`, si existe |
| `link` | invitado: `<SALES_UI_URL>/mi-compra?orden=<id>&codigo=<código>`; usuario: `<SALES_UI_URL>/compra/<id>` |
| `codigo_compra` | invitado: el código con guiones (`K7QF-M2XP-9R`); usuario: no va |

El destinatario es `{"email": orden.comprador_email}` para el mail y `{"telefono":
orden.comprador_telefono}` para el SMS.

El cliente de notifications suma `enviar_confirmacion(envio) -> None`, que reutiliza `_una_vez` y la
renovación del token. A diferencia de `enviar_codigo`, no reintenta dentro de la misma llamada: los
reintentos los hace la tarea. Ningún log incluye el cuerpo, el destinatario ni el link.

### D5. Email del cliente con cuenta: identity en el checkout

En el checkout de un `customer`, después de validar la sesión y antes de crear la orden, sales llama
a `GET <IDENTITY_API_URL>/api/v1/users/me` con el mismo access token que trajo el pedido: el header
`Authorization` o la cookie `access_token` en la API, y la cookie en la página.

- Timeout de 2 s, sin reintentos.
- Con 200 guarda `nombre` y `email` en `comprador_nombre` y `comprador_email`. `comprador_apellido`
  queda nulo, porque identity tiene un solo campo de nombre.
- Con cualquier error sigue sin esos datos y registra `datos_de_cuenta_no_disponibles`, con el tipo
  de error.

Un reintento idempotente del checkout devuelve la orden existente y no vuelve a llamar a identity.

**Por qué en el checkout:** es el último momento en el que sales tiene el token del usuario. La tarea
de envío corre sin él.

**Alternativas descartadas:**
- Un endpoint de identity para clientes de servicio (`identity:reader`): suma un rol y un cambio en
  otro servicio para un dato que el token del usuario ya permite leer.
- Agregar el email al JWT: cambia el contrato del token para todos los servicios.

La llamada a identity agrega latencia al checkout de un `customer`: lo normal son unos 10 ms y el
máximo, 2 s. El checkout de un invitado no la tiene.

### D6. "Ver mi compra": API, límites y página

**`POST /api/v1/orders/consulta`.** Es público y no lleva sesión ni token de invitado.

- **Request** (`ConsultaCompraIn`):
  - `codigo`: string de 10 a 14 caracteres, con o sin guiones;
  - `email`: opcional;
  - `orden_id`: opcional;
  - exactamente uno de `email` y `orden_id`. Si no, 422.
- **Normalización:** el código se pasa a mayúsculas y se le sacan guiones y espacios. El email se
  compara en minúsculas.
- **Búsqueda:**
  - con `email`, por `codigo_compra_hash` y comparando el email;
  - con `orden_id`, por id y comparando el hash.
  - Solo cuentan las órdenes de invitado `PAGADA`.
- **Respuesta 200** (`CompraConsultadaOut`): `{"orden": OrdenOut, "tickets": [TicketOut],
  "evento_nombre": str}`, los mismos esquemas que ya usan `/orders/{id}` y `/orders/{id}/tickets`.
- **Errores:**
  - 404 `PURCHASE_NOT_FOUND` "No encontramos una compra con esos datos";
  - 422 por validación;
  - 429 `TOO_MANY_ATTEMPTS` con `Retry-After`.

**Límites.** Se usan claves nuevas del `LimitadorRedis`: `micompra:ip:<ip>`, y `micompra:email:<sha256
del email>` o `micompra:orden:<id>`. Para que 10 fallos simultáneos no pasen de 5, cada consulta:

1. Hace `INCR` en sus claves y, si alguna supera `SALES_MI_COMPRA_INTENTOS`, responde 429 sin
   consultar la base.
2. Consulta la base.
3. Si encontró la compra, hace `DECR` para devolver el intento: solo cuentan los fallos.

Si Redis falla, deja pasar la consulta y registra `limite_no_disponible`, como los límites de
invitado de 04a.

**Página `/mi-compra`.**
- Tiene un formulario de email y código.
- En `on_load`, con `orden` y `codigo` en la URL, consulta enseguida y redirige a `/mi-compra`. El
  resultado queda en el state de Reflex, así que el código sale de la URL y del historial.
- La compra se muestra con el mismo componente de tickets que `/compra/{id}`: sector, asiento y
  código público de cada entrada.

**Bitácora de solicitudes.**
- El código de la API viaja en el cuerpo de un `POST`, que `RequestLogMiddleware` no registra.
- La URL de la página la pide el navegador al servidor del frontend de Reflex (`:3003`), no a la API
  de sales. El websocket de estado no la registra.

Un test verifica que ni el código ni el link aparecen en los logs de sales después de una consulta y
de un envío. Si el test mostrara que la URL sí aparece en un log, la tarea es enmascarar `codigo` en
ese log antes de tocar `ticketera-logging`.

### D7. Aviso en `/compra/{id}`

`ResultadoConsulta` suma `email_comprador` para las órdenes de invitado. Con la compra `PAGADA` de un
invitado, la página muestra "Te mandamos a {email} tu código de compra para volver a ver tus
entradas desde cualquier dispositivo" y un link a `/mi-compra`. No muestra el código.

### D8. Servicios, contratos y roles

| Interacción | Tipo | Si falla |
|---|---|---|
| sales → notifications `POST /api/v1/envios` (`compra-confirmada`) | sincrónica desde la tarea, con token de servicio `notifications:send` (ya lo tiene desde 04a) | el envío queda pendiente y se reintenta (D3) |
| sales → identity `GET /api/v1/users/me` | sincrónica en el checkout, con el token del usuario | el checkout sigue sin datos del comprador (D5) |

**Contratos.**
- No hay contratos nuevos entre servicios: se usan endpoints que ya existen, con las variables ya
  acordadas.
- No hay eventos de dominio nuevos ni cambios de esquema en `CompraConfirmada`, que sigue sin datos
  personales.

**Roles.**
- `POST /api/v1/orders/consulta` y `/mi-compra` son públicos.
- El checkout no cambia de roles.
- La tarea usa el token de servicio de sales.

**Cache.** No se agrega cache. Redis solo guarda los contadores de intentos, con el TTL de su
ventana.

### D9. Migración

Una revisión Alembic sobre `e7b3c1d9a5f2` (04a):

1. `orden.codigo_compra_hash varchar(64)`, nullable, con índice único y el check
   `codigo_compra_hash IS NULL OR invitado_id IS NOT NULL`.
2. La tabla `envio_confirmacion` (D2), con `ON DELETE CASCADE` hacia la orden.

No hay backfill: las órdenes pagadas antes de la migración quedan sin código ni envíos. El downgrade
borra la tabla y la columna.

### D10. Configuración y docker compose

| Variable | Por defecto | Uso |
|---|---|---|
| `SALES_COMPRA_SECRET` | `sales-compra-solo-desarrollo` | Clave del código de compra. Con `SALES_ENTORNO=produccion` sales no arranca con el valor por defecto ni con menos de 32 caracteres |
| `SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS` | `5` | Intervalo de la tarea `confirmaciones` |
| `SALES_MI_COMPRA_INTENTOS` | `5` | Intentos fallidos por ventana |
| `SALES_MI_COMPRA_VENTANA_MINUTOS` | `15` | Ventana de los intentos |
| `IDENTITY_API_URL` | `http://identity:8001` | API interna de identity para `/users/me` |

`docker-compose.yml` le pasa a sales `SALES_COMPRA_SECRET` e `IDENTITY_API_URL`. No hay
contenedores, puertos ni healthchecks nuevos. Los mails se ven en Mailpit y los SMS en `/fake-sms`
de notifications.

## Risks / Trade-offs

- [`SALES_COMPRA_SECRET` filtrado permite calcular todos los códigos] → Mínimo de 32 caracteres y
  sin el valor de desarrollo en producción, en una variable aparte de la de la verificación. Rotarlo
  invalida los códigos ya enviados.
- [Un invitado pierde el mail y no tiene cómo volver] → Fuera de alcance, según la spec de
  `compra-sin-sesion`. Mientras su token esté vigente, sigue viendo la compra con la cookie.
- [Identity lento demora el checkout de un `customer`] → Timeout de 2 s y sin reintentos. El pago
  sigue sin el mail.
- [Un admin rompe la plantilla `compra-confirmada` y los envíos fallan con 422] → Los envíos se
  reintentan hasta 20 veces, durante unas 2 h. Si se agotan quedan `FALLIDO` y el log lo registra.
- [Enumeración de emails con "Ver mi compra"] → El 404 es igual para email inexistente y código
  equivocado. Los límites son por IP y por email, y con 49 bits de código, 5 intentos cada 15 minutos
  hacen inviable adivinarlo.
- [Redis caído deja pasar consultas sin límite] → Se acepta, igual que en 04a: adivinar el código
  sigue siendo inviable. Queda un aviso en el log.
- [La tarea manda con 5 s de demora] → El comprador ve su compra enseguida en `/compra/{id}`. El
  mail llega unos segundos después.

## Migration Plan

1. Mergear 04a (`etapa2-sales-checkout-invitado`) en `service/sales`. Esta rama sale de su commit.
2. Desplegar sales: la migración corre al arrancar el contenedor, y la tarea empieza a mandar los
   envíos de las compras nuevas.
3. **Rollback:** bajar la migración (`alembic downgrade e7b3c1d9a5f2`) y revertir el commit. Se
   pierden los hashes de código y los envíos pendientes. Las compras siguen visibles con sesión o con
   la cookie del invitado.
