"""Consultas de lectura para el simulador (no son casos de uso del dominio)."""

import json
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
import redis
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from payments.domain.eventos import STREAM_PAGO
from payments.infrastructure.models import BitacoraIntentoRow, NotificacionGatewayRow, OutboxRow


def linea_de_tiempo(engine: Engine, intento_id: str) -> list[dict[str, Any]]:
    """Todo lo que pasó con un intento, en orden: bitácora (creación, cobros, consultas y cambios de
    estado), webhooks recibidos y eventos registrados y publicados."""
    entradas: list[tuple[datetime, int, str, dict]] = []
    with Session(engine) as s:
        for r in s.execute(select(BitacoraIntentoRow).where(BitacoraIntentoRow.intento_id == intento_id)).scalars():
            entradas.append((r.ts, r.id, r.tipo, dict(r.detalle)))
        for r in s.execute(
            select(NotificacionGatewayRow).where(NotificacionGatewayRow.intento_id == intento_id)
        ).scalars():
            tipo = "webhook_recibido" if r.firma_valida else "webhook_rechazado"
            entradas.append((r.recibida_en, r.id, tipo, {"gateway": r.gateway, "referencia": r.referencia}))
        for r in s.execute(select(OutboxRow).where(OutboxRow.intento_id == intento_id)).scalars():
            entradas.append(
                (r.occurred_at, r.id, "evento_registrado", {"event_type": r.event_type, "event_id": r.event_id})
            )
            if r.published_at:
                entradas.append(
                    (r.published_at, r.id, "evento_publicado", {"event_type": r.event_type, "event_id": r.event_id})
                )
    entradas.sort(key=lambda e: (e[0], e[1]))
    return [{"ts": ts.isoformat(), "tipo": tipo, "detalle": detalle} for ts, _, tipo, detalle in entradas]


# --- Simulador: eventos vistos por "sales" y owners de identity ----------------------------------

GRUPO_SIMULADOR = "simulador"


def leer_eventos(
    client: redis.Redis, consumidor: str, *, grupo: str = GRUPO_SIMULADOR, cuantos: int = 50
) -> list[dict[str, Any]]:
    """Lee los mensajes nuevos de `payments.pago` con el grupo de consumidores del simulador (como
    lo haría sales) y los confirma. Crea el grupo si no existe."""
    try:
        client.xgroup_create(STREAM_PAGO, grupo, id="0", mkstream=True)
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise
    leidos = client.xreadgroup(grupo, consumidor, {STREAM_PAGO: ">"}, count=cuantos) or []
    eventos = []
    for _, mensajes in leidos:
        for msg_id, campos in mensajes:
            eventos.append(
                {
                    "event_id": campos.get("event_id", ""),
                    "event_type": campos.get("event_type", ""),
                    "occurred_at": campos.get("occurred_at", ""),
                    "data": json.loads(campos.get("data") or "{}"),
                }
            )
            client.xack(STREAM_PAGO, grupo, msg_id)
    return eventos


def owners_de_identity(jwks_url: str, access_token: str, *, timeout: float = 3.0) -> list[dict[str, str]]:
    """Usuarios con el rol `event_owner`, pedidos a la API de identity con el token del admin.
    Si identity no responde, devuelve una lista vacía (el simulador acepta un id a mano)."""
    p = urlsplit(jwks_url)
    url = f"{p.scheme}://{p.netloc}/api/v1/users"
    try:
        r = httpx.get(
            url,
            params={"rol": "event_owner", "size": 100},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=timeout,
        )
        r.raise_for_status()
        return [{"id": u["id"], "email": u["email"]} for u in r.json()["items"]]
    except (httpx.HTTPError, KeyError, ValueError):
        return []
