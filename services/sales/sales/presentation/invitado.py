"""Token del comprador invitado en HTTP: dónde se lee y cómo se escribe (design D2 y D4 de
etapa2-sales-reserva-invitado). Lo usan la API y las páginas.

- Se lee de `X-Guest-Token` y, si no viene, de la cookie `tiketear_invitado`.
- Se escribe en una cookie `HttpOnly`, `SameSite=Lax`, con `Secure` y `Domain` de `COOKIE_SECURE` y
  `COOKIE_DOMAIN` (los mismos nombres que identity) y la vigencia del token. Una página de Reflex no
  puede escribirla: la escribe la API, en la respuesta de la reserva o en la entrega a la página.
"""

from collections.abc import Mapping

from starlette.responses import Response

from sales.settings import SalesSettings
from ticketera_auth.validation import parse_cookie_header

COOKIE_INVITADO = "tiketear_invitado"
HEADER_INVITADO = "X-Guest-Token"
RUTA_ENTREGA = "/api/v1/invitado/sesion"


def token_de_cookies(cookie_header: str | None) -> str | None:
    return parse_cookie_header(cookie_header).get(COOKIE_INVITADO) or None


def token_del_pedido(headers: Mapping[str, str], cookie_header: str | None) -> str | None:
    """El header manda sobre la cookie."""
    return (headers.get(HEADER_INVITADO) or "").strip() or token_de_cookies(cookie_header)


def entregar_token(response: Response, token: str, settings: SalesSettings, *, header: bool = True) -> None:
    """La cookie y, si `header`, `X-Guest-Token`. Solo cuando sales emitió el token."""
    if header:
        response.headers[HEADER_INVITADO] = token
    response.set_cookie(
        COOKIE_INVITADO,
        token,
        max_age=settings.invitado_token_ttl_horas * 3600,
        path="/",
        domain=settings.cookie_domain,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def ruta_de_sales(next_: str | None) -> str:
    """Solo rutas relativas de sales: empieza con `/` y no con `//` (ni `/\\`). Si no, `/`."""
    if not next_ or not next_.startswith("/") or next_.startswith(("//", "/\\")):
        return "/"
    return next_
