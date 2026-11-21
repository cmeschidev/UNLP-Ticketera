"""Enmascarado de datos sensibles en los eventos de log."""

from typing import Any
from urllib.parse import unquote_plus

from structlog.typing import EventDict, WrappedLogger

MASK = "***"
SENSITIVE_KEYS = frozenset(
    {"password", "token", "access_token", "refresh_token", "authorization", "secret", "api_key"}
)


def is_sensitive(key: object) -> bool:
    return isinstance(key, str) and key.lower() in SENSITIVE_KEYS


def mask_value(value: Any) -> Any:
    """Devuelve una copia de `value` con los valores de las claves sensibles reemplazados."""
    if isinstance(value, dict):
        return {k: MASK if is_sensitive(k) else mask_value(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [mask_value(v) for v in value]
    return value


def mask_sensitive(logger: WrappedLogger, method_name: str, event_dict: EventDict) -> EventDict:
    """Procesador de structlog que enmascara las claves sensibles en todo el evento."""
    return mask_value(event_dict)


def mask_query(query: str) -> str:
    """Enmascara los parámetros sensibles de un query string conservando el resto tal cual."""
    if not query:
        return query
    parts = []
    for pair in query.split("&"):
        key, sep, _ = pair.partition("=")
        parts.append(f"{key}={MASK}" if is_sensitive(unquote_plus(key)) else pair)
    return "&".join(parts)
