"""Relay del outbox a Redis Streams y limpieza de refresh tokens y tokens de recuperación viejos.

Cada ciclo toma hasta 100 eventos pendientes con `FOR UPDATE SKIP LOCKED` (varias réplicas no
se pisan), hace un `XADD` por evento y marca `published_at`. Si Redis falla, los eventos
quedan pendientes y se reintentan con backoff de hasta 30 s. La entrega es at-least-once: los
consumidores deduplican por `event_id`. Cada stream guarda unos `MAXLEN_STREAM` mensajes como máximo.
"""

import asyncio
import contextlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import redis
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from identity.infrastructure.models import OutboxRow
from identity.infrastructure.sql import SqlUnitOfWork
from ticketera_logging import get_logger

log = get_logger("identity.outbox")

LOTE = 100
# Tope aproximado de cada stream (ADR-0004): la fuente durable de un evento es el outbox.
MAXLEN_STREAM = 10_000
RETENCION_TOKENS_VENCIDOS = timedelta(days=30)


def stream_fields(payload: dict) -> dict[str, str]:
    """Campos planos del mensaje del stream (Redis solo guarda strings)."""
    return {
        "event_id": payload["event_id"],
        "event_type": payload["event_type"],
        "version": str(payload["version"]),
        "occurred_at": payload["occurred_at"],
        "request_id": payload.get("request_id") or "",
        "data": json.dumps(payload["data"], ensure_ascii=False, sort_keys=True),
    }


class OutboxRelay:
    def __init__(
        self,
        engine: Engine,
        client: redis.Redis,
        *,
        interval_seconds: float = 1.0,
        max_backoff_seconds: float = 30.0,
        cleanup_every: timedelta = timedelta(days=1),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.engine = engine
        self.client = client
        self.interval = interval_seconds
        self.max_backoff = max_backoff_seconds
        self.cleanup_every = cleanup_every
        self._now = now
        self._last_cleanup: datetime | None = None

    def publicar_pendientes(self) -> int:
        """Publica un lote. Devuelve cuántos eventos publicó; lanza `redis.RedisError` si Redis falla.

        Los eventos publicados antes de una falla quedan marcados.
        """
        publicados = 0
        with Session(self.engine) as session, session.begin():
            filas = session.execute(
                select(OutboxRow.id, OutboxRow.stream, OutboxRow.payload)
                .where(OutboxRow.published_at.is_(None))
                .order_by(OutboxRow.id)
                .limit(LOTE)
                .with_for_update(skip_locked=True)
            ).all()
            try:
                for fila_id, stream, payload in filas:
                    self.client.xadd(stream, stream_fields(payload), maxlen=MAXLEN_STREAM, approximate=True)
                    session.execute(update(OutboxRow).where(OutboxRow.id == fila_id).values(published_at=self._now()))
                    publicados += 1
            except redis.RedisError:
                if publicados:
                    log.info("outbox_publicado_parcial", publicados=publicados)
                raise
        return publicados

    def limpiar_vencidos(self) -> int:
        with SqlUnitOfWork(self.engine) as uow:
            antes_de = self._now() - RETENCION_TOKENS_VENCIDOS
            borrados = uow.sesiones.borrar_vencidos(antes_de)
            recuperaciones = uow.recuperaciones.borrar_viejos(antes_de)
            uow.commit()
        self._last_cleanup = self._now()
        if borrados:
            log.info("refresh_tokens_vencidos_borrados", borrados=borrados)
        if recuperaciones:
            log.info("tokens_recuperacion_borrados", borrados=recuperaciones)
        return borrados

    def _cleanup_due(self) -> bool:
        return self._last_cleanup is None or self._now() - self._last_cleanup >= self.cleanup_every

    async def run(self, stop: asyncio.Event) -> None:
        """Loop del relay; termina cuando se setea `stop`."""
        espera = self.interval
        while not stop.is_set():
            try:
                if self._cleanup_due():
                    await asyncio.to_thread(self.limpiar_vencidos)
                await asyncio.to_thread(self.publicar_pendientes)
                espera = self.interval
            except redis.RedisError as exc:
                espera = min(max(espera * 2, 1.0), self.max_backoff)
                log.warning("outbox_redis_no_disponible", error_type=type(exc).__name__, reintento_en=espera)
            except Exception as exc:  # noqa: BLE001 - la base caída no tiene que matar el relay
                espera = min(max(espera * 2, 1.0), self.max_backoff)
                log.warning("outbox_error", error_type=type(exc).__name__, reintento_en=espera)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=espera)
