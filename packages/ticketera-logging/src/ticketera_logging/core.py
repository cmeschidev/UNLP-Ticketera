"""Configuración del pipeline: structlog sobre el `logging` estándar.

Los loggers de structlog y los de las librerías terminan en el root logger, cuyos handlers
comparten un único `ProcessorFormatter`. Así todos los eventos salen con el mismo formato
JSON, con el contexto del request y ya enmascarados, por stdout, archivo y (opcionalmente)
base de datos.
"""

import atexit
import logging
import logging.handlers
import sys
from typing import Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

from ticketera_logging.config import LoggingConfig, load_config
from ticketera_logging.db import DatabaseOutput
from ticketera_logging.masking import mask_sensitive

FILE_BACKUP_COUNT = 30


class _State:
    handlers: list[logging.Handler] = []
    db_output: DatabaseOutput | None = None
    atexit_registered = False


class StdoutHandler(logging.StreamHandler):
    """Escribe en el `sys.stdout` vigente al emitir, aunque se haya reemplazado después de configurar."""

    def __init__(self) -> None:
        super().__init__(sys.stdout)

    @property
    def stream(self):  # type: ignore[override]
        return sys.stdout

    @stream.setter
    def stream(self, value) -> None:
        pass


def _add_service(service_name: str) -> Processor:
    def add_service(logger: WrappedLogger, method_name: str, event_dict: EventDict) -> EventDict:
        event_dict["service"] = service_name
        return event_dict

    return add_service


def build_formatter(service_name: str) -> structlog.stdlib.ProcessorFormatter:
    return structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _add_service(service_name),
            mask_sensitive,
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
    )


def _build_handlers(config: LoggingConfig, formatter: logging.Formatter) -> list[logging.Handler]:
    config.file_path.parent.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        StdoutHandler(),
        logging.handlers.TimedRotatingFileHandler(
            config.file_path, when="midnight", utc=True, backupCount=FILE_BACKUP_COUNT, encoding="utf-8"
        ),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
    return handlers


def configure_logging(service_name: str) -> LoggingConfig:
    """Configura el logging del servicio a partir de las variables de entorno.

    Se llama una vez al iniciar. Si se vuelve a llamar, reemplaza la configuración anterior.
    """
    config = load_config(service_name)
    _uninstall()

    formatter = build_formatter(service_name)
    handlers = _build_handlers(config, formatter)
    if config.to_db:
        _State.db_output = DatabaseOutput(config.database_url, formatter)
        handlers.append(_State.db_output.queue_handler)

    root = logging.getLogger()
    root.setLevel(config.level)
    for handler in handlers:
        root.addHandler(handler)
    _State.handlers = handlers

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    if not _State.atexit_registered:
        atexit.register(shutdown_logging)
        _State.atexit_registered = True
    return config


def get_logger(name: str | None = None, **initial_values: Any) -> structlog.stdlib.BoundLogger:
    return structlog.stdlib.get_logger(name, **initial_values)


def shutdown_logging() -> None:
    """Escribe en la base los eventos encolados y detiene la salida a base de datos.

    Stdout y archivo siguen activos. Se registra con `atexit` y puede llamarse más de una vez.
    """
    output, _State.db_output = _State.db_output, None
    if output is None:
        return
    logging.getLogger().removeHandler(output.queue_handler)
    if output.queue_handler in _State.handlers:
        _State.handlers.remove(output.queue_handler)
    output.stop()


def _uninstall() -> None:
    """Quita los handlers instalados por una configuración anterior."""
    shutdown_logging()
    root = logging.getLogger()
    for handler in _State.handlers:
        root.removeHandler(handler)
        handler.close()
    _State.handlers = []
