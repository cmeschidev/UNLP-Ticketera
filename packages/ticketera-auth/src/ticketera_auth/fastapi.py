"""Dependencias FastAPI: `optional_user`, `current_user` y `require_roles`.

Leen el `Principal` que `JwtAuthenticator` dejó en el request (vía `get_auth_result`): no
vuelven a validar el token ni consultan a identity. Requieren que la app esté envuelta con
`RequestLogMiddleware(app, authenticator=JwtAuthenticator(...))`; sin él, todo request es
anónimo.
"""

from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel

from ticketera_logging import AuthOutcome, get_auth_result, get_logger

from ticketera_auth.config import AuthConfig, get_auth_config
from ticketera_auth.principal import Principal, TokenSource
from ticketera_auth.validation import RejectionReason

log = get_logger("ticketera_auth")

STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class AuthErrorDetail(BaseModel):
    detail: str


AUTH_RESPONSES: dict[int | str, dict] = {
    401: {"model": AuthErrorDetail, "description": "No autenticado: falta el access token, está vencido o es inválido"},
    403: {"model": AuthErrorDetail, "description": "Sin permiso: el usuario no tiene el rol requerido o el origen no está permitido"},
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


async def current_user(
    request: Request,
    principal: Principal | None = Depends(optional_user),
    config: AuthConfig = Depends(get_auth_config),
) -> Principal:
    """El usuario del request; 401 si es anónimo y 403 si el origen no está permitido."""
    if principal is None:
        raise _unauthorized()
    _check_origin(request, principal, config)
    return principal


def require_roles(*roles: str) -> Callable[..., Awaitable[Principal]]:
    """Dependencia que exige al menos uno de `roles` (strings exactos, también `<servicio>:<rol>`).

    Anónimo: 401. Autenticado sin ninguno de los roles: 403.
    """
    if not roles:
        raise ValueError("require_roles necesita al menos un rol")
    required = frozenset(roles)

    async def dependency(principal: Principal = Depends(current_user)) -> Principal:
        if not principal.has_any_role(required):
            log.warning("auth_sin_rol", required_roles=sorted(required))
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tiene el rol requerido")
        return principal

    return dependency
