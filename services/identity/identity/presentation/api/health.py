"""Healthchecks: `/health` (liveness) y `/health/ready` (base y Redis)."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from identity.presentation.api.dependencias import chequear
from identity.presentation.api.schemas import HealthOut, ReadyOut

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness del servicio", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok")


@router.get(
    "/health/ready",
    summary="Readiness: base y Redis disponibles",
    response_model=ReadyOut,
    responses={503: {"model": ReadyOut, "description": "La base o Redis no responden"}},
)
async def ready(request: Request) -> JSONResponse:
    database, redis_ok = await chequear(request.app.state.container)
    ok = database and redis_ok
    body = ReadyOut(status="ok" if ok else "unavailable", database=database, redis=redis_ok)
    return JSONResponse(body.model_dump(), status_code=200 if ok else 503)
