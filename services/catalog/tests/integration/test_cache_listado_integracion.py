"""Caché del listado contra Redis y Postgres reales (etapa2-catalog-cache-listado)."""

import time

import pytest
from conftest import KEYPAIR, cliente_api
from test_use_cases_gestion_integracion import AHORA, borrar_eventos, datos, datos_sector, principal

from catalog.application.use_cases import CrearEvento, ListarEventos, PublicarEvento
from catalog.container import Container
from catalog.infrastructure.cache_listado import CLAVE_ACIERTOS, CLAVE_FALLOS, CLAVE_VERSION, CacheDeListadoRedis
from catalog.infrastructure.redis_client import crear_cliente_redis
from catalog.infrastructure.sql import RepositorioEventosSQL
from catalog.settings import CatalogSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_token

pytestmark = pytest.mark.integration

OWNER = "o-cache-int"


class NotificadorQueLista:
    """Doble de `NotificadorSales` que, al recibir el aviso, lee el listado como lo haría sales."""

    def __init__(self) -> None:
        self.listar = None
        self.vistos: list[str] = []

    async def notificar_publicacion(self, evento_id: str) -> bool:
        self.vistos = [e.id for e in self.listar().eventos]
        return True


def esperar_clave(cliente, patron: str, plazo: float = 2.0) -> list[str]:
    """Las escrituras corren en segundo plano: espera a que aparezca alguna clave del patrón."""
    limite = time.monotonic() + plazo
    while True:
        claves = list(cliente.scan_iter(match=patron))
        if claves:
            return claves
        assert time.monotonic() < limite, f"no se escribió {patron}"
        time.sleep(0.01)


def crear_container(database_url, redis_url, engine, *, habilitada=True, notificador=None) -> Container:
    return Container(
        CatalogSettings(database_url=database_url, redis_url=redis_url, cache_habilitada=habilitada),
        load_config({}),
        engine=engine,
        redis_client=crear_cliente_redis(redis_url),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        notificador_sales=notificador,
    )


@pytest.fixture
def container(database_url, redis_url, engine) -> Container:
    """Container con la caché encendida (el de conftest la apaga para el resto de los tests)."""
    return crear_container(database_url, redis_url, engine)


@pytest.fixture
def redis_cliente(redis_url):
    cliente = crear_cliente_redis(redis_url)
    yield cliente
    cliente.close()


@pytest.fixture
def creados(engine):
    ids: list[str] = []
    yield ids
    borrar_eventos(engine, ids)


async def test_segunda_lectura_sale_de_la_cache_y_cuenta_en_redis(container, redis_cliente):
    async with cliente_api(container) as http:
        primera = await http.get("/api/v1/events")
        claves = esperar_clave(redis_cliente, "catalog:cache:eventos:v0:p1:s20:*")
        segunda = await http.get("/api/v1/events")
    assert primera.status_code == segunda.status_code == 200
    assert primera.json() == segunda.json()
    assert segunda.headers["cache-control"] == "public, max-age=10"
    assert claves == ["catalog:cache:eventos:v0:p1:s20:todos"]
    assert 0 < redis_cliente.ttl(claves[0]) <= 60
    assert redis_cliente.get(CLAVE_ACIERTOS) == "1"
    assert redis_cliente.get(CLAVE_FALLOS) == "1"


def test_la_copia_vuelve_igual_a_la_base(container, redis_cliente, creados):
    owner = principal(OWNER, ("event_owner",))
    repo = container.repositorio_eventos
    creado = CrearEvento(repo)(
        owner,
        datos(nombre="Copia fiel"),
        [datos_sector(), datos_sector(nombre="Campo", es_numerado=False, asientos_por_fila=None)],
    )
    creados.append(creado.id)
    PublicarEvento(repo, reloj=lambda: AHORA, cache=container.cache_listado)(owner, creado.id)

    listar = ListarEventos(repo, container.cache_listado)
    desde_la_base = listar(page=1, size=100)
    esperar_clave(redis_cliente, "catalog:cache:eventos:v1:p1:s100:*")
    desde_la_cache = listar(page=1, size=100)
    assert desde_la_cache == desde_la_base
    assert redis_cliente.get(CLAVE_ACIERTOS) == "1"


def test_publicar_sube_la_version_y_la_lectura_siguiente_trae_el_evento(container, redis_cliente, creados):
    owner = principal(OWNER, ("event_owner",))
    repo = container.repositorio_eventos
    listar = ListarEventos(repo, container.cache_listado)
    borrador = CrearEvento(repo)(owner, datos(nombre="Recién publicado"), [datos_sector()])
    creados.append(borrador.id)

    antes = listar(page=1, size=100)
    assert borrador.id not in [e.id for e in antes.eventos]  # un borrador nunca aparece
    esperar_clave(redis_cliente, "catalog:cache:eventos:v0:p1:s100:*")

    PublicarEvento(repo, reloj=lambda: AHORA, cache=container.cache_listado)(owner, borrador.id)
    assert redis_cliente.get(CLAVE_VERSION) == "1"
    despues = listar(page=1, size=100)
    assert borrador.id in [e.id for e in despues.eventos]
    esperar_clave(redis_cliente, "catalog:cache:eventos:v1:p1:s100:*")  # que no caiga en el test siguiente


async def test_cuando_sales_recibe_el_aviso_el_listado_ya_incluye_el_evento(database_url, redis_url, engine, creados):
    notificador = NotificadorQueLista()
    c = crear_container(database_url, redis_url, engine, notificador=notificador)
    notificador.listar = lambda: ListarEventos(c.repositorio_eventos, c.cache_listado)(page=1, size=100)
    owner = principal(OWNER, ("event_owner",))
    borrador = CrearEvento(c.repositorio_eventos)(owner, datos(nombre="Aviso a sales"), [datos_sector()])
    creados.append(borrador.id)
    ListarEventos(c.repositorio_eventos, c.cache_listado)(page=1, size=100)  # deja la página v0 cacheada
    esperar_clave(c.cache_redis.client, "catalog:cache:eventos:v0:p1:s100:*")

    token = issue_token(KEYPAIR, sub=OWNER, roles=["event_owner"])
    async with cliente_api(c) as http:
        r = await http.post(f"/api/v1/owner/events/{borrador.id}/publish", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    esperar_clave(c.cache_redis.client, "catalog:cache:eventos:v1:p1:s100:*")
    assert borrador.id in notificador.vistos  # lo que leyó sales al recibir el aviso


async def test_interruptor_apagado_no_escribe_en_redis(database_url, redis_url, engine, redis_cliente):
    c = crear_container(database_url, redis_url, engine, habilitada=False)
    async with cliente_api(c) as http:
        for _ in range(3):
            assert (await http.get("/api/v1/events")).status_code == 200
    time.sleep(0.2)
    assert list(redis_cliente.scan_iter(match="catalog:cache:*")) == []


def test_redis_caido_responde_desde_la_base(container, engine):
    caida = CacheDeListadoRedis(crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.2), plazo_segundos=0.2)
    repo = RepositorioEventosSQL(engine)
    sin_cache = ListarEventos(repo)(page=1, size=50)
    con_cache_caida = ListarEventos(repo, caida)(page=1, size=50)
    assert con_cache_caida == sin_cache
    assert caida.errores >= 1
