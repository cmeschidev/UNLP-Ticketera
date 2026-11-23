"""Healthchecks y `/api/v1/sesion` con PostgreSQL y Redis reales."""

import pytest
from conftest import KEYPAIR

from notifications.infrastructure.redis_client import crear_cliente_redis
from ticketera_auth.testing import issue_token

pytestmark = pytest.mark.integration


async def test_ready_con_base_y_redis(client):
    response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True, "redis": True}


async def test_ready_con_redis_detenido(container, client):
    container.__dict__["redis"] = crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.3)

    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": True, "redis": False}


async def test_sesion(client):
    token = issue_token(KEYPAIR, sub="u-9", roles=["admin", "customer"])

    response = await client.get("/api/v1/sesion", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200 and response.json() == {"user_id": "u-9", "roles": ["admin", "customer"]}
