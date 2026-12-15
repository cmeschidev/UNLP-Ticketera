"""Healthchecks: `/health` y `/health/ready`. El dashboard no tiene base ni Redis, y no depende de los
servicios que monitorea: tiene que seguir mostrándose cuando ellos caen."""

from fastapi import APIRouter

from dashboard.presentation.api.schemas import HealthOut

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness del servicio", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok")


@router.get("/health/ready", summary="Readiness: el proceso está listo", response_model=HealthOut)
async def ready() -> HealthOut:
    return HealthOut(status="ok")
