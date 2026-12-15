"""Relay del outbox a Redis Streams (mismo patrón que identity).

Cada ciclo toma hasta 100 eventos pendientes con `FOR UPDATE SKIP LOCKED` (varias réplicas no se
pisan), hace un `XADD` por evento y marca `published_at`. Si Redis falla, los eventos quedan
pendientes y se reintentan con backoff. La entrega es at-least-once: los consumidores deduplican
por `event_id`. El stream tiene un tope aproximado de `MAXLEN_STREAM` mensajes (ADR-0004): la fuente
durable de cada evento es el outbox.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime

import redis
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from payments.infrastructure.models import OutboxRow
from ticketera_logging import get_logger

log = get_logger("payments.outbox")

LOTE = 100
MAXLEN_STREAM = 10_000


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
        self, engine: Engine, client: redis.Redis, *, now: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self.engine = engine
        self.client = client
        self._now = now

    def publicar_pendientes(self) -> int:
        """Publica un lote. Devuelve cuántos publicó; lanza `redis.RedisError` si Redis falla
        (los publicados antes de la falla quedan marcados)."""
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
