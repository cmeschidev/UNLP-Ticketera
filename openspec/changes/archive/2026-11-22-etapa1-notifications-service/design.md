# Design

## Context

- **Servicios existentes:** identity, catalog, sales y payments siguen el mismo esqueleto: Reflex
  con la API FastAPI montada por `api_transformer`, capas DDD, `container.py` perezoso, outbox con
  relay, tareas periódicas en el lifespan, bitácora HTTP y su schema en PostgreSQL. El esqueleto se
  generó con el mismo procedimiento para catalog, sales y payments (`etapa1-*-base`).
- **Eventos publicados hoy:** `identity:events:usuario` y `payments.pago`, con el envoltorio
  `event_id`, `event_type`, `version`, `occurred_at`, `request_id` y `data` (JSON). Todavía no hay
  ningún consumidor en el sistema: notifications es el primero.
- **Resiliencia ya resuelta en payments:** timeouts de `httpx`, reintentos con `tenacity`, circuit
  breaker con `pybreaker` y estado en Redis, y `ServiceTokenProvider`/`ServiceAuth` de
  `ticketera-auth` para llamar a otro servicio con token de servicio.
- **Lo que todavía no existe:** el endpoint de identity `user_id` → email, la llamada de identity a
  notifications y el evento `sales.cortesia.emitida`. Este change define esos contratos del lado de
  notifications y los prueba con fakes (ver la proposal).
- Motivación y alcance: [proposal.md](proposal.md). Requisitos: las cuatro specs de
  `specs/notifications/`.

## Goals / Non-Goals

**Goals:**
- Un microservicio nuevo con el esqueleto común, que levante con el resto del sistema solo con Docker.
- Un motor de notificaciones reutilizable: consumo de eventos con grupos, envío directo, entrega con
  reintentos y un registro consultable. Sumar una notificación nueva tiene que ser solo agregar una
  regla y una plantilla.
- Los contratos con identity y sales definidos y probados, para que sus changes solo tengan que
  cumplirlos.

**Non-Goals:**
- Implementar el lado de identity o de sales (sus changes son aparte).
- Canales distintos del email, preferencias, mensajes promocionales y reenvío manual desde la UI.
- Mails reales a internet: solo el servidor simulado.
- Garantía de "exactamente una vez" en la entrega del mail. SMTP no lo permite; ver Risks.

## Decisions

### 1. Microservicio `notifications`, N = 5

`services/notifications/`, interfaz en `:3005` y API en `:8005` (los orígenes `3005` ya están en
`AUTH_ALLOWED_ORIGINS`), schema y usuario `notifications`, nombre en inglés como el resto. El esqueleto
se genera igual que catalog, sales y payments: `rxconfig.py`, capas, `settings.py`, `container.py`,
health, `/api/v1/sesion`, página `/`, assets compartidos, Alembic y Dockerfile. Así la base cumple
`notifications/service-base` con el mismo código que ya está probado.

*Alternativa:* un worker sin interfaz ni API. Se descartó porque la API es necesaria para el envío
directo y para la consulta del admin, y porque la arquitectura pide que todo servicio publique una API
HTTP.

### 2. Bounded context y modelo

Contexto **Notificaciones**: "qué se le avisa a una persona, cuándo y por qué canal". No conoce
reglas de venta ni de cuentas: traduce eventos en avisos.

- **Agregado `Notificacion`:** `id`, origen (`evento` con `stream`, `event_id` y `event_type`, o
  `directo` con el cliente de servicio), `user_id`, `plantilla`, `parametros` (sin secretos),
  `estado` (`pendiente` → `enviada` | `fallida`), `intentos`, `proximo_intento_en`, `ultimo_error`,
  `creada_en` y `enviada_en`. Transiciones válidas: `pendiente → enviada`, `pendiente → pendiente`
  (reintento) y `pendiente → fallida`. `enviada` y `fallida` son finales.
- **`Plantilla`** (valor del dominio): nombre, asunto, cuerpo en texto y HTML, parámetros requeridos,
  parámetros secretos y si admite envío directo. Plantillas iniciales:
  - `cortesia-emitida`: por evento; parámetros `evento_nombre`, `inicio_evento` y `link_registro`;
    ninguno es secreto.
  - `completar-registro`: solo envío directo; parámetros `nombre` (opcional) y `link`; `link` es
    secreto.
- **`ReglaDeEvento`:** dado `(event_type, version)`, valida `data` y produce `user_id`, plantilla y
  parámetros. Registro estático en el dominio:
  `{("sales.cortesia.emitida", 1): regla_cortesia}`. Agregar una notificación es agregar una regla y
  una plantilla.
- **Puertos:** `CanalEmail` (enviar mail), `DirectorioDeContactos` (`user_id` → email),
  repositorios y reloj.

Eventos de dominio publicados por notifications: ninguno en esta versión, así que no tiene outbox.

### 3. Tablas (schema `notifications`)

| Tabla | Contenido | Restricciones |
|---|---|---|
| `notificacion` | el agregado | `UNIQUE (event_id, plantilla)` donde `event_id` no es nulo; índice `(estado, proximo_intento_en)` |
| `idempotencia_envio` | `cliente`, `clave`, hash del cuerpo, `notificacion_id`, respuesta | `PRIMARY KEY (cliente, clave)` |
| `log_entry` | bitácora HTTP | la común |

La restricción única sobre `event_id` es la garantía de "una notificación por evento" (no hace falta
una tabla aparte de eventos procesados). Los eventos sin regla o inválidos no se registran: solo se
confirman y se loguean.

### 4. Consumo de eventos (asincrónico)

Tarea en el lifespan, como las tareas periódicas de payments:

1. Al arrancar: `XGROUP CREATE <stream> notifications $ MKSTREAM` para cada stream con regla. Ignora
   `BUSYGROUP` si ya existe.
2. Bucle: `XREADGROUP GROUP notifications <consumidor> COUNT 10 BLOCK 5000 STREAMS ... >`. El
   consumidor es `<hostname>-<pid>`.
3. Por cada mensaje, en una transacción: parsear el envoltorio, buscar la regla e insertar la
   `Notificacion` pendiente. Si viola la unicidad de `event_id`, es un duplicado y se ignora. Después,
   `XACK`. Si la base falla, no se confirma y el mensaje se vuelve a entregar.
4. Cada 30 s: `XAUTOCLAIM <stream> notifications <consumidor> 60000 0` para los mensajes pendientes
   de otro consumidor por más de `NOTIFICATIONS_RECLAMO_SEGUNDOS` (60 por defecto).
5. Si Redis falla: backoff de 1 s a 30 s, sin terminar el proceso.

Streams con regla: `sales.cortesia`.

```mermaid
sequenceDiagram
    participant S as sales (Etapa II)
    participant R as Redis Streams
    participant C as notifications: consumidor
    participant DB as PostgreSQL (notifications)
    participant E as notifications: entrega
    participant I as identity
    participant M as Mailpit (SMTP)
    S->>R: XADD sales.cortesia (outbox de sales)
    C->>R: XREADGROUP notifications
    R-->>C: sales.cortesia.emitida v1
    C->>DB: INSERT notificacion pendiente (UNIQUE event_id)
    C->>R: XACK
    loop cada NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS
        E->>DB: SELECT pendiente FOR UPDATE SKIP LOCKED
        E->>I: GET /api/v1/usuarios/{user_id}/contacto (token de servicio)
        I-->>E: {email, nombre}
        E->>M: SMTP (plantilla cortesia-emitida)
        E->>DB: estado enviada / reintento con backoff / fallida
    end
```

### 5. Entrega (tarea periódica)

Cada `NOTIFICATIONS_INTERVALO_ENTREGA_SEGUNDOS` (10 por defecto), hasta un lote:

- Una transacción por notificación:
  `SELECT ... WHERE estado = 'pendiente' AND proximo_intento_en <= now() ORDER BY creada_en LIMIT 1 FOR UPDATE SKIP LOCKED`.
  Dos procesos nunca toman la misma fila, y una notificación lenta o fallida no frena a las demás,
  que van en su propia transacción.
- Resolver el destinatario con `DirectorioDeContactos`. El email se usa en el intento y no se guarda.
  Renderizar la plantilla y enviar con `CanalEmail`.
- **Éxito:** `enviada`, `enviada_en`, `intentos + 1`.
- **Falla transitoria** (timeout, 5xx, circuito abierto o error SMTP temporal): `intentos + 1`,
  `proximo_intento_en = now + base · 2^(intentos-1)` (base `NOTIFICATIONS_BACKOFF_SEGUNDOS`, 30 por
  defecto) y `ultimo_error`. Al llegar a `NOTIFICATIONS_MAX_INTENTOS` (6 por defecto), pasa a
  `fallida`.
- **Falla definitiva** (identity responde 404, plantilla o parámetros inválidos, o SMTP rechaza la
  dirección con 5xx): `fallida` sin reintentos.

Las llamadas de red ocurren con la fila bloqueada. Se acepta porque cada transacción toma una sola
fila con `SKIP LOCKED` y los timeouts son cortos (identity 2 s, SMTP 5 s), así que ningún otro
proceso espera ese bloqueo.

### 6. Envío directo (sincrónico)

`POST /api/v1/envios`. Rol: token de servicio con `notifications:send` (`require_service`).

- Request: header `Idempotency-Key` (requerido) y cuerpo
  `EnvioDirectoIn {plantilla: str, destinatario: {user_id: str, email: EmailStr}, parametros: dict[str, str]}`.
- **201:** `EnvioOut {envio_id, plantilla, user_id, estado: "enviada", enviada_en}`.
- **Errores:**
  - 400: falta `Idempotency-Key`;
  - 401: sin token;
  - 403: token de usuario o servicio sin el rol;
  - 409: la misma clave con otro cuerpo;
  - 422: la plantilla no admite envío directo, falta un parámetro o el email no es válido;
  - 503: el servidor de mail no aceptó o no respondió (el envío queda `fallida`).
- **El email viene en el pedido:** quien llama es identity, que es dueña del dato. Volver a pedírselo
  a identity sería circular.
- **Idempotencia:** `INSERT INTO idempotencia_envio ... ON CONFLICT DO NOTHING` y después
  `SELECT ... FOR UPDATE` de la fila, en la misma transacción que el envío:
  - el primer pedido conserva el bloqueo mientras envía (máximo 5 s);
  - un pedido simultáneo con la misma clave espera ese bloqueo y después lee la respuesta guardada
    (mismo `envio_id`), o 409 si el hash del cuerpo difiere.
- **Sin reintentos propios:** si el servidor de mail falla, responde 503 y identity le avisa a la
  persona que reintente, porque el envío lo pidió ella.
- **Secretos:** los parámetros que la plantilla declara secretos se guardan como `"[redactado]"`. La
  bitácora HTTP no guarda cuerpos.

```mermaid
sequenceDiagram
    participant P as Persona
    participant I as identity (change aparte)
    participant N as notifications
    participant DB as PostgreSQL (notifications)
    participant M as Mailpit (SMTP)
    P->>I: "completar registro" con su email
    I->>I: genera el link de un solo uso
    I->>N: POST /api/v1/envios (token servicio, Idempotency-Key)
    N->>DB: idempotencia_envio (INSERT ON CONFLICT + FOR UPDATE)
    N->>M: SMTP completar-registro (con el link)
    alt aceptado
        N->>DB: notificacion enviada (link redactado)
        N-->>I: 201 {envio_id, estado: enviada}
        I-->>P: "te mandamos un mail"
    else servidor de mail caído
        N->>DB: notificacion fallida
        N-->>I: 503
        I-->>P: "no pudimos enviar el mail, probá en unos minutos"
    end
```

### 7. Contratos con otros servicios

| Contrato | Dirección | Tipo | Definido por | Si falla |
|---|---|---|---|---|
| `sales.cortesia.emitida` v1 en el stream `sales.cortesia` | sales → notifications | async (Redis Streams, outbox de sales) | este change (lo cumple sales en la Etapa II) | notifications caído: los mensajes esperan en el stream y se procesan al volver |
| `GET /api/v1/usuarios/{user_id}/contacto` | notifications → identity | sync, token de servicio del cliente `notifications`, rol `identity:contact_reader` | este change lo consume; lo implementa el change de identity | timeout 2 s, reintento `tenacity` (lectura idempotente), circuit breaker; la notificación queda pendiente y se reintenta con backoff |
| `POST /api/v1/envios` | identity → notifications | sync, token de servicio con `notifications:send` | este change | identity informa "reintentá en unos minutos" |

- **Payload de `sales.cortesia.emitida` v1:** envoltorio estándar más
  `data: {entrada_id, evento_id, evento_nombre, inicio_evento (ISO 8601), user_id, owner_id}`. Lleva
  el nombre y la fecha del evento como snapshot, para no consultar a catalog.
- **Respuesta de contacto:** `200 {user_id, email, nombre, registro_pendiente}`, `404` si el usuario
  no existe, y `401`/`403` sin token de servicio o sin el rol.
- **Enlace de registro** en `cortesia-emitida`: `${AUTH_IDENTITY_UI_URL}/completar-registro`. La
  página la implementa el change de identity.

### 8. API de consulta para el admin

- `GET /api/v1/envios?estado=&plantilla=&user_id=&limite=50&desde=<cursor>`, rol `admin`:
  `200 {items: [EnvioOut], siguiente: cursor | null}`, ordenado por `creada_en` descendente; `401` y
  `403`.
- `GET /api/v1/envios/{envio_id}`, rol `admin`: `200 EnvioDetalleOut` (origen, parámetros no
  secretos, intentos, último error y fechas), `404`, `401` y `403`.
- Página Reflex `/envios` (admin): tabla con filtro por estado, que usa los mismos casos de uso.

### 9. Resiliencia y caché

- **identity:** `httpx` con timeout de 2 s, `tenacity` con 2 reintentos solo en el GET y
  `pybreaker` (5 fallas lo abren 30 s) con estado en Redis bajo `notifications:breaker:identity`.
  Token con `ServiceTokenProvider` (cliente `notifications`).
- **SMTP:** `smtplib` de la biblioteca estándar en un hilo, con timeout de 5 s, y `pybreaker` bajo
  `notifications:breaker:smtp`. No se reintenta en el momento: los reintentos son los del backoff de
  la entrega (sec. 5).
- **Caché:** ninguna. El email se pide en cada entrega porque tiene que ser el vigente (requisito de
  delivery). Las plantillas son código y no se cachean aparte.

### 10. Docker Compose

- **`mailpit`:** imagen `axllent/mailpit:v1.33.1`; SMTP en `mailpit:1025`, solo en la red interna;
  bandeja web en `http://localhost:8025`; healthcheck sobre `/readyz`. Sin volumen, porque los mails
  de desarrollo no se conservan.
- **`notifications`:** puertos `3005` y `8005`; `DATABASE_URL` propia; `REDIS_URL`; `AUTH_*` (JWKS
  de identity); `NOTIFICATIONS_SMTP_HOST=mailpit`, `NOTIFICATIONS_SMTP_PORT=1025`;
  `NOTIFICATIONS_REMITENTE="tiketeAR <no-responder@tiketear.local>"`;
  `NOTIFICATIONS_IDENTITY_URL=http://identity:8001`; `AUTH_TOKEN_URL`, `SERVICE_CLIENT_ID=notifications`
  y su secreto; intervalos, backoff y máximo de intentos. Healthcheck sobre `/health/ready`;
  `depends_on` de `db-init`, `db` y `redis` (no de `mailpit` ni de identity: arranca aunque falten y
  los reintentos cubren la espera).
- **`db-init`:** `notifications` en `SERVICES` y `NOTIFICATIONS_DB_PASSWORD`.
- **identity:** `SERVICE_CLIENTS` suma `notifications` (rol `identity:contact_reader`) e `identity`
  (rol `notifications:send`, que usará identity), con secretos de desarrollo por defecto.
- **Datos demo:** ninguno. El README explica cómo enviar un mail de prueba por `POST /api/v1/envios`
  con el cliente `identity` y verlo en Mailpit.

### 11. Testing

Seams acordados en la spec de `.scratch/`:

- **Borde de notifications:** tests de integración con PostgreSQL y Redis en contenedores. Publican
  eventos reales en el stream o llaman a la API servida, y verifican los mails capturados por un fake
  de `CanalEmail` y el registro. identity se reemplaza por un fake HTTP (transporte de `httpx`).
- **Unitarios de dominio:** transiciones de `Notificacion`, reglas, renderizado de plantillas y
  redacción de secretos.
- El seam de identity (`user_id` → email) es del change de identity.

## Risks / Trade-offs

- **[Mail duplicado si SMTP acepta pero la base no confirma]** → La entrega es "al menos una vez". Se
  minimiza confirmando enseguida después del envío; en un aviso transaccional, un duplicado ocasional
  es aceptable. El riesgo queda documentado.
- **[Sin productores reales en la Etapa I]** → El flujo por eventos queda probado con fakes. En Docker,
  un evento de cortesía cargado a mano termina en `fallida` hasta que exista el endpoint de identity.
  El README lo aclara y muestra el envío directo, que sí funciona de punta a punta.
- **[El contrato de `sales.cortesia.emitida` se define antes que su productor]** → Se fija como v1
  acá y el change de cortesías de sales lo toma como requisito. Cualquier cambio será una v2 con su
  regla.
- **[Un cliente `identity` en `SERVICE_CLIENTS` antes de que identity lo use]** → Solo da el rol
  `notifications:send`, que no expone datos. Sirve para la verificación manual. Si al final identity
  emite su propio token sin pasar por client credentials, se quita en ese change.
- **[Llamadas de red con una fila bloqueada]** → Acotadas por `SKIP LOCKED` y timeouts cortos (sec. 5).
- **[Pull lento de la imagen de Mailpit]** → Es una imagen chica, fijada por versión.

## Migration Plan

1. Rama `feature/notifications/etapa1-notifications-service` desde `service/notifications`. Esa rama
   no existe todavía: se crea desde `dev` (que ya tiene lint, skills y la regla de ramas).
2. Implementar según `tasks.md`; PR → `service/notifications` → `dev`.
3. **Rollback:** revertir el merge. Ningún servicio depende de notifications todavía; se quitan los
   contenedores y las variables, y los clientes de servicio agregados a identity quedan sin uso.

## Open Questions

- El nombre final del rol de identity (`identity:contact_reader`) y la ruta de la página de completar
  registro los confirma el change de identity. Si cambian, solo se ajustan la configuración y la URL
  del enlace, no este diseño.
