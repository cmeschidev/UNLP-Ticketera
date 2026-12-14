"""`GET /api/v1/estadisticas` con PostgreSQL y Redis reales y los breakers reales en Redis."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import KEYPAIR
from fakes import DirectorioFake
from sqlalchemy import create_engine

from notifications.container import Container
from notifications.domain.canales import Canal
from notifications.domain.notificacion import Notificacion
from notifications.domain.puertos import FiltroEnvios
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.infrastructure.resiliencia import crear_breaker
from notifications.infrastructure.sql import SqlUnitOfWork
from notifications.presentation.api.app import create_app
from notifications.settings import NotificationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_service_token, issue_token
from ticketera_estadisticas import EstadoServicio

pytestmark = pytest.mark.integration

RUTA = "/api/v1/estadisticas"


def servicio(*roles, client_id="dashboard") -> dict:
    return {"Authorization": f"Bearer {issue_service_token(KEYPAIR, client_id, list(roles))}"}


def usuario(*roles) -> dict:
    return {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-1', roles=list(roles))}"}


DASHBOARD = servicio("notifications:stats_reader")


def armar(database_url, redis_url, *, engine, redis_client=None) -> Container:
    c = Container(
        NotificationsSettings(database_url=database_url, redis_url=redis_url),
        load_config({}),
        engine=engine,
        redis_client=redis_client or crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        directorio=DirectorioFake({}),
    )
    c.directorio.breaker = crear_breaker("identity", c.redis_bytes)
    return c


@pytest.fixture
def contenedor(db, database_url, redis_url, redis_client):
    return armar(database_url, redis_url, engine=db)


def cliente(c: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def sembrar(engine) -> None:
    """El escenario de la spec, con fechas relativas a ahora."""
    ahora = datetime.now(UTC)

    def envio(canal=Canal.EMAIL, hace=timedelta(minutes=1), estado="pendiente") -> Notificacion:
        destino = "a@x.com" if canal is Canal.EMAIL else "+5492215550101"
        n = Notificacion.directa(
            plantilla="completar-registro",
            parametros={},
            cliente="sales",
            canal=canal,
            destino=destino,
            ahora=ahora - hace,
        )
        if estado == "enviada":
            n.marcar_enviada(ahora)
        elif estado == "fallida":
            n.registrar_falla_definitiva("rechazado")
        return n

    with SqlUnitOfWork(engine) as uow:
        for minutos in (12, 5, 1):
            uow.notificaciones.agregar(envio(hace=timedelta(minutes=minutos, seconds=10)))
        uow.notificaciones.agregar(envio(Canal.SMS))
        for _ in range(5):
            uow.notificaciones.agregar(envio(hace=timedelta(hours=3), estado="enviada"))
        for _ in range(2):
            uow.notificaciones.agregar(envio(hace=timedelta(hours=1), estado="fallida"))
        uow.notificaciones.agregar(envio(hace=timedelta(days=2), estado="fallida"))


def indicadores(cuerpo: dict) -> dict:
    return {i["clave"]: i for i in cuerpo["indicadores"]}


def dependencias(cuerpo: dict) -> dict:
    return {d["nombre"]: (d["estado"], d.get("detalle")) for d in cuerpo["dependencias"]}


async def test_escenario_de_la_spec(contenedor, db):
    sembrar(db)
    async with cliente(contenedor) as api:
        r = await api.get(RUTA, headers=DASHBOARD)
    assert r.status_code == 200
    cuerpo = r.json()
    EstadoServicio.model_validate(cuerpo)
    assert (cuerpo["servicio"], cuerpo["salud"]) == ("notifications", "ok")
    ind = indicadores(cuerpo)
    assert ind["envios_pendientes"]["valor"] == 4
    assert (ind["pendiente_mas_antiguo"]["valor"], ind["pendiente_mas_antiguo"]["unidad"]) == (12, "min")
    assert (ind["enviadas_24h"]["valor"], ind["fallidas_24h"]["valor"]) == (5, 2)
    assert ind["envios_por_canal"]["filas"] == [["email", 3, 5, 2], ["sms", 1, 0, 0]]
    assert dependencias(cuerpo) == {
        "postgres": ("ok", None),
        "redis": ("ok", None),
        "smtp": ("ok", None),
        "sms": ("ok", None),
        "identity": ("ok", None),
    }


async def test_cola_vacia(contenedor):
    async with cliente(contenedor) as api:
        cuerpo = (await api.get(RUTA, headers=DASHBOARD)).json()
    ind = indicadores(cuerpo)
    assert ind["envios_pendientes"]["valor"] == 0
    assert (ind["pendiente_mas_antiguo"]["valor"], ind["pendiente_mas_antiguo"]["nota"]) == (None, "sin pendientes")
    assert ind["envios_por_canal"]["filas"] == [["email", 0, 0, 0], ["sms", 0, 0, 0]]


async def test_pedidos_simultaneos_no_cambian_la_cola(contenedor, db):
    sembrar(db)
    with SqlUnitOfWork(db) as uow:
        antes = sorted((n.id, n.estado, n.intentos) for n in uow.notificaciones.listar(FiltroEnvios(limite=100))[0])
    async with cliente(contenedor) as api:
        a, b = await asyncio.gather(api.get(RUTA, headers=DASHBOARD), api.get(RUTA, headers=DASHBOARD))
    assert a.status_code == b.status_code == 200
    assert indicadores(a.json())["envios_por_canal"] == indicadores(b.json())["envios_por_canal"]
    with SqlUnitOfWork(db) as uow:
        despues = sorted((n.id, n.estado, n.intentos) for n in uow.notificaciones.listar(FiltroEnvios(limite=100))[0])
    assert antes == despues


async def test_smtp_con_el_circuito_abierto(contenedor):
    contenedor.canales[Canal.EMAIL].breaker.open()
    async with cliente(contenedor) as api:
        cuerpo = (await api.get(RUTA, headers=DASHBOARD)).json()
    assert cuerpo["salud"] == "degradado"
    assert dependencias(cuerpo)["smtp"] == ("caido", "circuito abierto")
    assert indicadores(cuerpo)["envios_pendientes"]["valor"] == 0


async def test_redis_caido(db, database_url, redis_url, redis_client):
    c = armar(database_url, redis_url, engine=db, redis_client=crear_cliente_redis("redis://127.0.0.1:1/0"))
    async with cliente(c) as api:
        r = await api.get(RUTA, headers=DASHBOARD)
    cuerpo = r.json()
    assert (r.status_code, cuerpo["salud"]) == (200, "degradado")
    deps = dependencias(cuerpo)
    assert deps["redis"] == ("caido", None)
    assert {deps[n] for n in ("smtp", "sms", "identity")} == {("ok", "sin datos del circuito")}
    assert "envios_pendientes" in indicadores(cuerpo)


async def test_base_caida(database_url, redis_url, redis_client):
    rota = create_engine("postgresql+psycopg://x:y@127.0.0.1:1/z", connect_args={"connect_timeout": 1})
    c = armar(database_url, redis_url, engine=rota)
    async with cliente(c) as api:
        r = await api.get(RUTA, headers=DASHBOARD)
    cuerpo = r.json()
    assert (r.status_code, cuerpo["salud"], cuerpo["indicadores"]) == (200, "caido", [])
    assert dependencias(cuerpo)["postgres"] == ("caido", None)
    EstadoServicio.model_validate(cuerpo)


@pytest.mark.parametrize("headers", [usuario("notifications:admin"), usuario("admin"), DASHBOARD])
async def test_quien_puede_leer(contenedor, headers):
    async with cliente(contenedor) as api:
        assert (await api.get(RUTA, headers=headers)).status_code == 200


async def test_sin_token(contenedor):
    async with cliente(contenedor) as api:
        assert (await api.get(RUTA)).status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        usuario("customer"),
        servicio("notifications:send", client_id="sales"),
        usuario("notifications:stats_reader"),
    ],
)
async def test_roles_que_no_alcanzan(contenedor, headers):
    async with cliente(contenedor) as api:
        assert (await api.get(RUTA, headers=headers)).status_code == 403
