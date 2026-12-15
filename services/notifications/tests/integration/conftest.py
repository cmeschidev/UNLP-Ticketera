"""PostgreSQL y Redis efímeros (testcontainers) para los tests de integración de notifications.

La base se aprovisiona con `ticketera-db` (usuario y schema `notifications`) y se migra con
`reflex db migrate`, igual que en el contenedor.
"""

import importlib.util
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

from notifications.container import Container
from notifications.infrastructure.models import PlantillaRow
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair
from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin

SERVICE_DIR = Path(__file__).resolve().parents[2]
KEYPAIR = generate_keypair("k-int")
TABLES = ("notificacion", "idempotencia_envio", "log_entry", "plantilla")
MIGRACION_COLA = SERVICE_DIR / "alembic" / "versions" / "9c3e5b7a2d41_cola_y_plantillas.py"
MIGRACION_COMPRA = SERVICE_DIR / "alembic" / "versions" / "b7e4d2a9c513_plantillas_de_compra.py"
MIGRACION_IDENTITY = SERVICE_DIR / "alembic" / "versions" / "d4a1f7c3e925_plantillas_de_identity.py"


def _modulo(ruta: Path):
    spec = importlib.util.spec_from_file_location(ruta.stem, ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def sembrar_plantillas_del_sistema(conn) -> None:
    """Las doce plantillas del sistema, como las dejan las migraciones."""
    for migracion in (MIGRACION_COLA, MIGRACION_COMPRA, MIGRACION_IDENTITY):
        _modulo(migracion).sembrar(conn, PlantillaRow.__table__)


def run_migrations(database_url: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": database_url}
    return subprocess.run(
        [sys.executable, "-m", "reflex", "db", "migrate"],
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
        provision(conn, "notifications", "notifications")
    url = build_database_url(admin_url, "notifications", "notifications")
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
    """La base migrada al empezar cada test: sin envíos y solo con las plantillas del sistema."""
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
        sembrar_plantillas_del_sistema(conn)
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
    settings = NotificationsSettings(database_url=database_url, redis_url=redis_url)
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
