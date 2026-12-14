# sales — Ventas

Microservicio N = 3 de tiketeAR: interfaz Reflex en `http://localhost:3003` y API en
`http://localhost:8003` (Swagger en `/docs`).

Responsabilidad (se implementa en los changes de dominio; inventario y reservas ya están): la reserva temporal de butacas (entradas numeradas) y de cupos por zona (no numeradas), la compra de entradas por los clientes sin vender dos veces la misma, las colas de venta para eventos masivos (Etapa III) y los reembolsos.

Base común de los servicios:

- `GET /health` y `GET /health/ready` (base y Redis).
- `GET /api/v1/sesion`: el usuario del access token, validado con la clave pública de identity.
- Página `/`: lleva a la entrada de tiketeAR, `/events` de catalog, sin pedir sesión
  ([`ticketera-ui`](../../packages/ticketera-ui/README.md)).
- Header de todas las páginas: logo, "Mis reservas" para un cliente con reservas pendientes y el menú
  compartido, que ofrece "Mis entradas" al cliente.
- Schema `sales` en PostgreSQL, con la tabla `log_entry` de la bitácora; las migraciones se
  aplican al arrancar el contenedor.

## Inventario y disponibilidad (Etapa I)

Modelo de datos: [`docs/sales/modelo-de-datos.md`](../../docs/sales/modelo-de-datos.md). Tablas
`estado_venta_evento`, `inventario_sector` e `inventario_asiento`, con las invariantes (sin
sobreventa, ids de catalog únicos, asiento reservado con reserva y vencimiento) garantizadas por
la base. `estado_venta_evento` guarda también el lugar y las rutas `imagen_hero` e `imagen_tile`
que informa catalog: son datos descriptivos para "Mis entradas", se actualizan como el nombre o las
fechas y no cuentan como cambio comercial. Una ruta de imagen inválida queda nula (log
`imagen_de_catalog_descartada`); si la consulta individual de catalog no trae `lugar` (una versión
anterior), sales conserva lo guardado.

| Endpoint | Acceso | Qué hace |
|---|---|---|
| `PUT /api/v1/events/{event_id}/inventory` | token de servicio con el rol `sales:inventario` (cliente `catalog`) | "Sincronizá ya" de un evento: sales consulta ese evento directamente por ID (`GET /api/v1/events/{evento_id}` de catalog, con su token `catalog:reader`) y lo aplica con la misma conciliación que el ciclo periódico. 200 (`creado`, `actualizado`, `sin_cambios`), 401, 403, 404 `EVENT_NOT_FOUND`, 409 `IMMUTABLE_CONFIGURATION`, 422, 502 `CATALOG_INVALID_CONFIGURATION` / `CATALOG_REJECTED`, 503 `CATALOG_UNAVAILABLE` |
| `GET /api/v1/usuarios/{usuario_id}/historial` | token de servicio con el rol `sales:recommendations_reader` (cliente `recommendations`) | Historial de compras confirmadas del usuario por evento (tickets `VALIDO`, incluye eventos pasados; pendientes y no confirmadas no cuentan), con la última compra. 200, 401, 403, 422 |
| `GET /api/v1/estadisticas/eventos` | token de servicio con el rol `sales:recommendations_reader` (cliente `recommendations`) | Entradas efectivamente vendidas por evento (solo tickets `VALIDO`), de mayor a menor. 200, 401, 403 |
| `GET /api/v1/events/{event_id}/availability` | pública | Disponibilidad por sector y asientos de los numerados, desde una copia en Redis de hasta 5 s (ver abajo), con `Cache-Control: no-store`. 200, 404, 422 |
| `GET /api/v1/cache/estadisticas` | usuario `admin` o `sales:admin`, o token de servicio con `sales:stats_reader` | Aciertos, fallos y tasa de aciertos de la copia, y fallas de Redis del proceso. Con Redis caído, los contadores vienen en `null`. 200, 401, 403 |
| Página `/eventos/[evento_id]` | pública (reserva un `customer` o, sin sesión, un comprador invitado) | La misma disponibilidad con el plano de asientos y, si el evento está a la venta, la selección y la reserva ([mockups](../../docs/mockups/sales/README.md)) |

- **Sincronización desde el listado de catalog (`etapa1-sales-eventos-catalog`).** Al arrancar y
  cada `CATALOG_SYNC_INTERVALO_SEGUNDOS`, sales lee todas las páginas de `GET /api/v1/events` de
  catalog (público, sin token) y sincroniza cada evento por separado. Un evento `HABILITADO` que
  deja de publicarse pasa a `SUSPENDIDO` (solo si el listado se leyó completo); un cambio comercial
  en un evento ya sincronizado no se aplica y deja un aviso. Datos **provisorios** hasta que catalog
  los publique: inicio en hora de Argentina (UTC−3), fin = inicio + `SALES_DURACION_EVENTO_HORAS`,
  venta hasta el inicio y asientos generados desde la capacidad
  (filas de 10, ids `uuid5`). El owner sale del `owner_id` del listado; `SALES_OWNER_PROVISORIO_ID`
  queda solo para un catalog que no lo traiga. Sales cobra en `ARS` y saltea un evento con otra
  `moneda`. Es un desvío deliberado del patrón de eventos del proyecto: el
  contrato definitivo con catalog (y sus eventos) queda para `etapa1-sales-contrato-catalog`.
- Cada sincronización es todo o nada y se serializa por evento con un advisory lock de
  PostgreSQL, desde la consulta a catalog hasta la escritura. Las llamadas a catalog tienen
  timeout, reintentos con backoff y circuit breaker (estado en Redis, `sales:breaker:catalog`).
- La configuración comercial (sectores, capacidades, precios y asientos) es inmutable: solo se
  sincronizan el estado, el nombre, el owner y las fechas (reprogramación y cancelación).
- **Eventos:** son los del listado de catalog (en local, `e-1`, `e-2` y `e-3`); ya no hay evento
  demo propio. El evento `900001` de una base anterior queda `SUSPENDIDO`, con sus compras. Los ids
  de catalog (evento, sector y asiento) son texto en la base y strings en el JSON de la API, por
  ejemplo `"evento_id": "e-1"` (`etapa1-sales-ids-catalog`).

| Variable | Por defecto | Uso |
|---|---|---|
| `CATALOG_API_URL` | `http://catalog:8002` | API de catalog |
| `CATALOG_TIMEOUT_SECONDS` | `5` | Timeout de cada llamada a catalog |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | `sales` / `dev-sales-secret-change-me` | Cliente de servicio de sales en identity |
| `AUTH_TOKEN_URL` | `http://identity:8001/api/v1/oauth/token` | Endpoint de tokens de servicio |
| `CATALOG_SYNC_INTERVALO_SEGUNDOS` | `60` | Cada cuánto se sincroniza el listado de catalog |
| `SALES_DURACION_EVENTO_HORAS` | `3` | Duración provisoria de un evento (su fin = inicio + duración) |
| `SALES_OWNER_PROVISORIO_ID` | `00000000-0000-4000-8000-000000000001` | Owner de respaldo si el listado de catalog no trae `owner_id` (lo recibe payments) |
| `CATALOG_UI_URL` | `http://localhost:3002` | Catálogo al que enlaza "Mis entradas" sin tickets, y raíz de las imágenes de los eventos |
| `SALES_CACHE_HABILITADA` | `true` | Copia de la disponibilidad en Redis; con `false`, siempre se lee la base |
| `CACHE_TIMEOUT_SEGUNDOS` | `0.5` | Timeout de cada operación de la caché en Redis (la conexión, 0,2 s) |

### Caché de la disponibilidad (Etapa II)

Estrategia en [ADR-0003](../../docs/adr/0003-estrategia-de-cache.md); change
`etapa2-sales-cache-disponibilidad`.

- **Copia de hasta 5 s.** La disponibilidad de un evento sale de una copia de su inventario en
  Redis (`sales:cache:disponibilidad:<evento_id>`, vence a los 5 s). Sin copia, se lee la base y se
  guarda. `a_la_venta` se calcula en cada consulta con la hora actual.
- **Write-through.** Después de confirmar un cambio de inventario (reservar, vencer una reserva,
  aprobar o vencer un pago, vencer una orden sin intento, sincronizar con catalog y suspender),
  sales vuelve a leer el inventario de la base y reescribe la copia: un cambio se ve enseguida.
  Un cambio hecho a mano en la base, fuera de esos casos de uso, se ve cuando vence la copia.
- **La copia no decide una reserva.** La reserva valida siempre contra la base, con sus locks: una
  copia vieja nunca permite reservar un asiento ocupado.
- **Si Redis falla, sigue con la base.** Cada operación de la caché tiene un plazo total de
  `CACHE_TIMEOUT_SEGUNDOS` (0,5 s), que incluye la resolución del nombre `redis`, la conexión y el
  comando. Corre en un pool de 8 hilos: con Redis colgado nunca hay más de 8 operaciones ni 8
  conexiones vivas. Cada falla se loguea como `cache_no_disponible` y se cuenta en las
  estadísticas. Tras 5 fallas seguidas, el corte deja de consultar Redis por 10 s y después vuelve
  a probar con una sola consulta a la vez.
- **Escrituras ordenadas.** Cada copia lleva la marca del momento en que se leyó la base: un
  refresco lento, o una consulta sin copia que leyó antes de una reserva, no pisa una copia más
  nueva.
- **Pendiente, para un change aparte de resiliencia de Redis en sales:** los locks rápidos de las
  reservas y los límites de invitados y de "Ver mi compra" tienen timeouts de socket que no cubren
  la resolución del nombre. Con el contenedor de Redis detenido, una reserva puede esperar unos 4 s
  antes de seguir sin locks ni límites. Además, los breakers de catalog y payments (`pybreaker`)
  hacen sus llamadas de a una por proceso. Este change no los modifica.
- **Estadísticas.** Los contadores `sales:cache:stats:disponibilidad:aciertos` y `...:fallos` se
  ven en `GET /api/v1/cache/estadisticas`, por ejemplo con el token de un admin:

  ```bash
  curl -H "Authorization: Bearer $TOKEN" http://localhost:8003/api/v1/cache/estadisticas
  ```

- **Apagarla en local**, para comparar el stress test con y sin caché:

  ```bash
  SALES_CACHE_HABILITADA=false docker compose up -d sales
  docker compose exec redis redis-cli KEYS 'sales:cache:disponibilidad:*'   # vacío
  ```

## Reservas (Etapa I)

Tablas `reserva`, `item_reserva`, `intento_reserva` y `outbox`, y la FK de
`inventario_asiento.reserva_id` a `reserva`. Una reserva es de un solo evento y aparta, todo o
nada, asientos numerados y cantidades de sectores generales por `RESERVA_TTL_MINUTOS`.

| Endpoint | Acceso | Qué hace |
|---|---|---|
| `POST /api/v1/reservations` | rol `customer` sin `admin` ni `event_owner`, o sin sesión (comprador invitado); header `Idempotency-Key` (UUID) | Reserva atómica e idempotente por dueño. 201 nueva (con `X-Guest-Token` y la cookie si emitió un token de invitado), 200 reintento con la misma clave y el mismo contenido, 400 `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID`, 401 (access token inválido: nunca pasa a invitado), 403, 404 `EVENT_NOT_FOUND`, 409 `SEATS_NOT_AVAILABLE` / `INSUFFICIENT_CAPACITY` / `IDEMPOTENCY_KEY_REUSED` / `EVENT_NOT_ON_SALE` / `TOO_MANY_ACTIVE_RESERVATIONS`, 422 `INVALID_ITEMS` / `TOO_MANY_TICKETS`, 429 `TOO_MANY_REQUESTS` con `Retry-After`, 503 `RESERVATION_BUSY` con `Retry-After` |
| `GET /api/v1/reservations/{reservation_id}` | dueño (por sesión o por token de invitado) o `admin` | Estado (una `PENDIENTE` vencida se informa `VENCIDA`), ítems, total y vencimiento. Una ajena responde 404 `RESERVATION_NOT_FOUND`, igual que una inexistente; sin ninguna credencial, 401 |
| `GET /api/v1/invitado/sesion?token=&next=` | pública | Entrega la cookie del invitado a la página: con un token emitido hace menos de 2 minutos la guarda y redirige con 303 a `next` en la interfaz de sales; si no, redirige sin guardarla. `next` externo o `//…` → `/` |
| Página `/reservas/[reserva_id]` | dueño (por sesión o por la cookie de invitado) o `admin`; sin sesión y sin ser el dueño, login | Detalle con la cuenta regresiva y "Pagar". Una reserva de invitado `PENDIENTE` se paga en tres pasos: datos del comprador, código de verificación y "Pagar" (ver [Pago del comprador invitado](#pago-del-comprador-invitado-etapa-ii)) |

- **Sin sobreventa.** Locks cortos en Redis (`sales:lock:asiento:*` falla rápido; `sales:lock:sector:*`
  espera hasta `RESERVA_LOCK_ESPERA_MS` y, si se agota, sigue sin el lock) para no cargar la base;
  la garantía la dan `SELECT ... FOR UPDATE` de los asientos, el `UPDATE` condicional del cupo y
  los `CHECK` de la base. Si Redis no responde, se reserva solo con PostgreSQL.
- **Idempotencia.** Advisory lock por dueño y clave + `UNIQUE(usuario_id, clave_idempotencia)` y
  `UNIQUE(invitado_id, clave_idempotencia)` + `hash_solicitud`. Un rechazo no consume la clave. La
  clave de un dueño no afecta a otro (un usuario y un invitado tampoco chocan).
- **Vencimiento.** Solo la tarea periódica (`RESERVA_JOB_INTERVALO_SEGUNDOS`, lanzada en el
  `lifespan`) vence las reservas y libera el inventario; hasta entonces los lugares siguen
  apartados. Con varias réplicas, cada reserva se vence una vez (`FOR UPDATE SKIP LOCKED` + recheck).
- **Monitoreo y eventos.** Cada solicitud con clave válida, de un usuario o de un invitado, queda en
  `intento_reserva` (`EXITO`, `REPETIDA`, `RECHAZADO`, `ERROR`), en una transacción aparte, sin el
  token ni la IP. `ReservaCreada` (con `invitado: true` y `usuario_id` nulo para un invitado) y
  `ReservaVencida` se registran en `outbox` en la misma transacción que el cambio; se publican desde
  la Etapa III.

| Variable | Por defecto | Uso |
|---|---|---|
| `RESERVA_TTL_MINUTOS` | `10` | Vigencia de una reserva (plazo para pagar) |
| `RESERVA_JOB_INTERVALO_SEGUNDOS` | `5` | Intervalo de la tarea de vencimiento |
| `RESERVA_MAX_ENTRADAS` | `10` | Máximo de entradas por reserva (y por compra) |
| `RESERVA_LOCK_ESPERA_MS` | `1000` | Espera máxima del lock de Redis de un sector general |

### Comprador invitado (Etapa II)

Sin sesión se reserva como comprador invitado (`etapa2-sales-reserva-invitado`, ADR-0002). La
reserva tiene un dueño fijo: un usuario (`usuario_id`) o un token de invitado (`invitado_id`, FK a
`token_invitado`), nunca los dos (`ck_reserva_un_dueno`).

- **Token.** `secrets.token_urlsafe(32)`; la base guarda solo su SHA-256 (`token_invitado`). Vale
  `INVITADO_TOKEN_TTL_HORAS` desde que se emite, sin renovarse. Se lee de `X-Guest-Token` o de la
  cookie `tiketear_invitado` (el header manda); uno desconocido, vencido o mal formado se trata como
  ausente. Nunca va a los logs, al outbox ni a `intento_reserva`.
- **Cookie.** `HttpOnly`, `SameSite=Lax`, `Path=/`, con la vigencia del token y `Secure` y `Domain`
  de `COOKIE_SECURE` y `COOKIE_DOMAIN` (los de identity). La escribe la API: en la respuesta de la
  reserva o, desde la página del evento (que corre sobre el websocket de Reflex y no puede
  escribirla), pasando por `GET /api/v1/invitado/sesion`.
- **Con sesión manda la sesión**, aunque el navegador tenga una cookie de invitado. Un `admin` o un
  `event_owner` no reserva ni con un token de invitado. Una reserva que se hizo como invitado se
  sigue viendo después de iniciar sesión en el mismo navegador, pero no pasa a la cuenta.
- **Límites.** Un token tiene hasta `INVITADO_MAX_RESERVAS_ACTIVAS` reservas sin pagar (advisory lock
  del invitado + conteo en la transacción; se aplica aunque Redis no responda): por encima, 409
  `TOO_MANY_ACTIVE_RESERVATIONS`. Por IP, en Redis con ventana fija
  (`sales:ratelimit:invitado:reservas|tokens:ip:<ip>`, `INCR` + `EXPIRE NX`): reservas y tokens
  nuevos; por encima, 429 `TOO_MANY_REQUESTS` con `Retry-After`. Si Redis no responde, los límites
  por IP no se aplican. Un reintento idempotente no consume límites. La IP es la del cliente
  directo: detrás de un proxy habrá que leer `X-Forwarded-For` de proxies confiables.

| Variable | Por defecto | Uso |
|---|---|---|
| `INVITADO_TOKEN_TTL_HORAS` | `24` | Vigencia del token de invitado (y de su cookie) |
| `INVITADO_MAX_RESERVAS_ACTIVAS` | `2` | Reservas sin pagar por token (`PENDIENTE` vigentes y `PROCESANDO_PAGO`) |
| `INVITADO_RESERVAS_POR_IP` / `INVITADO_RESERVAS_VENTANA_MINUTOS` | `10` / `10` | Reservas de invitados por IP en cada ventana |
| `INVITADO_TOKENS_POR_IP` / `INVITADO_TOKENS_VENTANA_MINUTOS` | `5` / `60` | Tokens nuevos por IP en cada ventana (el stress test los sube: sus usuarios salen de una IP) |
| `COOKIE_SECURE` / `COOKIE_DOMAIN` | `false` / vacío | Atributos `Secure` y `Domain` de la cookie del invitado (los mismos que identity) |

### Pago del comprador invitado (Etapa II)

El invitado paga su reserva sin crear una cuenta (`etapa2-sales-checkout-invitado`): carga sus datos,
confirma su email con un código y paga. El recorrido en local, con `docker compose up --build`:

1. Sin sesión, en `http://localhost:3003/eventos/<id>`, elegir entradas y "Reservar".
2. En `/reservas/<id>`, cargar nombre, apellido, el email dos veces y, si se quiere, el teléfono
   (E.164). "Continuar" manda un código de 6 dígitos con la plantilla `verificacion-email`.
3. Abrir el mail en Mailpit (`http://localhost:8025`) y escribir el código. Con el email verificado
   aparece "Pagar".
4. "Pagar" lleva al simulador de payments; al aprobar, vuelve a `/compra/<id>` con la cookie del
   invitado y muestra la compra y sus entradas (`/entradas` también, sin el link a "Mis entradas").

| Endpoint | Acceso | Qué hace |
|---|---|---|
| `PUT /api/v1/reservations/{reservation_id}/comprador` | token de invitado dueño | Guarda `{nombre, apellido, email, telefono?}` y manda un código. Los mismos datos no mandan otro; datos nuevos invalidan la verificación. 200 `CompradorOut`, 401, 404 `RESERVATION_NOT_FOUND`, 409 `RESERVATION_NOT_PAYABLE`, 422, 429 `VERIFICATION_RESEND_TOO_SOON` con `Retry-After`, 503 `NOTIFICATIONS_UNAVAILABLE` con `Retry-After` |
| `POST /api/v1/reservations/{reservation_id}/comprador/codigo` | token de invitado dueño | Reenvía un código nuevo (el anterior deja de valer y los intentos vuelven a 5). 202 `CompradorOut`, 401, 404, 409 `RESERVATION_NOT_PAYABLE` / `BUYER_DATA_REQUIRED`, 429, 503 |
| `POST /api/v1/reservations/{reservation_id}/comprador/verificacion` | token de invitado dueño | Verifica `{codigo}`. 200 `CompradorOut`, 401, 404, 409 `RESERVATION_NOT_PAYABLE` / `BUYER_DATA_REQUIRED` / `VERIFICATION_CODE_EXPIRED` / `VERIFICATION_ATTEMPTS_EXCEEDED`, 422 `VERIFICATION_CODE_INVALID` con `intentos_restantes` |

- **Código.** 6 dígitos; la base guarda solo su HMAC-SHA256 con `SALES_VERIFICACION_SECRET`
  (`verificacion_comprador`, una fila por reserva). Vale 10 minutos, nunca más que la reserva, y
  admite 5 intentos. Entre dos envíos pasan al menos 60 segundos; un envío que notifications no
  acepta no consume ese turno. El código solo viaja en el cuerpo: no va a la URL, a los logs ni al
  outbox, y tampoco el token.
- **Envío.** `POST /api/v1/envios` de notifications con un token de servicio de sales
  (`notifications:send`) e `Idempotency-Key` por envío; un timeout o un 5xx se reintenta una vez.
- **Checkout.** Una reserva de invitado la paga quien trae su token, con o sin sesión (el dueño se
  fija al reservar), y solo con el email verificado: si no, 409 `BUYER_NOT_VERIFIED`. Un `admin` o
  un `event_owner` con sesión recibe 403. La orden guarda los datos del comprador y se identifica
  ante payments como `invitado:<orden_id>`.
- **Acceso.** La orden, sus tickets y el detalle de un ticket se consultan con el token durante su
  vigencia (`INVITADO_TOKEN_TTL_HORAS`, 24 h). Después, o desde otro dispositivo, el invitado vuelve
  a su compra con el código de compra del mail en `/mi-compra` (ver abajo).

| Variable | Por defecto | Uso |
|---|---|---|
| `SALES_VERIFICACION_EMAIL` | `true` | Con `false` el email queda verificado al guardar los datos, sin código: para el stress test (Locust), que no lee mails. En `produccion` no se puede apagar |
| `SALES_VERIFICACION_SECRET` | valor de desarrollo | Clave del HMAC de los códigos. En `produccion` es obligatoria y distinta del valor de desarrollo |
| `SALES_ENTORNO` | `desarrollo` | `desarrollo` o `produccion`: en producción el servicio no arranca con la verificación apagada o la clave de desarrollo |
| `NOTIFICATIONS_API_URL` | `http://notifications:8005` | API interna de notifications |
| `NOTIFICATIONS_TIMEOUT_SECONDS` | `3` | Timeout de cada envío |

### Compra confirmada y "Ver mi compra" (Etapa II)

Con el pago aprobado, el comprador recibe la confirmación por mail y, si cargó teléfono, también
por SMS (`etapa2-sales-compra-confirmada`). En local el mail se ve en Mailpit
(`http://localhost:8025`) y el SMS en `http://localhost:3005/fake-sms`.

- **Envíos.** La transacción que pasa la orden a `PAGADA` encola un envío por canal en
  `envio_confirmacion` (email siempre que la orden tenga email; SMS si además tiene teléfono). La
  tarea `confirmaciones` toma hasta 20 envíos cada `SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS` con
  `FOR UPDATE SKIP LOCKED` y un lease de 60 s, y los manda a notifications con la plantilla
  `compra-confirmada` e `Idempotency-Key` `<orden_id>-<canal>`. Un fallo (notifications caído, un
  5xx o un 4xx por la plantilla) suma un intento y reintenta a los 5 s · 2^intentos, hasta 10 min;
  al vigésimo queda `FALLIDO` y el log registra `confirmacion_fallida`. La compra se confirma igual
  con notifications detenido: el mail sale cuando vuelve.
- **Contenido.** Evento, fecha y hora (Buenos Aires), cantidad de entradas con sector y asiento, el
  nombre del comprador y un link: a `/compra/{id}` para un `customer`, a `/mi-compra?orden=…&codigo=…`
  para un invitado, que además recibe el código de compra.
- **Código de compra.** 10 caracteres sin ambiguos (`XXXX-XXXX-XX`), derivado con HMAC-SHA256 de
  `SALES_COMPRA_SECRET` y el id de la orden: el mail y el SMS llevan el mismo. La orden guarda solo
  su hash (`orden.codigo_compra_hash`), y el código no va a la base en claro, a los logs ni al outbox.
  Solo las órdenes de invitado tienen código.
- **Email del cliente.** En el checkout con sesión, sales lee nombre y email de la cuenta en identity
  (`GET /api/v1/users/me` con el token del usuario, timeout de 2 s) y los guarda en la orden. Si
  identity no responde, la orden se crea igual y el log registra `confirmacion_sin_email` al pagar,
  sin mandar el mail.
- **Página `/mi-compra`.** Formulario de email y código, sin sesión ni cookie. Con el link del mail
  consulta enseguida y redirige a `/mi-compra`, así el código no queda en la URL ni en el historial.
  `/compra/{id}` le avisa al invitado, con la compra pagada, a qué email le mandamos el código.

| Endpoint | Acceso | Qué hace |
|---|---|---|
| `POST /api/v1/orders/consulta` | público | La compra de un invitado con `{codigo, email}` o `{codigo, orden_id}` (uno de los dos). El código se compara sin mayúsculas, guiones ni espacios, y el email sin mayúsculas. 200 `{orden, tickets, evento_nombre}`, 404 `PURCHASE_NOT_FOUND` (el mismo mensaje para cualquier dato incorrecto, una orden de `customer` o una sin pagar), 422, 429 `TOO_MANY_ATTEMPTS` con `Retry-After` |

- **Límites.** Se cuentan los intentos fallidos por IP y por email (o por orden) en Redis: al
  llegar a `SALES_MI_COMPRA_INTENTOS` en `SALES_MI_COMPRA_VENTANA_MINUTOS`, responde 429 aunque el
  código sea correcto. Cada consulta suma antes de buscar y devuelve el intento si acierta, así las
  consultas correctas repetidas no se bloquean. Si Redis no responde, deja pasar y registra
  `limite_no_disponible`.

| Variable | Por defecto | Uso |
|---|---|---|
| `SALES_COMPRA_SECRET` | valor de desarrollo | Clave del HMAC de los códigos de compra. En `produccion` es obligatoria, de 32 caracteres o más y distinta del valor de desarrollo. Cambiarla invalida los códigos ya mandados |
| `SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS` | `5` | Intervalo de la tarea `confirmaciones` |
| `SALES_MI_COMPRA_INTENTOS` | `5` | Intentos fallidos de "Ver mi compra" por ventana |
| `SALES_MI_COMPRA_VENTANA_MINUTOS` | `15` | Ventana de esos intentos |
| `IDENTITY_API_URL` | `http://identity:8001` | API de identity para el nombre y el email de la cuenta |

## Compras y tickets (Etapa I)

| Endpoint | Acceso | Qué hace |
|---|---|---|
| `POST /api/v1/reservations/{reservation_id}/checkout` | reserva de usuario: su dueño con rol `customer` sin `admin` ni `event_owner`; reserva de invitado: su token, con el email verificado. Header `Idempotency-Key` (UUID) | Crea o recupera una sola orden y crea el intento en payments. 201 nueva, 200 repetida, 400 clave inválida, 401 sin sesión ni token, 403, 404 reserva ajena, 409 reserva no pagable, clave reutilizada o `BUYER_NOT_VERIFIED`, 502 rechazo de payments, 503 payments no disponible |
| `GET /api/v1/orders/{order_id}` | dueño (por sesión o por token de invitado) o `admin` | Consulta el estado de la orden sin llamar a payments |
| `GET /api/v1/orders/{order_id}/tickets` | dueño (por sesión o por token de invitado) o `admin` | Lista los tickets emitidos por una orden |
| `GET /api/v1/tickets` | rol `customer` | Lista las entradas del usuario, más recientes primero |
| `POST /api/v1/tickets/consulta` | dueño (por sesión o por token de invitado) o `admin` | Detalle de un ticket, con `{"codigo_ticket": "<uuid>"}` en el cuerpo. 200, 401, 403, 404 `TICKET_NOT_FOUND` (ajeno o inexistente, misma respuesta), 422 cuerpo inválido |

- Páginas: `/reservas/[reserva_id]`, `/compra/[orden_id]`, `/mis-entradas`, `/entradas` (detalle
  de una entrada) y `/mi-compra` ("Ver mi compra" de un invitado).
- `/mis-entradas` (mockup `docs/mockups/sales/mis-entradas.svg`) destaca arriba el próximo evento
  con su `imagen_hero`, la cuenta regresiva en días de Argentina ("Hoy", "Mañana", "Faltan N días")
  y sus entradas; debajo van los demás próximos por fecha, con su `imagen_tile` y las entradas en un
  desplegable, y al final los pasados (ya terminados), atenuados y plegados. Las imágenes se piden a
  la interfaz de catalog (`CATALOG_UI_URL`); un evento sin imagen, o cuya imagen no carga, muestra
  la inicial de su nombre.
- `/compra/{id}` (mockup `docs/mockups/sales/compra.svg`) usa el mismo banner: la `imagen_hero`, un
  chip con el estado ("Compra confirmada", "Procesando tu pago", "El pago venció", "Compra
  cancelada"), el nombre, la fecha y el lugar. Debajo van la cantidad de entradas y el total, y lo de
  cada estado: con el pago pendiente, "Actualizar" y "Continuar el pago"; con la compra pagada, los
  talones y "Ver mis entradas" (o "Ver mi compra" para un invitado) más "Seguir explorando eventos";
  con el pago vencido, "Volver al evento". El banner y los talones viven en `componentes_evento.py`.
- `/entradas` (mockup `docs/mockups/sales/entrada.svg`) usa el mismo banner con un chip por estado
  ("Válida", "Cancelada", "Devuelta") y muestra la entrada como un ticket: sector, ubicación y precio
  arriba de la línea de corte, y abajo el código con "Copiar" (lo copia al portapapeles del navegador
  y muestra "Copiado" 2 s). Una entrada cancelada o devuelta se ve apagada, con el código tachado y
  sin "Copiar". El portapapeles del navegador exige `localhost` o HTTPS.
- El detalle de un ticket usa `POST` aunque es una lectura sin efectos: así el código (que en la
  Etapa III va a ser el contenido del QR) no queda en la URL, en el historial ni en la bitácora de
  solicitudes. Por lo mismo, la página `/entradas` no lleva el código en la URL: la entrada se elige
  en "Mis entradas" o en la compra y el código queda en el estado de la sesión.
- Una orden sin intento se completa con payments en el checkout posterior o en la tarea periódica.
  Si llega `vence_en`, reserva y orden pasan a `VENCIDA` y se libera el inventario.
- La tarea `ConsultarPagosEnCurso` consulta órdenes pendientes cada
  `PAGOS_CONSULTA_INTERVALO_SEGUNDOS` (15 por defecto), aplica aprobados/vencidos una sola vez
  y continúa ante fallas de una orden.
- `OrdenCreada`, `CompraConfirmada` y `ReservaVencida` se guardan en `outbox` en la misma
  transacción. En la Etapa I no se publican.

| Variable | Por defecto | Uso |
|---|---|---|
| `PAYMENTS_API_URL` | `http://payments:8004` | API interna de payments |
| `PAYMENTS_TIMEOUT_SECONDS` | `5` | Timeout de creación y consulta de intentos |
| `SALES_UI_URL` | `http://localhost:3003` | Base pública de la interfaz para `return_url` |
| `PAGOS_CONSULTA_INTERVALO_SEGUNDOS` | `15` | Intervalo de consulta de pagos en curso |

## Estructura

```text
sales/
├── domain/           # entidades, reglas y eventos (Python puro)
├── application/      # casos de uso
├── infrastructure/   # SQLModel, Redis y clientes de otros servicios
├── presentation/
│   ├── api/          # routers FastAPI y DTOs (/health, /api/v1/...)
│   └── pages/        # páginas y State de Reflex
├── container.py      # raíz de composición (perezosa)
└── settings.py       # variables de entorno
```

## Desarrollo

```bash
uv run reflex run          # interfaz :3003 y API :8003 (requiere PostgreSQL y Redis)
uv run pytest -m "not integration"
uv run pytest -m integration   # PostgreSQL y Redis con testcontainers (requiere Docker)
```
