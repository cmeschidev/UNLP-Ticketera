"""Contratos internos para el servicio `recommendations` (solo tokens de servicio).

- `GET /api/v1/usuarios/{usuario_id}/historial`: compras confirmadas del usuario por evento
  (incluye eventos pasados); las reservas pendientes y las compras no confirmadas no cuentan.
- `GET /api/v1/estadisticas/eventos`: entradas efectivamente vendidas por evento.

Ambos agregan en SQL en una sola consulta y exigen el rol `sales:recommendations_reader`.
"""

from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Depends, Request

from sales.application.historial import ConsultarHistorialCompras, ConsultarVendidosPorEvento
from sales.presentation.api.schemas import (
    CompraOut,
    EstadisticasEventosOut,
    EventoVendidoOut,
    HistorialOut,
)
from ticketera_auth import AUTH_RESPONSES, Principal, require_service
from ticketera_logging import get_logger

log = get_logger("sales.api.interno")

router = APIRouter(prefix="/api/v1", tags=["interno"])
ROL_RECOMMENDATIONS = "sales:recommendations_reader"


@router.get(
    "/usuarios/{usuario_id}/historial",
    summary="Historial de compras confirmadas de un usuario",
    description="Entradas efectivamente vendidas al usuario por evento (tickets VALIDO), con la fecha de la "
    "última compra. Incluye eventos pasados. Solo para el servicio `recommendations`.",
    response_model=HistorialOut,
    responses=AUTH_RESPONSES,
)
async def historial_compras(
    usuario_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_service(ROL_RECOMMENDATIONS)),
):
    c = request.app.state.container
    compras = await asyncio.to_thread(ConsultarHistorialCompras(c.lectura_compras).ejecutar, usuario_id)
    log.info("historial_consultado", usuario_id=str(usuario_id), eventos=len(compras), cliente=principal.user_id)
    return HistorialOut(
        usuario_id=str(usuario_id),
        compras=[CompraOut(evento_id=x.evento_id, tickets=x.tickets, ultima_compra=x.ultima_compra) for x in compras],
    )


@router.get(
    "/estadisticas/eventos",
    summary="Entradas vendidas por evento",
    description="Cantidad de tickets VALIDO por evento, de mayor a menor. Solo para el servicio `recommendations`.",
    response_model=EstadisticasEventosOut,
    responses=AUTH_RESPONSES,
)
async def estadisticas_eventos(
    request: Request,
    principal: Principal = Depends(require_service(ROL_RECOMMENDATIONS)),
):
    c = request.app.state.container
    vendidos = await asyncio.to_thread(ConsultarVendidosPorEvento(c.lectura_compras).ejecutar)
    log.info("estadisticas_eventos_consultadas", eventos=len(vendidos), cliente=principal.user_id)
    return EstadisticasEventosOut(eventos=[EventoVendidoOut(evento_id=eid, vendidos=n) for eid, n in vendidos])
