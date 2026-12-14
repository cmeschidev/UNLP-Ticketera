"""Contratos internos para recommendations: historial de compras y vendidos por evento."""

import itertools
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from conftest import KEYPAIR, sembrar_evento
from sqlalchemy import select, text
from sqlmodel import Session

from sales.infrastructure.models import InventarioSectorRow, ItemReservaRow, OrdenRow, ReservaRow, TicketRow
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(81_000))
USUARIO = uuid.UUID("22222222-2222-4222-8222-222222222222")
OTRO_USUARIO = uuid.UUID("33333333-3333-4333-8333-333333333333")


def token_rec() -> str:
    return issue_service_token(KEYPAIR, "recommendations", roles=["sales:recommendations_reader"])


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def evento(engine):
    eid = next(_ids)
    yield eid, sembrar_evento(engine, eid)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": eid})


def insertar_compra(
    engine, evento_id, sembrado, usuario_id=USUARIO, *, tickets=2, estado_ticket="VALIDO", pagada=True, creado_en=None
):
    """Inserta reserva+orden+items+tickets mínimos para el agregado (sin pasar por la API)."""
    creado_en = creado_en or datetime(2026, 11, 1, tzinfo=UTC)
    with Session(engine) as s, s.begin():
        sector_interno_id = s.exec(
            select(InventarioSectorRow.id).where(InventarioSectorRow.sector_evento_id == sembrado["campo"])
        ).scalar_one()
        reserva = ReservaRow(
            evento_id=str(evento_id),
            usuario_id=usuario_id,
            estado="CONFIRMADA",
            vence_en=creado_en + timedelta(days=1),
            clave_idempotencia=uuid.uuid4(),
            hash_solicitud="0" * 64,
            confirmada_en=creado_en,
            creado_en=creado_en,
            actualizado_en=creado_en,
        )
        s.add(reserva)
        s.flush()
        s.refresh(reserva)
        item = ItemReservaRow(
            reserva_id=reserva.id,
            inventario_sector_id=sector_interno_id,
            cantidad=tickets,
            precio_unitario=Decimal("50.00"),
            creado_en=creado_en,
        )
        s.add(item)
        s.flush()
        s.refresh(item)
        orden = OrdenRow(
            reserva_id=reserva.id,
            usuario_id=usuario_id,
            estado="PAGADA" if pagada else "PENDIENTE",
            monto_total=Decimal("50.00") * tickets,
            moneda="ARS",
            clave_idempotencia=uuid.uuid4(),
            hash_solicitud="0" * 64,
            creado_en=creado_en,
            actualizado_en=creado_en,
            pagada_en=creado_en if pagada else None,
        )
        s.add(orden)
        s.flush()
        s.refresh(orden)
        for i in range(tickets):
            s.add(
                TicketRow(
                    orden_id=orden.id,
                    item_reserva_id=item.id,
                    evento_id=str(evento_id),
                    sector_evento_id=sembrado["campo"],
                    asiento_evento_id=None,
                    usuario_id=usuario_id,
                    codigo_ticket=uuid.uuid4(),
                    estado=estado_ticket,
                    precio_pagado=Decimal("50.00"),
                    creado_en=creado_en + timedelta(days=i),
                    actualizado_en=creado_en,
                )
            )


async def test_historial_y_estadisticas_solo_cuentan_confirmadas(client, engine, evento):
    evento_id, sembrado = evento
    t0 = datetime(2026, 11, 1, tzinfo=UTC)
    insertar_compra(engine, evento_id, sembrado, tickets=2, creado_en=t0)
    insertar_compra(engine, evento_id, sembrado, tickets=1, creado_en=t0 + timedelta(days=5))
    insertar_compra(engine, evento_id, sembrado, tickets=4, estado_ticket="CANCELADO", creado_en=t0 + timedelta(days=9))
    insertar_compra(engine, evento_id, sembrado, tickets=7, pagada=False, creado_en=t0 + timedelta(days=12))

    historial = await client.get(f"/api/v1/usuarios/{USUARIO}/historial", headers=bearer(token_rec()))
    estadisticas = await client.get("/api/v1/estadisticas/eventos", headers=bearer(token_rec()))

    assert historial.status_code == 200, historial.text
    assert historial.json()["usuario_id"] == str(USUARIO)
    compras = {c["evento_id"]: c for c in historial.json()["compras"]}
    assert compras[str(evento_id)]["tickets"] == 3  # solo VALIDO de compras confirmadas
    assert compras[str(evento_id)]["ultima_compra"].startswith("2026-11-06")
    vendidos = {e["evento_id"]: e["vendidos"] for e in estadisticas.json()["eventos"]}
    assert vendidos[str(evento_id)] == 3


async def test_historial_de_usuario_sin_compras_es_lista_vacia(client):
    r = await client.get(f"/api/v1/usuarios/{OTRO_USUARIO}/historial", headers=bearer(token_rec()))
    assert r.status_code == 200
    assert r.json() == {"usuario_id": str(OTRO_USUARIO), "compras": []}


@pytest.mark.parametrize(
    "cabeceras",
    [
        pytest.param({}, id="sin-token"),
        pytest.param(bearer(issue_token(KEYPAIR, sub=str(USUARIO), roles=["customer"])), id="usuario"),
        pytest.param(bearer(issue_service_token(KEYPAIR, "otro", roles=["catalog:reader"])), id="servicio-sin-rol"),
    ],
)
async def test_ambos_endpoints_exigen_el_rol_de_servicio(client, cabeceras):
    r1 = await client.get(f"/api/v1/usuarios/{USUARIO}/historial", headers=cabeceras)
    r2 = await client.get("/api/v1/estadisticas/eventos", headers=cabeceras)
    assert r1.status_code in (401, 403)
    assert r2.status_code == r1.status_code


@pytest.mark.parametrize("ruta", ["/api/v1/estadisticas/eventos"])
async def test_estadisticas_con_token_de_recommendations(client, ruta):
    r = await client.get(ruta, headers=bearer(token_rec()))
    assert r.status_code == 200
    assert isinstance(r.json()["eventos"], list)
