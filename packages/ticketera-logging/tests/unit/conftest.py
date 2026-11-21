import json
import logging
import logging.handlers

import pytest
import structlog

from ticketera_logging import core

LOG_VARS = ("LOG_LEVEL", "LOG_FILE_PATH", "LOG_TO_DB", "DATABASE_URL")


@pytest.fixture(autouse=True)
def clean_logging(monkeypatch, tmp_path):
    """Cada test corre en una carpeta vacía, sin variables de logging y sin configuración previa."""
    for var in LOG_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    structlog.contextvars.clear_contextvars()
    yield
    core._uninstall()
    structlog.contextvars.clear_contextvars()
    structlog.reset_defaults()
    logging.getLogger().setLevel(logging.WARNING)


@pytest.fixture
def stdout_events(capsys):
    """Devuelve los eventos JSON emitidos por stdout desde la última llamada."""

    def _read() -> list[dict]:
        return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]

    return _read


@pytest.fixture
def file_handler():
    """Devuelve el handler de archivo instalado por `configure_logging`."""

    def _get() -> logging.handlers.TimedRotatingFileHandler:
        handlers = logging.getLogger().handlers
        return next(h for h in handlers if isinstance(h, logging.handlers.TimedRotatingFileHandler))

    return _get
