# Design

## Context

- `etapa1-platform-base` (archivado) dejó el workspace uv, el compose con PostgreSQL y Redis, y
  `ticketera-logging`. `RequestLogMiddleware` ya tiene un punto de enganche: un `Authenticator`
  recibe los headers (en minúsculas) y devuelve un `AuthResult` (`anonymous`, `authenticated`
  con `user_id` o `rejected`). Hoy un rechazo es siempre 401, y el endpoint no tiene forma de
  leer el resultado.
- Todavía no hay microservicios. `identity` (`etapa1-identity-auth`) va a emitir los tokens e
  implementar el contrato de la sección 7. Este change no depende de que identity exista.
- **Microservicios / bounded contexts afectados:** ninguno de negocio. No se crean agregados ni
  eventos de dominio. Los componentes son el paquete `ticketera-auth` y una extensión
  compatible de `ticketera-logging`.
- Requisitos: ver las specs `platform/service-auth` y el delta de `platform/http-request-log`.
- Motivación y alcance: ver proposal.md.

## Goals / Non-Goals

**Goals:**
- Que un servicio quede protegido con tres pasos:
  - montar `RequestLogMiddleware(app, authenticator=JwtAuthenticator(...))`;
  - usar `Depends(current_user)` / `Depends(require_roles("admin"))` en sus endpoints;
  - llamar a `resolve_page_session(...)` en el `on_load` de sus páginas protegidas.
- Que el núcleo no dependa de Reflex: se testea sin levantar ninguna app Reflex, igual que
  `ticketera-logging`.
- Una sola validación del token por request.

**Non-Goals:**
- Emitir tokens, el login, el refresh, la rotación de refresh tokens y la validación de `next`:
  son de identity.
- Revocación inmediata de access tokens (por ejemplo, una lista de `jti` revocados): la ventana
  de revocación de 15 minutos está aceptada.
- Autenticación de los eventos de Reflex que viajan por websocket más allá del `on_load` de
  cada página. Los event handlers que modifican datos vuelven a pedir la sesión con el mismo
  helper.
- Tokens entre servicios con identidad propia (service accounts). Por ahora una llamada entre
  servicios propaga el token del usuario. Si hace falta algo más, irá en otro change.
- Rotación de la clave de firma. El soporte de `kid` y la nueva consulta del JWKS ante un `kid`
  desconocido la dejan preparada, pero no se prueba un flujo de rotación.

## Decisions

### 1. Paquete `packages/ticketera-auth` y sus dependencias

Módulo `ticketera_auth`, miembro del workspace, con `requires-python = ">=3.12,<3.13"`.

| Dependencia | Para qué |
|---|---|
| `pyjwt[crypto]` | Decodificar y verificar RS256 y construir claves a partir de un JWK (`jwt.PyJWK`). |
| `httpx` | Obtener el JWKS de forma async, con timeout. |
| `fastapi` | Las dependencias `current_user` / `require_roles`. Reflex ya la trae, así que no suma peso a los servicios. |
| `ticketera-logging` (workspace) | `AuthResult`, `Authenticator` y `get_logger`. |

No depende de Reflex. Para las páginas, el paquete decide qué hacer y devuelve el resultado; el
servicio hace el `rx.redirect` (decisión 6).

- **Alternativa: `PyJWKClient` de PyJWT.** Usa `urllib` en forma síncrona y bloquearía el
  event loop. Además, no permite usar claves vencidas cuando identity no responde ni deduplicar
  consultas concurrentes. Se descarta: el caché se implementa en el paquete.
- **Alternativa: `authlib` / `joserfc`.** Son más completas (JWE, OAuth), pero acá no hace falta
  nada de eso. PyJWT es la librería más conocida y alcanza.

Estructura:

```
packages/ticketera-auth/src/ticketera_auth/
  __init__.py      # API pública
  config.py        # AuthConfig + load_config() desde variables de entorno
  principal.py     # Principal(user_id, roles, jti, source), TokenSource(HEADER|COOKIE)
  keys.py          # JwksKeyProvider (httpx + caché + single-flight), StaticKeyProvider
  validation.py    # TokenValidator: extraer token, validar, motivo de rechazo
  middleware.py    # JwtAuthenticator (implementa el Authenticator de ticketera-logging)
  fastapi.py       # current_user, optional_user, require_roles
  pages.py         # resolve_page_session -> PageSession (Allow | Redirect | Forbidden)
  testing.py       # generate_keypair, issue_token, StaticKeyProvider para tests
```

### 2. Extensión de `ticketera-logging` (compatible)

Implementa el delta de `platform/http-request-log`:

- `AuthResult` suma dos campos con default:
  - `status_code: int = 401`;
  - `principal: object | None = None`, que son los datos adjuntos.
- `AuthResult.rejected(detail, status_code=401)`.
- `AuthResult.authenticated(user_id, principal=None)`.
- `RequestLogMiddleware` guarda el `AuthResult` en `scope["state"]["auth"]`. Para eso hace
  `scope.setdefault("state", {})`, que es lo mismo que lee `request.state` de Starlette. También
  guarda el resultado de los requests anónimos.
- `_reject` usa `auth.status_code` y agrega `WWW-Authenticate: Bearer` solo si es 401.
- `get_auth_result(scope_or_request)` lee el resultado, y devuelve un resultado anónimo si no
  hay ninguno.

Los tests actuales de `test_middleware.py` siguen pasando sin cambios, y se agregan tests para
el código 503 y para la lectura desde el endpoint.

- **Alternativa: validar el token de nuevo en la dependencia de FastAPI.** Se descarta: son dos
  validaciones por request y la bitácora podría registrar `authenticated` mientras la dependencia
  rechaza el request.
- **Alternativa: devolver 500 (lanzar una excepción) cuando no hay claves.** Se descarta: un
  error de un servicio del que depende no es un bug del servicio, y 503 le indica al cliente que
  puede reintentar.

### 3. Validación del token

`TokenValidator.validate(token) -> Principal | Rejection(reason)`:

1. Lee el header JWT sin verificarlo. Si `alg != "RS256"` o falta el `kid`, rechaza con el
   motivo `invalid`.
2. Obtiene la clave por `kid` del proveedor de claves (decisión 4).
3. Llama a `jwt.decode(token, key, algorithms=["RS256"], issuer=cfg.issuer, leeway=30,
   options={"require": ["sub", "roles", "iat", "exp", "jti"]})`.
4. Verifica que `roles` sea una lista de strings.
5. Devuelve `Principal(user_id=sub, roles=frozenset(roles), jti, source)`.

Motivos de rechazo: `expired`, `invalid`, `keys_unavailable` y `origin_not_allowed`. Son los
que se loguean. El token, o cualquier parte de él, nunca se loguea ni aparece en el `detail`.

**Fuente del token** (`extract_token(headers)`):
- Si hay header `authorization`, debe tener la forma `Bearer <token>`. Si no la tiene, el
  request se rechaza con `invalid`, y la cookie no se consulta.
- Si no hay header, se busca `access_token` en el header `cookie`, parseado con
  `http.cookies.SimpleCookie`.
- Si no hay ninguno de los dos, el request es anónimo.

### 4. Claves: caché en memoria con single-flight y claves vencidas

`JwksKeyProvider` mantiene `{kid: PyJWK}`, el momento de la última consulta exitosa y el de la
última consulta, haya salido bien o no.

| Dato | Dónde | TTL | Invalidación |
|---|---|---|---|
| Claves públicas de identity (JWKS) | En memoria, por proceso | `AUTH_JWKS_TTL_SECONDS` (por defecto 300 s) | Por TTL, o al recibir un `kid` desconocido (respetando el intervalo mínimo) |

Reglas para obtener una clave:

```
get_key(kid):
  if kid in cache and cache fresca:            -> clave
  if puede_consultar():                        # ultima consulta hace >= AUTH_JWKS_MIN_INTERVAL (30 s)
                                               # o cache vencida por TTL
      async with lock:                         # single-flight: un solo fetch concurrente
          if otro request ya refresco:  usar resultado
          else: fetch JWKS (timeout 2 s, 2 reintentos con backoff 0.2 s / 0.4 s)
  if kid in cache (aunque este vencida):       -> clave         # degradacion: claves stale
  if cache vacia y el fetch fallo:             -> KeysUnavailable  (503)
  else:                                        -> kid desconocido (401 invalid)
```

- El **lock** (`asyncio.Lock`) más volver a revisar el caché después de tomarlo hace que N
  requests concurrentes generen una sola consulta.
- El **intervalo mínimo** entre consultas cumple dos funciones:
  - Frena el abuso con `kid` inventados.
  - Actúa como circuit breaker simple: después de una falla, no se vuelve a consultar hasta que
    pasa el intervalo, así que identity caído no agrega 2 segundos a cada request.
- El GET del JWKS es idempotente, así que reintentarlo es seguro. Cada consulta propaga
  `X-Request-ID` con `outgoing_headers()` de `ticketera-logging`.

- **Alternativa: guardar las claves en Redis, compartidas entre procesos.** Se descarta. El
  config indica caché en memoria para la clave pública, porque es un dato chico y casi
  inmutable. Además, Redis pasaría a ser un punto de falla de la autenticación.

### 5. Autorización en endpoints (FastAPI)

| Dependencia | Sin token | Token válido sin el rol | Token válido con el rol |
|---|---|---|---|
| `optional_user` | `None` | `Principal` | `Principal` |
| `current_user` | 401 | `Principal` | `Principal` |
| `require_roles(*roles)` | 401 | 403 | `Principal` |

Las dependencias leen el `Principal` con `get_auth_result(request)`, sin volver a validar el
token. Los errores 401 y 403 se declaran en `responses=` para que figuren en OpenAPI; el paquete
exporta `AUTH_RESPONSES` para reutilizarlos.

**Control de origen:** `current_user` y `require_roles` lo aplican cuando el método es
`POST`, `PUT`, `PATCH` o `DELETE` y `principal.source == COOKIE`. Si el request trae `Origin` y
no está en `AUTH_ALLOWED_ORIGINS`, responden 403 con el motivo `origin_not_allowed`. Si no trae
`Origin`, el control no se aplica.

Se hace en la dependencia, y no en el middleware, porque el `Authenticator` solo recibe los
headers, no el método. Un endpoint que no usa estas dependencias no actúa en nombre del usuario,
así que no tiene nada que proteger. La primera defensa sigue siendo `SameSite=Lax`, que no envía
la cookie en un `POST` desde otro sitio; el control de origen es una segunda capa. Entre puertos
de `localhost` el sitio es el mismo, así que la lista de orígenes permitidos es la que separa lo
que es de la Ticketera de lo que no.

### 6. Páginas Reflex: la decisión en el paquete, la redirección en el servicio

Las páginas Reflex se sirven desde el frontend (`:300N`), y sus event handlers corren por
websocket, por fuera de `RequestLogMiddleware`. El handshake del websocket envía las cookies del
host, porque las cookies no distinguen puertos. Por eso un `on_load` puede leer
`self.router.headers.cookie`.

```python
# En el servicio (ejemplo ilustrativo, no es código del paquete)
class MisEventosState(rx.State):
    async def on_load(self):
        session = await resolve_page_session(
            cookie_header=self.router.headers.cookie,
            page_url=self.router.page.full_raw_path,   # URL completa de la página
            required_roles=("event_owner",),
        )
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        self.forbidden = session.forbidden
        ...
```

Así decide `resolve_page_session`:

```
access_token valido?
  si -> tiene algun rol requerido (o no se exigen)?  si -> Allow(principal)
                                                      no -> Forbidden
  no -> page_url tiene auth_refreshed=1?
          si -> Redirect(<identity_ui>/login?next=<page_url sin auth_refreshed>)
          no -> Redirect(<identity_public>/api/v1/auth/refresh?next=<page_url>)
```

Si las claves no están disponibles, la página no redirige, para no entrar en un bucle con
identity caído: devuelve `Unavailable`, y el servicio muestra un aviso.

Secuencia de una renovación exitosa:

```
Navegador            catalog UI (:3002)          identity API (:8001)
   |  GET /mis-eventos      |                             |
   |----------------------->| on_load: access vencido     |
   |<-- redirect -----------|                             |
   |  GET /api/v1/auth/refresh?next=http://localhost:3002/mis-eventos
   |----------------------------------------------------->| valida refresh (cookie Path=/api/v1/auth)
   |                        |                             | rota refresh, emite access
   |<-- 302 Set-Cookie access_token, refresh_token -------|
   |    Location: http://localhost:3002/mis-eventos?auth_refreshed=1
   |  GET /mis-eventos?auth_refreshed=1                   |
   |----------------------->| on_load: access valido -> Allow
```

- **Alternativa: un helper que dependa de Reflex y devuelva `rx.redirect` directamente.** Se
  descarta por ahora: obligaría a instalar Reflex en el paquete y a levantar estado de Reflex en
  los tests. El servicio tiene que escribir una línea más.

### 7. Contrato con identity

Este change fija el contrato. Identity lo implementa en `etapa1-identity-auth` y lo verifica con
sus tests.

| Elemento | Valor |
|---|---|
| Cookie del access token | `access_token`; `HttpOnly`, `SameSite=Lax`, `Path=/`; `Secure` fuera de desarrollo |
| Cookie del refresh token | `refresh_token`; `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth` |
| Algoritmo | RS256, con `kid` en el header |
| Claims | `sub` (user_id, string), `roles` (lista de strings), `iat`, `exp`, `iss` (= `AUTH_ISSUER`), `jti` |
| JWKS | `GET /api/v1/auth/jwks` → `{"keys": [{"kty": "RSA", "kid", "use": "sig", "alg": "RS256", "n", "e"}]}`; público, sin auth |
| Renovación | `GET /api/v1/auth/refresh?next=<url>` → 302 a `next` con `auth_refreshed=1` agregado, o 302 al login de la UI si no hay un refresh válido |
| Login (UI) | `GET <identity_ui>/login?next=<url>` |

Interacción con identity: **sincrónica** (HTTP GET del JWKS) y solo cuando el caché lo
necesita. Si identity falla, se aplica la decisión 4: se siguen usando las claves vencidas, y
sin claves se responde 503. Los requests anónimos no se ven afectados.

### 8. Configuración

`load_config()` lee las variables al arrancar y falla con un mensaje que nombra la variable si
un valor es inválido.

| Variable | Por defecto (compose local) |
|---|---|
| `AUTH_ISSUER` | `identity` |
| `AUTH_JWKS_URL` | `http://identity:8001/api/v1/auth/jwks` |
| `AUTH_JWKS_TTL_SECONDS` | `300` |
| `AUTH_JWKS_MIN_INTERVAL_SECONDS` | `30` |
| `AUTH_JWKS_TIMEOUT_SECONDS` | `2` |
| `AUTH_IDENTITY_PUBLIC_URL` | `http://localhost:8001` (redirección a refresh, desde el navegador) |
| `AUTH_IDENTITY_UI_URL` | `http://localhost:3001` (login) |
| `AUTH_ALLOWED_ORIGINS` | `http://localhost:3001,http://localhost:3002,...,http://localhost:3009` |

`AUTH_JWKS_URL` usa el nombre del contenedor, porque la consulta se hace de servicio a servicio.
Las URLs públicas usan `localhost`, porque las sigue el navegador.

### 9. Utilidades de test

`ticketera_auth.testing`:
- `generate_keypair(kid="test")` devuelve una clave privada y un JWK público.
- `issue_token(private_key, *, sub, roles, ttl=..., iss=..., kid=..., **overrides)` permite
  tokens vencidos, sin claims o firmados con otra clave.
- `StaticKeyProvider(jwks)` sirve claves fijas sin hacer requests de red.

Los servicios configuran `JwtAuthenticator(key_provider=StaticKeyProvider(...))` en sus tests.

### Docker Compose

Este change no agrega contenedores, puertos ni datos demo. Las variables `AUTH_*` tienen valores
por defecto que funcionan con el compose. Cada servicio las va a recibir cuando se agregue su
contenedor, empezando por identity.

## Risks / Trade-offs

- **[Revocación con demora de hasta 15 minutos]** → Es una decisión aceptada en la exploración.
  Desactivar un usuario revoca sus refresh tokens al momento, en identity.
- **[Bucle de redirección si el navegador no guarda las cookies]** → La guarda
  `auth_refreshed=1` corta el bucle en el segundo intento y manda al login.
- **[Claves vencidas aceptan tokens después de una rotación de emergencia de la clave]** →
  Solo pasa mientras identity está caído. Los tokens duran 15 minutos como máximo. En la
  Etapa I no hay rotación de claves.
- **[`localhost` en distintos puertos es el mismo sitio, y `SameSite` no los separa]** → La
  lista de orígenes permitidos solo incluye los puertos de la Ticketera, y en producción hay un
  dominio propio.
- **[Un event handler de Reflex que modifica datos podría no revisar la sesión]** → La
  convención es llamar a `resolve_page_session` también en esos handlers. El template de
  servicio y los reviews tienen que verificarlo, y los tests de cada servicio cubren al menos un
  handler protegido.
- **[Diferencia de reloj entre contenedores]** → Hay 30 segundos de tolerancia. Todos los
  contenedores comparten el reloj del host.

## Migration Plan

1. Integrar este change en `service/platform`: extensión de `ticketera-logging`, nuevo
   `ticketera-auth` y `uv.lock`.
2. Identity lo usa desde `service/identity`.
3. **Rollback:** revertir el merge. La extensión de `ticketera-logging` es compatible, así que
   revertirla no afecta a nadie mientras ningún servicio use `ticketera-auth`.
