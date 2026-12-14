"""Healthchecks: `/health` (liveness) y `/health/ready` (base)."""

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from recommendations.presentation.api.schemas import HealthOut, ReadyOut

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


@router.get(
    "/health/ready",
    summary="Readiness: base disponible",
    response_model=ReadyOut,
    responses={503: {"model": ReadyOut, "description": "La base no responde"}},
)
async def ready(request: Request) -> JSONResponse:
    database = await asyncio.to_thread(_db_ok, request)
    body = ReadyOut(status="ok" if database else "unavailable", database=database)
    return JSONResponse(body.model_dump(), status_code=200 if database else 503)
