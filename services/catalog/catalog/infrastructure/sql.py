"""Repositorio SQL de eventos del catálogo (PostgreSQL, schema `catalog`).

La consulta de publicados es de solo lectura y usa `COUNT` más un `SELECT` con `LIMIT/OFFSET`
enlazados, orden por `fecha_inicio` e `id`, y una segunda consulta para los sectores de la página.
Los sectores se agrupan en memoria porque el agregado `Evento` los expone como entidades locales.
Los fallos identificables de conexión/timeout se traducen a `CatalogoNoDisponible`; cualquier otro
error se propaga para que se trate como fallo inesperado.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import Engine, func, select, true
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session

from catalog.application.errors import CatalogoNoDisponible
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector
from catalog.infrastructure.models import EventoRow, SectorRow

FALLOS_CONEXION = (InterfaceError, OperationalError, TimeoutError)


class RepositorioEventosSQL:
    """Implementación SQL del puerto `RepositorioEventos`."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @staticmethod
    def _consulta_total():
        return select(func.count()).select_from(EventoRow).where(EventoRow.publicado == true())

    @staticmethod
    def _consulta_pagina(size: int, offset: int):
        return (
            select(EventoRow)
            .where(EventoRow.publicado == true())
            .order_by(EventoRow.fecha_inicio, EventoRow.id)
            .limit(size)
            .offset(offset)
        )

    def listar_publicados(self, page: int, size: int) -> tuple[Sequence[Evento], int]:
        offset = (page - 1) * size
        try:
            with Session(self.engine) as session:
                total = session.execute(self._consulta_total()).scalar_one()
                filas = session.execute(self._consulta_pagina(size, offset)).scalars().all()
                sectores = self._sectores_por_evento(session, [fila.id for fila in filas])
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return [self._a_evento(fila, sectores.get(fila.id, ())) for fila in filas], total

    @staticmethod
    def _sectores_por_evento(session: Session, evento_ids: Sequence[str]) -> dict[str, list[Sector]]:
        if not evento_ids:
            return {}
        filas = (
            session.execute(
                select(SectorRow).where(SectorRow.evento_id.in_(evento_ids)).order_by(SectorRow.id)
            )
            .scalars()
            .all()
        )
        agrupados: dict[str, list[Sector]] = {id_: [] for id_ in evento_ids}
        for fila in filas:
            sector = Sector(
                id=fila.id,
                nombre=fila.nombre,
                es_numerado=fila.es_numerado,
                capacidad=fila.capacidad,
                precio=fila.precio,
            )
            agrupados.setdefault(fila.evento_id, []).append(sector)
        return agrupados

    @staticmethod
    def _a_evento(fila: EventoRow, sectores: Sequence[Sector]) -> Evento:
        return Evento(
            id=fila.id,
            nombre=fila.nombre,
            descripcion=fila.descripcion,
            fecha_inicio=fila.fecha_inicio,
            hora_inicio=fila.hora_inicio,
            lugar=fila.lugar,
            direccion=fila.direccion,
            inicio_venta=fila.inicio_venta,
            owner_id=fila.owner_id,
            publicado=fila.publicado,
            sectores=list(sectores),
        )
