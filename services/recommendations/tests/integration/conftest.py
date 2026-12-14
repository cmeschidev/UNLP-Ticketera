"""PostgreSQL efímero (testcontainers) para los tests de integración de recommendations.

La base se aprovisiona con `ticketera-db` (usuario y schema `recommendations`) y se migra con
`reflex db migrate`, igual que en el contenedor.
"""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from recommendations.container import Container
from recommendations.presentation.api.app import create_app
from recommendations.settings import RecommendationsSettings
from sqlalchemy import Engine, create_engine, text
from testcontainers.community.postgres import PostgresContainer

from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair
from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin

SERVICE_DIR = Path(__file__).resolve().parents[2]
KEYPAIR = generate_keypair("k-int")
TABLES = ("preferencia", "vista", "log_entry")
REVISION_INICIAL = "c7a91e3b5d2f"


def run_migrations(database_url: str, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": database_url}
    return subprocess.run(
        [sys.executable, "-m", "reflex", "db", *args] if args else [sys.executable, "-m", "reflex", "db", "migrate"],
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
        provision(conn, "recommendations", "recommendations")
    url = build_database_url(admin_url, "recommendations", "recommendations")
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
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    return engine


@pytest.fixture
def container(engine, database_url) -> Container:
    settings = RecommendationsSettings(database_url=database_url)
    return Container(
        settings,
        load_config({}),
        engine=engine,
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )


@pytest.fixture
async def client(container):
    transport = httpx.ASGITransport(app=create_app(container, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
