import asyncio

from dashboard.infrastructure.cache import CacheDeConsultas


class Reloj:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def contador(demora: float = 0):
    llamadas = []

    async def producir():
        llamadas.append(1)
        await asyncio.sleep(demora)
        return len(llamadas)

    return producir, llamadas


async def test_segunda_lectura_dentro_del_plazo_no_consulta():
    reloj = Reloj()
    cache = CacheDeConsultas(25, reloj)
    producir, llamadas = contador()
    assert await cache.obtener("k", producir) == 1
    reloj.t += 10
    assert await cache.obtener("k", producir) == 1
    assert len(llamadas) == 1


async def test_vencida_consulta_de_nuevo():
    reloj = Reloj()
    cache = CacheDeConsultas(25, reloj)
    producir, llamadas = contador()
    await cache.obtener("k", producir)
    reloj.t += 26
    assert await cache.obtener("k", producir) == 2


async def test_refrescar_consulta_de_nuevo():
    cache = CacheDeConsultas(25, Reloj())
    producir, llamadas = contador()
    await cache.obtener("k", producir)
    assert await cache.obtener("k", producir, refrescar=True) == 2


async def test_lecturas_simultaneas_hacen_una_sola_consulta():
    cache = CacheDeConsultas(25, Reloj())
    producir, llamadas = contador(demora=0.05)
    resultados = await asyncio.gather(*(cache.obtener("k", producir) for _ in range(10)))
    assert resultados == [1] * 10 and len(llamadas) == 1


async def test_refrescar_se_suma_a_la_consulta_en_vuelo():
    cache = CacheDeConsultas(25, Reloj())
    producir, llamadas = contador(demora=0.05)
    await asyncio.gather(cache.obtener("k", producir), cache.obtener("k", producir, refrescar=True))
    assert len(llamadas) == 1


async def test_claves_independientes():
    cache = CacheDeConsultas(25, Reloj())
    producir, llamadas = contador()
    await cache.obtener("a", producir)
    await cache.obtener("b", producir)
    assert len(llamadas) == 2


async def test_un_pedido_cancelado_no_corta_la_consulta_de_los_demas():
    cache = CacheDeConsultas(25, Reloj())
    producir, llamadas = contador(demora=0.05)
    primero = asyncio.ensure_future(cache.obtener("k", producir))
    segundo = asyncio.ensure_future(cache.obtener("k", producir))
    await asyncio.sleep(0.01)
    primero.cancel()
    assert await segundo == 1 and len(llamadas) == 1
