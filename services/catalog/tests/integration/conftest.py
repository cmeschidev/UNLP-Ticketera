"""PostgreSQL y Redis efímeros (testcontainers) para los tests de integración de catalog.

La base se aprovisiona con `ticketera-db` (usuario y schema `catalog`) y se migra con
`reflex db migrate`, igual que en el contenedor.
"""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Engine, create_engine
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from catalog.container import Container
from catalog.infrastructure.redis_client import crear_cliente_redis
from catalog.presentation.api.app import create_app
from catalog.settings import CatalogSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair
from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin

SERVICE_DIR = Path(__file__).resolve().parents[2]
KEYPAIR = generate_keypair("k-int")


def run_migrations(database_url: str, *args: str) -> subprocess.CompletedProcess:
    """`reflex db migrate`, o `alembic <args>` si se pasan argumentos."""
    env = {**os.environ, "DATABASE_URL": database_url}
    cmd = (
        [sys.executable, "-m", "alembic", *args]
        if args
        else [sys.executable, "-m", "reflex", "db", "migrate"]
    )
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
        provision(conn, "catalog", "catalog")
    url = build_database_url(admin_url, "catalog", "catalog")
    result = run_migrations(url)
    assert result.returncode == 0, result.stdout + result.stderr
    return url


@pytest.fixture(scope="session")
def engine(database_url) -> Iterator[Engine]:
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    container = RedisContainer("redis:7-alpine").start()
    yield f"redis://{container.get_container_host_ip()}:{container.get_exposed_port(6379)}/0"
    container.stop()


@pytest.fixture
def container(engine, database_url, redis_url) -> Container:
    settings = CatalogSettings(database_url=database_url, redis_url=redis_url)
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
