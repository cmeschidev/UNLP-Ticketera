import logging
import uuid
from collections.abc import Callable, Iterator

import psycopg
import pytest
import structlog
from sqlalchemy import create_engine
from sqlmodel import SQLModel
from testcontainers.community.postgres import PostgresContainer

from ticketera_dbtools import build_database_url, deprovision, provision
from ticketera_dbtools.provision import connect_admin
from ticketera_logging import LogEntry, core

LOG_VARS = ("LOG_LEVEL", "LOG_FILE_PATH", "LOG_TO_DB", "DATABASE_URL")


@pytest.fixture(scope="session")
def admin_url() -> Iterator[str]:
    container = PostgresContainer("postgres:16-alpine", dbname="ticketera", driver="psycopg").start()
    yield container.get_connection_url()
    container.stop()


@pytest.fixture
def admin_conn(admin_url: str) -> Iterator[psycopg.Connection]:
    with connect_admin(admin_url) as conn:
        yield conn


@pytest.fixture
def service(admin_conn: psycopg.Connection, admin_url: str) -> Iterator[tuple[str, str]]:
    """Servicio aprovisionado con ticketera-db y con la tabla `log_entry` creada en su schema.

    Devuelve `(nombre, DATABASE_URL)`.
    """
    name = f"svc_{uuid.uuid4().hex[:8]}"
    provision(admin_conn, name)
    url = build_database_url(admin_url, name, name)
    engine = create_engine(url)
    # Equivale a la migración del servicio que incluye LogEntry.
    SQLModel.metadata.create_all(engine, tables=[LogEntry.__table__])
    engine.dispose()
    yield name, url
    deprovision(admin_conn, name)


@pytest.fixture(autouse=True)
def clean_logging(monkeypatch, tmp_path) -> Iterator[None]:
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
def log_to_db(monkeypatch, service) -> Callable[[], str]:
    """Activa LOG_TO_DB contra el schema del servicio y configura el logging."""
    name, url = service
    monkeypatch.setenv("LOG_TO_DB", "true")
    monkeypatch.setenv("DATABASE_URL", url)

    def _configure() -> str:
        core.configure_logging(name)
        return name

    return _configure


@pytest.fixture
def fetch_entries(admin_conn) -> Callable[..., list[dict]]:
    """Filas de `log_entry` del schema del servicio, como diccionarios."""

    def _fetch(schema: str, where: str = "TRUE") -> list[dict]:
        cur = admin_conn.cursor(row_factory=psycopg.rows.dict_row)
        return cur.execute(f'SELECT * FROM "{schema}".log_entry WHERE {where} ORDER BY id').fetchall()

    return _fetch
