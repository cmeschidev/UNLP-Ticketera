import uuid
from collections.abc import Callable, Iterator

import psycopg
import pytest
from testcontainers.community.postgres import PostgresContainer

from ticketera_dbtools import build_database_url, deprovision
from ticketera_dbtools.provision import connect_admin, to_libpq_url

POSTGRES_IMAGE = "postgres:16-alpine"


def start_postgres() -> PostgresContainer:
    return PostgresContainer(POSTGRES_IMAGE, dbname="ticketera", driver="psycopg").start()


@pytest.fixture(scope="session")
def postgres_factory() -> Callable[[], PostgresContainer]:
    return start_postgres


@pytest.fixture(scope="session")
def postgres() -> Iterator[PostgresContainer]:
    container = start_postgres()
    yield container
    container.stop()


@pytest.fixture(scope="session")
def admin_url(postgres: PostgresContainer) -> str:
    return postgres.get_connection_url()


@pytest.fixture
def admin_conn(admin_url: str) -> Iterator[psycopg.Connection]:
    with connect_admin(admin_url) as conn:
        yield conn


@pytest.fixture
def service_name(admin_conn: psycopg.Connection) -> Iterator[Callable[[], str]]:
    """Genera nombres de servicio únicos y los desaprovisiona al terminar el test."""
    names: list[str] = []

    def _new() -> str:
        name = f"svc_{uuid.uuid4().hex[:8]}"
        names.append(name)
        return name

    yield _new
    for name in names:
        deprovision(admin_conn, name)


@pytest.fixture
def connect_service(admin_url: str) -> Callable[..., psycopg.Connection]:
    """Conexión como el usuario del servicio, usando el DATABASE_URL que informa la herramienta."""

    def _connect(service: str, password: str | None = None) -> psycopg.Connection:
        url = build_database_url(admin_url, service, password or service)
        return psycopg.connect(to_libpq_url(url), autocommit=True)

    return _connect


@pytest.fixture
def schema_exists(admin_conn: psycopg.Connection) -> Callable[[str], bool]:
    def _exists(schema: str) -> bool:
        row = admin_conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (schema,)).fetchone()
        return row is not None

    return _exists
