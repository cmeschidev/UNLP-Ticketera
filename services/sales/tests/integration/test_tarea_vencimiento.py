"""El `lifespan` de la API lanza la tarea de vencimiento y la detiene al apagar."""

import asyncio
import uuid
from dataclasses import replace

import pytest
from conftest import CatalogoCaido, borrar_evento, sembrar_evento
from sqlalchemy import text

from sales.container import Container
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado
from sales.presentation.api.app import create_app, lifespan

pytestmark = pytest.mark.integration


async def test_el_lifespan_vence_las_reservas(container, engine):
    ev = sembrar_evento(engine, 95_001)
    try:
        r = (
            container.reservar()
            .ejecutar(
                uuid.uuid4(),
                ClaveIdempotencia(uuid.uuid4()),
                ev["id"],
                [ItemSolicitado(ev["platea"], ev["asientos"][0])],
            )
            .reserva
        )
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE reserva SET creado_en = creado_en - interval '11 minute',"
                    " vence_en = vence_en - interval '11 minute' WHERE id = :r"
                ),
                {"r": r.id},
            )
        settings = replace(container.settings, reserva_job_intervalo_segundos=1)
        c = Container(
            settings,
            container.auth_config,
            engine=engine,
            redis_client=container.redis,
            key_provider=container.key_provider,
            catalogo=CatalogoCaido(),
        )
        app = create_app(c, run_lifespan=False)
        async with lifespan(app):
            for _ in range(50):
                with engine.connect() as conn:
                    estado = conn.execute(text("SELECT estado FROM reserva WHERE id = :r"), {"r": r.id}).scalar()
                if estado == "VENCIDA":
                    break
                await asyncio.sleep(0.1)
        assert estado == "VENCIDA"
        with engine.connect() as conn:
            asiento = conn.execute(
                text("SELECT estado FROM inventario_asiento WHERE asiento_evento_id = :a"), {"a": ev["asientos"][0]}
            ).scalar()
        assert asiento == "DISPONIBLE"
    finally:
        borrar_evento(engine, ev["id"])
