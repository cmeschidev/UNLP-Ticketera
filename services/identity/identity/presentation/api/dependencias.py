"""Chequeos de la base y de Redis, compartidos por `/health/ready` y las estadísticas."""

import asyncio

from fastapi import Request
from sqlalchemy import text


def db_ok(request: Request) -> bool:
    try:
        with request.app.state.container.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - cualquier falla de la base es "no listo"
        return False


def redis_ok(request: Request) -> bool:
    try:
        return bool(request.app.state.container.redis.ping())
    except Exception:  # noqa: BLE001 - cualquier falla de Redis es "no listo"
        return False


async def chequear(request: Request) -> tuple[bool, bool]:
    """(base, redis), en paralelo y en hilos: los clientes son síncronos."""
    database, redis_ = await asyncio.gather(asyncio.to_thread(db_ok, request), asyncio.to_thread(redis_ok, request))
    return database, redis_
