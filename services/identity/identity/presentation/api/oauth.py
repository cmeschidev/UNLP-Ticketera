"""`POST /api/v1/oauth/token`: tokens de servicio con el grant `client_credentials` (RFC 6749 §4.4).

Las credenciales llegan en el cuerpo `application/x-www-form-urlencoded` o en
`Authorization: Basic` (RFC 6749 §2.3.1). Los errores usan el formato de RFC 6749 §5.2
(`{"error": ...}`), que es lo que espera cualquier cliente OAuth.

`BasicCredentialsMiddleware` saca el header `Authorization: Basic` de este endpoint antes de que
lo vea el middleware de la bitácora: así no se rechaza como un Bearer mal formado y el secreto no
llega a ningún log. El endpoint lo lee de `request.state`.
"""

import base64
import binascii
from urllib.parse import unquote_plus

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from identity.application.errors import ClienteInvalido, LimiteExcedido
from identity.container import Container
from identity.presentation.api import web

TOKEN_PATH = "/api/v1/oauth/token"
GRANT = "client_credentials"
SECRETO_MAXIMO = 1024
BASIC_STATE_KEY = "oauth_basic_authorization"
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}

router = APIRouter(prefix="/api/v1/oauth", tags=["oauth"])


class TokenServicioOut(BaseModel):
    access_token: str
    token_type: str = Field(default="Bearer", examples=["Bearer"])
    expires_in: int = Field(examples=[300])


class OAuthErrorOut(BaseModel):
    error: str = Field(examples=["invalid_client"])


def _error(codigo: int, error: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": error}, codigo, headers={**NO_STORE, **(headers or {})})


def _basic(raw: str | None) -> tuple[str, str] | None | bool:
    """`(client_id, secret)`, `None` si no hay header o `False` si está mal formado."""
    if raw is None:
        return None
    scheme, _, valor = raw.strip().partition(" ")
    try:
        decodificado = base64.b64decode(valor.strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return False
    client_id, sep, secret = decodificado.partition(":")
    if scheme.lower() != "basic" or not sep:
        return False
    return unquote_plus(client_id), unquote_plus(secret)


@router.post(
    "/token",
    summary="Obtener un token de servicio (client credentials)",
    description=(
        "Para microservicios declarados como clientes de servicio. Credenciales en el cuerpo "
        "(`client_id`, `client_secret`) o en `Authorization: Basic`. El token dura "
        "`SERVICE_TOKEN_TTL_SECONDS` y no tiene refresh token."
    ),
    response_model=TokenServicioOut,
    responses={
        400: {"model": OAuthErrorOut, "description": "`invalid_request` o `unsupported_grant_type`"},
        401: {
            "model": OAuthErrorOut,
            "description": "`invalid_client`: cliente inexistente, inactivo o secreto incorrecto",
        },
        429: {"model": OAuthErrorOut, "description": "`slow_down`: demasiados fallos (ver Retry-After)"},
    },
)
def token(
    request: Request,
    grant_type: str | None = Form(default=None),
    client_id: str | None = Form(default=None),
    client_secret: str | None = Form(default=None),
) -> JSONResponse:
    basic = _basic(request.scope.get("state", {}).get(BASIC_STATE_KEY))
    if basic is False:
        return _error(status.HTTP_400_BAD_REQUEST, "invalid_request")
    if not grant_type:
        return _error(status.HTTP_400_BAD_REQUEST, "invalid_request")
    if grant_type != GRANT:
        return _error(status.HTTP_400_BAD_REQUEST, "unsupported_grant_type")
    if basic is not None:
        if client_secret is not None:  # RFC 6749 §2.3: un solo método de autenticación por pedido
            return _error(status.HTTP_400_BAD_REQUEST, "invalid_request")
        if client_id is not None and client_id != basic[0]:
            return _error(status.HTTP_400_BAD_REQUEST, "invalid_request")
        client_id, client_secret = basic
    if not client_id or not client_secret or len(client_secret) > SECRETO_MAXIMO:
        return _error(status.HTTP_400_BAD_REQUEST, "invalid_request")

    c: Container = request.app.state.container
    try:
        access = c.emitir_token_servicio(client_id=client_id, client_secret=client_secret, ip=web.client_ip(request))
    except ClienteInvalido:
        return _error(status.HTTP_401_UNAUTHORIZED, "invalid_client", {"WWW-Authenticate": 'Basic realm="identity"'})
    except LimiteExcedido as exc:
        return _error(status.HTTP_429_TOO_MANY_REQUESTS, "slow_down", {"Retry-After": str(exc.retry_after)})
    body = TokenServicioOut(access_token=access.token, expires_in=access.expires_in)
    return JSONResponse(body.model_dump(), headers=NO_STORE)


class BasicCredentialsMiddleware:
    """En `TOKEN_PATH`, mueve `Authorization: Basic` del request a `scope["state"]`."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] == TOKEN_PATH:
            headers = []
            for name, value in scope["headers"]:
                if name.lower() == b"authorization" and value.strip()[:6].lower() == b"basic ":
                    scope.setdefault("state", {})[BASIC_STATE_KEY] = value.decode("latin-1")
                else:
                    headers.append((name, value))
            scope = {**scope, "headers": headers}
        await self.app(scope, receive, send)
