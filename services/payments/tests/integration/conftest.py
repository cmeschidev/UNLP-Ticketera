"""PostgreSQL y Redis efímeros (testcontainers) para los tests de integración de payments.

La base se aprovisiona con `ticketera-db` (usuario y schema `payments`) y se migra con
`reflex db migrate`, igual que en el contenedor.
"""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Engine, create_engine, text
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from payments.container import Container
from payments.infrastructure.redis_client import crear_cliente_redis
from payments.presentation.api.app import create_app
from payments.settings import PaymentsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair
from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin

SERVICE_DIR = Path(__file__).resolve().parents[2]
KEYPAIR = generate_keypair("k-int")


TABLES = (
    "asiento",
    "transaccion",
    "cobro",
    "intento_pago",
    "idempotencia",
    "notificacion_gateway",
    "bitacora_intento",
    "outbox",
    "retencion_evento",
    "liquidacion_linea",
    "liquidacion",
    "fake_gw_cobro",
    "log_entry",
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
        provision(conn, "payments", "payments")
    url = build_database_url(admin_url, "payments", "payments")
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
    """La base migrada y vacía al empezar cada test (TRUNCATE no dispara los triggers del ledger)."""
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    return engine


@pytest.fixture
def redis_client(redis_url):
    import redis

    client = redis.Redis.from_url(redis_url, decode_responses=True)
    client.flushdb()
    yield client
    client.close()


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    container = RedisContainer("redis:7-alpine").start()
    yield f"redis://{container.get_container_host_ip()}:{container.get_exposed_port(6379)}/0"
    container.stop()


@pytest.fixture
def container(engine, database_url, redis_url) -> Container:
    settings = PaymentsSettings(database_url=database_url, redis_url=redis_url)
    return Container(
        settings,
        load_config({}),
        engine=engine,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )


@pytest.fixture
async def client(container):
    transport = httpx.ASGITransport(app=create_app(container, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


# --- App real servida por HTTP (gateways simulados, webhooks y adaptadores reales) ---------------

import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import uvicorn  # noqa: E402


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def servidor(db, database_url, redis_url, redis_client):
    """payments servido en 127.0.0.1:<puerto> con su propio contenedor; devuelve `(base_url, container)`."""
    puerto = _puerto_libre()
    base = f"http://127.0.0.1:{puerto}"
    settings = PaymentsSettings(database_url=database_url, redis_url=redis_url, api_interna_url=base, simulador=True)
    c = Container(
        settings,
        load_config({}),
        engine=db,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        reintentar_con_espera=False,
    )
    c.enviador_webhooks.espera_inicial = 0.05
    server = uvicorn.Server(
        uvicorn.Config(create_app(c, run_lifespan=False), host="127.0.0.1", port=puerto, log_level="warning")
    )
    hilo = threading.Thread(target=server.run, daemon=True)
    hilo.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield base, c
    server.should_exit = True
    hilo.join(timeout=10)
