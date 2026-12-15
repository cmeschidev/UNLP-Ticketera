"""PostgreSQL y Redis efímeros (testcontainers) para los tests de integración de sales.

La base se aprovisiona con `ticketera-db` (usuario y schema `sales`) y se migra con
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

from sales.container import Container
from sales.infrastructure.redis_client import crear_cliente_redis
from sales.presentation.api.app import create_app
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair
from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin

SERVICE_DIR = Path(__file__).resolve().parents[2]
KEYPAIR = generate_keypair("k-int")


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
        provision(conn, "sales", "sales")
    url = build_database_url(admin_url, "sales", "sales")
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


class CuentasFalsas:
    """Identity falso para el checkout con sesión (etapa2-sales-compra-confirmada, design D5): sin
    datos, como si identity no respondiera, salvo que el test los cargue."""

    def __init__(self):
        self.datos = None
        self.tokens: list[str] = []

    def datos_de(self, access_token):
        self.tokens.append(access_token)
        return self.datos


@pytest.fixture
def container(engine, database_url, redis_url) -> Container:
    settings = SalesSettings(database_url=database_url, redis_url=redis_url)
    return Container(
        settings,
        load_config({}),
        engine=engine,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        cuentas=CuentasFalsas(),
    )


@pytest.fixture
async def client(container):
    transport = httpx.ASGITransport(app=create_app(container, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def sembrar_evento(
    engine: Engine, evento_id: int | str, *, campo: int = 200, filas: str = "AB", por_fila: int = 5
) -> dict:
    """Crea un evento a la venta desde ayer, con "Platea" numerada y "Campo" general. Los ids son texto:
    `sembrar_evento(engine, 99000)` crea el evento `"99000"`."""
    from dataclasses import replace
    from datetime import UTC, datetime, timedelta

    from fabricas import config, sector_general, sector_numerado

    from sales.domain.valores import VentanaDeVentas
    from sales.infrastructure.sql import UnidadDeTrabajoSql

    ahora = datetime.now(UTC)
    platea = sector_numerado(int(evento_id) * 10 + 1, filas=filas, por_fila=por_fila)
    general = sector_general(int(evento_id) * 10 + 2, capacidad=campo)
    cfg = config(evento_id, sectores=(platea, general))
    cfg = replace(cfg, ventas=VentanaDeVentas(ahora - timedelta(days=1), cfg.ventas.hasta))
    with UnidadDeTrabajoSql(engine)() as repo:
        repo.crear(cfg, ahora)
    return {
        "id": cfg.evento_id,
        "config": cfg,
        "platea": platea.sector_evento_id,
        "campo": general.sector_evento_id,
        "asientos": [a.asiento_evento_id for a in platea.asientos],
    }


def borrar_evento(engine: Engine, evento_id: int | str) -> None:
    from sqlalchemy import text

    with engine.begin() as conn:
        e = {"e": str(evento_id)}
        conn.execute(text("DELETE FROM intento_reserva WHERE evento_id = :e"), e)
        conn.execute(text("DELETE FROM outbox WHERE datos->>'evento_id' = :e"), e)
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), e)


class CatalogoCaido:
    """Catalog que no responde, para tests que corren el `lifespan` sin querer sincronizar eventos:
    la tarea de catalog reintenta sin cambiar ni suspender nada (etapa1-sales-eventos-catalog)."""

    def listar(self):
        from sales.domain.errores import CatalogoNoDisponible

        raise CatalogoNoDisponible("catalog no disponible en este test")

    def obtener_configuracion(self, evento_id):
        return self.listar()
