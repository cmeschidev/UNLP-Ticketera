"""Healthchecks: `/health` (liveness) y `/health/ready` (base y Redis)."""

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from notifications.presentation.api.schemas import HealthOut, ReadyOut

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness del servicio", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok")


def _db_ok(request: Request) -> bool:
    try:
        with request.app.state.container.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - cualquier falla de la base es "no listo"
        return False


def _redis_ok(request: Request) -> bool:
    try:
        return bool(request.app.state.container.redis.ping())
    except Exception:  # noqa: BLE001 - cualquier falla de Redis es "no listo"
        return False


@router.get(
    "/health/ready",
    summary="Readiness: base y Redis disponibles",
    response_model=ReadyOut,
    responses={503: {"model": ReadyOut, "description": "La base o Redis no responden"}},
)
async def ready(request: Request) -> JSONResponse:
    database, redis_ok = await asyncio.gather(asyncio.to_thread(_db_ok, request), asyncio.to_thread(_redis_ok, request))
    ok = database and redis_ok
    body = ReadyOut(status="ok" if ok else "unavailable", database=database, redis=redis_ok)
    return JSONResponse(body.model_dump(), status_code=200 if ok else 503)
