"""5.1: app montada, healthchecks y arranque (admin y demo) por el lifespan."""

import pytest
from sqlalchemy import select

from identity.infrastructure.models import UsuarioRolRow, UsuarioRow
from identity.infrastructure.ratelimit import crear_cliente_redis

pytestmark = pytest.mark.integration


async def test_health_sin_entrada_en_la_bitacora(client, stdout_events):
    response = await client.get("/health")
    await client.get("/no-existe")  # control: este sí se registra

    assert response.status_code == 200 and response.json() == {"status": "ok"}
    assert [e["path"] for e in stdout_events() if e["event"] == "http_request"] == ["/no-existe"]


async def test_ready_con_base_y_redis(client):
    response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True, "redis": True}


async def test_ready_sin_redis(make_container, make_client):
    container = make_container()
    container._redis = crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.3)
    container.__dict__.pop("redis", None)

    async with make_client(container) as client:
        response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": True, "redis": False}


async def test_arranque_sobre_base_vacia_crea_admin_y_demo(make_container, make_client, db):
    container = make_container()
    app_client = make_client(container, run_lifespan=True)
    app = app_client._transport.app

    async with app.router.lifespan_context(app):
        with db.connect() as conn:
            emails = set(conn.execute(select(UsuarioRow.email)).scalars())
            roles = set(conn.execute(select(UsuarioRow.email, UsuarioRolRow.rol).join(UsuarioRolRow)).all())
        async with app_client as client:
            login = await client.post(
                "/api/v1/auth/login", json={"email": "admin@ticketera.local", "password": "admin1234"}
            )

    assert emails == {"admin@ticketera.local", "owner@ticketera.local", "cliente@ticketera.local"}
    assert ("admin@ticketera.local", "admin") in roles and ("owner@ticketera.local", "event_owner") in roles
    assert ("cliente@ticketera.local", "event_owner") not in roles
    assert login.status_code == 200


async def test_arranque_con_demo_desactivado(make_container, db):
    make_container(demo_data=False).bootstrap()

    with db.connect() as conn:
        assert set(conn.execute(select(UsuarioRow.email)).scalars()) == {"admin@ticketera.local"}


async def test_dos_arranques_a_la_vez(make_container, db):
    import asyncio

    a, b = make_container(), make_container()
    await asyncio.gather(asyncio.to_thread(a.bootstrap), asyncio.to_thread(b.bootstrap))

    with db.connect() as conn:
        admins = conn.execute(select(UsuarioRow.email).where(UsuarioRow.email == "admin@ticketera.local")).all()
    assert len(admins) == 1
