"""Dependencias FastAPI de autenticación y autorización.

| Dependencia | Acepta | Anónimo | Tipo incorrecto | Sin rol |
|---|---|---|---|---|
| `current_user` | usuario | 401 | 403 | — |
| `require_roles(*roles)` | usuario | 401 | 403 | 403 |
| `require_roles(*roles, servicios=True)` | usuario o servicio | 401 | — | 403 |
| `require_service(*roles)` | servicio | 401 | 403 | 403 |
| `current_principal` | usuario o servicio | 401 | — | — |

Leen el `Principal` que `JwtAuthenticator` dejó en el request (vía `get_auth_result`): no
vuelven a validar el token ni consultan a identity. Requieren que la app esté envuelta con
`RequestLogMiddleware(app, authenticator=JwtAuthenticator(...))`; sin él, todo request es
anónimo.
"""

from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel

from ticketera_auth.config import AuthConfig, get_auth_config
from ticketera_auth.principal import Principal, TokenSource
from ticketera_auth.validation import RejectionReason
from ticketera_logging import AuthOutcome, get_auth_result, get_logger

log = get_logger("ticketera_auth")

STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class AuthErrorDetail(BaseModel):
    detail: str


AUTH_RESPONSES: dict[int | str, dict] = {
    401: {"model": AuthErrorDetail, "description": "No autenticado: falta el access token, está vencido o es inválido"},
    403: {
        "model": AuthErrorDetail,
        "description": "Sin permiso: el usuario no tiene el rol requerido o el origen no está permitido",
    },
}


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "No autenticado", headers={"WWW-Authenticate": "Bearer"})


async def optional_user(request: Request) -> Principal | None:
    """El usuario del request, o `None` si es anónimo."""
    auth = get_auth_result(request)
    if auth.outcome is AuthOutcome.AUTHENTICATED and isinstance(auth.principal, Principal):
        return auth.principal
    return None


def _check_origin(request: Request, principal: Principal, config: AuthConfig) -> None:
    """Rechaza con 403 un request que modifica estado, con token en la cookie, desde otro origen."""
    if request.method not in STATE_CHANGING_METHODS or principal.source is not TokenSource.COOKIE:
        return
    origin = request.headers.get("origin")
    if origin is None or origin.rstrip("/") in config.allowed_origins:
        return
    log.warning("auth_rechazada", reason=RejectionReason.ORIGIN_NOT_ALLOWED.value, origin=origin)
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Origen no permitido")


async def current_principal(
    request: Request,
    principal: Principal | None = Depends(optional_user),
    config: AuthConfig = Depends(get_auth_config),
) -> Principal:
    """Quien hace el request, usuario o servicio; 401 si es anónimo y 403 si el origen no está permitido."""
    if principal is None:
        raise _unauthorized()
    _check_origin(request, principal, config)
    return principal


def _tipo_no_permitido(principal: Principal, mensaje: str) -> HTTPException:
    log.warning("auth_rechazada", reason=RejectionReason.TOKEN_TYPE_NOT_ALLOWED.value, kind=principal.kind.value)
    return HTTPException(status.HTTP_403_FORBIDDEN, mensaje)


async def current_user(principal: Principal = Depends(current_principal)) -> Principal:
    """El usuario del request; 401 si es anónimo y 403 si es un token de servicio o el origen
    no está permitido."""
    if principal.is_service:
        raise _tipo_no_permitido(principal, "Los tokens de servicio no pueden usar este endpoint")
    return principal


def _con_roles(base: Callable[..., Awaitable[Principal]], roles: tuple[str, ...], nombre: str):
    if not roles:
        raise ValueError(f"{nombre} necesita al menos un rol")
    required = frozenset(roles)

    async def dependency(principal: Principal = Depends(base)) -> Principal:
        if not principal.has_any_role(required):
            log.warning("auth_sin_rol", required_roles=sorted(required))
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tiene el rol requerido")
        return principal

    return dependency


def require_roles(*roles: str, servicios: bool = False) -> Callable[..., Awaitable[Principal]]:
    """Dependencia que exige al menos uno de `roles` (strings exactos, también `<servicio>:<rol>`).

    Anónimo: 401. Sin ninguno de los roles: 403. Por defecto solo acepta tokens de usuario (un
    token de servicio recibe 403); con `servicios=True` acepta los dos tipos.
    """
    return _con_roles(current_principal if servicios else current_user, roles, "require_roles")


async def _current_service(principal: Principal = Depends(current_principal)) -> Principal:
    if not principal.is_service:
        raise _tipo_no_permitido(principal, "Este endpoint es solo para servicios")
    return principal


def require_service(*roles: str) -> Callable[..., Awaitable[Principal]]:
    """Dependencia para endpoints exclusivos de servicios: exige un token de servicio con al menos
    uno de `roles`. Anónimo: 401. Token de usuario o servicio sin esos roles: 403."""
    return _con_roles(_current_service, roles, "require_service")
