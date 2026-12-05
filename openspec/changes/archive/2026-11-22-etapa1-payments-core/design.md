# Design

## Context

- payments tiene hoy:
  - la base de `payments/service-base`: Reflex 0.11 con la API FastAPI montada por
    `api_transformer`, `Container` perezoso con engine, Redis y validador de tokens;
  - el schema `payments` con `log_entry`, las páginas con `resolve_page_session` y los assets
    comunes.
- identity ya resuelve un outbox con relay (`FOR UPDATE SKIP LOCKED`, backoff, at-least-once) y
  lo lanza en el `lifespan` de su API. payments copia ese patrón: es poco código y no conviene
  compartirlo en `packages/` mientras haya un solo caso.
- Los tokens de servicio, `require_service` y `ServiceAuth` vienen de
  `etapa1-identity-service-clients` y `etapa1-platform-service-tokens`.
- Ver `proposal.md` para el porqué y los specs de este change para el comportamiento.

## Goals / Non-Goals

**Goals:**
- Flujo de pago completo con gateways simulados que se comportan como uno real: redirección,
  webhook, consulta, fallas.
- Dinero siempre cuadrado: ledger de doble entrada, sin floats, idempotente frente a duplicados y
  concurrencia.
- Contrato estable con sales (API y eventos) para cuando sales implemente la compra.

**Non-Goals:**
- Gateways reales, reembolsos y devoluciones (Etapa III; el puerto ya prevé `reembolsar`).
- Consumir eventos de catalog (definidos en `etapa1-catalog-contrato-eventos`, para más adelante).
- Datos bancarios de owners y transferencias reales: la liquidación se marca pagada al crearse.
- Pantalla para editar la tarifa de comisión: se configura por variables de entorno.
- Multimoneda: solo ARS.

## Decisions

### Bounded context, agregados y eventos

```
payments/
  domain/
    dinero.py           Dinero (Decimal, 2 decimales, ARS), operaciones y redondeo HALF_UP
    pago.py             IntentoDePago (agregado): estado, version, comision congelada,
                        cobros: list[Cobro]; Cobro (entidad): gateway, referencia_externa,
                        clave_idempotencia, estado; EstadoIntento, EstadoCobro
    comision.py         PoliticaDeComision (porcentaje + fijo) -> ComisionAplicada
    ledger.py           Cuenta (value object), Asiento, Transaccion (invariante debe == haber)
    retencion.py        RetencionDeEvento (agregado): retenida | liberada | bloqueada, version
    liquidacion.py      Liquidacion (agregado): owner_id, monto, estado pagada, lineas por evento
    eventos.py          PagoAprobado, PagoVencido
    puertos.py          GatewayDePago, RelojPort, repositorios
  application/          CrearIntentoDePago, ConsultarIntento, IniciarCobro,
                        ProcesarNotificacionGateway, ConciliarCobros, VencerIntentos,
                        LiberarFondos, AdministrarRetencion, GenerarLiquidaciones, ConsultarSaldoOwner
  infrastructure/       modelos rx.Model, repositorios SQL, outbox + relay, gateways/
                        (cliente HTTP, resiliencia, registro), tareas periódicas
  presentation/
    api/                intentos.py, webhooks.py, retenciones.py, liquidaciones.py, owners.py,
                        simulador.py (solo con el simulador)
    pages/              checkout.py, resultado.py, owner_saldo.py, simulador.py
  fake_gateways/        gateways simulados (ver abajo): fuera de las capas DDD porque modelan
                        un sistema externo, no el dominio de payments
```

La máquina de estados del intento (spec `payment-intents`):

```
              iniciar cobro              gateway: aprobado
  pendiente -----------------> en_gateway -----------------> aprobado (final)
     ^   |                         |
     |   | vence_en                | gateway: rechazado / abandonado
     |   v                         v
     | vencido (final)          pendiente  (puede reintentar)
     +-------------------------------+
  en_gateway + vence_en: consulta al gateway; pendiente en el gateway espera hasta vence_en + 30 min
```

En la exploración se había previsto un evento `pago.rechazado`. Se reemplaza por el reintento
dentro del mismo intento: para sales, un rechazo no es un resultado final, y solo le importan
`aprobado` y `vencido`.

### Contrato con sales (sincrónico)

Todos los endpoints de intentos exigen `require_service("payments:client")`.

**`POST /api/v1/intentos-de-pago`** (header `Idempotency-Key`):

```json
{ "orden_id": "orden-123", "cliente_id": "uuid", "monto": "15000.00", "moneda": "ARS",
  "evento_id": "7", "owner_id": "uuid", "evento_nombre": "Recital X",
  "fin_evento": "2026-12-01T23:00:00Z", "descripcion": "2 entradas Campo",
  "return_url": "http://localhost:3003/compra/orden-123", "vence_en": null }
```

Respuestas:

| Código | Cuándo |
|---|---|
| 201 | `IntentoOut` |
| 400 | falta `Idempotency-Key` |
| 401 / 403 | autenticación o autorización |
| 409 | misma clave con otro cuerpo, u otra clave para la misma orden |
| 422 | validación (monto, moneda, `return_url`, comisión mayor que el monto) |

`IntentoOut`:

```json
{ "intento_id", "orden_id", "estado", "monto", "moneda", "gateway", "checkout_url",
  "vence_en", "aprobado_en" }
```

**`GET /api/v1/intentos-de-pago/{intento_id}`:** responde 200 con `IntentoOut`, o 401/403/404.

Los montos viajan como string decimal, nunca como número JSON, para no perder precisión.

**Idempotencia:**
- tabla `idempotencia` con `(clave, operacion)` como clave primaria, el hash SHA-256 del cuerpo
  canónico y la respuesta guardada;
- se inserta en la misma transacción que el intento;
- un pedido concurrente con la misma clave choca con la clave primaria, espera el commit y
  devuelve la respuesta guardada;
- además, `orden_id` es único en `intento_pago`.

**Comportamiento cuando payments no responde:** lo define sales en su change de compra. El
contrato garantiza que reintentar con la misma clave es seguro.

### Contrato con sales (asincrónico)

Stream `payments.pago`. Envoltorio estándar del proyecto:

```json
{ "event_id", "event_type", "version": 1, "occurred_at", "request_id", "data": {...} }
```

| `event_type` | `data` |
|---|---|
| `payments.pago.aprobado` | `intento_id`, `orden_id`, `monto`, `moneda`, `gateway`, `aprobado_en` |
| `payments.pago.vencido` | `intento_id`, `orden_id` |

El evento se escribe en `outbox` en la misma transacción que la transición y el ledger. El relay
publica con `XADD` y la entrega es at-least-once: sales deduplica por `event_id`.

```
 sales          payments API         DB (tx)                     relay        Redis
   |  POST intento  |                   |                          |             |
   |--------------->| intento+idemp ---->| commit                   |             |
   |<-- 201 --------|                   |                          |             |
            ... cliente paga en el gateway simulado ...
 gateway sim.   payments API         DB (tx)                     relay        Redis
   |-- webhook ---->| verifica HMAC     |                          |             |
   |                | consultar() al gateway (HTTP, breaker)       |             |
   |                | intento FOR UPDATE                           |             |
   |                |  -> aprobado; ledger; retencion; outbox ---->| commit      |
   |<-- 200 --------|                   |<--- SKIP LOCKED ---------|             |
   |                |                   |                          |-- XADD ---->|
 sales (consumidor) <=================== payments.pago.aprobado =================|
```

### Concurrencia e idempotencia del pago

- Toda transición del intento carga la fila con `SELECT ... FOR UPDATE` dentro de la transacción
  y verifica el estado actual antes de cambiarlo. Se eligió locking pesimista en lugar de
  optimista porque el webhook, la conciliación y el vencimiento compiten por el mismo intento en
  ventanas cortas, y un reintento optimista obligaría a repetir la consulta al gateway. La
  consulta HTTP al gateway se hace **antes** de tomar el lock, para no mantenerlo durante una
  llamada de red. Dentro del lock se vuelve a mirar el estado.
- El ledger tiene `UNIQUE (origen_tipo, origen_id)` en `transaccion`. Una aprobación procesada dos
  veces no puede asentar dos veces, aunque falle el chequeo de estado.
- La retención se crea con `INSERT ... ON CONFLICT (evento_id) DO NOTHING` y luego
  `SELECT ... FOR UPDATE`.
- Liberación y vencimiento: cada fila se toma con `FOR UPDATE` y se vuelve a mirar su estado antes
  de cambiarla, así dos procesos nunca liberan ni vencen lo mismo. Liquidación: advisory lock por
  owner y saldo releído con el lock tomado, así dos procesos nunca liquidan el mismo saldo.
- Saldos: se calculan sumando asientos por cuenta, con índice por cuenta. En Etapa I el volumen es
  chico; si hiciera falta, se agrega una tabla de saldos materializados.

### Ledger

Tablas `transaccion` (`id`, `origen_tipo`, `origen_id`, `descripcion`, `creada_en`) y `asiento`
(`transaccion_id`, `cuenta`, `debe`, `haber`, con `CHECK` de exactamente uno mayor que 0). La
invariante debe = haber la valida `Transaccion` en el dominio; la base la refuerza con un trigger
diferido que verifica la suma al hacer commit.

| Origen | Debe | Haber |
|---|---|---|
| pago aprobado | `caja:gateway:<gw>` monto | `owner:<id>:retenido` (o `disponible`) neto; `tiketear:comisiones` comisión |
| liberación | `owner:<id>:retenido` saldo del evento | `owner:<id>:disponible` |
| liquidación | `owner:<id>:disponible` saldo | `egresos:liquidaciones` |

El saldo retenido de un evento sale de los asientos de `owner:<id>:retenido` cuyo origen es un
pago de ese evento (el asiento guarda `evento_id` como dimensión).

### Puerto de gateway, gateways simulados y resiliencia

```python
class GatewayDePago(Protocol):
    nombre: str; etiqueta: str
    def crear_cobro(self, intento, clave_idempotencia) -> CobroIniciado   # ref + url de pago
    def consultar(self, referencia) -> EstadoExterno                      # aprobado | rechazado | pendiente | abandonado
    def verificar_notificacion(self, headers, cuerpo: bytes) -> Notificacion  # firma HMAC
    def reembolsar(self, referencia, monto) -> ...                        # Etapa III, NotImplementedError
```

**Gateways simulados** (`payments/fake_gateways/`): un `FakeGatewayApp` por gateway, montado en
la misma app FastAPI bajo `/fake-gw/<gateway>/`.
- Endpoints de la API del gateway:
  - `POST /api/cobros` (con `X-Idempotency-Key`);
  - `GET /api/cobros/{ref}`;
  - `POST /api/cobros/{ref}/resolver-automatico`, que aplica los montos mágicos para tests y el
    botón de pago rápido del simulador.
- Página de pago Reflex: `/fake-gw/<gateway>/pagar/{ref}`.
- Estado en su propia tabla `fake_gw_cobro`, separada de las tablas del dominio. Representa la
  base del gateway.
- Al resolver un cobro, el gateway envía el webhook en segundo plano con hasta 5 reintentos con
  backoff si payments no responde 2xx.

Las dos variantes difieren donde importa probar el puerto:

| | Mercado Pago (simulado) | MODO (simulado) |
|---|---|---|
| Firma | `X-Signature: ts=<t>,v1=<hmac(ts.cuerpo)>` | `X-Modo-Firma: <hmac(cuerpo)>` |
| Cuerpo del webhook | `{"type": "payment", "data": {"id": ref}}` (aviso sin estado) | `{"referencia": ref, "estado": ...}` |
| Pendiente | pendiente | "esperando confirmación en la app" |

La UI usa solo los nombres "Mercado Pago (simulado)" y "MODO (simulado)", con la paleta de
tiketeAR y sin logos ni colores de las marcas reales.

**Llamadas al gateway:** aunque el gateway simulado vive en el mismo proceso, el adaptador lo
llama por HTTP (`PAYMENTS_FAKE_GW_BASE_URL`, por defecto `http://localhost:8004`). Así timeout,
reintentos y breaker actúan sobre una llamada de red real, y reemplazarlo por un gateway real es
cambiar solo el adaptador.

**Resiliencia (`GatewayResiliente`, decorador del puerto):**
- timeout de `httpx.Client`: connect 2 s, read 5 s;
- `tenacity` en `consultar`: 3 intentos, backoff exponencial de 0,5 a 4 s con jitter, solo ante
  timeout, error de red o 5xx;
- `crear_cobro` se reintenta igual pero siempre con la misma `clave_idempotencia` (el id del
  `Cobro`), que el gateway usa para devolver el mismo cobro;
- `pybreaker.CircuitBreaker` por gateway (`fail_max=5`, `reset_timeout=30`) con
  `CircuitRedisStorage` en el namespace `payments:breaker:<gateway>`, así todos los procesos ven
  el mismo estado. Los reintentos de tenacity van dentro del breaker: un intento agotado cuenta
  como una sola falla.
- el breaker no cuenta los 4xx, que son errores del pedido y no del gateway.

Los adaptadores son sincrónicos (`httpx.Client`), porque `pybreaker` envuelve llamadas
sincrónicas. Los endpoints que los usan son `def` (FastAPI los corre en su threadpool), y las
tareas periódicas los ejecutan con `asyncio.to_thread`. Se evaluaron `aiobreaker` y `purgatory`
(asincrónicos); se prefirió `pybreaker` por ser el más usado y tener almacenamiento en Redis
probado. Las capas de dominio y aplicación de payments ya son sincrónicas, como en identity.

**Fallas inyectables:** se guardan en Redis (`payments:fakegw:<gateway>:fallas`, un hash con
`caido`, `latencia_ms`, `tasa_error`, `perder_webhooks`). Se inicializan desde
`FAKE_GW_<GATEWAY>_*` al arrancar solo si la clave no existe, y el simulador las cambia en
caliente. El gateway simulado las lee en cada request. Si Redis falla al leerlas, el gateway
funciona sin fallas.

### Webhooks

`POST /api/v1/webhooks/{gateway}`, sin autenticación de identity: autentica la firma.
- Pasos: lee el cuerpo crudo, verifica la firma con `hmac.compare_digest` y registra la
  notificación en `notificacion_gateway` (para la línea de tiempo y la auditoría). Después
  resuelve la referencia, llama a `consultar()` y aplica la transición.
- Respuestas:

  | Código | Cuándo |
  |---|---|
  | 200 | aplicada, duplicada o cobro desconocido |
  | 401 | firma inválida o ausente |
  | 404 | gateway desconocido |
  | 503 | el gateway no respondió a la consulta: el gateway simulado reintentará el webhook |

### Tareas periódicas

Se lanzan en el `lifespan` de la API, como el relay de identity. Cada una corre en un bucle con
backoff ante errores. El relay toma el outbox con `FOR UPDATE SKIP LOCKED`; las demás bloquean
cada fila y vuelven a verificar su estado, así varias réplicas no se pisan.

| Tarea | Intervalo | Trabajo |
|---|---|---|
| relay del outbox | 1 s | publica `payments.pago.*` |
| vencimiento | 30 s | intentos `pendiente` vencidos y `en_gateway` vencidos (con consulta) |
| conciliación | 60 s | cobros `en_gateway` sin novedades hace más de 2 min |
| liberación | 5 min (configurable) | retenciones `retenida` con `libera_en` pasado |

### Endpoints de administración y del owner

| Método y path | Rol | Request | Respuesta | Errores |
|---|---|---|---|---|
| `POST /api/v1/retenciones/{evento_id}/bloqueo` | `admin` | — | `RetencionOut` | 401, 403, 404, 409 |
| `DELETE /api/v1/retenciones/{evento_id}/bloqueo` | `admin` | — | `RetencionOut` | 401, 403, 404, 409 |
| `PATCH /api/v1/retenciones/{evento_id}` | `admin` | `{"fin_evento"}` | `RetencionOut` | 401, 403, 404, 409, 422 |
| `GET /api/v1/retenciones` | `admin` | `?estado=` | `list[RetencionOut]` | 401, 403 |
| `POST /api/v1/liquidaciones` | `admin` | `Idempotency-Key` | `list[LiquidacionOut]` | 400, 401, 403, 409 |
| `GET /api/v1/liquidaciones` | `admin` | `?owner_id=` | `list[LiquidacionOut]` | 401, 403 |
| `GET /api/v1/owners/me/saldo` | `event_owner` | — | `SaldoOwnerOut` | 401, 403 |

Los esquemas son:
- `RetencionOut`: `evento_id`, `owner_id`, `evento_nombre`, `fin_evento`, `libera_en`, `estado`,
  `monto_retenido`.
- `LiquidacionOut`: `liquidacion_id`, `owner_id`, `monto`, `estado`, `creada_en`, `lineas`.
- `SaldoOwnerOut`: `retenido`, `disponible`, `liquidado`, `eventos`, `liquidaciones`.

El simulador agrega, solo con `PAYMENTS_SIMULADOR=true` y para `admin`:
- `GET/PUT /api/v1/simulador/fallas/{gateway}`;
- `GET /api/v1/simulador/breakers`;
- `POST /api/v1/simulador/retenciones/{evento_id}/forzar-liberacion`;
- `GET /api/v1/simulador/linea-de-tiempo/{intento_id}`.

### Páginas

- `/checkout/[intento_id]`: exige sesión; compara `principal.user_id` con `cliente_id`. Los
  gateways se listan con su disponibilidad según el estado del breaker.
- `/checkout/[intento_id]/resultado`: la actualización sin recargar es un `rx.background` que
  consulta el estado cada 2 segundos durante hasta 2 minutos.
- `/owner/saldo`: exige el rol `event_owner`.
- `/simulador`: exige `admin` y existe solo con `PAYMENTS_SIMULADOR=true`. Se registra la página
  solo si la variable está activa, así sin ella responde como inexistente. Tiene cuatro paneles:
  orden, fallas y breakers, línea de tiempo con eventos recibidos, y ledger con retenciones. El
  panel de eventos lee `payments.pago` con el grupo de consumidores `simulador` desde un
  `rx.background`.

Todas usan `tk-pagina`, `tk-encabezado` y `tk-tarjeta` de los assets comunes.

### Llamadas a otros servicios y comportamiento ante fallas

| Interacción | Tipo | Si falla |
|---|---|---|
| sales → payments (crear y consultar intento) | sync HTTP | lo maneja sales; reintentar con la misma clave es seguro |
| payments → sales (`payments.pago.*`) | async, Redis Streams | outbox: se publica cuando Redis vuelve |
| simulador → payments API | sync HTTP con `ServiceAuth` | muestra el error, no crea nada |
| simulador → identity (token de servicio) | sync HTTP | muestra "no se pudo obtener el token de servicio" |
| payments → gateway | sync HTTP con timeout, reintentos y breaker | checkout: gateway no disponible; webhook: 503 para que el gateway reintente; conciliación y vencimiento: se reintenta en el próximo ciclo |
| gateway → payments (webhook) | sync HTTP | el gateway reintenta; la conciliación cubre lo que se pierda |

### Caché

No hay caché de datos. El estado de los breakers y las fallas inyectadas viven en Redis como
estado compartido, no como caché. Si Redis no está, el breaker de `pybreaker` falla al leer su
estado; se envuelve para tratarlo como cerrado (fail-open) y registrar una advertencia.

### Configuración y docker compose

No hay contenedores ni puertos nuevos: siguen `:3004` (interfaz) y `:8004` (API). Variables
nuevas en el servicio `payments` del compose, con default:

| Variable | Default |
|---|---|
| `PAYMENTS_COMISION_PORCENTAJE` | `10` |
| `PAYMENTS_COMISION_FIJA` | `0` |
| `PAYMENTS_DIAS_RETENCION` | `7` |
| `PAYMENTS_VENCIMIENTO_MINUTOS` | `15` |
| `PAYMENTS_RETURN_URL_ORIGINS` | los `http://localhost:300N` |
| `PAYMENTS_PUBLIC_UI_URL` | `http://localhost:3004` |
| `PAYMENTS_FAKE_GW_BASE_URL` | `http://localhost:8004` |
| `FAKE_GW_MERCADOPAGO_WEBHOOK_SECRET` | secreto de desarrollo |
| `FAKE_GW_MODO_WEBHOOK_SECRET` | secreto de desarrollo |
| fallas iniciales `FAKE_GW_<GW>_CAIDO`, `_LATENCIA_MS`, `_TASA_ERROR`, `_PERDER_WEBHOOKS` | apagadas |
| `PAYMENTS_SIMULADOR` | `true` en el compose local, `false` en el código |
| `SERVICE_CLIENT_ID` | `payments-simulador` |
| `SERVICE_CLIENT_SECRET` | el mismo default que en identity |
| `AUTH_TOKEN_URL` | `http://identity:8001/api/v1/oauth/token` |

El healthcheck no cambia. No hay datos demo de pagos: se generan con el simulador. Los pasos de
verificación del README usan el admin demo.

### Decisiones tomadas al implementar

- **El simulador siempre existe en la interfaz.** El frontend de Reflex se compila en el build de
  la imagen (`reflex export`), así que registrar `/simulador` según `PAYMENTS_SIMULADOR`
  dependería de la variable en el build. La ruta existe siempre y su `on_load` muestra "Página no
  encontrada" si la variable no está en `true` o el usuario no es admin. Los endpoints
  `/api/v1/simulador/*` sí se registran según la variable al arrancar.
- **Aprobación de un intento ya vencido.** Si el gateway aprueba un cobro de un intento vencido
  (por ejemplo, el cliente dejó abierta la página del gateway), el intento sigue `vencido`, no se
  asienta en el ledger ni se publica evento, y queda registrado como
  `aprobado_fuera_de_termino` en la línea de tiempo y en los logs para devolverlo (Etapa III).
- **Cambio de medio de pago.** Elegir otro gateway con un cobro abierto lo marca `reemplazado` y
  abre uno nuevo. Si el reemplazado igual se aprueba, aprueba el intento si sigue abierto; si ya
  estaba aprobado por otro cobro, queda como `duplicado` en la línea de tiempo (dinero a devolver
  en la Etapa III).
- **Parámetros de ruta.** Las páginas con ruta dinámica toman el id de la URL de la página, porque
  Reflex mezcla los parámetros de ruta con los de query y crea variables de estado con su nombre.

## Risks / Trade-offs

- [Un pago se aprueba después de que la reserva de sales venció] → payments garantiza que un
  intento nunca termina aprobado y vencido a la vez, pero sales podría recibir `pago.aprobado` de
  una orden que ya liberó. La compensación (reembolso) es Etapa III; el change de compra de sales
  debe contemplarlo.
- [El gateway simulado vive en el mismo proceso: si payments cae, cae "el gateway"] → Se acepta
  para el TP. La comunicación igual es por HTTP y por webhook, como con uno externo.
- [Redis caído] → El outbox retiene los eventos, el breaker queda fail-open y las fallas
  inyectadas se desactivan. Los pagos siguen funcionando.
- [Saldos calculados sumando asientos] → Alcanza para el volumen del TP. Se documenta la salida
  (saldos materializados) si los tests de carga de la Etapa III lo piden.
- [Secretos de webhook de desarrollo en el compose] → Igual que los demás secretos de
  desarrollo: default identificado como tal y nota en el README.

## Migration Plan

1. Integrar antes `etapa1-identity-service-clients` y `etapa1-platform-service-tokens`.
2. Migración Alembic en el schema `payments`:
   - `intento_pago`, `cobro`, `idempotencia`, `notificacion_gateway`, `outbox`;
   - `transaccion`, `asiento` con su trigger, `retencion_evento`, `liquidacion` y sus líneas;
   - `fake_gw_cobro`;
   - con `downgrade` completo.
3. Desplegar payments con las variables nuevas.
4. Rollback: revertir el despliegue y aplicar el `downgrade`. Ningún otro servicio consume todavía
   `payments.pago`.

## Open Questions

- Intervalo de liberación y de conciliación definitivos: los valores de la tabla sirven para la
  demo y se pueden ajustar por variable sin cambiar specs ni tareas.
