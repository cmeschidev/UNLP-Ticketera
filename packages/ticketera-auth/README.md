# ticketera-auth

Autenticación y autorización comunes a todos los microservicios de tiketeAR, a partir de los
access tokens JWT que emite `identity`. Cada servicio:

- valida el token (RS256) con las claves públicas del JWKS de identity, que se guardan en
  memoria; nunca lee datos de identity;
- toma el token del header `Authorization: Bearer <token>` o, si no viene, de la cookie
  `access_token` (si vienen los dos, gana el header);
- autoriza por roles: `admin`, `event_owner`, `customer` y los propios de un servicio con
  prefijo (`<servicio>:<rol>`);
- en sus páginas Reflex, redirige a identity para renovar una sesión vencida.

El paquete no depende de Reflex. Se integra con la bitácora de solicitudes de
[`ticketera-logging`](../ticketera-logging/README.md): el token se valida una sola vez por
request, en `RequestLogMiddleware`, y las dependencias de los endpoints leen el resultado. Los
tokens y los valores de las cookies nunca se loguean: un rechazo se registra solo con su motivo
(`expired`, `invalid`, `keys_unavailable` u `origin_not_allowed`).

## Configuración

Variables de entorno, leídas una vez al arrancar (`get_auth_config()`). Un valor inválido hace
fallar el arranque con `AuthConfigError`, cuyo mensaje nombra la variable. Los valores por
defecto funcionan con el `docker-compose.yml` local.

| Variable | Por defecto | Uso |
|---|---|---|
| `AUTH_ISSUER` | `identity` | Valor esperado del claim `iss`. |
| `AUTH_JWKS_URL` | `http://identity:8001/api/v1/auth/jwks` | JWKS de identity, consultado de servicio a servicio. |
| `AUTH_JWKS_TTL_SECONDS` | `300` | Tiempo que se usan las claves sin volver a consultar. |
| `AUTH_JWKS_MIN_INTERVAL_SECONDS` | `30` | Intervalo mínimo entre consultas al JWKS, también después de una falla. |
| `AUTH_JWKS_TIMEOUT_SECONDS` | `2` | Timeout de cada consulta (se reintenta 2 veces, con 0,2 s y 0,4 s de espera). |
| `AUTH_IDENTITY_PUBLIC_URL` | `http://localhost:8001` | API de identity vista desde el navegador (renovación de sesión). |
| `AUTH_IDENTITY_UI_URL` | `http://localhost:3001` | Interfaz de identity vista desde el navegador (login). |
| `AUTH_ALLOWED_ORIGINS` | `http://localhost:3001,...,http://localhost:3009` | Orígenes permitidos para `POST`/`PUT`/`PATCH`/`DELETE` autenticados con la cookie, separados por comas. |

### Claves de identity

Las claves del JWKS se guardan en memoria, por proceso, durante `AUTH_JWKS_TTL_SECONDS`. Un
token con un `kid` desconocido provoca una nueva consulta, respetando el intervalo mínimo (así
tokens con `kid` inventados no generan una consulta cada uno). Si varios requests necesitan
consultar a la vez, se hace una sola consulta.

Si identity no responde, se siguen usando las últimas claves obtenidas aunque haya vencido el
TTL. Si nunca se obtuvieron, los requests con token reciben 503 (los anónimos siguen
funcionando) y se vuelve a intentar cuando pasa el intervalo mínimo.

## Montar el autenticador

```python
from fastapi import FastAPI

from ticketera_auth import JwtAuthenticator
from ticketera_logging import RequestLogMiddleware, configure_logging

configure_logging("catalog")

app = FastAPI()
app.add_middleware(RequestLogMiddleware, authenticator=JwtAuthenticator())
```

En una app Reflex, el router FastAPI del servicio se monta con `api_transformer` y el
middleware envuelve la app ASGI:

```python
import reflex as rx

from ticketera_auth import JwtAuthenticator
from ticketera_logging import RequestLogMiddleware

app = rx.App(
    api_transformer=lambda asgi_app: RequestLogMiddleware(asgi_app, authenticator=JwtAuthenticator()),
)
```

| Request | Resultado | Bitácora |
|---|---|---|
| Sin header ni cookie | El endpoint se ejecuta como anónimo | `auth=anonymous` |
| Token válido | El endpoint se ejecuta; el `Principal` queda disponible | `auth=authenticated`, `user_id` |
| Token vencido o inválido, o header que no es `Bearer <token>` | 401 con `WWW-Authenticate: Bearer`; el endpoint no se ejecuta | `auth=rejected` |
| Token, pero no hay claves de identity | 503; el endpoint no se ejecuta | `auth=rejected` |

`JwtAuthenticator()` sin argumentos usa las variables `AUTH_*` y comparte el caché de claves con
`resolve_page_session`.

## Dependencias FastAPI

```python
from fastapi import APIRouter, Depends

from ticketera_auth import AUTH_RESPONSES, Principal, current_user, optional_user, require_roles

router = APIRouter(prefix="/api/v1/eventos", tags=["eventos"])


@router.get("", summary="Listar eventos")
async def listar(user: Principal | None = Depends(optional_user)): ...


@router.post("", summary="Crear un evento", responses=AUTH_RESPONSES)
async def crear(user: Principal = Depends(require_roles("event_owner", "admin"))):
    # user.user_id, user.roles, user.jti
    ...


@router.get("/mios", summary="Mis eventos", responses=AUTH_RESPONSES)
async def mios(user: Principal = Depends(current_user)): ...
```

| Dependencia | Acepta | Sin token | Tipo de token incorrecto | Sin el rol |
|---|---|---|---|---|
| `optional_user` | usuario o servicio | `None` | — | — |
| `current_user` | usuario | 401 | 403 | — |
| `require_roles(*roles)` | usuario | 401 | 403 | 403 |
| `require_roles(*roles, servicios=True)` | usuario o servicio | 401 | — | 403 |
| `require_service(*roles)` | servicio | 401 | 403 | 403 |
| `current_principal` | usuario o servicio | 401 | — | — |

Ver [Tokens de servicio](#tokens-de-servicio) para los endpoints que llaman otros servicios.

- `require_roles` acepta si el usuario tiene **alguno** de los roles; la comparación es exacta
  (`catalog:moderator` no coincide con `moderator`).
- `current_user` y `require_roles` aplican además el **control de origen**: un `POST`, `PUT`,
  `PATCH` o `DELETE` autenticado con la cookie y con un header `Origin` que no está en
  `AUTH_ALLOWED_ORIGINS` recibe 403. No se aplica a las lecturas ni a los requests con el token
  en el header.
- `AUTH_RESPONSES` documenta las respuestas 401 y 403 en OpenAPI.
- Las dependencias leen el resultado de `RequestLogMiddleware`: sin el middleware, todos los
  requests son anónimos.

## Páginas Reflex

Las páginas protegidas llaman a `resolve_page_session` en su `on_load` (y en los event handlers
que modifican datos) con el header `Cookie` del navegador y la URL completa de la página:

```python
import reflex as rx

from ticketera_auth import resolve_page_session


class MisEventosState(rx.State):
    forbidden: bool = False
    unavailable: bool = False

    async def on_load(self):
        session = await resolve_page_session(
            cookie_header=self.router.headers.cookie,
            page_url=self.router.page.full_raw_path,
            required_roles=("event_owner",),
        )
        if session.redirect_to:
            return rx.redirect(session.redirect_to)
        self.forbidden = session.forbidden
        self.unavailable = session.unavailable
        if session.principal:
            ...  # session.principal.user_id, session.principal.roles
```

| Situación | Resultado |
|---|---|
| Token válido con alguno de los roles exigidos (o sin roles exigidos) | `Allow(principal)` |
| Token válido sin ninguno de los roles exigidos | `Forbidden()`: mostrar el aviso de acceso no autorizado |
| Sin token, vencido o inválido | `Redirect` a `<AUTH_IDENTITY_PUBLIC_URL>/api/v1/auth/refresh?next=<página>` |
| Igual, pero la página tiene `auth_refreshed=1` | `Redirect` a `<AUTH_IDENTITY_UI_URL>/login?next=<página sin auth_refreshed>&sesion=requerida` |
| Token, pero no hay claves de identity | `Unavailable()`: mostrar un aviso, sin redirigir |

El parámetro `auth_refreshed=1`, que identity agrega al volver de una renovación, evita un bucle
de redirecciones si el navegador no guardó la cookie nueva. `sesion=requerida` le avisa al login que la
página no aceptó la sesión: muestra el formulario aunque el token le parezca vigente a identity.

## Tokens de servicio

identity emite dos tipos de token, que `Principal.kind` distingue por el claim `token_use`:

| Tipo | `token_use` | `user_id` | Cómo llega |
|---|---|---|---|
| Usuario (`PrincipalKind.USUARIO`) | sin claim o `user` | id del usuario | header o cookie |
| Servicio (`PrincipalKind.SERVICIO`) | `service` | `svc:<client_id>` | solo header |

- `current_user` y `require_roles` rechazan los tokens de servicio con 403: un endpoint nuevo
  queda cerrado a servicios salvo que lo declare.
- Un token de servicio en la cookie se rechaza como inválido (401), también en las páginas.
- Otro valor de `token_use` hace el token inválido.

### Endpoint que llaman otros servicios

```python
from ticketera_auth import Principal, require_roles, require_service


@router.post("/api/v1/intentos-de-pago")
async def crear(svc: Principal = Depends(require_service("payments:client"))): ...  # svc.user_id == "svc:sales"


@router.get("/api/v1/eventos/{evento_id}")
async def ver(
    p: Principal = Depends(require_roles("admin", "catalog:reader", servicios=True)),
): ...  # un admin o un servicio con catalog:reader
```

### Llamar a otro servicio

`ServiceTokenProvider` pide el token a identity con client credentials y lo reutiliza;
`ServiceAuth` lo adjunta a los requests de un `httpx.AsyncClient`:

```python
import httpx
from ticketera_auth import ServiceAuth, ServiceTokenProvider, ServiceTokenUnavailable

provider = ServiceTokenProvider.from_env()  # uno por proceso


async def crear_intento(datos: dict) -> dict:
    async with httpx.AsyncClient(auth=ServiceAuth(provider), timeout=5) as client:
        response = await client.post("http://payments:8004/api/v1/intentos-de-pago", json=datos)
    return response.json()
```

| Variable | Default | Uso |
|---|---|---|
| `SERVICE_CLIENT_ID` | — | `client_id` del servicio en identity (obligatoria al pedir un token) |
| `SERVICE_CLIENT_SECRET` | — | su secreto (obligatoria al pedir un token) |
| `AUTH_TOKEN_URL` | `http://identity:8001/api/v1/oauth/token` | endpoint de token de identity |
| `AUTH_TOKEN_TIMEOUT_SECONDS` | `5` | tiempo máximo total del pedido |

- El token se renueva cuando le queda menos del 20% de su vigencia; varias llamadas simultáneas
  hacen un solo pedido a identity.
- Si el destino responde 401, se pide un token nuevo y el request se reintenta **una** vez.
- Si identity no responde o rechaza las credenciales, el request no sale y se lanza
  `ServiceTokenUnavailable`; durante 5 segundos los siguientes fallan sin consultar a identity.
  El caso de uso decide su comportamiento degradado (por ejemplo, responder 503).
- `ServiceAuth` solo funciona con `httpx.AsyncClient`.

### Tests con tokens de servicio

`issue_service_token` emite un token de servicio y `fake_token_endpoint` simula el endpoint de
token de identity (cuenta los pedidos en `.requests`):

<!-- ejemplo-ejecutable: tests/unit/test_readme.py lo ejecuta -->
```python
import httpx
from fastapi import Depends, FastAPI

from ticketera_auth import (
    JwtAuthenticator,
    Principal,
    ServiceAuth,
    ServiceClientConfig,
    ServiceTokenProvider,
    load_config,
    require_service,
)
from ticketera_auth.testing import StaticKeyProvider, fake_token_endpoint, generate_keypair, issue_service_token
from ticketera_logging import RequestLogMiddleware

keypair = generate_keypair()
app = FastAPI()


@app.post("/api/v1/intentos-de-pago")
async def crear(svc: Principal = Depends(require_service("payments:client"))):
    return {"cliente": svc.user_id}


app.add_middleware(
    RequestLogMiddleware,
    authenticator=JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider(keypair.jwks)),
)


async def test_endpoint_de_servicios():
    token = issue_service_token(keypair, "sales", ["payments:client"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/intentos-de-pago", headers={"Authorization": f"Bearer {token}"})
    assert response.json() == {"cliente": "svc:sales"}


async def test_token_de_servicio_con_identity_simulado():
    identity = fake_token_endpoint(keypair, {"sales": ("secreto-de-sales-123", ["payments:client"])})
    config = ServiceClientConfig(client_id="sales", client_secret="secreto-de-sales-123")
    provider = ServiceTokenProvider(config, transport=identity)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", auth=ServiceAuth(provider)
    ) as client:
        response = await client.post("/api/v1/intentos-de-pago")
    assert response.json() == {"cliente": "svc:sales"} and len(identity.requests) == 1
```

## Contrato con identity

Identity implementa este contrato (`etapa1-identity-auth`):

| Elemento | Valor |
|---|---|
| Cookie del access token | `access_token`; `HttpOnly`, `SameSite=Lax`, `Path=/`; `Secure` fuera de desarrollo |
| Cookie del refresh token | `refresh_token`; `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth` |
| Algoritmo | RS256, con `kid` en el header |
| Claims | `sub` (user_id, string), `roles` (lista de strings), `iat`, `exp`, `iss` (= `AUTH_ISSUER`), `jti`; `token_use` `service` en los tokens de servicio |
| Token de servicio | `POST /api/v1/oauth/token` (client credentials, HTTP Basic) → `{"access_token", "token_type": "Bearer", "expires_in"}` (`etapa1-identity-service-clients`) |
| Tolerancia de reloj | 30 segundos para `exp` e `iat` |
| JWKS | `GET /api/v1/auth/jwks` → `{"keys": [{"kty": "RSA", "kid", "use": "sig", "alg": "RS256", "n", "e"}]}`; público, sin auth |
| Renovación | `GET /api/v1/auth/refresh?next=<url>` → 302 a `next` con `auth_refreshed=1` agregado, o 302 al login de la UI con `sesion=requerida` si no hay un refresh válido. Sin un `next` permitido, va a la URL de inicio de los roles |
| Login (UI) | `GET <AUTH_IDENTITY_UI_URL>/login?next=<url>`; con sesión vigente redirige, salvo con `sesion=requerida` |

## Tests de un servicio sin identity

`ticketera_auth.testing` genera un par de claves y emite tokens sin red ni identity:

```python
import httpx
from fastapi import Depends, FastAPI

from ticketera_auth import JwtAuthenticator, Principal, load_config, require_roles
from ticketera_auth.testing import StaticKeyProvider, generate_keypair, issue_token
from ticketera_logging import RequestLogMiddleware

keypair = generate_keypair()  # kid "test"
app = FastAPI()


@app.post("/api/v1/eventos")
async def crear(user: Principal = Depends(require_roles("event_owner"))):
    return {"owner": user.user_id}


app.add_middleware(
    RequestLogMiddleware,
    authenticator=JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider(keypair.jwks)),
)


async def test_event_owner_crea_un_evento():
    token = issue_token(keypair, sub="u-1", roles=["event_owner"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/eventos", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


async def test_token_vencido_da_401():
    token = issue_token(keypair, ttl_seconds=-120)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/eventos", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
```

`issue_token(keypair, *, sub, roles, ttl_seconds=900, issued_at=None, iss="identity", kid=..., alg="RS256", omit=(), **claims)`
permite tokens vencidos (`ttl_seconds` negativo), sin un claim (`omit=["roles"]`), sin `kid`
(`kid=None`), con otro emisor o firmados con otra clave. Para una página, pasar
`validator=TokenValidator(StaticKeyProvider(keypair.jwks), issuer="identity")` a
`resolve_page_session`, y `app.dependency_overrides[get_auth_config]` cambia la configuración
que usan las dependencias.

## Tests

```bash
uv run pytest -m "not integration"   # unitarios
uv run pytest -m integration         # levanta un servidor JWKS real con uvicorn (no requiere Docker)
```
