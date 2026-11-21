"""Logging estructurado y bitácora de solicitudes HTTP comunes a los microservicios."""

from ticketera_logging.config import LoggingConfig, load_config
from ticketera_logging.context import REQUEST_ID_HEADER, bind_user, outgoing_headers
from ticketera_logging.core import configure_logging, get_logger, shutdown_logging
from ticketera_logging.db import LogEntry
from ticketera_logging.masking import SENSITIVE_KEYS
from ticketera_logging.middleware import (
    AuthOutcome,
    AuthResult,
    Authenticator,
    RequestLogMiddleware,
    get_auth_result,
)

__all__ = [
    "REQUEST_ID_HEADER",
    "SENSITIVE_KEYS",
    "AuthOutcome",
    "AuthResult",
    "Authenticator",
    "LogEntry",
    "LoggingConfig",
    "RequestLogMiddleware",
    "bind_user",
    "configure_logging",
    "get_auth_result",
    "get_logger",
    "load_config",
    "outgoing_headers",
    "shutdown_logging",
]
