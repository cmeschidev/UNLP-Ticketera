"""Contexto por request: `request_id`, `user_id` y propagación a otros servicios."""

import re
import uuid

from structlog.contextvars import bind_contextvars, get_contextvars

REQUEST_ID_HEADER = "X-Request-ID"
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def is_valid_request_id(value: str | None) -> bool:
    return value is not None and REQUEST_ID_RE.fullmatch(value) is not None


def new_request_id() -> str:
    return uuid.uuid4().hex


def bind_user(user_id: str) -> None:
    """Agrega `user_id` al contexto de los logs del request en curso."""
    bind_contextvars(user_id=user_id)


def outgoing_headers() -> dict[str, str]:
    """Headers a agregar en una llamada a otro servicio para propagar el `request_id`."""
    request_id = get_contextvars().get("request_id")
    return {REQUEST_ID_HEADER: request_id} if request_id else {}
