"""Sesión en las páginas Reflex: el paquete decide, el servicio hace el `rx.redirect`.

```
access_token válido?
  sí -> tiene algún rol requerido (o no se exigen)?  sí -> Allow(principal)
                                                      no -> Forbidden
  no -> sin claves de identity?                       sí -> Unavailable (sin redirigir)
        page_url tiene auth_refreshed=1?               sí -> Redirect(<identity_ui>/login?next=<page_url sin auth_refreshed>&sesion=requerida)
                                                      no -> Redirect(<identity_public>/api/v1/auth/refresh?next=<page_url>)
```
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import ClassVar
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from ticketera_auth.config import AuthConfig, get_auth_config
from ticketera_auth.middleware import default_validator
from ticketera_auth.principal import Principal, TokenSource
from ticketera_auth.validation import (
    ACCESS_TOKEN_COOKIE,
    RejectionReason,
    TokenValidator,
    parse_cookie_header,
)

REFRESH_PATH = "/api/v1/auth/refresh"
LOGIN_PATH = "/login"
REFRESHED_PARAM = "auth_refreshed"
# La página no aceptó la sesión del navegador: el login muestra el formulario aunque identity la
# considere vigente, para no volver solo a la página que la rechazó.
SESSION_PARAM = "sesion"
SESSION_REQUIRED = "requerida"


@dataclass(frozen=True)
class Allow:
    principal: Principal
    redirect_to: ClassVar[None] = None
    forbidden: ClassVar[bool] = False
    unavailable: ClassVar[bool] = False


@dataclass(frozen=True)
class Redirect:
    url: str
    principal: ClassVar[None] = None
    forbidden: ClassVar[bool] = False
    unavailable: ClassVar[bool] = False

    @property
    def redirect_to(self) -> str:
        return self.url


@dataclass(frozen=True)
class Forbidden:
    principal: ClassVar[None] = None
    redirect_to: ClassVar[None] = None
    forbidden: ClassVar[bool] = True
    unavailable: ClassVar[bool] = False


@dataclass(frozen=True)
class Unavailable:
    principal: ClassVar[None] = None
    redirect_to: ClassVar[None] = None
    forbidden: ClassVar[bool] = False
    unavailable: ClassVar[bool] = True


PageSession = Allow | Redirect | Forbidden | Unavailable


def _with_next(base_url: str, path: str, next_url: str, **params: str) -> str:
    return f"{base_url}{path}?{urlencode({'next': next_url, **params}, quote_via=quote)}"


def _was_refreshed(page_url: str) -> bool:
    return any(
        k == REFRESHED_PARAM and v == "1" for k, v in parse_qsl(urlsplit(page_url).query, keep_blank_values=True)
    )


def _without_refreshed(page_url: str) -> str:
    parts = urlsplit(page_url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != REFRESHED_PARAM]
    return urlunsplit(parts._replace(query=urlencode(query, quote_via=quote)))


async def resolve_page_session(
    cookie_header: str | None,
    page_url: str,
    required_roles: Iterable[str] = (),
    *,
    config: AuthConfig | None = None,
    validator: TokenValidator | None = None,
) -> PageSession:
    """Decide qué hacer con una página protegida a partir del header `Cookie` del navegador.

    `page_url` es la URL completa de la página (con host), que se manda en `next`. `config`
    aporta las URLs de identity; `validator`, por defecto, es el del proceso (comparte el caché
    de claves con `JwtAuthenticator()`).
    """
    config = config or get_auth_config()
    validator = validator or default_validator()
    roles = frozenset(required_roles)

    token = parse_cookie_header(cookie_header).get(ACCESS_TOKEN_COOKIE)
    if token:
        result = await validator.validate(token, TokenSource.COOKIE)
        if isinstance(result, Principal):
            if roles and not result.has_any_role(roles):
                return Forbidden()
            return Allow(result)
        if result.reason is RejectionReason.KEYS_UNAVAILABLE:
            return Unavailable()

    if _was_refreshed(page_url):
        url = _with_next(
            config.identity_ui_url, LOGIN_PATH, _without_refreshed(page_url), **{SESSION_PARAM: SESSION_REQUIRED}
        )
        return Redirect(url)
    return Redirect(_with_next(config.identity_public_url, REFRESH_PATH, page_url))
