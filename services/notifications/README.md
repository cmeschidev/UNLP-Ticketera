# notifications — Notificaciones

Microservicio N = 5 de tiketeAR: interfaz Reflex en `http://localhost:3005` y API en
`http://localhost:8005` (Swagger en `/docs`).

Es el único servicio que se comunica con las personas. Escucha los eventos de dominio de los demás
servicios y decide qué avisar, a quién, con qué plantilla y por qué canal. Para los mensajes que
llevan un secreto (el link de un solo uso para completar el registro), identity le pide el envío
directamente, así el secreto no queda en los eventos. En esta versión el único canal es el email;
en local, los mails llegan a la bandeja simulada de Mailpit (`http://localhost:8025`).

## Contratos con otros servicios

| Contrato | Dirección | Tipo | Si falla |
|---|---|---|---|
| `sales.cortesia.emitida` v1, stream `sales.cortesia` | sales → notifications | async (Redis Streams) | los mensajes esperan en el stream y se procesan al volver |
| `GET /api/v1/usuarios/{user_id}/contacto` | notifications → identity | sync, token de servicio (`identity:contact_reader`) | la entrega queda pendiente y se reintenta con backoff |
| `POST /api/v1/envios` | identity → notifications | sync, token de servicio (`notifications:send`) | identity le pide a la persona que reintente |

Payload de `sales.cortesia.emitida` (versión 1), además del envoltorio estándar (`event_id`,
`event_type`, `version`, `occurred_at`, `request_id`):

```json
{"entrada_id": "...", "evento_id": "...", "evento_nombre": "Recital X",
 "inicio_evento": "2026-12-01T21:00:00-03:00", "user_id": "<invitado>", "owner_id": "<owner>"}
```

Respuesta esperada de identity: `200 {"user_id", "email", "nombre", "registro_pendiente"}` o `404` si
el usuario no existe. El endpoint lo implementa un change de identity.

## Envío directo

```http
POST /api/v1/envios
Authorization: Bearer <token de servicio con notifications:send>
Idempotency-Key: registro-u-1-20261122

{"plantilla": "completar-registro",
 "destinatario": {"user_id": "u-1", "email": "ana@ejemplo.com"},
 "parametros": {"link": "http://localhost:3001/completar-registro/<token>", "nombre": "Ana"}}
```

| Código | Cuándo |
|---|---|
| 201 | `{"envio_id", "plantilla", "user_id", "estado": "enviada", "enviada_en"}` |
| 400 | falta `Idempotency-Key` |
| 401 / 403 | sin token, token de usuario o servicio sin `notifications:send` |
| 409 | la misma clave del mismo cliente con otro cuerpo |
| 422 | plantilla que no admite envío directo, parámetro faltante o email inválido |
| 503 | el servidor de mail no aceptó el envío (sin reintentos: reintenta quien lo pidió) |

- La misma clave con el mismo cuerpo devuelve la respuesta original sin mandar otro mail; dos
  pedidos simultáneos con la misma clave producen un solo envío.
- Los parámetros secretos de la plantilla (`link` en `completar-registro`) se guardan como
  `[redactado]`.

## Plantillas

| Plantilla | Origen | Parámetros | Secretos |
|---|---|---|---|
| `cortesia-emitida` | evento `sales.cortesia.emitida` | `evento_nombre`, `inicio_evento`, `link_registro` | ninguno |
| `completar-registro` | envío directo | `link`, `nombre` (opcional) | `link` |

Las plantillas (texto y HTML, en español y con la marca tiketeAR) están en
`notifications/domain/plantillas.py`. Nunca piden contraseñas, tokens de acceso ni datos de pago.

## Entrega, reintentos y registro

- El consumidor lee con el grupo `notifications` y confirma cada mensaje después de registrarlo;
  `UNIQUE (event_id, plantilla)` garantiza una notificación por evento aunque se entregue varias
  veces. Los mensajes que otro consumidor dejó sin confirmar se reclaman a los
  `NOTIFICATIONS_RECLAMO_SEGUNDOS`.
- La entrega corre cada `NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS`: pide el email vigente a identity,
  arma el mail y lo manda. Una falla transitoria (identity o el servidor de mail caídos) se reintenta
  con backoff exponencial (`NOTIFICATIONS_BACKOFF_SEGUNDOS` · 2^(intentos-1)) hasta
  `NOTIFICATIONS_MAX_INTENTOS`; después queda `fallida`. Un destinatario inexistente o una dirección
  rechazada la dejan `fallida` sin reintentos. Una notificación que falla no frena a las demás.
- Timeouts y un circuit breaker por dependencia (`notifications:breaker:identity` y
  `notifications:breaker:smtp` en Redis): 5 fallas lo abren 30 segundos.
- `GET /api/v1/envios` (filtros `estado`, `plantilla`, `user_id`; paginado con `limite` y `desde`) y
  `GET /api/v1/envios/{envio_id}`, solo `admin`. La página `/envios` muestra lo mismo.

## Cómo agregar una notificación

1. Una plantilla en `notifications/domain/plantillas.py` (y en `PLANTILLAS`).
2. Una regla en `notifications/domain/eventos.py`: una función que valida `data` y devuelve
   `AvisoAGenerar`, registrada en `REGLAS` con su `(event_type, version)`, y el stream en `STREAMS`.
3. Tests de la regla y de la plantilla. Los productores no cambian.

## Variables

| Variable | Por defecto | Uso |
|---|---|---|
| `NOTIFICATIONS_SMTP_HOST` / `NOTIFICATIONS_SMTP_PORT` | `mailpit` / `1025` | servidor SMTP |
| `NOTIFICATIONS_REMITENTE` | `tiketeAR <no-responder@tiketear.local>` | remitente de los mails |
| `NOTIFICATIONS_IDENTITY_URL` | `http://identity:8001` | API de identity (contactos) |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | `notifications` / el del compose | token de servicio |
| `NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS` | `10` | cada cuánto corre la entrega |
| `NOTIFICATIONS_BACKOFF_SEGUNDOS` | `30` | base del backoff |
| `NOTIFICATIONS_MAX_INTENTOS` | `6` | intentos antes de `fallida` |
| `NOTIFICATIONS_RECLAMO_SEGUNDOS` | `60` | inactividad para reclamar mensajes sin confirmar |

## Estructura

```text
notifications/
├── domain/           # Notificacion, plantillas, reglas de eventos y puertos
├── application/      # casos de uso (registrar por evento, entregar, envío directo, consultas)
├── infrastructure/   # SQL, consumidor de Redis Streams, SMTP, identity, breakers y tareas
├── presentation/
│   ├── api/          # routers FastAPI y DTOs (/health, /api/v1/sesion, /api/v1/envios)
│   └── pages/        # header y /envios (admin); la `/` lleva a la entrada de tiketeAR
├── container.py      # raíz de composición (perezosa)
└── settings.py       # variables de entorno
```

## Desarrollo

```bash
uv run reflex run          # interfaz :3005 y API :8005 (requiere PostgreSQL, Redis y un SMTP)
uv run pytest -m "not integration"
uv run pytest -m integration   # PostgreSQL y Redis con testcontainers (requiere Docker)
```
