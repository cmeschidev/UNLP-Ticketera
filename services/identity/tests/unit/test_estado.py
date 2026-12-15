"""`estado_de_identity`: salud, dependencias e indicadores según la base y Redis, con chequeos falsos."""

from types import SimpleNamespace

import pytest

import identity.presentation.estado as estado_module
from identity.application.estadisticas import ConsultarEstadisticas, EstadisticasView
from identity.presentation.estado import estado_de_identity

VISTA = EstadisticasView(
    usuarios_activos=3,
    usuarios_inactivos=1,
    activos_por_rol=(("admin", 1), ("customer", 2)),
    solicitudes_pendientes=2,
    eventos_sin_publicar=0,
)


class FakeContainer:
    def __init__(self, vista=VISTA) -> None:
        self.vista = vista
        self.casos: list[type] = []

    def caso(self, cls):
        self.casos.append(cls)

        def ejecutar():
            if isinstance(self.vista, Exception):
                raise self.vista
            return self.vista

        return ejecutar


def con_chequeos(monkeypatch, base: bool, redis_: bool) -> None:
    async def chequear(_container):
        return base, redis_

    monkeypatch.setattr(estado_module, "chequear", chequear)


def deps(estado) -> dict:
    return {d.nombre: d.estado.value for d in estado.dependencias}


def claves(estado) -> list[str]:
    return [i.clave for i in estado.indicadores]


async def test_todo_disponible(monkeypatch):
    con_chequeos(monkeypatch, True, True)
    c = FakeContainer()

    estado = await estado_de_identity(c)

    assert (estado.servicio, estado.salud.value) == ("identity", "ok")
    assert deps(estado) == {"postgres": "ok", "redis": "ok"}
    assert claves(estado) == [
        "usuarios_activos",
        "usuarios_inactivos",
        "usuarios_por_rol",
        "solicitudes_pendientes",
        "eventos_sin_publicar",
    ]
    assert estado.indicadores[0].valor == 3
    assert estado.indicadores[2].filas == [["admin", 1], ["customer", 2]]
    assert c.casos == [ConsultarEstadisticas]


async def test_redis_caido_degradado_con_indicadores(monkeypatch):
    con_chequeos(monkeypatch, True, False)

    estado = await estado_de_identity(FakeContainer())

    assert estado.salud.value == "degradado"
    assert deps(estado) == {"postgres": "ok", "redis": "caido"}
    assert len(estado.indicadores) == 5


async def test_base_caida_sin_indicadores(monkeypatch):
    con_chequeos(monkeypatch, False, True)
    c = FakeContainer()

    estado = await estado_de_identity(c)

    assert estado.salud.value == "caido"
    assert deps(estado) == {"postgres": "caido", "redis": "ok"}
    assert estado.indicadores == [] and c.casos == []


async def test_base_caida_durante_los_conteos(monkeypatch):
    con_chequeos(monkeypatch, True, True)

    estado = await estado_de_identity(FakeContainer(vista=RuntimeError("se cortó la conexión")))

    assert estado.salud.value == "caido"
    assert deps(estado)["postgres"] == "caido" and estado.indicadores == []


@pytest.mark.parametrize(("base", "redis_"), [(True, True), (False, False)])
async def test_chequeos_reales_con_el_contenedor(base, redis_):
    """`chequear` recibe el contenedor: usa su engine y su Redis."""
    from identity.presentation.api.dependencias import chequear

    class Conexion:
        def __enter__(self):
            if not base:
                raise ConnectionError
            return SimpleNamespace(execute=lambda _q: None)

        def __exit__(self, *_):
            return False

    def ping():
        if not redis_:
            raise ConnectionError
        return True

    container = SimpleNamespace(engine=SimpleNamespace(connect=Conexion), redis=SimpleNamespace(ping=ping))

    assert await chequear(container) == (base, redis_)
