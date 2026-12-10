"""El `lifespan` lanza la sincronización con el listado de catalog: crea los eventos al arrancar,
reintenta si catalog no responde y suspende los que dejan de publicarse (etapa1-sales-eventos-catalog
4.1)."""

import asyncio
from dataclasses import replace

import pytest
from sqlalchemy import text

from sales.container import Container
from sales.domain.errores import CatalogoNoDisponible
from sales.domain.puertos import ListadoDeCatalog
from sales.presentation.api.app import create_app, lifespan

pytestmark = pytest.mark.integration

IDS = ("e-951", "e-952")


def evento(eid: str) -> dict:
    return {
        "id": eid,
        "nombre": f"Evento {eid}",
        "fecha_inicio": "2027-02-20",
        "hora_inicio": "21:00:00",
        "inicio_venta": "2026-11-01T00:00:00Z",
        "sectores": [
            {"id": f"{eid}-p", "nombre": "Platea", "es_numerado": True, "capacidad": 15, "precio": "100.00"},
            {"id": f"{eid}-c", "nombre": "Campo", "es_numerado": False, "capacidad": 40, "precio": "50.00"},
        ],
    }


class ListadoFalso:
    """Las primeras `caidas` consultas fallan como si catalog no respondiera."""

    def __init__(self, *eventos, caidas=0):
        self.eventos, self.caidas, self.consultas = list(eventos), caidas, 0

    def listar(self):
        self.consultas += 1
        if self.consultas <= self.caidas:
            raise CatalogoNoDisponible("catalog caído")
        return ListadoDeCatalog(tuple(self.eventos), completo=True)


def estados(engine) -> dict:
    with engine.connect() as conn:
        filas = conn.execute(
            text("SELECT evento_id, estado FROM estado_venta_evento WHERE evento_id = ANY(:ids)"), {"ids": list(IDS)}
        )
        return dict(filas.all())


@pytest.fixture
def limpiar(engine):
    yield
    with engine.begin() as conn:
        for eid in IDS:
            conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": eid})


async def esperar(condicion, segundos=10.0):
    for _ in range(int(segundos / 0.1)):
        if condicion():
            return True
        await asyncio.sleep(0.1)
    return condicion()


def container_con(container, engine, listado) -> Container:
    settings = replace(container.settings, catalog_sync_intervalo_segundos=1)
    return Container(
        settings,
        container.auth_config,
        engine=engine,
        redis_client=container.redis,
        key_provider=container.key_provider,
        catalogo=listado,
    )


@pytest.mark.parametrize("caidas", [0, 2])
async def test_el_lifespan_sincroniza_el_listado(container, engine, limpiar, caidas):
    listado = ListadoFalso(evento("e-951"), evento("e-952"), caidas=caidas)
    app = create_app(container_con(container, engine, listado), run_lifespan=False)
    async with lifespan(app):
        assert await esperar(lambda: estados(engine) == {"e-951": "HABILITADO", "e-952": "HABILITADO"})
    assert listado.consultas > caidas
    with engine.connect() as conn:
        asientos = conn.execute(
            text(
                "SELECT count(*) FROM inventario_asiento a JOIN inventario_sector s ON s.id = a.inventario_sector_id"
                " WHERE s.evento_id = 'e-951'"
            )
        ).scalar()
    assert asientos == 15


async def test_evento_despublicado_queda_suspendido(container, engine, limpiar):
    listado = ListadoFalso(evento("e-951"), evento("e-952"))
    app = create_app(container_con(container, engine, listado), run_lifespan=False)
    async with lifespan(app):
        assert await esperar(lambda: len(estados(engine)) == 2)
        listado.eventos = [evento("e-951")]
        assert await esperar(lambda: estados(engine).get("e-952") == "SUSPENDIDO")
    assert estados(engine)["e-951"] == "HABILITADO"
