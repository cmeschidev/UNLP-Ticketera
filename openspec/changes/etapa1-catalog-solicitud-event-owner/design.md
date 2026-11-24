# Design

## Context

- Catalog no llama a otros servicios con token de servicio ni consume eventos: tiene API, páginas y un
  repositorio de eventos. Su `lifespan` no lanza tareas.
- Identity ofrece `/api/v1/role-requests` (crear o reenviar es idempotente por usuario y rol) y publica en
  `identity:events:solicitud_rol` con la referencia que mandó el servicio. El cliente `catalog` ya está
  habilitado para `event_owner`.
- `ticketera-auth` da el token de servicio; sales y notifications tienen los patrones de cliente resiliente,
  tareas periódicas y consumidor de Redis Streams.
- El contrato completo está en `openspec/specs/identity/role-requests`; los motivos, en `proposal.md`.

## Goals / Non-Goals

**Goals:**
- Que el pedido del usuario nunca dependa de que identity o Redis respondan en ese momento.
- Que las condiciones se puedan definir después sin tocar la entrega, el consumidor ni la API de consulta.

**Non-Goals:**
- Definir condiciones, pedir datos o guardarlos.
- Retirar un trámite, dar de baja el rol o decidir desde catalog.

## Decisions

### D1. Agregado `TramiteOrganizador`

| Campo | Tipo | Notas |
|---|---|---|
| `id` | `varchar(36)` | UUID4; es la referencia de la solicitud en identity |
| `user_id` | `varchar(64)` | `sub` del token, sin clave foránea |
| `estado` | `varchar(12)` | `CHECK` con los seis valores |
| `solicitud_id` | `varchar(36)` nulo | id en identity, cuando se conoce |
| `creado_en`, `actualizado_en`, `decidido_en` | `timestamptz` | |
| `intentos`, `proximo_intento_en` | entero, `timestamptz` | entrega (D3) y consulta (D5) |

```mermaid
stateDiagram-v2
    [*] --> por_enviar: pedido
    por_enviar --> pendiente: identity la recibió
    por_enviar --> fallido: rechazo definitivo
    por_enviar --> aprobado: evento
    por_enviar --> rechazado: evento
    por_enviar --> cancelado: evento
    pendiente --> aprobado: evento o consulta
    pendiente --> rechazado: evento o consulta
    pendiente --> cancelado: evento o consulta
```

Índice único parcial sobre `user_id` con estado `por_enviar` o `pendiente`: es la garantía de un solo trámite
en curso, y la violación se traduce a 409. Toda transición es un `UPDATE ... WHERE id = :id AND estado IN
(...)`: gana la primera y las demás no hacen nada. No hace falta bloqueo ni versión.

Alternativa descartada: no guardar nada y consultar siempre a identity; el pedido fallaría con identity caída y
catalog no tendría dónde colgar los datos cuando defina las condiciones.

### D2. Condiciones como puerto del dominio

`CondicionesEventOwner.evaluar(user_id) -> Sequence[Motivo]`, con `Motivo(codigo, mensaje)`. `SolicitarRol` lo
llama antes de insertar y, con motivos, lanza `CondicionesIncumplidas` (409). La implementación de este change
devuelve una lista vacía. El change que defina las condiciones reemplaza esa implementación en el contenedor y
agrega sus datos y su formulario.

Alternativa descartada: definir acá los datos fiscales; qué se pide y cómo se valida es una decisión de catalog
que este change no toma.

### D3. Entrega a identity con una tarea

El caso de uso confirma el trámite `por_enviar` y la tarea `enviar_tramites` (cada 5 s) lo entrega. Reclama un
lote con `SELECT ... FOR UPDATE SKIP LOCKED` y `proximo_intento_en <= now()`, adelanta `proximo_intento_en` y
confirma antes de llamar, así no hay transacciones abiertas durante el HTTP ni dos procesos con el mismo trámite.

| Respuesta de identity | Efecto |
|---|---|
| 200, 201 | `pendiente`, si sigue `por_enviar`; guarda `solicitud_id` en cualquier caso |
| 404, 409, 422 | `fallido` |
| 401 | `ServiceAuth` renueva el token y reintenta una vez; después, como 5xx |
| 403 | sigue `por_enviar`, `log.error`: es un problema de configuración |
| 5xx, timeout, sin token, circuito abierto | sigue `por_enviar` |

Backoff de 5 s a 5 min según `intentos`. Timeout de 5 s, dos reintentos cortos con `tenacity` (crear es
idempotente) y un `pybreaker` en `catalog:breaker:identity`; los 4xx no cuentan como falla.

Alternativa descartada: llamar a identity dentro del request; obliga a resolver igual el reintento y demora al
usuario por un servicio que no necesita para aceptar el pedido.

### D4. Consumidor de decisiones

Grupo `catalog` sobre `identity:events:solicitud_rol`, creado desde `0` para no perder lo publicado antes del
primer arranque. Solo procesa versión 1 con `servicio = catalog` y `rol = event_owner`; el trámite se busca por
`referencia`. El `event_id` se guarda en `evento_procesado` en la misma transacción que el cambio, y el mensaje
se confirma (`XACK`) después. `SolicitudRolCreada` pasa `por_enviar` a `pendiente`.

Un mensaje inválido se registra y se confirma. Con la base caída no se confirma y se reintenta. Con Redis caído,
el consumidor espera con backoff y el servicio sigue.

Alternativa descartada: buscar por `solicitud_id`; el evento puede llegar antes que la respuesta HTTP.

### D5. Consulta de los que no tienen novedades

La tarea `consultar_tramites` (cada 60 s) toma los `pendiente` sin cambios en los últimos 10 minutos y pide
`GET /api/v1/role-requests/{solicitud_id}`. Aplica el estado con las mismas transiciones. Un trámite que pasó a
`pendiente` por evento toma su `solicitud_id` del propio evento. Un 404 deja el trámite como está y se registra
un error.

### D6. API

| Método y ruta | Rol | Request | Respuesta | Errores |
|---|---|---|---|---|
| `POST /api/v1/owner/application` | usuario autenticado | vacío (`extra="forbid"`) | 201 `TramiteOut` | 401, 403, 409, 422, 503 |
| `GET /api/v1/owner/application` | usuario autenticado | — | 200 `TramiteOut` | 401, 403, 404, 503 |
| `GET /api/v1/admin/owner-applications/{id}` | `admin`, `identity:admin`, `catalog:admin` | — | 200 `TramiteAdminOut` | 401, 403, 404, 503 |

- `TramiteOut`: `id`, `estado`, `creado_en`, `actualizado_en`, `decidido_en`. `TramiteAdminOut` suma `user_id`
  y `solicitud_id`.
- 409 de condiciones: `{"detail": "...", "motivos": [{"codigo", "mensaje"}]}`.
- Rutas y tags en inglés (`owner-applications`) y dominio en español, como en `etapa1-catalog-gestion-eventos`.
- `POST` no usa `Idempotency-Key`: repetirlo da 409 por el índice único y no crea nada.
- El 403 a un token de servicio, la validación y el control de origen son los de `ticketera-auth`.

```mermaid
sequenceDiagram
    participant U as Usuario
    participant C as catalog
    participant I as identity
    participant A as Administrador
    U->>C: POST /api/v1/owner/application
    C->>C: evalúa condiciones, inserta por_enviar
    C-->>U: 201 por_enviar
    C->>I: POST /api/v1/role-requests (token de servicio, referencia = id)
    I-->>C: 201 → pendiente
    A->>I: ve la solicitud
    A->>C: abre /admin/owner-applications/{id}
    A->>I: aprueba
    I--)C: SolicitudRolAprobada (Redis Streams)
    C->>C: aprobado
    U->>C: abre /owner/application y renueva la sesión
```

### D7. Interfaz

- `/owner/application`: usa el caso de uso directamente y vuelve a revisar la sesión en cada handler. Mientras el
  trámite está en curso, se actualiza al recargar. El link para renovar es el `refresh` de identity con `next`.
- `/admin/owner-applications/{id}`: solo lectura; el link a identity sale de `identity_ui_url`.
- El link de la solicitud se arma con `CATALOG_PUBLIC_UI_URL`, cuyo origen tiene que estar en
  `AUTH_ALLOWED_ORIGINS` de identity (ya está el 3002). Nunca con el host del request.
- Muestra el id del usuario y no su email, que es de identity; el administrador lo ve en la solicitud.

### Microservicios, contratos, roles y datos

- **Afectados:** solo catalog. Agregado nuevo `TramiteOrganizador`. Sin eventos propios.
- **Con identity:** saliente, crear y consultar solicitudes (sync, desde tareas); entrante, eventos (async). Con
  identity caída, los pedidos se aceptan y se envían después. Con Redis caído, la decisión llega por consulta.
- **Caché:** ninguna.
- **Concurrencia:** índice único parcial para los pedidos y `UPDATE` condicional para las transiciones.
- **docker-compose:** sin contenedores ni puertos nuevos. Catalog suma `SERVICE_CLIENT_ID`,
  `SERVICE_CLIENT_SECRET` (el mismo `SERVICE_CLIENT_CATALOG_SECRET` de identity), `AUTH_TOKEN_URL`,
  `IDENTITY_API_URL` y `CATALOG_PUBLIC_UI_URL`, con valores por defecto. No depende de que identity arranque
  antes. Sin datos demo: el cliente demo hace el trámite siguiendo el README.

## Risks / Trade-offs

- [Sin condiciones definidas, cualquier usuario puede pedir el rol] → un administrador decide cada pedido, y hay
  uno solo en curso por usuario.
- [Un usuario puede insistir después de un rechazo] → aceptado: los límites se definen con las condiciones.
- [Cambios simultáneos con `etapa1-catalog-gestion-eventos`] → sincronizar `service/catalog` antes de empezar y
  encadenar la migración sobre la última revisión; un test verifica que hay una sola cabeza.
- [Sesión sin el rol recién aprobado] → la página lo explica y ofrece renovarla; como máximo son 15 minutos.
- [Un administrador asigna el rol directamente con un trámite en curso] → identity aprueba la solicitud y el
  evento lo refleja; si todavía no se envió, queda `fallido` y el usuario ya tiene el rol.

## Migration Plan

1. `etapa1-identity-solicitudes-roles` en `dev` y `service/catalog` sincronizado.
2. Desplegar catalog: la migración crea `tramite_organizador` y `evento_procesado`.
3. Vuelta atrás: ver "Rollback" en `proposal.md`.
