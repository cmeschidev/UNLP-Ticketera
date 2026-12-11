# Design

## Context

Ver proposal.md (Why). Estado actual de sales que condiciona el diseño:

- `ReservarEntradas` recibe un `usuario_id: UUID` y lo usa en tres lugares: el advisory lock
  `pg_advisory_xact_lock(hash("…{usuario}:{clave}"))`, la búsqueda de idempotencia por
  `(usuario_id, clave)` y el token de los locks rápidos de Redis.
- `reserva.usuario_id` e `intento_reserva.usuario_id` son `NOT NULL`, con
  `uq_reserva_usuario_clave (usuario_id, clave_idempotencia)`.
- La API usa `require_comprador` (rol `customer`, sin `admin` ni `event_owner`). Las páginas no
  llaman a la API: ejecutan los casos de uso en el backend de Reflex, sobre un websocket, y leen las
  cookies del header `Cookie` que llegó al conectarse (`router.headers.cookie`).
- Las cookies de sesión las escribe identity desde su API (`HttpOnly`, `SameSite=Lax`, `Secure` y
  `Domain` configurables). Como las cookies no distinguen puertos, la interfaz de sales (`:3003`) ve
  las que escribe la API de sales (`:8003`).
- Identity ya tiene un rate limiter en Redis de ventana fija (`INCR` + `EXPIRE NX`, fail-open).

Microservicio afectado: solo **sales** (bounded context de ventas). Agregados: `Reserva` (cambia su
dueño) y `TokenInvitado` (nuevo, solo dentro de sales). Evento de dominio: `ReservaCreada` (cambia).
No hay contratos nuevos entre servicios.

## Goals / Non-Goals

**Goals:**

- Un solo modelo de dueño para usuarios e invitados en el dominio, la base, la API y las páginas.
- Mantener las garantías actuales: sin sobreventa, idempotencia por dueño y reserva atómica.
- Límites anónimos que no frenen a los usuarios con sesión ni los reintentos idempotentes.

**Non-Goals:**

- Orden, pago, tickets, formulario y código de verificación del invitado: issue 04.
- "Mis reservas" para invitados: un invitado vuelve a su reserva por la URL de `/reservas/{id}`.
- Adoptar una reserva de invitado al iniciar sesión (fuera de alcance según la spec).
- Detrás de un proxy, tomar la IP de `X-Forwarded-For`: hoy no hay proxy (ver riesgos).

## Decisions

### D1. Dueño de la reserva

En el dominio, `Dueño` es un valor con exactamente uno de `usuario_id` o `invitado_id` (el id de la
fila de `token_invitado`, no el token). `Reserva` pasa a tener `dueño`; `usuario_id` queda como
propiedad de conveniencia, nula para un invitado.

En la base:

- tabla nueva `token_invitado (id uuid PK, hash_token char(64) UNIQUE, creado_en, vence_en)`;
- `reserva.usuario_id` pasa a `NULL`, se agrega `reserva.invitado_id uuid NULL REFERENCES
  token_invitado(id)` y el `CHECK (num_nonnulls(usuario_id, invitado_id) = 1)`;
- `uq_reserva_invitado_clave (invitado_id, clave_idempotencia)`; la de usuario se mantiene (en
  PostgreSQL los `NULL` no chocan en un `UNIQUE`);
- índice parcial `(invitado_id) WHERE estado IN ('PENDIENTE','PROCESANDO_PAGO')` para contar activas;
- `intento_reserva.usuario_id` pasa a `NULL` y se agrega `intento_reserva.invitado_id uuid NULL`, sin
  FK (es un registro y no debe frenar el borrado de tokens).

*Alternativa descartada:* un `dueño_id` texto con prefijo (`invitado:…`). Pierde el FK, el tipo UUID
de los ids de usuario y obliga a parsear en cada consulta.

El advisory lock, la idempotencia y el token de los locks rápidos usan la clave del dueño
(`u:<usuario_id>` o `i:<invitado_id>`), así un usuario y un invitado con la misma `Idempotency-Key`
no se bloquean entre sí.

### D2. Token de invitado

- Generación: `secrets.token_urlsafe(32)` (256 bits). Se guarda `sha256(token)` en hex: con esa
  entropía no hace falta un hash lento ni sal.
- Vigencia: `INVITADO_TOKEN_TTL_HORAS` (24) desde la emisión, sin renovación: cubre la reserva (10
  minutos) y el pago del issue 04 con margen.
- Lectura: `X-Guest-Token` y, si no viene, la cookie `tiketear_invitado`. Un token sin fila, vencido
  o mal formado se trata como ausente, sin error: el pedido sigue como un invitado nuevo.
- Escritura: la API devuelve el token en `X-Guest-Token` y en la cookie solo cuando lo emite. La
  cookie usa `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age` igual a la vigencia, y `Secure` y
  `Domain` de `COOKIE_SECURE` y `COOKIE_DOMAIN` (los mismos nombres que identity).
- El token nunca va al outbox, al registro de intentos ni a los logs. El header `X-Guest-Token` no
  se registra, y la entrega a la página (D4) lo manda en el parámetro `token`, que el middleware de
  logging ya enmascara.

*Alternativa descartada:* un JWT firmado sin estado. No se puede revocar, y el límite de reservas
activas por token igual necesita una fila con la cual contar.

### D3. Quién reserva en la API

Una dependencia nueva, `dueño_del_pedido`, reemplaza a `require_comprador` en `POST` y `GET
/api/v1/reservations/{id}`:

```
¿llega un access token (header Authorization o cookie access_token)?
├── sí → validarlo
│   ├── inválido o vencido → 401 (nunca pasa a invitado)
│   ├── token de servicio o sin customer → 403
│   ├── admin o event_owner → 403 (aunque traiga token de invitado)
│   └── customer → Dueño(usuario)
└── no → invitado: el token de X-Guest-Token o de la cookie, o ninguno (se emite al reservar)
```

En la consulta, el dueño se compara con la sesión **o** con el token de invitado, así quien reservó
como invitado y después inició sesión en el mismo navegador sigue viendo su reserva (dueño fijo). Un
`admin` ve todas. Sin access token ni token de invitado, la consulta responde 401.

| Método y ruta | Quién | Respuestas |
|---|---|---|
| `POST /api/v1/reservations` | `customer` sin `admin` ni `event_owner`, o anónimo (invitado) | 201/200 `ReservaOut` (+ `X-Guest-Token` y `Set-Cookie` si emite token); 400 `IDEMPOTENCY_KEY_*`; 401; 403; 404 `EVENT_NOT_FOUND`; 409 `SEATS_NOT_AVAILABLE` \| `INSUFFICIENT_CAPACITY` \| `IDEMPOTENCY_KEY_REUSED` \| `EVENT_NOT_ON_SALE` \| `TOO_MANY_ACTIVE_RESERVATIONS`; 422; 429 `TOO_MANY_REQUESTS` (`Retry-After`); 503 `RESERVATION_BUSY` |
| `GET /api/v1/reservations/{id}` | dueño por sesión o token de invitado, o `admin` | 200 `ReservaOut`; 401; 403 (servicio); 404 `RESERVATION_NOT_FOUND` |
| `GET /api/v1/reservations/mine` | `customer` (sin cambios) | sin cambios |
| `GET /api/v1/invitado/sesion?token=&next=` | público | 303 a `SALES_UI_URL + next`, con `Set-Cookie` si el token es válido y tiene menos de 2 minutos |

### D4. Cómo llega la cookie a la página

La página del evento corre sobre el websocket de Reflex, que no puede escribir una cookie
`HttpOnly`. En vez de escribirla antes de reservar (que obligaría a volver a la página y repetir la
selección mientras otro puede ganar el asiento), sales reserva primero y entrega la cookie después:

```
Navegador (página /eventos/7)      Backend Reflex de sales          API de sales (:8003)
  │ clic "Reservar"                  │                                 │
  │ ───────────────────────────────▶ │ cookie tiketear_invitado?       │
  │                                  │  ├ vigente → reserva con ella   │
  │                                  │  │           → rx.redirect(/reservas/42)
  │                                  │  └ no → emite token T, reserva  │
  │                                  │         con T                   │
  │ ◀──── rx.redirect(:8003/api/v1/invitado/sesion?token=T&next=/reservas/42)
  │ ──────────────────────────────────────────────────────────────────▶│ T válido y < 2 min
  │ ◀──────────── 303 a :3003/reservas/42 + Set-Cookie tiketear_invitado=T (HttpOnly)
  │ GET /reservas/42 (websocket nuevo, con la cookie) ─▶ dueño = T → muestra la reserva
```

- La ventana de 2 minutos acota el uso del link si queda en el historial: después, el endpoint ya no
  escribe la cookie.
- `next` solo acepta rutas relativas de sales (empieza con `/`, no con `//`); si no, `/`.
- Si el token queda emitido pero la reserva falla (por ejemplo, asiento tomado), la página igual
  entrega la cookie al siguiente intento exitoso: el token emitido se guarda en el estado del backend
  (no en el navegador) para reusarlo en los reintentos de esa pestaña y no gastar el límite de tokens.

*Alternativas descartadas:* `rx.Cookie` (no puede ser `HttpOnly`, quedaría expuesta a JavaScript);
mandar la página a la API antes de reservar (pierde la selección y el tiempo en una venta disputada).

### D5. Límites

| Límite | Dónde | Clave / mecanismo | Sin Redis |
|---|---|---|---|
| Reservas activas por token (2) | transacción de la reserva | advisory lock `i:<invitado_id>` + `COUNT` de activas | se aplica |
| Reservas nuevas por IP (10 / 10 min) | antes de la reserva | `sales:ratelimit:invitado:reservas:ip:<ip>`, `INCR` + `EXPIRE NX` | no se aplica |
| Tokens nuevos por IP (5 / 60 min) | antes de emitir | `sales:ratelimit:invitado:tokens:ip:<ip>`, `INCR` + `EXPIRE NX` | no se aplica |
| Entradas por reserva (10) | validador actual | sin cambios | se aplica |

Orden en `ReservarEntradas` para un invitado:

1. Con token vigente, si ya existe una reserva de `(dueño, clave)`, sigue el camino idempotente actual
   (200 o 409 `IDEMPOTENCY_KEY_REUSED`) sin consumir límites.
2. Límite de reservas por IP (429 con `Retry-After` = TTL de la clave).
3. Sin token vigente: límite de tokens por IP y emisión del token, en su propia transacción.
4. Transacción de la reserva: advisory lock del invitado, luego el de `(dueño, clave)` (siempre en ese
   orden, para no generar deadlocks), conteo de activas (409 `TOO_MANY_ACTIVE_RESERVATIONS`) y el
   resto igual que hoy.

El advisory lock por invitado serializa las reservas simultáneas del mismo token, así el conteo no
deja pasar dos a la vez. Los usuarios con sesión no toman este lock ni pasan por los pasos 1 a 3.

La IP es `request.client.host` en la API y `router.session.client_ip` en las páginas. Las fallas de
Redis se registran como advertencia (`ratelimit_no_disponible`) y la reserva sigue (fail-open), como
en identity.

### D6. Registro de intentos y evento de dominio

- `IntentoDeReserva` lleva `usuario_id` o `invitado_id` (los dos nulos si el pedido se rechazó antes
  de emitir un token). No guarda ni el token ni la IP.
- `ReservaCreada` agrega `invitado: bool` y deja `usuario_id` nulo para un invitado. El `invitado_id`
  no va en el evento: es un detalle interno de sales. Nadie consume todavía estos eventos.

### D7. Páginas

- `/eventos/{id}`: sin sesión, "Reservar" sigue D4. Con sesión, igual que hoy. El encabezado no
  cambia para un invitado (no tiene "Mis reservas").
- `/reservas/{id}`: resuelve el dueño con la sesión y con la cookie de invitado. Si ninguna coincide
  y no hay sesión, va al login (puede ser la reserva de un usuario que perdió su sesión); con sesión,
  "Reserva no encontrada". Para una reserva de invitado no muestra "Pagar": muestra "El pago sin
  cuenta todavía no está disponible", que el issue 04 reemplaza por el formulario.
- Mensajes nuevos en la página del evento: "Ya tenés 2 reservas sin pagar. Pagalas o esperá a que
  venzan para reservar otra." y "Hiciste muchas reservas seguidas. Probá de nuevo en unos minutos."

### D8. Configuración y docker compose

Variables nuevas de sales, con valor por defecto y validación de entero positivo como las actuales:
`INVITADO_TOKEN_TTL_HORAS=24`, `INVITADO_MAX_RESERVAS_ACTIVAS=2`, `INVITADO_RESERVAS_POR_IP=10`,
`INVITADO_RESERVAS_VENTANA_MINUTOS=10`, `INVITADO_TOKENS_POR_IP=5`,
`INVITADO_TOKENS_VENTANA_MINUTOS=60`, más `COOKIE_SECURE` y `COOKIE_DOMAIN` (compartidas con
identity en `.env`). Se agregan al servicio `sales` de `docker-compose.yml` y a `.env.example`. No
hay contenedores, puertos ni healthchecks nuevos; Redis ya está. El stress test sube los límites por
IP con estas variables, porque todos sus usuarios salen de la misma IP.

## Risks / Trade-offs

- [Todos los invitados detrás de la misma IP (NAT de una facultad, el simulador de carga) comparten
  el límite por IP] → valores configurables; el stress test los sube.
- [Detrás de un proxy, `request.client.host` sería la IP del proxy] → hoy no hay proxy; cuando lo
  haya, leer `X-Forwarded-For` solo de proxies confiables (fuera de alcance).
- [El link de entrega de D4 lleva el token en la URL y puede quedar en el historial] → vale 2
  minutos para escribir la cookie, y el parámetro se enmascara en los logs.
- [Un tercero podría hacer que un navegador adopte su token con el link de entrega dentro de los 2
  minutos] → el impacto es bajo: la víctima vería las reservas del tercero, no al revés; el issue 04
  verifica el email antes de pagar.
- [Reservas de invitado sin forma de pagar mientras no esté el issue 04] → no promover
  `service/sales` a `dev` hasta tener el issue 04, o aceptar el aviso de la página como estado
  intermedio.
- [Más contención en el advisory lock de un mismo invitado] → solo serializa pedidos del mismo
  token, que en uso normal son de a uno.

## Migration Plan

1. Migración de Alembic nueva sobre `c3e8a5f1d6b2`: crea `token_invitado`, agrega las columnas,
   relaja los `NOT NULL`, agrega el `CHECK`, la unicidad y los índices. Las filas existentes ya
   cumplen el `CHECK` (todas tienen `usuario_id`).
2. Desplegar sales; no requiere coordinar con otros servicios.
3. **Rollback:** el `downgrade` falla con un mensaje claro si existen reservas o intentos con
   `invitado_id`; si no hay, revierte las columnas, el `CHECK` y la tabla sin perder datos.
