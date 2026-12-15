"""Caché del listado público (etapa2-catalog-cache-listado): caso de uso, publicación, API,
degradación con Redis caído o colgado y serialización."""

import threading
import time as reloj_real
from datetime import UTC, date, datetime, time
from decimal import Decimal

import httpx
import pytest
from fakes import NotificadorSalesFalso, RepositorioEventosEnMemoria

from catalog.application.cache_listado import SinCacheDeListado, parametros_de_clave
from catalog.application.use_cases import ListarEventos, PublicarEvento, ResultadoListado
from catalog.container import Container
from catalog.domain.evento import ZONA_REFERENCIA, Evento
from catalog.domain.repositories import FiltroEventos
from catalog.domain.sector import Sector
from catalog.infrastructure.cache_listado import (
    CacheDeListadoRedis,
    CopiaIlegible,
    CorteDeCache,
    a_json,
    desde_json,
)
from catalog.presentation.api.app import create_app
from catalog.settings import CatalogSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token

KEYPAIR = generate_keypair("k-catalog-cache")
OWNER = "u-owner"
AHORA = datetime(2026, 11, 24, 12, 0, tzinfo=ZONA_REFERENCIA)
PUBLICADO = "22222222-2222-4222-8222-222222222222"
BORRADOR = "11111111-1111-4111-8111-111111111111"


def evento(id_: str, *, publicado: bool, **kwargs) -> Evento:
    datos = {
        "id": id_,
        "nombre": "Concierto de primavera",
        "descripcion": "Con ñandú y acentos",
        "fecha_inicio": date(2026, 11, 24),
        "hora_inicio": time(14, 0),
        "fecha_fin": date(2026, 11, 24),
        "hora_fin": time(18, 30),
        "lugar": "Teatro Argentino",
        "direccion": "Av. 51 entre 9 y 10",
        "ciudad": "La Plata",
        "provincia": "Buenos Aires",
        "inicio_venta": datetime(2026, 11, 24, 1, tzinfo=UTC),
        "owner_id": OWNER,
        "publicado": publicado,
        "sectores": [
            Sector(
                id="s-1",
                nombre="Platea",
                es_numerado=True,
                capacidad=100,
                precio=Decimal("1500.50"),
                asientos_por_fila=10,
            ),
            Sector(id="s-2", nombre="Campo", es_numerado=False, capacidad=500, precio=Decimal("900")),
        ],
        "tipo": "concierto",
        "imagen_hero": None,
        "imagen_tile": None,
    }
    datos.update(kwargs)
    return Evento(**datos)


class CacheEnMemoria:
    """Doble del puerto con versión, como la de Redis, y registro de operaciones."""

    def __init__(self, registro: list[str] | None = None) -> None:
        self.version = 0
        self.copias: dict[str, ResultadoListado] = {}
        self.aciertos = 0
        self.fallos = 0
        self.registro = registro if registro is not None else []

    def leer(self, parametros):
        copia = self.copias.get(f"v{self.version}:{parametros}")
        if copia is None:
            self.fallos += 1
        else:
            self.aciertos += 1
        return copia, self.version

    def escribir(self, version, parametros, resultado):
        self.copias[f"v{version}:{parametros}"] = resultado

    def subir_version(self):
        self.registro.append("version")
        self.version += 1


class RegistroNotificador(NotificadorSalesFalso):
    def __init__(self, registro: list[str]) -> None:
        super().__init__()
        self.registro = registro

    async def notificar_publicacion(self, evento_id: str) -> bool:
        self.registro.append("aviso")
        return await super().notificar_publicacion(evento_id)


def contenedor(repositorio, cache=None, notificador=None, settings=None) -> Container:
    c = Container(
        settings or CatalogSettings(),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        notificador_sales=notificador or NotificadorSalesFalso(),
        cache_listado=cache,
    )
    c.repositorio_eventos = repositorio
    c.reloj_publicacion = lambda: AHORA
    return c


def cliente(c: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# -- caso de uso -------------------------------------------------------------------------------


def test_segunda_lectura_sale_de_la_cache():
    repo = RepositorioEventosEnMemoria([evento(PUBLICADO, publicado=True)])
    cache = CacheEnMemoria()
    listar = ListarEventos(repo, cache)

    primera = listar(page=1, size=20)
    segunda = listar(page=1, size=20)

    assert len(repo.llamadas) == 1
    assert [e.id for e in segunda.eventos] == [e.id for e in primera.eventos] == [PUBLICADO]
    assert (cache.aciertos, cache.fallos) == (1, 1)


def test_filtros_distintos_son_claves_distintas():
    repo = RepositorioEventosEnMemoria([evento(PUBLICADO, publicado=True)])
    listar = ListarEventos(repo, CacheEnMemoria())
    listar(page=1, size=20)
    listar(page=1, size=20, texto="teatro")
    listar(page=2, size=20)
    assert len(repo.llamadas) == 3
    assert parametros_de_clave(1, 20, None) == "p1:s20:todos"
    assert parametros_de_clave(1, 20, FiltroEventos(texto="a")) != parametros_de_clave(1, 20, FiltroEventos(texto="b"))


def test_publicar_sube_la_version_y_el_listado_incluye_el_evento():
    repo = RepositorioEventosEnMemoria([evento(PUBLICADO, publicado=True), evento(BORRADOR, publicado=False)])
    cache = CacheEnMemoria()
    listar = ListarEventos(repo, cache)

    antes = listar(page=1, size=20)
    assert [e.id for e in antes.eventos] == [PUBLICADO]  # el borrador nunca aparece
    assert [e.id for e in listar(page=1, size=20).eventos] == [PUBLICADO]  # desde la caché

    principal = _principal_owner()
    PublicarEvento(repo, reloj=lambda: AHORA, cache=cache)(principal, BORRADOR)

    despues = listar(page=1, size=20)
    assert cache.version == 1
    assert sorted(e.id for e in despues.eventos) == sorted([PUBLICADO, BORRADOR])


def test_publicacion_fallida_no_sube_la_version():
    repo = RepositorioEventosEnMemoria([evento(BORRADOR, publicado=False, sectores=[])])
    cache = CacheEnMemoria()
    with pytest.raises(Exception):  # noqa: B017 - cualquier rechazo de la publicación
        PublicarEvento(repo, reloj=lambda: AHORA, cache=cache)(_principal_owner(), BORRADOR)
    assert cache.version == 0


def test_sin_cache_es_el_comportamiento_de_siempre():
    repo = RepositorioEventosEnMemoria([evento(PUBLICADO, publicado=True)])
    listar = ListarEventos(repo, SinCacheDeListado())
    listar(page=1, size=20)
    listar(page=1, size=20)
    assert len(repo.llamadas) == 2


def _principal_owner():
    from ticketera_auth import Principal, PrincipalKind, TokenSource

    return Principal(
        user_id=OWNER,
        roles=frozenset({"event_owner"}),
        jti="j-1",
        source=TokenSource.HEADER,
        kind=PrincipalKind.USUARIO,
    )


# -- API -----------------------------------------------------------------------------------------


async def test_listado_responde_cache_control():
    c = contenedor(RepositorioEventosEnMemoria([evento(PUBLICADO, publicado=True)]), CacheEnMemoria())
    async with cliente(c) as http:
        r = await http.get("/api/v1/events")
        detalle = await http.get(f"/api/v1/events/{PUBLICADO}")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=10"
    assert detalle.headers.get("cache-control") != "public, max-age=10"


async def test_publicar_por_api_sube_la_version_antes_de_avisar_a_sales():
    registro: list[str] = []
    repo = RepositorioEventosEnMemoria([evento(BORRADOR, publicado=False)])
    cache = CacheEnMemoria(registro)
    c = contenedor(repo, cache, RegistroNotificador(registro))
    token = issue_token(KEYPAIR, sub=OWNER, roles=["event_owner"])
    async with cliente(c) as http:
        assert [i["id"] for i in (await http.get("/api/v1/events")).json()["items"]] == []
        r = await http.post(f"/api/v1/owner/events/{BORRADOR}/publish", headers=bearer(token))
        listado = await http.get("/api/v1/events")
    assert r.status_code == 200
    assert registro == ["version", "aviso"]
    assert [i["id"] for i in listado.json()["items"]] == [BORRADOR]


def test_interruptor_apagado_usa_sin_cache():
    c = Container(CatalogSettings(cache_habilitada=False), load_config({}))
    assert isinstance(c.cache_listado, SinCacheDeListado)


def test_interruptor_encendido_usa_redis():
    c = Container(CatalogSettings(), load_config({}))
    assert isinstance(c.cache_listado, CacheDeListadoRedis)


class RedisConContadores:
    def __init__(self, valores):
        self.valores = valores

    def mget(self, *claves):
        if isinstance(self.valores, Exception):
            raise self.valores
        return self.valores


@pytest.mark.parametrize(
    "valores,esperado",
    [
        (["3", "1"], {"aciertos": 3, "fallos": 1, "tasa_aciertos": 0.75}),
        ([None, None], {"aciertos": 0, "fallos": 0, "tasa_aciertos": None}),
        (ConnectionError("sin redis"), {"aciertos": None, "fallos": None, "tasa_aciertos": None}),
    ],
)
async def test_estadisticas_formato_y_autorizacion(valores, esperado):
    cache = CacheDeListadoRedis(RedisConContadores(valores))
    c = contenedor(RepositorioEventosEnMemoria(), cache)
    async with cliente(c) as http:
        admin = await http.get(
            "/api/v1/cache/estadisticas", headers=bearer(issue_token(KEYPAIR, sub="a-1", roles=["admin"]))
        )
        servicio = await http.get(
            "/api/v1/cache/estadisticas",
            headers=bearer(issue_service_token(KEYPAIR, "simulador", roles=["catalog:stats_reader"])),
        )
        comun = await http.get(
            "/api/v1/cache/estadisticas", headers=bearer(issue_token(KEYPAIR, sub="c-1", roles=["customer"]))
        )
        sin_token = await http.get("/api/v1/cache/estadisticas")
    assert admin.status_code == 200
    cuerpo = admin.json()
    assert cuerpo["servicio"] == "catalog" and cuerpo["habilitada"] is True
    assert cuerpo["datos"]["listado"] == esperado
    assert servicio.status_code == 200
    assert comun.status_code == 403
    assert sin_token.status_code == 401


# -- Redis caído o colgado -----------------------------------------------------------------------


class RedisColgado:
    """No contesta nada hasta que el test lo suelta (como una resolución de nombre colgada)."""

    def __init__(self) -> None:
        self.soltar = threading.Event()
        self.llamadas = 0

    def _colgar(self, *args, **kw):
        self.llamadas += 1
        self.soltar.wait(5)
        raise ConnectionError("sin redis")

    eval = set = incr = mget = _colgar


@pytest.fixture
def redis_colgado():
    r = RedisColgado()
    yield r
    r.soltar.set()


def test_lectura_con_redis_colgado_respeta_el_plazo_y_va_a_la_base(redis_colgado):
    repo = RepositorioEventosEnMemoria([evento(PUBLICADO, publicado=True)])
    cache = CacheDeListadoRedis(redis_colgado, plazo_segundos=0.3)
    inicio = reloj_real.monotonic()
    resultado = ListarEventos(repo, cache)(page=1, size=20)
    assert reloj_real.monotonic() - inicio < 0.6
    assert [e.id for e in resultado.eventos] == [PUBLICADO]
    assert cache.errores == 1


def test_publicar_con_redis_colgado_no_se_corta(redis_colgado):
    repo = RepositorioEventosEnMemoria([evento(BORRADOR, publicado=False)])
    cache = CacheDeListadoRedis(redis_colgado, plazo_segundos=0.3)
    inicio = reloj_real.monotonic()
    publicado = PublicarEvento(repo, reloj=lambda: AHORA, cache=cache)(_principal_owner(), BORRADOR)
    assert publicado.publicado is True
    assert reloj_real.monotonic() - inicio < 0.6


def test_escritura_no_hace_esperar(redis_colgado):
    cache = CacheDeListadoRedis(redis_colgado, plazo_segundos=0.3)
    inicio = reloj_real.monotonic()
    cache.escribir(0, "p1:s20:todos", ResultadoListado(eventos=[], page=1, size=20, total=0))
    assert reloj_real.monotonic() - inicio < 0.1


def test_corte_abierto_no_toca_redis(redis_colgado):
    cache = CacheDeListadoRedis(redis_colgado, plazo_segundos=0.05, reloj=lambda: 0.0)
    for _ in range(5):
        cache.leer("p1:s20:todos")
    assert cache.corte.estado == "abierto"
    llamadas = redis_colgado.llamadas
    for _ in range(20):
        assert cache.leer("p1:s20:todos") == (None, None)
        cache.subir_version()
    assert redis_colgado.llamadas == llamadas


def test_corte_prueba_una_sola_vez_al_reabrir():
    ahora = [0.0]
    corte = CorteDeCache(reloj=lambda: ahora[0])
    for _ in range(5):
        corte.falla()
    assert not corte.permitir()
    ahora[0] = 10.0
    assert corte.permitir() and not corte.permitir()
    corte.exito()
    assert corte.estado == "cerrado"


# -- serialización -------------------------------------------------------------------------------


def test_serializacion_ida_y_vuelta():
    original = ResultadoListado(
        eventos=[evento(PUBLICADO, publicado=True), evento(BORRADOR, publicado=True, fecha_fin=None, hora_fin=None)],
        page=2,
        size=5,
        total=7,
    )
    copia = desde_json(a_json(original))
    assert copia == original


@pytest.mark.parametrize("texto", ["no es json", '{"f": 99}', '{"f": 1, "page": 1}'])
def test_copia_ilegible(texto):
    with pytest.raises(CopiaIlegible):
        desde_json(texto)
