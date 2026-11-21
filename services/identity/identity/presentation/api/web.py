"""Cookies de sesión, validación de `next` y control de `Origin`."""

from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from fastapi import HTTPException, Request, Response, status

from identity.application.views import SesionEmitida
from identity.container import Container

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
REFRESH_PATH = "/api/v1/auth"


def set_session_cookies(response: Response, sesion: SesionEmitida, c: Container) -> None:
    s = c.settings
    response.set_cookie(
        ACCESS_COOKIE,
        sesion.access.token,
        max_age=sesion.access.expires_in,
        path="/",
        domain=s.cookie_domain,
        secure=s.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    if sesion.refresh is not None:
        response.set_cookie(
            REFRESH_COOKIE,
            sesion.refresh,
            max_age=s.refresh_token_ttl_seconds,
            path=REFRESH_PATH,
            domain=s.cookie_domain,
            secure=s.cookie_secure,
            httponly=True,
            samesite="lax",
        )


def clear_cookie(response: Response, name: str, c: Container) -> None:
    path = "/" if name == ACCESS_COOKIE else REFRESH_PATH
    response.delete_cookie(
        name, path=path, domain=c.settings.cookie_domain, secure=c.settings.cookie_secure, httponly=True, samesite="lax"
    )


def cuenta_url(c: Container) -> str:
    return f"{c.auth_config.identity_ui_url}/cuenta"


def login_url(c: Container, **params: str) -> str:
    query = urlencode({k: v for k, v in params.items() if v}, quote_via=quote)
    return f"{c.auth_config.identity_ui_url}/login" + (f"?{query}" if query else "")


def _origin(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def next_permitido(next_url: str | None, c: Container) -> str | None:
    """`next` si es una URL absoluta de un origen permitido; si no, `None`."""
    if not next_url:
        return None
    origin = _origin(next_url.strip())
    if origin is None or origin not in c.auth_config.allowed_origins:
        return None
    return next_url.strip()


def destino(next_url: str | None, c: Container) -> str:
    """El `next` validado, o la página "mi cuenta" de identity."""
    return next_permitido(next_url, c) or cuenta_url(c)


def con_auth_refreshed(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "auth_refreshed"]
    query.append(("auth_refreshed", "1"))
    return urlunsplit(parts._replace(query=urlencode(query, quote_via=quote)))


def verificar_origen(request: Request, c: Container) -> None:
    """403 si el request trae un `Origin` que no es de la Ticketera."""
    origin = request.headers.get("origin")
    if origin is not None and origin.rstrip("/").lower() not in c.auth_config.allowed_origins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Origen no permitido")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconocida"
