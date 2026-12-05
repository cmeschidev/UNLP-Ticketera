"""El `lifespan` lanza la tarea de consulta de pagos: aplica los intentos aprobados y sobrevive a
payments caído (tarea 6.1)."""

import asyncio
import uuid
from dataclasses import replace

import pytest
from conftest import CatalogoCaido, borrar_evento, sembrar_evento
from sqlalchemy import text
from test_compras_concurrencia import PagosFalsos

from sales.container import Container
from sales.domain.errores import PagosNoDisponible
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado
from sales.presentation.api.app import create_app, lifespan

pytestmark = pytest.mark.integration


class PagosIntermitentes(PagosFalsos):
    """Las primeras `caidas` consultas fallan como si payments no respondiera."""

    def __init__(self, caidas: int):
        super().__init__()
        self.caidas = caidas
        self.consultas = 0

    def consultar_intento(self, intento_id):
        self.consultas += 1
        if self.consultas <= self.caidas:
            raise PagosNoDisponible("payments caído")
        return super().consultar_intento(intento_id)


def estado_orden(engine, orden_id):
    with engine.connect() as conn:
        return conn.execute(text("SELECT estado FROM orden WHERE id = :o"), {"o": orden_id}).scalar()


@pytest.mark.parametrize("caidas", [0, 2])
async def test_el_lifespan_aplica_los_pagos_aprobados(container, engine, caidas):
    ev = sembrar_evento(engine, 97_000 + caidas)
    usuario = uuid.uuid4()
    pagos = PagosIntermitentes(caidas)
    try:
        r = (
            container.reservar()
            .ejecutar(usuario, ClaveIdempotencia(uuid.uuid4()), ev["id"], [ItemSolicitado(ev["campo"], cantidad=2)])
            .reserva
        )
        orden = container.iniciar_checkout().ejecutar(usuario, r.id, ClaveIdempotencia(uuid.uuid4()), pagos).orden
        pagos.aprobar(orden.intento_pago_id)
        settings = replace(container.settings, pagos_consulta_intervalo_segundos=1)
        c = Container(
            settings,
            container.auth_config,
            engine=engine,
            redis_client=container.redis,
            key_provider=container.key_provider,
            pagos=pagos,
            catalogo=CatalogoCaido(),
        )
        app = create_app(c, run_lifespan=False)
        async with lifespan(app):
            for _ in range(100):
                if estado_orden(engine, orden.id) == "PAGADA":
                    break
                await asyncio.sleep(0.1)
        assert estado_orden(engine, orden.id) == "PAGADA"
        assert pagos.consultas > caidas
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ticket WHERE orden_id = :o"), {"o": orden.id}).scalar() == 2
    finally:
        borrar_evento(engine, ev["id"])
