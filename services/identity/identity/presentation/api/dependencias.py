"""Chequeos de la base y de Redis, compartidos por `/health/ready`, las estadísticas y `/admin/estado`."""

import asyncio

from sqlalchemy import text

from identity.container import Container


def db_ok(container: Container) -> bool:
    try:
        with container.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - cualquier falla de la base es "no listo"
        return False


def redis_ok(container: Container) -> bool:
    try:
        return bool(container.redis.ping())
    except Exception:  # noqa: BLE001 - cualquier falla de Redis es "no listo"
        return False


async def chequear(container: Container) -> tuple[bool, bool]:
    """(base, redis), en paralelo y en hilos: los clientes son síncronos."""
    database, redis_ = await asyncio.gather(asyncio.to_thread(db_ok, container), asyncio.to_thread(redis_ok, container))
    return database, redis_
