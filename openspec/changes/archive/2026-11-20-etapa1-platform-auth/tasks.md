# Tasks

Microservicio: `platform` (infraestructura compartida, Etapa I). No tiene capas DDD; las tareas
se agrupan por paquete y componente. Branch: `feature/platform/etapa1-platform-auth`, desde
`service/platform` (con `etapa1-platform-base` ya integrado).

## 1. `ticketera-logging`: resultado de la autenticación y código de rechazo

- [x] 1.1 Agregar a `AuthResult` los campos `status_code` (401 por defecto) y `principal` (`None` por defecto), y los parámetros correspondientes en `rejected()` y `authenticated()`; verificar que los tests existentes de `tests/unit/test_middleware.py` pasan sin cambios
- [x] 1.2 Hacer que `RequestLogMiddleware` guarde el `AuthResult` en `scope["state"]["auth"]` (también para los anónimos), que `_reject` use `auth.status_code` y que agregue `WWW-Authenticate: Bearer` solo con 401. Agregar `get_auth_result(scope_or_request)` y exportarlo. Escribir tests unitarios: rechazo con 503 sin `WWW-Authenticate` y con `status_code=503`/`auth=rejected` en la bitácora, rechazo sin código que da 401, endpoint que lee el `principal` adjunto con el mecanismo ejecutado una sola vez, y endpoint anónimo que lee un resultado anónimo; verificar con `uv run pytest tests/unit` en el paquete
- [x] 1.3 Documentar en `packages/ticketera-logging/README.md` el código de rechazo y `get_auth_result`; verificar que el ejemplo del README coincide con la API exportada en `__init__.py`

## 2. `ticketera-auth`: paquete y configuración

- [x] 2.1 Crear `packages/ticketera-auth/` (layout `src/`, módulo `ticketera_auth`, dependencias `pyjwt[crypto]`, `httpx`, `fastapi` y `ticketera-logging` del workspace, marcador `integration`, `asyncio_mode = "auto"`) con `tests/unit/` y `tests/integration/`; verificar que `uv sync --all-packages` lo instala, que `uv run python -c "import ticketera_auth"` funciona y que `uv.lock` se actualizó
- [x] 2.2 Implementar `AuthConfig` y `load_config()` con las variables `AUTH_*` y sus valores por defecto (design, decisión 8), fallando con un mensaje que nombra la variable si un valor es inválido. Escribir tests unitarios de los valores por defecto sin variables definidas, del override por variable, de `AUTH_JWKS_TTL_SECONDS=abc` y del parseo de `AUTH_ALLOWED_ORIGINS`; verificar con `uv run pytest tests/unit`

## 3. `ticketera-auth`: utilidades de test y validación del token

- [x] 3.1 Implementar `ticketera_auth.testing` (`generate_keypair`, `issue_token` con overrides de claims, vigencia, `kid`, `iss` y `alg`) y `StaticKeyProvider`. Escribir tests unitarios de que un token emitido se puede decodificar con el JWK público generado y de que los overrides se reflejan en el token; verificar con `uv run pytest tests/unit`
- [x] 3.2 Implementar `Principal`, `TokenSource` y `extract_token(headers)`: header `Bearer` con prioridad sobre la cookie `access_token`, header con formato inválido rechazado sin consultar la cookie, y ninguno de los dos como anónimo. Escribir tests unitarios de los cinco escenarios de "Fuente del access token", incluidas cookies con varios valores; verificar con `uv run pytest tests/unit`
- [x] 3.3 Implementar `TokenValidator` (solo RS256, `kid` requerido, `iss`, `leeway=30`, claims requeridos, `roles` como lista de strings) con los motivos `expired` e `invalid`. Escribir tests unitarios de cada escenario de "Validación del access token": válido, vencido, vencido dentro de la tolerancia, firma ajena, `alg` `none` y `HS256` (incluido un HS256 firmado con la clave pública como secreto), `iss` incorrecto y falta de `roles`; verificar con `uv run pytest tests/unit`

## 4. `ticketera-auth`: claves de identity (JWKS)

- [x] 4.1 Implementar `JwksKeyProvider`: consulta con httpx (timeout, 2 reintentos con backoff, propaga `X-Request-ID` con `outgoing_headers()`), caché en memoria con TTL, nueva consulta ante un `kid` desconocido, intervalo mínimo entre consultas y uso de claves vencidas si la consulta falla. Escribir tests unitarios con `httpx.MockTransport` y reloj inyectable para: clave en memoria sin consulta, TTL vencido que vuelve a consultar, `kid` nuevo que aparece después de consultar, `kid` que no aparece (inválido), identity caído con claves anteriores (se acepta), identity caído sin claves (`keys_unavailable`) y nueva consulta después del intervalo; verificar con `uv run pytest tests/unit`
- [x] 4.2 Implementar el single-flight con `asyncio.Lock` y la revisión del caché después de tomar el lock. Escribir tests unitarios concurrentes (`asyncio.gather`) de que 20 validaciones con caché vacío hacen una única consulta y todas se aceptan, y de que 100 tokens con `kid` distintos dentro del intervalo mínimo no generan consultas y se rechazan; verificar con `uv run pytest tests/unit`
- [x] 4.3 Agregar un test de integración que levante un servidor JWKS real (uvicorn con una app FastAPI mínima, en un puerto libre) y valide un token de punta a punta, incluido el caso de servidor detenido después de la primera consulta; verificar con `uv run pytest -m integration` en el paquete

## 5. `ticketera-auth`: integración con la bitácora y endpoints FastAPI

- [x] 5.1 Implementar `JwtAuthenticator` (el `Authenticator` de `ticketera-logging`): sin token devuelve anónimo, con token válido devuelve `authenticated(user_id, principal)`, con `expired`/`invalid` rechaza con 401 y con `keys_unavailable` rechaza con 503. Loguea solo el motivo. Escribir tests unitarios con `RequestLogMiddleware` y una app FastAPI que verifiquen las entradas de la bitácora (`auth`, `user_id`, `status_code`) de "Resultado de la autenticación en la bitácora" e "Identity no disponible", incluido el anónimo con identity caído, y que ningún log capturado contenga el token ni un fragmento de él; verificar con `uv run pytest tests/unit`
- [x] 5.2 Implementar `optional_user`, `current_user`, `require_roles(*roles)` y `AUTH_RESPONSES`, leyendo el `Principal` con `get_auth_result`. Escribir tests unitarios de "Endpoint que requiere autenticación", "Autorización por roles" (rol presente, ausente, cualquiera de varios, prefijo de servicio, anónimo da 401 y no 403) y "Datos del usuario disponibles para el endpoint"; verificar con `uv run pytest tests/unit`
- [x] 5.3 Implementar el control de origen en `current_user`/`require_roles` para `POST`/`PUT`/`PATCH`/`DELETE` con token en la cookie. Escribir tests unitarios de origen permitido, origen no permitido (403, endpoint no ejecutado), `GET` desde otro origen y token en el header desde otro origen; verificar con `uv run pytest tests/unit`
- [x] 5.4 Agregar un test de que el OpenAPI de una app de ejemplo protegida con `AUTH_RESPONSES` documenta las respuestas 401 y 403 del endpoint; verificar con `uv run pytest tests/unit`

## 6. `ticketera-auth`: sesión en páginas Reflex

- [x] 6.1 Implementar `resolve_page_session(cookie_header, page_url, required_roles)` con los resultados `Allow(principal)`, `Redirect(url)`, `Forbidden` y `Unavailable`, armando las URLs de refresh y de login con `next` codificado, y la guarda de `auth_refreshed=1` (que se quita del `next` del login). Escribir tests unitarios de cada escenario de "Renovación de sesión en las interfaces", "Sin bucle de renovación" y "Página que exige un rol", más el caso sin claves (`Unavailable`, sin redirección); verificar con `uv run pytest tests/unit`

## 7. Documentación y verificación

- [x] 7.1 Crear `packages/ticketera-auth/README.md` con las variables de configuración, cómo montar el autenticador, las dependencias FastAPI, el ejemplo de `on_load` en Reflex, el contrato con identity (cookies, claims, rutas) y el uso de `ticketera_auth.testing`; verificar que los fragmentos de código usan solo nombres exportados en `ticketera_auth/__init__.py`
- [x] 7.2 Agregar `ticketera-auth` a la estructura del monorepo en `README.md` y las variables `AUTH_*` con sus valores por defecto en `.env.example`; verificar que `.env.example` lista las mismas variables que `load_config()`
- [x] 7.3 Ejecutar `uv sync --locked` y `uv run pytest` (unit e integration) en `ticketera-logging` y en `ticketera-auth`; verificar que todo pasa
- [x] 7.4 Desde un clon limpio, solo con Docker, ejecutar `docker compose up --build --wait` y verificar que el sistema levanta igual que antes del change (este change no agrega contenedores: `db` y `redis` quedan `healthy` y `db-init` termina con 0)
- [x] 7.5 Ejecutar `openspec validate etapa1-platform-auth --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` y archivar con `/opsx:archive etapa1-platform-auth`.
- Abrir el PR de `feature/platform/etapa1-platform-auth` contra `service/platform`.
- Seguir con `/opsx:propose etapa1-identity-auth`, que implementa el contrato de la decisión 7 del design.
