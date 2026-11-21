"""Salida de los logs a la tabla `log_entry` del schema del servicio.

Los eventos se formatean en el hilo que los emite (con su contexto y ya enmascarados), se
encolan en un `QueueHandler` acotado y un `QueueListener` los inserta en la base desde su
propio hilo, de modo que una base lenta o caída no bloquea ni rompe al servicio.
"""

import json
import logging
import logging.handlers
import queue
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, TextIO

from sqlalchemy import BigInteger, Column, DateTime, Engine, Identity, Index, create_engine, insert
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

QUEUE_MAXSIZE = 10_000
WARNING_INTERVAL_S = 60.0
CONNECT_TIMEOUT_S = 5


class LogEntry(SQLModel, table=True):
    """Tabla `log_entry`. Sin schema explícito: queda en el schema propio de cada servicio."""

    __tablename__ = "log_entry"
    __table_args__ = (
        Index("ix_log_entry_timestamp", "timestamp"),
        Index("ix_log_entry_event", "event"),
        Index("ix_log_entry_request_id", "request_id"),
    )

    id: int | None = Field(default=None, sa_column=Column(BigInteger, Identity(), primary_key=True))
    timestamp: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    level: str
    service: str
    logger: str
    event: str
    request_id: str | None = None
    user_id: str | None = None
    payload: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))


class RateLimitedWarning:
    """Escribe avisos en `stderr` como máximo una vez cada `interval` segundos."""

    def __init__(
        self,
        interval: float = WARNING_INTERVAL_S,
        clock: Callable[[], float] = time.monotonic,
        stream: TextIO | None = None,
    ) -> None:
        self.interval = interval
        self.clock = clock
        self.stream = stream
        self._last: float | None = None
        self._lock = threading.Lock()

    def warn(self, message: str) -> bool:
        now = self.clock()
        with self._lock:
            if self._last is not None and now - self._last < self.interval:
                return False
            self._last = now
        print(f"ticketera-logging: {message}", file=self.stream or sys.stderr, flush=True)
        return True


# Marca el hilo mientras el DatabaseHandler escribe: lo que logueen SQLAlchemy o psycopg
# durante la escritura no se vuelve a encolar (evita logs recursivos).
_writing = threading.local()


def _is_writing() -> bool:
    return getattr(_writing, "active", False)


def entry_from_event(event: dict[str, Any]) -> dict[str, Any]:
    """Valores de las columnas de `log_entry` para un evento ya procesado."""
    return {
        "timestamp": datetime.fromisoformat(event["timestamp"]),
        "level": event.get("level", ""),
        "service": event.get("service", ""),
        "logger": event.get("logger", ""),
        "event": str(event.get("event", "")),
        "request_id": event.get("request_id"),
        "user_id": event.get("user_id"),
        "payload": event,
    }


class DatabaseHandler(logging.Handler):
    """Inserta una fila en `log_entry` por evento. Ante cualquier error descarta el evento."""

    def __init__(self, engine: Engine, warning: RateLimitedWarning) -> None:
        super().__init__()
        self.engine = engine
        self.warning = warning
        self._insert = insert(LogEntry.__table__)

    def emit(self, record: logging.LogRecord) -> None:
        _writing.active = True
        try:
            values = entry_from_event(json.loads(record.getMessage()))
            with self.engine.begin() as conn:
                conn.execute(self._insert, values)
        except Exception as exc:  # noqa: BLE001 - el logging nunca debe romper al servicio
            self.warning.warn(f"no se pudo guardar un log en la base, se descarta ({type(exc).__name__}: {exc})")
        finally:
            _writing.active = False


class BoundedQueueHandler(logging.handlers.QueueHandler):
    """`QueueHandler` que descarta (con aviso) cuando la cola está llena."""

    def __init__(self, q: queue.Queue, warning: RateLimitedWarning) -> None:
        super().__init__(q)
        self.warning = warning

    def emit(self, record: logging.LogRecord) -> None:
        if _is_writing():
            return
        super().emit(record)

    def enqueue(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            self.warning.warn("la cola de logs para la base está llena, se descartan eventos")


def create_log_engine(database_url: str) -> Engine:
    return create_engine(
        database_url,
        pool_size=1,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_S},
    )


class DatabaseOutput:
    """Agrupa la cola, el listener y el engine de la salida a base de datos."""

    def __init__(self, database_url: str, formatter: logging.Formatter, maxsize: int = QUEUE_MAXSIZE) -> None:
        self.warning = RateLimitedWarning()
        self.engine = create_log_engine(database_url)
        self.queue: queue.Queue = queue.Queue(maxsize=maxsize)
        self.queue_handler = BoundedQueueHandler(self.queue, self.warning)
        self.queue_handler.setFormatter(formatter)
        self.listener = logging.handlers.QueueListener(self.queue, DatabaseHandler(self.engine, self.warning))
        self.listener.start()

    def stop(self) -> None:
        """Detiene el listener después de escribir los eventos pendientes."""
        self.listener.stop()
        self.engine.dispose()
