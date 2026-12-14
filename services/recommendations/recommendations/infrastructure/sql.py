"""Repositorios SQL y unidad de trabajo.

- Preferencias: `INSERT ... ON CONFLICT (usuario_id) DO UPDATE` (upsert en una sentencia).
- Vistas: `INSERT ... ON CONFLICT DO NOTHING ... RETURNING`; sin fila devuelta ⇒ duplicado del
  minuto (con psycopg, `rowcount` de un ON CONFLICT no es confiable, igual que en notifications).
- Purga: `DELETE ... WHERE vista_en < corte`, indexada por `vista_en`.

La unidad de trabajo confirma al salir del bloque sin errores y deshace si hubo una excepción.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import Engine, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session

from recommendations.domain.preferencias import Preferencia, Vista
from recommendations.infrastructure.models import PreferenciaRow, VistaRow


class RelojDelSistema:
    def ahora(self) -> datetime:
        return datetime.now(UTC)


def _preferencia_de_fila(f: PreferenciaRow) -> Preferencia:
    return Preferencia(
        usuario_id=f.usuario_id,
        provincia=f.provincia,
        ciudad=f.ciudad,
        tipos=tuple(f.tipos or ()),
        creada_en=f.creada_en,
        actualizada_en=f.actualizada_en,
    )


class SqlPreferencias:
    def __init__(self, session: Session) -> None:
        self.s = session

    def por_usuario(self, usuario_id: str) -> Preferencia | None:
        fila = self.s.get(PreferenciaRow, usuario_id)
        return _preferencia_de_fila(fila) if fila else None

    def guardar(self, preferencia: Preferencia, ahora: datetime) -> Preferencia:
        stmt = (
            insert(PreferenciaRow)
            .values(
                usuario_id=preferencia.usuario_id,
                provincia=preferencia.provincia,
                ciudad=preferencia.ciudad,
                tipos=list(preferencia.tipos),
                creada_en=preferencia.creada_en or ahora,
                actualizada_en=ahora,
            )
            .on_conflict_do_update(
                index_elements=["usuario_id"],
                set_={
                    "provincia": preferencia.provincia,
                    "ciudad": preferencia.ciudad,
                    "tipos": list(preferencia.tipos),
                    "actualizada_en": ahora,
                },
            )
            .returning(PreferenciaRow)
        )
        return _preferencia_de_fila(self.s.execute(stmt).scalar_one())


class SqlVistas:
    def __init__(self, session: Session) -> None:
        self.s = session

    def registrar(self, vista: Vista) -> bool:
        stmt = (
            insert(VistaRow)
            .values(
                usuario_id=vista.usuario_id,
                evento_id=vista.evento_id,
                minuto=vista.minuto,
                vista_en=vista.vista_en,
            )
            .on_conflict_do_nothing(index_elements=["usuario_id", "evento_id", "minuto"])
            .returning(VistaRow.usuario_id)
        )
        return self.s.execute(stmt).scalar_one_or_none() is not None

    def recientes(self, usuario_id: str, desde: datetime) -> list[Vista]:
        stmt = (
            select(VistaRow)
            .where(VistaRow.usuario_id == usuario_id, VistaRow.vista_en >= desde)
            .order_by(VistaRow.vista_en.desc(), VistaRow.evento_id)
        )
        return [
            Vista(usuario_id=f.usuario_id, evento_id=f.evento_id, vista_en=f.vista_en)
            for f in self.s.execute(stmt).scalars().all()
        ]

    def purgar_anteriores_a(self, corte: datetime) -> int:
        resultado = self.s.execute(delete(VistaRow).where(VistaRow.vista_en < corte))
        return resultado.rowcount or 0


class UnidadDeTrabajo(Protocol):
    preferencias: SqlPreferencias
    vistas: SqlVistas

    def __enter__(self) -> UnidadDeTrabajo: ...

    def __exit__(self, *exc) -> None: ...


UnidadDeTrabajoFactory = Callable[[], AbstractContextManager[UnidadDeTrabajo]]


class SqlUnitOfWork:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def __enter__(self) -> SqlUnitOfWork:
        self.session = Session(self.engine, expire_on_commit=False)
        self.session.begin()
        self.preferencias = SqlPreferencias(self.session)
        self.vistas = SqlVistas(self.session)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self.session.commit()
            elif self.session.in_transaction():
                self.session.rollback()
        finally:
            self.session.close()
