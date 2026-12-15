"""Caché (ADR-0003): candidatos compartidos, resultados por usuario, invalidación y estadísticas."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fakes import (
    CacheFalsa,
    ProveedorFalso,
    RelojFalso,
    RepoPreferencias,
    RepoVistas,
    VentasFalsas,
    evento_fake,
)

from recommendations.application.casos import Dependencias, GuardarPreferencias, RegistrarVista
from recommendations.application.motor import DependenciasMotor, ObtenerRecomendaciones
from recommendations.container import Container
from recommendations.domain.errores import CatalogoNoDisponible
from recommendations.domain.preferencias import DatosPreferencia
from recommendations.infrastructure.cache import CacheRedis, CorteDeCache, ProveedorConCache, VentasConCache
from recommendations.presentation.api.app import create_app
from recommendations.settings import RecommendationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token

KEYPAIR = generate_keypair("k-cache")
AHORA = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
VENTA = datetime(2026, 12, 1, tzinfo=UTC)
U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"


def escenario(cache=None):
    jazz = evento_fake("e-jazz", nombre="Jazz LP", inicio=AHORA + timedelta(days=5), inicio_venta=VENTA)
    rock = evento_fake(
        "e-rock",
        nombre="Rock LP",
        inicio=AHORA + timedelta(days=6),
        inicio_venta=VENTA,
        tipo="concierto",
        owner_id="o-2",
    )
    prefs, vistas = RepoPreferencias(), RepoVistas()
    reloj = RelojFalso(AHORA)

    @contextmanager
    def uow():
        yield SimpleNamespace(preferencias=prefs, vistas=vistas)

    cache = cache if cache is not None else CacheFalsa()
    proveedor = ProveedorConCache(
        ProveedorFalso([jazz, rock]), cache, reloj, ttl_segundos=60, antiguedad_maxima_segundos=300
    )
    ventas = VentasFalsas(vendidos={"e-rock": 90, "e-jazz": 10})
    deps = DependenciasMotor(
        uow=uow, reloj=reloj, proveedor=proveedor, ventas=ventas, cache=cache, cache_ttl_segundos=60
    )
    deps_casos = Dependencias(uow=uow, reloj=reloj, retencion_vistas_dias=30, cache=cache)
    return deps, deps_casos, proveedor, ventas, cache, reloj, prefs


async def test_candidatos_compartidos_entre_usuarios_y_expiracion():
    deps, *_, proveedor, ventas, cache, reloj, _ = escenario()
    interno = proveedor.interno
    r1 = await ObtenerRecomendaciones(deps).ejecutar(usuario_id=U1, limite=5)
    r2 = await ObtenerRecomendaciones(deps).ejecutar(usuario_id=U2, limite=5)
    assert len(interno.pedidos) == 1  # la segunda pasada salió de la caché compartida
    assert [x.evento.id for x in r1.recomendados] == [x.evento.id for x in r2.recomendados]

    cache.avanzar(61)  # vence el TTL de 60 s
    await ObtenerRecomendaciones(deps).ejecutar(usuario_id=U1, limite=5)
    assert len(interno.pedidos) == 2


async def test_resultados_cacheados_no_recalculan_y_aislan_por_usuario():
    deps, _, proveedor, ventas, cache, reloj, _ = escenario()
    caso = ObtenerRecomendaciones(deps)
    a = await caso.ejecutar(usuario_id=U1, limite=5)
    pedidos_tras_primera = list(proveedor.interno.pedidos)
    b = await caso.ejecutar(usuario_id=U1, limite=5)
    assert [x.evento.id for x in a.recomendados] == [x.evento.id for x in b.recomendados]
    assert proveedor.interno.pedidos == pedidos_tras_primera  # hit de resultados: ni catalogo

    await caso.ejecutar(usuario_id=U2, limite=5)  # otro usuario: clave distinta
    assert any(k.startswith(f"recommendations:cache:resultado:{U2}:") for k in cache.datos)


async def test_invalidacion_por_preferencias_y_vista_nueva():
    deps, deps_casos, proveedor, ventas, cache, reloj, prefs = escenario()
    caso = ObtenerRecomendaciones(deps)
    await caso.ejecutar(usuario_id=U1, limite=5)
    assert any(k.startswith(f"recommendations:cache:resultado:{U1}:") for k in cache.datos)

    GuardarPreferencias(deps_casos).ejecutar(U1, DatosPreferencia(tipos=("concierto",)))
    assert not any(k.startswith(f"recommendations:cache:resultado:{U1}:") for k in cache.datos)

    await caso.ejecutar(usuario_id=U1, limite=5)
    assert any(k.startswith(f"recommendations:cache:resultado:{U1}:") for k in cache.datos)
    RegistrarVista(deps_casos).ejecutar(U1, "e-rock")
    assert not any(k.startswith(f"recommendations:cache:resultado:{U1}:") for k in cache.datos)

    # Una vista repetida en el mismo minuto no invalida (no es una vista nueva).
    await caso.ejecutar(usuario_id=U1, limite=5)
    RegistrarVista(deps_casos).ejecutar(U1, "e-rock")
    assert any(k.startswith(f"recommendations:cache:resultado:{U1}:") for k in cache.datos)


async def test_respuesta_degradada_no_se_cachea():
    deps, _, proveedor, ventas, cache, reloj, _ = escenario()
    ventas.falla = True
    caso = ObtenerRecomendaciones(deps)
    r = await caso.ejecutar(usuario_id=U1, limite=5)
    assert r.avisos == ("sales_no_disponible",)
    assert not any(k.startswith("recommendations:cache:resultado:") for k in cache.datos)

    ventas.falla = False
    pedidos_historial = len(ventas.pedidos_historial)
    await caso.ejecutar(usuario_id=U1, limite=5)
    assert len(ventas.pedidos_historial) > pedidos_historial  # recalculó contra la fuente (sin hit de resultados)


async def test_fallback_a_ultimos_candidatos_y_vencimiento():
    cache = CacheFalsa()
    reloj = RelojFalso(AHORA)
    interno = ProveedorFalso([evento_fake("e-jazz", inicio=AHORA + timedelta(days=5), inicio_venta=VENTA)])
    proveedor = ProveedorConCache(interno, cache, reloj, ttl_segundos=60, antiguedad_maxima_segundos=300)
    from datetime import date

    ok = await proveedor.obtener_eventos(date(2026, 12, 13), 500, desde_futuro=date(2026, 12, 13))
    assert not ok.desde_cache

    interno.falla = True
    cache.avanzar(61)  # venció el TTL normal, pero sigue el último conocido
    fb = await proveedor.obtener_eventos(date(2026, 12, 13), 500, desde_futuro=date(2026, 12, 13))
    assert fb.desde_cache and fb.parcial and [e.id for e in fb.eventos] == ["e-jazz"]

    reloj.fijar(AHORA + timedelta(seconds=301))  # supera la antigüedad máxima del fallback
    with pytest.raises(CatalogoNoDisponible):
        await proveedor.obtener_eventos(date(2026, 12, 13), 500, desde_futuro=date(2026, 12, 13))


async def test_ventas_agregadas_se_reutilizan():
    cache = CacheFalsa()
    ventas = VentasConCache(VentasFalsas(vendidos={"e-1": 5}), cache, ttl_segundos=60)
    assert await ventas.vendidos_por_evento() == {"e-1": 5}
    ventas.interno._vendidos = {"e-1": 999}  # la fuente cambió: manda la caché hasta vencer
    assert await ventas.vendidos_por_evento() == {"e-1": 5}
    cache.avanzar(61)
    assert await ventas.vendidos_por_evento() == {"e-1": 999}


def test_breaker_redis_caido_degrada_sin_romper():
    class RedisRoto:
        def get(self, clave):
            raise ConnectionError("sin redis")

        def eval(self, *args):
            raise ConnectionError("sin redis")

        def set(self, *args, **kw):
            raise ConnectionError("sin redis")

        def incr(self, *args):
            raise ConnectionError("sin redis")

        def scan(self, **kw):
            raise ConnectionError("sin redis")

        def delete(self, *args):
            raise ConnectionError("sin redis")

    cache = CacheRedis(RedisRoto(), CorteDeCache(reloj=lambda: 0.0))
    assert cache.obtener("k", "candidatos") is None
    cache.guardar("k", "v", 60)  # no lanza
    cache.borrar_con_patron("k:*")  # no lanza
    stats = cache.estadisticas()
    assert stats["errores"] >= 1
    assert stats["datos"]["candidatos"]["fallos"] == 1


@pytest.fixture
def entorno_stats():
    cache = CacheFalsa()
    cache.obtener("x", "candidatos")  # un fallo
    cache.guardar("y", "v", 60)
    cache.obtener("y", "candidatos")  # un acierto
    c = Container(
        RecommendationsSettings(),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        cache=cache,
    )
    return c


async def test_endpoint_estadisticas_formato_y_roles(entorno_stats):
    transport = httpx.ASGITransport(app=create_app(entorno_stats, run_lifespan=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cliente:
        admin = await cliente.get(
            "/api/v1/cache/estadisticas",
            headers={"Authorization": f"Bearer {issue_token(KEYPAIR, sub='a-1', roles=['admin'])}"},
        )
        servicio = await cliente.get(
            "/api/v1/cache/estadisticas",
            headers={
                "Authorization": f"Bearer {issue_service_token(KEYPAIR, 'locust', roles=['recommendations:stats_reader'])}"
            },
        )
        cliente_comun = await cliente.get(
            "/api/v1/cache/estadisticas",
            headers={"Authorization": f"Bearer {issue_token(KEYPAIR, sub=U1, roles=['customer'])}"},
        )
        sin_token = await cliente.get("/api/v1/cache/estadisticas")
    assert admin.status_code == 200
    cuerpo = admin.json()
    assert cuerpo["servicio"] == "recommendations" and cuerpo["habilitada"] is True
    assert cuerpo["datos"]["candidatos"] == {"aciertos": 1, "fallos": 1, "tasa_aciertos": 0.5}
    assert servicio.status_code == 200
    assert cliente_comun.status_code == 403
    assert sin_token.status_code == 401


# -- Redis caído o colgado (etapa2-recommendations-cache-sin-redis) --------------------------


class RedisColgado:
    """No contesta nada hasta que el test lo suelta (como una resolución de nombre colgada)."""

    def __init__(self) -> None:
        import threading

        self.soltar = threading.Event()
        self.llamadas = 0

    def _colgar(self, *args, **kw):
        self.llamadas += 1
        self.soltar.wait(5)
        raise ConnectionError("sin redis")

    eval = set = scan = delete = incr = _colgar


@pytest.fixture
def redis_colgado():
    r = RedisColgado()
    yield r
    r.soltar.set()


def test_corte_abre_a_las_cinco_fallas_y_prueba_una_sola_vez():
    ahora = [0.0]
    corte = CorteDeCache(reloj=lambda: ahora[0])
    for _ in range(4):
        assert corte.permitir()
        corte.falla()
    assert corte.estado == "cerrado"
    corte.falla()
    assert corte.estado == "abierto" and not corte.permitir()

    ahora[0] = 10.0
    assert corte.permitir()  # la única prueba
    assert not corte.permitir()  # el resto sigue sin Redis mientras prueba
    corte.falla()
    assert corte.estado == "abierto"

    ahora[0] = 20.0
    assert corte.permitir()
    corte.exito()
    assert corte.estado == "cerrado" and corte.permitir()


def test_lectura_con_redis_colgado_respeta_el_plazo(redis_colgado):
    import time

    cache = CacheRedis(redis_colgado, plazo_segundos=0.3)
    inicio = time.monotonic()
    assert cache.obtener("k", "candidatos") is None
    assert time.monotonic() - inicio < 0.6
    assert cache.errores == 1
    assert cache.estadisticas()["datos"]["candidatos"]["fallos"] == 1


def test_escritura_no_hace_esperar(redis_colgado):
    import time

    cache = CacheRedis(redis_colgado, plazo_segundos=0.3)
    inicio = time.monotonic()
    cache.guardar("k", "v", 60)
    assert time.monotonic() - inicio < 0.1


def test_con_el_corte_abierto_no_toca_redis(redis_colgado):
    cache = CacheRedis(redis_colgado, CorteDeCache(reloj=lambda: 0.0), plazo_segundos=0.05)
    for _ in range(5):
        cache.obtener("k", "candidatos")
    llamadas = redis_colgado.llamadas
    for _ in range(20):
        assert cache.obtener("k", "candidatos") is None
        cache.guardar("k", "v", 60)
    assert redis_colgado.llamadas == llamadas  # ni lecturas ni contadores ni escrituras


async def test_diez_solicitudes_con_redis_colgado_responden_en_menos_de_2_s(redis_colgado):
    import asyncio
    import time

    cache = CacheRedis(redis_colgado, plazo_segundos=0.5)
    deps, *_ = escenario(cache)

    async def una():
        inicio = time.monotonic()
        r = await ObtenerRecomendaciones(deps).ejecutar(usuario_id=U1, limite=5)
        return time.monotonic() - inicio, r

    resultados = await asyncio.gather(*(una() for _ in range(10)))
    for duracion, r in resultados:
        assert duracion < 2.0
        assert r.recomendados  # se calculó desde la fuente
