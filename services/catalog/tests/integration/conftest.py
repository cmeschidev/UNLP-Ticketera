"""PostgreSQL y Redis efímeros (testcontainers) para los tests de integración de catalog.

La base se aprovisiona con `ticketera-db` (usuario y schema `catalog`) y se migra con
`reflex db migrate`, igual que en el contenedor.
"""

import os
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, date, datetime
from datetime import time as hora
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, delete, event, func, insert, select, true
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from catalog.application.cache_listado import SinCacheDeListado
from catalog.container import Container
from catalog.infrastructure.models import EventoRow, SectorRow
from catalog.infrastructure.redis_client import crear_cliente_redis
from catalog.presentation.api.app import create_app
from catalog.settings import CatalogSettings
from ticketera_auth import JwksKeyProvider, StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair
from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin

SERVICE_DIR = Path(__file__).resolve().parents[2]
KEYPAIR = generate_keypair("k-int")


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


@pytest.fixture(autouse=True)
def redis_limpio(request):
    """Cada test arranca con Redis vacío: la caché del listado no arrastra páginas de otro test."""
    if "redis_url" not in request.fixturenames:
        yield
        return
    cliente = crear_cliente_redis(request.getfixturevalue("redis_url"))
    cliente.flushdb()
    yield
    cliente.close()


@pytest.fixture
def container(engine, database_url, redis_url) -> Container:
    settings = CatalogSettings(database_url=database_url, redis_url=redis_url)
    return Container(
        settings,
        load_config({}),
        engine=engine,
        redis_client=crear_cliente_redis(redis_url),
        # Sin caché del listado: estos tests escriben la base directo entre lecturas. La caché se
        # prueba en test_cache_listado_integracion.py.
        cache_listado=SinCacheDeListado(),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )


@pytest.fixture
async def client(container):
    transport = httpx.ASGITransport(app=create_app(container, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


# ---------------------------------------------------------------------------
# Soporte para los tests de integración de `GET /api/v1/events` (tarea 3.3).
# ---------------------------------------------------------------------------

NOMBRE_XSS = "<script>alert(1)</script>"


class RelojFalso:
    """Reloj manual para el provider JWKS, sin esperas reales."""

    def __init__(self, ahora: float = 1_000.0) -> None:
        self.ahora = ahora

    def __call__(self) -> float:
        return self.ahora

    def avanzar(self, segundos: float) -> None:
        self.ahora += segundos


class TransporteJWKS:
    """Transporte HTTP controlado: devuelve el JWKS o simula identity caído."""

    def __init__(self, documento: dict) -> None:
        self.documento = documento
        self.fallar = False
        self.llamadas = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.llamadas += 1
        if self.fallar:
            raise httpx.ConnectError("identity no disponible", request=request)
        return httpx.Response(200, json=self.documento)


class ProveedorClavesEspia:
    """Cuenta las llamadas a `get_key` sin cambiar el comportamiento del provider."""

    def __init__(self, proveedor) -> None:
        self.proveedor = proveedor
        self.llamadas = 0

    async def get_key(self, kid: str):
        self.llamadas += 1
        return await self.proveedor.get_key(kid)


class RepositorioEspia:
    """Registra los argumentos recibidos y delega en el repositorio real."""

    def __init__(self, repositorio) -> None:
        self.repositorio = repositorio
        self.llamadas: list[tuple[int, int]] = []
        self.lecturas_publicadas: list[str] = []

    def listar_publicados(self, page: int, size: int):
        self.llamadas.append((page, size))
        return self.repositorio.listar_publicados(page, size)

    def obtener_publicado_por_id(self, evento_id: str):
        self.lecturas_publicadas.append(evento_id)
        return self.repositorio.obtener_publicado_por_id(evento_id)


class RepositorioConError:
    """Repositorio que falla con una excepción configurable, sin tocar PostgreSQL."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def listar_publicados(self, page: int, size: int):
        raise self.error

    def obtener_publicado_por_id(self, evento_id: str):
        raise self.error


class RegistroErrores:
    """Stub de logger para revisar los campos logs de 503/500 sin depender de stdout."""

    def __init__(self) -> None:
        self.eventos: list[tuple[str, dict]] = []

    def error(self, evento: str, **campos) -> None:
        self.eventos.append((evento, campos))


def motor_caido() -> Engine:
    """Engine apuntando a un puerto cerrado, para forzar el 503 del catálogo."""
    return create_engine(
        "postgresql+psycopg://catalog:catalog@127.0.0.1:1/catalog",
        pool_pre_ping=True,
        connect_args={"connect_timeout": 1},
    )


def contenedor_api(
    database_url: str,
    redis_url: str,
    *,
    motor: Engine | None = None,
    proveedor_claves=None,
    repositorio=None,
) -> Container:
    """Container de test con los overrides aplicados antes de construir la app."""
    app_container = Container(
        CatalogSettings(database_url=database_url, redis_url=redis_url),
        load_config({}),
        engine=motor,
        redis_client=crear_cliente_redis(redis_url),
        # Sin caché del listado: estos tests escriben la base directo entre lecturas. La caché se
        # prueba en test_cache_listado_integracion.py.
        cache_listado=SinCacheDeListado(),
        key_provider=proveedor_claves or StaticKeyProvider(KEYPAIR.jwks),
    )
    if repositorio is not None:
        app_container.repositorio_eventos = repositorio
    return app_container


def cliente_api(app_container: Container) -> httpx.AsyncClient:
    """Cliente HTTP asíncrono sobre la app con el container ya inyectado."""
    transport = httpx.ASGITransport(app=create_app(app_container, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def cliente_api_sync(app_container: Container) -> TestClient:
    """Cliente síncrono para el handler de excepción no controlada (500)."""
    return TestClient(create_app(app_container, run_lifespan=False), raise_server_exceptions=False)


@pytest.fixture
def fabrica_contenedor_api(database_url, redis_url, engine):
    """Fábrica de containers con base, Redis y claves de los tests de integración."""

    def crear(*, motor: Engine | None = engine, proveedor_claves=None, repositorio=None) -> Container:
        return contenedor_api(
            database_url,
            redis_url,
            motor=motor,
            proveedor_claves=proveedor_claves,
            repositorio=repositorio,
        )

    return crear


@pytest.fixture
def jwks_controlado():
    """Provider JWKS real con transporte, reloj y respuesta controlados."""
    reloj = RelojFalso()
    transporte = TransporteJWKS(KEYPAIR.jwks)
    proveedor = JwksKeyProvider(
        "http://identity:8001/api/v1/auth/jwks",
        ttl_seconds=300,
        min_interval_seconds=0,
        retry_backoff_seconds=(),
        transport=httpx.MockTransport(transporte),
        clock=reloj,
    )
    return SimpleNamespace(proveedor=proveedor, transporte=transporte, reloj=reloj)


@pytest.fixture
def jwks_caido(jwks_controlado):
    """El mismo provider, con identity caído desde el primer intento."""
    jwks_controlado.transporte.fallar = True
    return jwks_controlado


@pytest.fixture
def eventos_api(engine):
    """Eventos propios, anteriores a la semilla, con limpieza garantizada."""
    eventos = [
        ("api-a", date(2026, 1, 10), True, [("s-api-a1", "100.00"), ("s-api-a2", "50.00")]),
        ("api-b", date(2026, 1, 10), True, [("s-api-b1", "70.00")]),
        ("api-c", date(2026, 1, 20), True, [("s-api-c1", "80.00")]),
        ("api-xss", date(2026, 1, 30), True, [("s-api-x1", "10.00")]),
        ("api-privado", date(2026, 1, 5), False, [("s-api-p1", "20.00")]),
    ]
    ids = [id_evento for id_evento, _, _, _ in eventos]
    with engine.begin() as conn:
        total_base = conn.execute(
            select(func.count()).select_from(EventoRow).where(EventoRow.publicado == true())
        ).scalar_one()
        for id_evento, fecha, publicado, sectores in eventos:
            conn.execute(
                insert(EventoRow).values(
                    id=id_evento,
                    nombre=NOMBRE_XSS if id_evento == "api-xss" else f"Evento {id_evento}",
                    descripcion=None,
                    fecha_inicio=fecha,
                    hora_inicio=hora(20, 0),
                    lugar="Sala de integración",
                    direccion=None,
                    inicio_venta=datetime(2026, 1, 1, tzinfo=UTC),
                    owner_id="o-api",
                    publicado=publicado,
                )
            )
            for orden, (id_sector, precio) in enumerate(sectores):
                conn.execute(
                    insert(SectorRow).values(
                        id=id_sector,
                        evento_id=id_evento,
                        nombre="Platea numerada",
                        es_numerado=True,
                        capacidad=50,
                        precio=Decimal(precio),
                        asientos_por_fila=10,
                        orden=orden,
                    )
                )
    try:
        yield SimpleNamespace(
            publicados=["api-a", "api-b", "api-c", "api-xss"],
            privado="api-privado",
            total_base=total_base,
            total=total_base + 4,
            ids=ids,
            nombre_xss=NOMBRE_XSS,
        )
    finally:
        with engine.begin() as conn:
            conn.execute(delete(EventoRow).where(EventoRow.id.in_(ids)))


@pytest.fixture
def motor_caido_api():
    """Engine caído, cerrado al finalizar el test."""
    motor = motor_caido()
    try:
        yield motor
    finally:
        motor.dispose()


@pytest.fixture
def capturador_sql(engine):
    """Captura sentencias y parámetros enlazados ejecutados por PostgreSQL."""
    sentencias: list[tuple[str, object]] = []

    def capturar(conexion, cursor, sentencia, parametros, contexto, executemany):
        sentencias.append((sentencia, parametros))

    event.listen(engine, "before_cursor_execute", capturar)
    try:
        yield sentencias
    finally:
        event.remove(engine, "before_cursor_execute", capturar)
