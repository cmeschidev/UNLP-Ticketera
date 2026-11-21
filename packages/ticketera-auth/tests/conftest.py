import json
import logging

import pytest
import structlog

from ticketera_auth import config as auth_config
from ticketera_auth import middleware as auth_middleware
from ticketera_auth.testing import TestKeypair, generate_keypair
from ticketera_logging import core

AUTH_VARS = (
    "AUTH_ISSUER",
    "AUTH_JWKS_URL",
    "AUTH_JWKS_TTL_SECONDS",
    "AUTH_JWKS_MIN_INTERVAL_SECONDS",
    "AUTH_JWKS_TIMEOUT_SECONDS",
    "AUTH_IDENTITY_PUBLIC_URL",
    "AUTH_IDENTITY_UI_URL",
    "AUTH_ALLOWED_ORIGINS",
)
LOG_VARS = ("LOG_LEVEL", "LOG_FILE_PATH", "LOG_TO_DB", "DATABASE_URL")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    """Cada test corre sin variables AUTH_*/LOG_*, en una carpeta vacía y sin cachés del proceso."""
    for var in (*AUTH_VARS, *LOG_VARS):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    auth_config.get_auth_config.cache_clear()
    auth_middleware.default_validator.cache_clear()
    structlog.contextvars.clear_contextvars()
    yield
    auth_config.get_auth_config.cache_clear()
    auth_middleware.default_validator.cache_clear()
    core._uninstall()
    structlog.contextvars.clear_contextvars()
    structlog.reset_defaults()
    logging.getLogger().setLevel(logging.WARNING)


@pytest.fixture(scope="session")
def keypair() -> TestKeypair:
    return generate_keypair("k1")


@pytest.fixture(scope="session")
def other_keypair() -> TestKeypair:
    """Una clave que identity no publicó (con el mismo `kid` que `keypair`)."""
    return generate_keypair("k1")


@pytest.fixture
def stdout_events(capsys):
    """Eventos JSON emitidos por stdout desde la última llamada (requiere `configure_logging`)."""

    def _read() -> list[dict]:
        return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]

    return _read
