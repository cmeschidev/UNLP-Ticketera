"""Motor de recomendaciones: `GET /api/v1/recommendations` (tres estrategias).

Sin sesión también responde (cold start: populares y, si se pasa zona, populares en tu zona);
con sesión suma preferencias guardadas, historial y vistas de las últimas 24 h. Consulta
catalog y sales con el token de servicio `recommendations`; si catalog no responde, 503, y si
falla sales, degrada y avisa con `sales_no_disponible` en `avisos`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from recommendations.application.motor import ObtenerRecomendaciones
from recommendations.presentation.api.schemas import (
    EstrategiaOut,
    EventoResumenOut,
    RecomendacionesOut,
    RecomendacionOut,
)
from ticketera_auth import Principal, optional_user
from ticketera_logging import get_logger

log = get_logger("recommendations.api.recomendaciones")

router = APIRouter(prefix="/api/v1", tags=["recomendaciones"])

LIMITE_DEFAULT = 5
LIMITE_MAX = 20


def _evento(e) -> EventoResumenOut:
    return EventoResumenOut(
        id=e.id,
        nombre=e.nombre,
        fecha_inicio=e.inicio.date().isoformat(),
        inicio=e.inicio,
        lugar=e.lugar,
        ciudad=e.ciudad,
        provincia=e.provincia,
        tipo=e.tipo,
        owner_id=e.owner_id,
        precio_desde=e.precio_desde,
        imagen_tile=e.imagen_tile,
    )


async def _usuario_opcional(principal: Principal | None = Depends(optional_user)) -> str | None:
    """El `user_id` si hay token de usuario; anónimo (o token de servicio) ⇒ `None`."""
    if principal is None or principal.is_service:
        return None
    return principal.user_id


@router.get(
    "/recommendations",
    summary="Recomendaciones en tres estrategias",
    description="Populares en tu zona, recomendados para vos y porque viste. Anónimo responde "
    "(cold start); con sesión personaliza con preferencias, historial y vistas de 24 h. "
    "`provincia`/`ciudad` explícitas mandan sobre las guardadas; `evento_id` fija el contexto "
    "de «porque viste». Si sales no responde, `avisos` trae `sales_no_disponible`; si catalog "
    "no responde, 503.",
    response_model=RecomendacionesOut,
)
async def obtener_recomendaciones(
    request: Request,
    usuario_id: str | None = Depends(_usuario_opcional),
    limite: int = Query(default=LIMITE_DEFAULT, ge=1, le=LIMITE_MAX, description="Cantidad por estrategia"),
    provincia: str | None = Query(default=None, max_length=100, description="Zona explícita (manda)"),
    ciudad: str | None = Query(default=None, max_length=100, description="Ciudad explícita (manda)"),
    evento_id: str | None = Query(default=None, max_length=36, description="Evento de contexto («porque viste»)"),
) -> RecomendacionesOut:
    c = request.app.state.container
    resultado = await ObtenerRecomendaciones(c.motor_deps).ejecutar(
        usuario_id=usuario_id,
        limite=limite,
        provincia=provincia,
        ciudad=ciudad,
        evento_contexto_id=evento_id,
    )

    def bloque(clave: str, titulo: str, items) -> EstrategiaOut:
        return EstrategiaOut(
            clave=clave,
            titulo=titulo,
            recomendaciones=[
                RecomendacionOut(evento=_evento(r.evento), puntaje=round(r.puntaje, 4), motivos=list(r.motivos))
                for r in items
            ],
        )

    return RecomendacionesOut(
        estrategias=[
            bloque("populares_en_tu_zona", "Populares en tu zona", resultado.populares),
            bloque("recomendados_para_vos", "Recomendados para vos", resultado.recomendados),
            bloque("porque_viste", "Porque viste…", resultado.porque_viste),
        ],
        avisos=list(resultado.avisos),
    )
