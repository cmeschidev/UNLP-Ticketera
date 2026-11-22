# Design

## Context

- `ticketera-auth` hoy:
  - `TokenValidator.validate` devuelve `Principal(user_id, roles, jti, source)`;
  - `current_user` y `require_roles(*roles)` son las dependencias de FastAPI;
  - `resolve_page_session` resuelve las páginas a partir de la cookie;
  - `JwksKeyProvider` ya resuelve un caché con un solo pedido concurrente y un intervalo mínimo
    entre fallos, igual que el que necesita el cliente de tokens.
- Los tokens de servicio (de `etapa1-identity-service-clients`) traen `token_use: "service"` y
  `sub` `svc:<client_id>`; los de usuario no traen `token_use`.
- `httpx` es el cliente HTTP entre servicios definido para el proyecto.

## Goals / Non-Goals

**Goals:**
- Una sola implementación del lado entrante (clasificar y autorizar por tipo de token) y del lado
  saliente (obtener, cachear y adjuntar el token), reutilizada por todos los servicios.
- Que ningún endpoint ni página de usuario existente acepte un token de servicio, sin tocar el
  código de los servicios.

**Non-Goals:**
- Circuit breaker y reintentos de las llamadas entre servicios: los decide cada caso de uso (por
  ejemplo, payments con sus gateways). Este cliente solo resuelve el token.
- Propagación del `X-Request-ID`: ya la resuelve `ticketera-logging`.
- Caché del token compartido entre réplicas (Redis): cada proceso cachea el suyo, porque un pedido
  cada pocos minutos por proceso es despreciable.

## Decisions

### Tipo de token en `Principal`

Se agrega `Principal.kind: PrincipalKind` (`USUARIO` | `SERVICIO`), con propiedad `is_service`.
`TokenValidator` lo calcula de `token_use` y rechaza con `INVALID` un valor desconocido o un token
de servicio que llega por cookie (`source == COOKIE`).

Rechazarlo en el validador y no en cada dependencia cubre de una vez la API, el middleware de la
bitácora y las páginas: `resolve_page_session` recibe un rechazo y aplica el flujo de sesión
inválida que ya tiene.

### Dependencias de FastAPI

| Dependencia | Acepta | Anónimo | Tipo incorrecto | Sin rol |
|---|---|---|---|---|
| `current_user` (existente) | usuario | 401 | 403 | — |
| `require_roles(*roles)` (existente) | usuario | 401 | 403 | 403 |
| `require_roles(*roles, servicios=True)` | usuario o servicio | 401 | — | 403 |
| `require_service(*roles)` (nueva) | servicio | 401 | 403 | 403 |

Se eligió que el default de las dependencias existentes rechace servicios, en lugar de un opt-out
por endpoint: un endpoint nuevo queda cerrado a servicios salvo que lo declare. El 403 (y no 401)
indica que el token es válido pero no sirve para ese endpoint, y evita que el cliente de tokens
entre a renovar y reintentar.

`require_service` se apoya en una dependencia `current_principal` que acepta ambos tipos y devuelve
el `Principal` crudo, sin la restricción de `current_user`.

### Cliente de tokens salientes

Módulo `ticketera_auth.service_client`:

```
ServiceClientConfig     client_id, client_secret, token_url, timeout (5 s), renovar_al (0.8),
                        intervalo_tras_fallo (5 s); se carga de SERVICE_CLIENT_ID,
                        SERVICE_CLIENT_SECRET, AUTH_TOKEN_URL (default
                        http://identity:8001/api/v1/oauth/token)
ServiceTokenProvider    async get_token() -> str ; invalidate(token)
                        caché en memoria + asyncio.Lock (un solo pedido concurrente)
ServiceAuth(httpx.Auth) auth_flow asíncrono: adjunta el Bearer; si la respuesta es 401,
                        invalidate() + un reintento
ServiceTokenUnavailable excepción del pedido fallido (timeout, red, 4xx/5xx de identity)
```

Secuencia de un request saliente con token vencido y llamadas simultáneas:

```
 tarea A          tarea B          ServiceTokenProvider            identity          destino
    | get_token()    |                     |                           |                 |
    |--------------->|-------------------->| lock: sin token vigente   |                 |
    |                | get_token() espera  |-- POST /oauth/token ----->|                 |
    |                |                     |<-- 200 {access_token} ----|                 |
    |<---------------+---------------------| guarda token, exp        |                 |
    |                |<--------------------| (B reutiliza el mismo)    |                 |
    |-- GET con Bearer ----------------------------------------------------------------->|
    |<-------------------------------------------------------------------------- 200 ----|
```

`invalidate(token)` borra el token solo si sigue siendo el cacheado, para que una tarea que recibió
un 401 tarde no descarte el token nuevo que obtuvo otra.

`ServiceAuth` usa `requires_response_body = False` y el `async_auth_flow` de httpx. El reintento
tras un 401 es seguro aunque el request no sea idempotente: el destino rechazó el token antes de
ejecutar el endpoint, como exige el spec existente ("Endpoint que requiere autenticación").

Las credenciales se mandan por HTTP Basic, que es el método recomendado por RFC 6749 y evita que
el secreto quede en el cuerpo.

### Comportamiento cuando identity falla

Se lanza `ServiceTokenUnavailable`. El request no sale sin token y no se reintenta dentro del
cliente; el caso de uso que llamaba decide qué hacer (por ejemplo, responder 503). Tras un fallo,
durante `intervalo_tras_fallo` las llamadas fallan sin contactar a identity, el mismo patrón que
`JwksKeyProvider._can_fetch`.

### Testing

`ticketera_auth.testing` agrega:
- `issue_service_token(keypair, client_id, roles, ttl)`;
- `fake_token_endpoint(keypair)`, un `httpx.MockTransport` que responde como identity y cuenta
  los pedidos, para probar caché, concurrencia y reintentos sin red.

### Docker compose

No hay contenedores nuevos ni cambios de puertos. Las variables se agregan al servicio que hace
llamadas salientes, en su propio change (payments en `etapa1-payments-core`).

## Risks / Trade-offs

- [Un servicio podría estar usando `current_user` para algo que debería aceptar servicios] → Hoy
  ningún servicio recibe tokens de servicio, y la suite de cada servicio se corre en este change.
- [Reloj del servicio adelantado respecto de identity] → Se calcula el vencimiento con
  `expires_in` desde la recepción, no con el `exp` del token, y se renueva al 80%.
- [identity caído impide toda llamada interna una vez vencido el token] → Es el comportamiento
  esperado (sin identidad no hay autorización). Cada caso de uso declara su comportamiento
  degradado y la vigencia de 5 minutos absorbe caídas cortas.

## Migration Plan

1. Publicar el paquete en el workspace (`uv sync`); los servicios toman la versión nueva al
   reconstruir.
2. Correr la suite de todos los servicios para confirmar que ningún endpoint depende de aceptar
   tokens de servicio.
3. Rollback: revertir el merge; ningún dato persistido depende de este change.
