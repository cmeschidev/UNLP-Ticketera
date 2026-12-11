"""Bitácora de solicitudes HTTP: `RequestLogMiddleware`.

Un único middleware ASGI que, en este orden, inicia el timer, identifica el request
(`request_id`), autentica con el mecanismo del servicio, ejecuta la app y registra el evento
`http_request` con el resultado y la duración. No depende de FastAPI ni de Reflex.
"""

import json
import logging
from collections.abc import Awaitable, Callable, Iterable, MutableMapping
from dataclasses import dataclass
from enum import StrEnum
from time import perf_counter
from typing import Any, Protocol

from structlog.contextvars import bind_contextvars, clear_contextvars

from ticketera_logging.context import REQUEST_ID_HEADER, bind_user, is_valid_request_id, new_request_id
from ticketera_logging.core import get_logger
from ticketera_logging.masking import mask_query

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

DEFAULT_EXCLUDE_PATHS = ("/health", "/health/ready")
HTTP_REQUEST_EVENT = "http_request"
_REQUEST_ID_HEADER_KEY = REQUEST_ID_HEADER.lower().encode("latin-1")


class AuthOutcome(StrEnum):
    ANONYMOUS = "anonymous"
    AUTHENTICATED = "authenticated"
    REJECTED = "rejected"


@dataclass(frozen=True)
class AuthResult:
    """Resultado del mecanismo de autenticación.

    `status_code` es el código con el que se responde un rechazo (401 por defecto; por ejemplo
    503 si el mecanismo no puede verificar las credenciales). `principal` son los datos del
    usuario que el mecanismo adjunta para que el endpoint los lea con `get_auth_result`.
    """

    outcome: AuthOutcome
    user_id: str | None = None
    detail: str = "Credenciales inválidas"
    status_code: int = 401
    principal: object | None = None

    @classmethod
    def anonymous(cls) -> "AuthResult":
        return cls(AuthOutcome.ANONYMOUS)

    @classmethod
    def authenticated(cls, user_id: str, principal: object | None = None) -> "AuthResult":
        return cls(AuthOutcome.AUTHENTICATED, user_id=user_id, principal=principal)

    @classmethod
    def rejected(cls, detail: str = "Credenciales inválidas", status_code: int = 401) -> "AuthResult":
        return cls(AuthOutcome.REJECTED, detail=detail, status_code=status_code)


_ANONYMOUS = AuthResult.anonymous()
AUTH_STATE_KEY = "auth"


def get_auth_result(scope_or_request: Any) -> AuthResult:
    """Devuelve el `AuthResult` que `RequestLogMiddleware` guardó para el request.

    Acepta el scope ASGI o un objeto con `.scope` (por ejemplo un `Request` de Starlette).
    Si el request no pasó por el middleware, devuelve un resultado anónimo.
    """
    scope = getattr(scope_or_request, "scope", scope_or_request)
    state = scope.get("state") if isinstance(scope, MutableMapping) else None
    result = state.get(AUTH_STATE_KEY) if isinstance(state, MutableMapping) else None
    return result if isinstance(result, AuthResult) else _ANONYMOUS


class Authenticator(Protocol):
    """Mecanismo de autenticación del servicio.

    Recibe los headers del request (nombres en minúsculas) y devuelve `anonymous` si no hay
    credenciales, `authenticated` con el `user_id` si son válidas o `rejected` si no lo son.
    """

    async def __call__(self, headers: dict[str, str]) -> AuthResult: ...


def _decode_headers(scope: Scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}


def _level_for(status_code: int) -> int:
    if status_code >= 500:
        return logging.ERROR
    if status_code >= 400:
        return logging.WARNING
    return logging.INFO


class RequestLogMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        authenticator: Authenticator | None = None,
        exclude_paths: Iterable[str] = DEFAULT_EXCLUDE_PATHS,
    ) -> None:
        self.app = app
        self.authenticator = authenticator
        self.exclude_paths = frozenset(exclude_paths)
        self.logger = get_logger("ticketera_logging.http")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in self.exclude_paths:
            await self.app(scope, receive, send)
            return

        # 1. Timer
        t0 = perf_counter()

        # 2. Identificación del request
        clear_contextvars()
        headers = _decode_headers(scope)
        request_id = headers.get(REQUEST_ID_HEADER.lower())
        if not is_valid_request_id(request_id):
            request_id = new_request_id()
        bind_contextvars(request_id=request_id)

        status_code: int | None = None
        auth = AuthResult.anonymous()
        error_type: str | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_headers = [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != _REQUEST_ID_HEADER_KEY
                ]
                response_headers.append((_REQUEST_ID_HEADER_KEY, request_id.encode("latin-1")))
                message = {**message, "headers": response_headers}
            await send(message)

        try:
            # 3. Autenticación
            if self.authenticator is not None:
                auth = await self.authenticator(headers)
            scope.setdefault("state", {})[AUTH_STATE_KEY] = auth
            if auth.outcome is AuthOutcome.REJECTED:
                await self._reject(send_with_request_id, auth)
                return
            if auth.outcome is AuthOutcome.AUTHENTICATED and auth.user_id:
                bind_user(auth.user_id)

            # 4. Endpoint
            await self.app(scope, receive, send_with_request_id)
        except Exception as exc:
            status_code = 500
            error_type = type(exc).__name__
            raise
        finally:
            # 5. Registro
            self._log(scope, status_code or 500, (perf_counter() - t0) * 1000, auth, error_type)

    @staticmethod
    async def _reject(send: Send, auth: AuthResult) -> None:
        body = json.dumps({"detail": auth.detail}).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("latin-1")),
        ]
        if auth.status_code == 401:
            headers.append((b"www-authenticate", b"Bearer"))
        await send({"type": "http.response.start", "status": auth.status_code, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    def _log(
        self, scope: Scope, status_code: int, duration_ms: float, auth: AuthResult, error_type: str | None
    ) -> None:
        fields: dict[str, Any] = {
            "method": scope.get("method"),
            "path": scope.get("path"),
            "status_code": status_code,
            "duration_ms": round(duration_ms, 3),
            "auth": auth.outcome.value,
        }
        route = getattr(scope.get("route"), "path", None)
        if route:
            fields["route"] = route
        query = scope.get("query_string", b"").decode("latin-1")
        if query:
            fields["query"] = mask_query(query)
        if auth.outcome is AuthOutcome.AUTHENTICATED and auth.user_id:
            fields["user_id"] = auth.user_id
        client = scope.get("client")
        if client:
            fields["client_ip"] = client[0]
        if error_type:
            fields["error_type"] = error_type
        self.logger.log(_level_for(status_code), HTTP_REQUEST_EVENT, **fields)
