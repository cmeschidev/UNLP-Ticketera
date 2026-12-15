# payments — Pagos

Microservicio N = 4 de tiketeAR: interfaz Reflex en `http://localhost:3004` y API en
`http://localhost:8004` (Swagger en `/docs`).

Cobra las órdenes de sales a través de gateways de pago, separa la comisión de tiketeAR de lo que
le corresponde a cada event owner, retiene ese dinero hasta que el evento termina y lo liquida a
los owners. En la Etapa I los gateways son **simulados** ("Mercado Pago (simulado)" y "MODO
(simulado)"): recorren el mismo flujo que uno real (redirección, webhook firmado, consulta de
estado) sin conectarse a ningún servicio externo.

## Contrato con sales

### Crear y consultar un intento (sincrónico)

Endpoints solo para **tokens de servicio** con el rol `payments:client` (ver
[clientes de servicio](../identity/README.md#clientes-de-servicio)):

```http
POST /api/v1/intentos-de-pago
Authorization: Bearer <token de servicio>
Idempotency-Key: orden-123

{"orden_id": "orden-123", "cliente_id": "<uuid>", "monto": "15000.00", "moneda": "ARS",
 "evento_id": "7", "owner_id": "<uuid>", "evento_nombre": "Recital X",
 "fin_evento": "2026-12-01T23:00:00Z", "descripcion": "2 entradas Campo",
 "return_url": "http://localhost:3003/compra/orden-123", "vence_en": null}
```

| Código | Cuándo |
|---|---|
| 201 | `{"intento_id", "orden_id", "estado": "pendiente", "monto", "moneda", "gateway", "checkout_url", "vence_en", "aprobado_en"}` |
| 400 | falta `Idempotency-Key` |
| 401 / 403 | sin token, token de usuario o sin `payments:client` |
| 409 | misma clave con otro cuerpo, u otra clave para una orden que ya tiene intento |
| 422 | monto no positivo o con más de 2 decimales, moneda distinta de ARS, `return_url` de un origen no permitido, comisión mayor que el monto |

- La misma clave con el mismo cuerpo devuelve la respuesta original sin crear otro intento.
- `vence_en` es opcional: por defecto, 15 minutos (`PAYMENTS_VENCIMIENTO_MINUTOS`).
- Sales redirige al cliente a `checkout_url`. Al terminar, payments lo devuelve a
  `return_url?intento_id=<id>&estado=<estado>`.
- `GET /api/v1/intentos-de-pago/{intento_id}` devuelve el mismo cuerpo con el estado actual.
- **Comprador invitado** (sin cuenta): sales manda `cliente_id` `invitado:<orden_id>` (`invitado:` solo
  es 422). Su `checkout_url` lleva un token de checkout, `…/checkout/<id>?token=<token>`, que autoriza
  ver y pagar ese intento sin sesión. Es siempre el mismo para el intento (HMAC con
  `PAYMENTS_CHECKOUT_TOKEN_SECRET`, 32+ caracteres) y no se guarda: ni en la base ni en los logs, y la
  bitácora de solicitudes enmascara `token`. Cambiar el secreto corta los checkouts de invitado
  abiertos. Sales trata `checkout_url` como opaca.

Estados: `pendiente` → `en_gateway` → `aprobado` (final). Un pago rechazado o abandonado vuelve a
`pendiente` para reintentar con otro medio. Sin pagar, vence en `vence_en` → `vencido` (final).
`aprobado` y `vencido` son excluyentes.

### Eventos (asincrónico)

Stream de Redis `payments.pago`, escrito con outbox transaccional (entrega al menos una vez:
deduplicar por `event_id`). Redis conserva unos 10.000 eventos como máximo (`MAXLEN ~`); la fuente
durable es el outbox:

| `event_type` | `data` |
|---|---|
| `payments.pago.aprobado` | `intento_id`, `orden_id`, `monto`, `moneda`, `gateway`, `aprobado_en` |
| `payments.pago.vencido` | `intento_id`, `orden_id` |

Envoltorio: `event_id`, `event_type`, `version` (`1`), `occurred_at`, `request_id`, `data` (JSON).

## Dinero: comisión, ledger, retención y liquidación

- **Comisión:** `PAYMENTS_COMISION_PORCENTAJE` (10) más `PAYMENTS_COMISION_FIJA` (0), redondeada a
  centavos y congelada en el intento al crearlo.
- **Ledger de doble entrada** (inmutable; triggers de la base verifican debe = haber):

  | Origen | Debe | Haber |
  |---|---|---|
  | pago aprobado | `caja:gateway:<gw>` | `owner:<id>:retenido` (neto) y `tiketear:comisiones` |
  | liberación | `owner:<id>:retenido` | `owner:<id>:disponible` |
  | liquidación | `owner:<id>:disponible` | `egresos:liquidaciones` |

- **Retención por evento:** se libera en `fin_evento + PAYMENTS_DIAS_RETENCION` días (7). El admin
  puede bloquearla (por ejemplo, si el evento se cancela) o cambiar la fecha de fin:
  `POST`/`DELETE /api/v1/retenciones/{evento_id}/bloqueo`, `PATCH /api/v1/retenciones/{evento_id}`.
- **Liquidaciones:** `POST /api/v1/liquidaciones` (admin, con `Idempotency-Key`) liquida el saldo
  disponible de cada owner. La transferencia es simulada.
- **Saldo del owner:** `GET /api/v1/owners/me/saldo` y la página `/owner/saldo` (`event_owner`).

## Gateways simulados y resiliencia

- La API del gateway simulado está en `/fake-gw/<gateway>/api` y su página de pago en
  `/fake-gw/<gateway>/pagar/<referencia>`, con los botones Aprobar, Rechazar, Dejar pendiente y
  Abandonar.
- Al resolver un cobro, el gateway manda un webhook firmado con HMAC-SHA256 a
  `POST /api/v1/webhooks/<gateway>`. Cada variante tiene su propio formato y header de firma.
- El webhook es solo un aviso: payments consulta el estado real a la API del gateway. Además, cada
  minuto concilia los cobros sin novedades hace más de 2 minutos, para cubrir los webhooks perdidos.
- Hay timeouts y reintentos con backoff (`tenacity`), y un circuit breaker por gateway
  (`pybreaker`): 5 fallas lo abren 30 segundos. Su estado se guarda en Redis y lo comparten todos
  los procesos.
- **Fallas inyectables** (variables al arrancar, y en caliente desde `/simulador` o
  `PUT /api/v1/simulador/fallas/<gateway>`), guardadas en Redis en
  `payments:simulador_de_pagos:<gateway>:fallas`:

  | Variable | Efecto |
  |---|---|
  | `FAKE_GW_<GW>_CAIDO=true` | responde 503 siempre: el circuito se abre y el checkout lo muestra no disponible |
  | `FAKE_GW_<GW>_LATENCIA_MS=8000` | demora cada respuesta (más de 5 s dispara el timeout) |
  | `FAKE_GW_<GW>_TASA_ERROR=0.3` | 30% de respuestas 500: se ven los reintentos en los logs |
  | `FAKE_GW_<GW>_PERDER_WEBHOOKS=true` | no manda webhooks: los resuelve la conciliación |

- **Montos de prueba** (pago rápido `POST /fake-gw/<gw>/api/cobros/<ref>/resolver-automatico`):
  los que terminan en `.13` se rechazan, en `.99` quedan pendientes y el resto se aprueba.

## Páginas

| Ruta | Acceso |
|---|---|
| `/` | pública: lleva a la entrada de tiketeAR, `/events` de catalog |
| `/checkout/[intento_id]` y `/checkout/[intento_id]/resultado` | el cliente de la orden (sesión); para un intento de invitado, quien tenga el token de checkout (`?token=`), sin sesión. Sin token válido: "Pago no encontrado" |
| `/fake-gw/[gateway]/pagar/[referencia]` | página del gateway simulado |
| `/owner/saldo` | `event_owner` |
| `/simulador` | `admin`, con `PAYMENTS_SIMULADOR=true` |

Mockups en [`docs/mockups/payments/`](../../docs/mockups/payments/README.md).

## Estructura

```text
payments/
├── domain/           # IntentoDePago, Cobro, Dinero, comisión, ledger, retención, liquidación, puertos
├── application/      # casos de uso (crear intento, iniciar cobro, webhooks, conciliar, vencer, liberar, liquidar)
├── infrastructure/   # SQL, outbox, adaptadores de gateway con resiliencia, tareas periódicas
├── fake_gateways/    # gateways simulados: protocolo y firmas, API, fallas y webhooks
├── presentation/
│   ├── api/          # routers FastAPI y DTOs
│   └── pages/        # checkout, resultado, gateway simulado, saldo del owner, simulador
├── container.py      # raíz de composición (perezosa)
└── settings.py       # variables de entorno
```

## Desarrollo

```bash
uv run reflex run          # interfaz :3004 y API :8004 (requiere PostgreSQL y Redis)
uv run pytest -m "not integration"
uv run pytest -m integration   # PostgreSQL y Redis con testcontainers (requiere Docker)
```
