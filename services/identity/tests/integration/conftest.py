"""PostgreSQL y Redis efímeros (testcontainers) para los tests de integración de identity.

La base se aprovisiona con `ticketera-db` (usuario y schema `identity`) y se migra con
`reflex db migrate`, igual que en el contenedor.
"""

import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog
from sqlalchemy import Engine, create_engine, text
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin
from ticketera_logging import core

SERVICE_DIR = Path(__file__).resolve().parents[2]
TABLES = (
    "token_recuperacion",
    "solicitud_rol",
    "usuario_rol",
    "refresh_token",
    "sesion_refresh",
    "usuario",
    "outbox",
    "log_entry",
    "cliente_servicio_rol",
    "cliente_servicio",
)


def run_migrations(database_url: str, *args: str) -> subprocess.CompletedProcess:
    """`reflex db migrate`, o `alembic <args>` si se pasan argumentos."""
    env = {**os.environ, "DATABASE_URL": database_url}
    cmd = [sys.executable, "-m", "alembic", *args] if args else [sys.executable, "-m", "reflex", "db", "migrate"]
    return subprocess.run(
        cmd,
        cwd=SERVICE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


@pytest.fixture(scope="session")
def postgres() -> Iterator[PostgresContainer]:
    container = PostgresContainer("postgres:16-alpine", dbname="ticketera", driver="psycopg").start()
    yield container
    container.stop()


@pytest.fixture(scope="session")
def database_url(postgres) -> str:
    admin_url = postgres.get_connection_url().replace("postgresql+psycopg://", "postgresql://")
    with connect_admin(admin_url) as conn:
        provision(conn, "identity", "identity")
    url = build_database_url(admin_url, "identity", "identity")
    result = run_migrations(url)
    assert result.returncode == 0, result.stdout + result.stderr
    return url


@pytest.fixture(scope="session")
def engine(database_url) -> Iterator[Engine]:
    engine = create_engine(database_url, pool_size=20, max_overflow=10)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine) -> Engine:
    """La base migrada y vacía al empezar cada test."""
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    return engine


@pytest.fixture(scope="session")
def redis_container() -> Iterator[RedisContainer]:
    container = RedisContainer("redis:7-alpine").start()
    yield container
    container.stop()


@pytest.fixture(scope="session")
def redis_url(redis_container) -> str:
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    return f"redis://{host}:{port}/0"


@pytest.fixture
def redis_client(redis_url):
    import redis

    client = redis.Redis.from_url(redis_url, decode_responses=True)
    client.flushdb()
    yield client
    client.close()


@pytest.fixture(autouse=True)
def clean_logging(monkeypatch, tmp_path):
    for var in ("LOG_LEVEL", "LOG_FILE_PATH", "LOG_TO_DB"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    structlog.contextvars.clear_contextvars()
    yield
    core._uninstall()
    structlog.contextvars.clear_contextvars()
    structlog.reset_defaults()
    logging.getLogger().setLevel(logging.WARNING)


# --- API ----------------------------------------------------------------------------------------

import json  # noqa: E402

import httpx  # noqa: E402

from identity.container import Container  # noqa: E402
from identity.infrastructure.ratelimit import crear_cliente_redis  # noqa: E402
from identity.presentation.api.app import create_app  # noqa: E402
from identity.settings import IdentitySettings  # noqa: E402
from ticketera_auth import load_config  # noqa: E402
from ticketera_logging import configure_logging  # noqa: E402


@pytest.fixture(scope="session")
def signing_key_path(tmp_path_factory) -> str:
    return str(tmp_path_factory.mktemp("keys") / "signing.pem")


@pytest.fixture
def make_container(db, database_url, redis_url, redis_client, signing_key_path):
    def _make(**overrides) -> Container:
        settings = IdentitySettings(
            database_url=database_url, redis_url=redis_url, signing_key_path=signing_key_path, **overrides
        )
        return Container(settings, load_config({}), engine=db, redis_client=crear_cliente_redis(redis_url))

    return _make


@pytest.fixture
def make_client():
    def _make(container: Container, **app_kwargs) -> httpx.AsyncClient:
        app = create_app(container, **{"run_lifespan": False, **app_kwargs})
        transport = httpx.ASGITransport(app=app, client=("10.1.1.1", 5000))
        return httpx.AsyncClient(transport=transport, base_url="http://testserver")

    return _make


@pytest.fixture
def container(make_container) -> Container:
    c = make_container()
    c.bootstrap()
    return c


@pytest.fixture
async def client(container, make_client):
    async with make_client(container) as client:
        yield client


@pytest.fixture
def stdout_events(capsys):
    configure_logging("identity")
    logging.getLogger("httpx").disabled = True
    capsys.readouterr()

    def _read() -> list[dict]:
        return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]

    yield _read
    logging.getLogger("httpx").disabled = False
