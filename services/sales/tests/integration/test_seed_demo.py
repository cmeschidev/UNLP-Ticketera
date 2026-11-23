"""Evento demo: se crea al arrancar, no cambia al reiniciar y es seguro con réplicas simultáneas."""

import threading

import pytest
from conftest import KEYPAIR
from fastapi.testclient import TestClient
from sqlalchemy import text

from sales.container import Container
from sales.domain.demo import DEMO_EVENTO_ID
from sales.infrastructure.redis_client import crear_cliente_redis
from sales.presentation.api.app import create_app, sembrar_demo
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config

pytestmark = pytest.mark.integration


@pytest.fixture
def sin_demo(engine):
    def borrar():
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": DEMO_EVENTO_ID})

    borrar()
    yield
    borrar()


@pytest.fixture
def hacer_container(engine, database_url, redis_url):
    def _hacer(**settings):
        return Container(
            SalesSettings(database_url=database_url, redis_url=redis_url, **settings),
            load_config({}),
            engine=engine,
            redis_client=crear_cliente_redis(redis_url),
            key_provider=StaticKeyProvider(KEYPAIR.jwks),
        )

    return _hacer


def foto(engine):
    with engine.connect() as conn:
        evento = (
            conn.execute(text("SELECT * FROM estado_venta_evento WHERE evento_id = :e"), {"e": DEMO_EVENTO_ID})
            .mappings()
            .all()
        )
        sectores = (
            conn.execute(
                text("SELECT * FROM inventario_sector WHERE evento_id = :e ORDER BY id"), {"e": DEMO_EVENTO_ID}
            )
            .mappings()
            .all()
        )
        asientos = (
            conn.execute(
                text(
                    "SELECT a.* FROM inventario_asiento a JOIN inventario_sector s ON s.id = a.inventario_sector_id"
                    " WHERE s.evento_id = :e ORDER BY a.id"
                ),
                {"e": DEMO_EVENTO_ID},
            )
            .mappings()
            .all()
        )
    return [dict(r) for r in evento], [dict(r) for r in sectores], [dict(r) for r in asientos]


def test_primer_arranque_crea_el_evento_demo(sin_demo, hacer_container, engine):
    with TestClient(create_app(hacer_container())) as client:  # corre el lifespan
        r = client.get(f"/api/v1/events/{DEMO_EVENTO_ID}/availability")
    assert r.status_code == 200
    d = r.json()
    assert d["nombre"] == "Recital demo tiketeAR" and d["estado"] == "HABILITADO" and d["a_la_venta"] is True
    platea, campo = d["sectores"]
    assert (platea["nombre"], platea["tipo_sector"], len(platea["asientos"]), platea["precio"]) == (
        "Platea",
        "NUMERADO",
        50,
        "15000.00",
    )
    assert (campo["nombre"], campo["tipo_sector"], campo["disponibles"], campo["precio"]) == (
        "Campo",
        "GENERAL",
        200,
        "8000.00",
    )


def test_reinicio_no_cambia_el_evento_demo(sin_demo, hacer_container, engine):
    assert sembrar_demo(hacer_container()) is True
    antes = foto(engine)
    assert sembrar_demo(hacer_container()) is False
    assert foto(engine) == antes


def test_replicas_simultaneas(sin_demo, hacer_container, engine):
    resultados, barrera = [], threading.Barrier(4)

    def arrancar():
        barrera.wait()
        resultados.append(sembrar_demo(hacer_container()))

    hilos = [threading.Thread(target=arrancar) for _ in range(4)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(30)
    assert sorted(resultados) == [False, False, False, True]
    evento, sectores, asientos = foto(engine)
    assert (len(evento), len(sectores), len(asientos)) == (1, 2, 50)


def test_seed_desactivado(sin_demo, hacer_container, engine):
    assert sembrar_demo(hacer_container(demo_seed=False)) is None
    with TestClient(create_app(hacer_container(demo_seed=False))) as client:
        assert client.get(f"/api/v1/events/{DEMO_EVENTO_ID}/availability").status_code == 404
    assert foto(engine) == ([], [], [])


def test_base_caida_no_impide_arrancar(hacer_container):
    from sqlalchemy.exc import OperationalError

    def base_caida():
        raise OperationalError("SELECT 1", {}, Exception("sin base"))

    c = hacer_container()
    c.__dict__["uow"] = base_caida  # pisa la cached_property
    assert sembrar_demo(c) is False
