"""API de inventario contra PostgreSQL real, con catalog simulado."""

import asyncio
import itertools
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import KEYPAIR
from fabricas import config, reprogramar, sector_general, sector_numerado
from sqlalchemy import text

from sales.container import Container
from sales.domain.errores import CatalogoRechazo, ConfiguracionInvalida, EventoNoEncontrado
from sales.domain.listado import ParametrosProvisorios
from sales.domain.puertos import SinCache
from sales.domain.valores import EstadoVenta, Precio
from sales.infrastructure.catalog_client import CatalogoHttp, CatalogoResiliente, crear_breaker
from sales.infrastructure.redis_client import crear_cliente_redis
from sales.presentation.api.app import create_app
from sales.settings import SalesSettings
from ticketera_auth import ServiceClientConfig, StaticKeyProvider, load_config
from ticketera_auth.testing import issue_service_token, issue_token

pytestmark = pytest.mark.integration

_ids = map(str, itertools.count(70_000))  # ids de catalog: texto
TOKEN_CATALOG = issue_service_token(KEYPAIR, "catalog", roles=["sales:inventario"])


def auth(token=TOKEN_CATALOG) -> dict:
    return {"Authorization": f"Bearer {token}"}


def cfg(eid: int | str, **kw):
    return config(eid, sectores=(sector_numerado(int(eid) * 10 + 1), sector_general(int(eid) * 10 + 2)), **kw)


class CatalogoFalso:
    """Devuelve la configuración vigente (o lanza el error) y cuenta las consultas."""

    def __init__(self, respuesta, demora: float = 0.0):
        self.respuesta = respuesta
        self.demora = demora
        self.consultas = 0
        self._lock = threading.Lock()

    def obtener_configuracion(self, evento_id):
        with self._lock:
            self.consultas += 1
        respuesta = self.respuesta  # se lee al consultar: lo vigente en ese momento
        if self.demora:
            time.sleep(self.demora)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


@pytest.fixture
def evento_id(engine):
    eid = next(_ids)
    yield eid
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": eid})


@pytest.fixture
def api(engine, database_url, redis_url):
    @asynccontextmanager
    async def _api(catalogo=None, **kwargs):
        c = Container(
            SalesSettings(database_url=database_url, redis_url=redis_url),
            load_config({}),
            engine=engine,
            redis_client=crear_cliente_redis(redis_url),
            key_provider=StaticKeyProvider(KEYPAIR.jwks),
            catalogo=catalogo,
            **kwargs,
        )
        transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client

    return _api


# --- PUT /inventory ------------------------------------------------------------------------


async def test_primera_notificacion_y_repetida(api, evento_id):
    cat = CatalogoFalso(cfg(evento_id))
    async with api(cat) as c:
        r1 = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        r2 = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
    assert r1.status_code == 200, r1.text
    assert r1.json() == {
        "evento_id": evento_id,
        "estado": "HABILITADO",
        "sectores": 2,
        "asientos": 10,
        "resultado": "creado",
    }
    assert r2.status_code == 200 and r2.json()["resultado"] == "sin_cambios"


async def test_suspension_y_cancelacion(api, evento_id):
    cat = CatalogoFalso(cfg(evento_id))
    async with api(cat) as c:
        await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        cat.respuesta = replace(cfg(evento_id), estado=EstadoVenta.SUSPENDIDO)
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        assert r.json()["estado"] == "SUSPENDIDO" and r.json()["resultado"] == "actualizado"
        cat.respuesta = reprogramar(replace(cfg(evento_id), estado=EstadoVenta.CANCELADO), 2)
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        assert r.json()["estado"] == "CANCELADO"
        d = (await c.get(f"/api/v1/events/{evento_id}/availability")).json()
    assert d["estado"] == "CANCELADO" and d["a_la_venta"] is False
    assert d["inicia_en"].startswith(cat.respuesta.inicia_en.date().isoformat())


async def test_sin_token(api, evento_id):
    cat = CatalogoFalso(cfg(evento_id))
    async with api(cat) as c:
        r = await c.put(f"/api/v1/events/{evento_id}/inventory")
    assert r.status_code == 401 and cat.consultas == 0


async def test_token_de_usuario_admin(api, evento_id):
    cat = CatalogoFalso(cfg(evento_id))
    token = issue_token(KEYPAIR, sub="u-admin", roles=["admin", "sales:inventario"])
    async with api(cat) as c:
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth(token))
    assert r.status_code == 403 and cat.consultas == 0


async def test_servicio_sin_el_rol(api, evento_id):
    cat = CatalogoFalso(cfg(evento_id))
    token = issue_service_token(KEYPAIR, "payments", roles=["payments:client"])
    async with api(cat) as c:
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth(token))
    assert r.status_code == 403 and cat.consultas == 0


@pytest.mark.parametrize("evento", ["x" * 37, "1.5", "e%201", "e~1"])
async def test_id_no_valido(api, evento):
    cat = CatalogoFalso(None)
    async with api(cat) as c:
        r = await c.put(f"/api/v1/events/{evento}/inventory", headers=auth())
    assert r.status_code == 422 and cat.consultas == 0


async def test_configuracion_inmutable(api, evento_id, engine):
    cat = CatalogoFalso(cfg(evento_id))
    async with api(cat) as c:
        await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        platea, campo = cfg(evento_id).sectores
        cat.respuesta = replace(cfg(evento_id), sectores=(platea, replace(campo, precio=Precio.de("9000"))))
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
    assert r.status_code == 409 and r.json()["code"] == "IMMUTABLE_CONFIGURATION"
    with engine.connect() as conn:
        precio = conn.execute(
            text("SELECT precio FROM inventario_sector WHERE sector_evento_id = :s"), {"s": campo.sector_evento_id}
        ).scalar()
    assert str(precio) == "8000.00"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (EventoNoEncontrado("no"), 404, "EVENT_NOT_FOUND"),
        (ConfiguracionInvalida("capacidad"), 502, "CATALOG_INVALID_CONFIGURATION"),
        (CatalogoRechazo("403"), 502, "CATALOG_REJECTED"),
    ],
)
async def test_errores_de_catalog(api, evento_id, engine, error, status, code):
    async with api(CatalogoFalso(error)) as c:
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
    assert r.status_code == status and r.json()["code"] == code
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT count(*) FROM estado_venta_evento WHERE evento_id = :e"), {"e": evento_id}
            ).scalar()
            == 0
        )


def catalogo_caido(llamadas: list) -> CatalogoResiliente:
    def caido(request):
        llamadas.append(request)
        return httpx.Response(503)

    http = CatalogoHttp(
        "http://catalog",
        provisorios=ParametrosProvisorios(timedelta(hours=3), "o-1"),
        client=httpx.Client(transport=httpx.MockTransport(caido)),
    )
    return CatalogoResiliente(http, crear_breaker(None), esperar=False, intentos=3)


async def test_catalog_caido_con_evento_nuevo(api, evento_id, engine):
    llamadas: list = []
    async with api(catalogo_caido(llamadas)) as c:
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
    assert r.status_code == 503 and r.json()["code"] == "CATALOG_UNAVAILABLE"
    assert r.headers["Retry-After"] == "10"
    assert len(llamadas) == 3  # con reintentos
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT count(*) FROM estado_venta_evento WHERE evento_id = :e"), {"e": evento_id}
            ).scalar()
            == 0
        )


async def test_catalog_caido_con_evento_conocido(api, evento_id):
    async with api(CatalogoFalso(cfg(evento_id))) as c:
        await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        antes = (await c.get(f"/api/v1/events/{evento_id}/availability")).json()
    async with api(catalogo_caido([])) as c:
        r = await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        despues = (await c.get(f"/api/v1/events/{evento_id}/availability")).json()
    assert r.status_code == 503 and despues == antes and despues["estado"] == "HABILITADO"


async def test_la_consulta_individual_pide_token_de_servicio(api, engine):
    """La sincronización individual consulta `GET /api/v1/events/{id}` con el token de servicio
    (`catalog:reader`), sin recorrer el listado paginado."""
    from datetime import timedelta

    from sales.domain.listado import ParametrosProvisorios
    from sales.infrastructure.catalog_client import CatalogoHttp, CatalogoResiliente, crear_breaker

    class TokenFalso:
        valor = "tok-test"

        def renovar(self):
            return self.valor

    pedidos: list[httpx.Request] = []
    contrato = {
        "evento_id": "e-71",
        "owner_id": "o-1",
        "nombre": "Listado",
        "estado": "publicado",
        "inicio": "2027-03-11T00:00:00Z",
        "fin": None,
        "version_evento": 1,
        "inicio_venta": "2026-11-01T00:00:00Z",
        "moneda": "ARS",
        "sectores": [
            {
                "id": "e-71-c",
                "nombre": "Campo",
                "es_numerado": False,
                "capacidad": 10,
                "precio": "1.00",
                "asientos_por_fila": None,
            }
        ],
    }

    def catalog(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        return httpx.Response(200, json=contrato)

    http = CatalogoHttp(
        "http://catalog:8002",
        provisorios=ParametrosProvisorios(timedelta(hours=3), "o-1"),
        client=httpx.Client(transport=httpx.MockTransport(catalog)),
        token=TokenFalso(),
    )
    try:
        async with api(CatalogoResiliente(http, crear_breaker(None)), service_client=ServiceClientConfig()) as c:
            r = await c.put("/api/v1/events/e-71/inventory", headers=auth())
        assert r.status_code == 200 and r.json()["resultado"] == "creado"
        assert len(pedidos) == 1
        assert pedidos[0].url.path == "/api/v1/events/e-71"
        assert not pedidos[0].url.params
        assert pedidos[0].headers["Authorization"] == "Bearer tok-test"
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = 'e-71'"))


# --- concurrencia (6.2) --------------------------------------------------------------------


async def test_notificaciones_simultaneas_del_mismo_evento(api, evento_id, engine):
    cat = CatalogoFalso(cfg(evento_id), demora=0.2)
    async with api(cat) as c:
        respuestas = await asyncio.gather(
            *[c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth()) for _ in range(5)]
        )
    assert [r.status_code for r in respuestas] == [200] * 5
    resultados = sorted(r.json()["resultado"] for r in respuestas)
    assert resultados == ["creado"] + ["sin_cambios"] * 4
    with engine.connect() as conn:
        sectores = conn.execute(
            text("SELECT count(*) FROM inventario_sector WHERE evento_id = :e"), {"e": evento_id}
        ).scalar()
        asientos = conn.execute(
            text(
                "SELECT count(*) FROM inventario_asiento a JOIN inventario_sector s ON s.id = a.inventario_sector_id WHERE s.evento_id = :e"
            ),
            {"e": evento_id},
        ).scalar()
    assert (sectores, asientos) == (2, 10)


async def test_una_consulta_vieja_no_pisa_una_nueva(api, evento_id):
    """La 1ª sincronización lee la fecha vieja y tarda; mientras tanto catalog reprograma y notifica.
    La 2ª consulta a catalog recién cuando la 1ª terminó, así que la fecha final es la nueva."""
    vieja, nueva = cfg(evento_id), reprogramar(cfg(evento_id), 10)
    cat = CatalogoFalso(vieja, demora=0.5)
    async with api(cat) as c:
        primera = asyncio.create_task(c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth()))
        while cat.consultas == 0:
            await asyncio.sleep(0.01)
        cat.respuesta = nueva  # catalog reprograma mientras la primera está en curso
        segunda = asyncio.create_task(c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth()))
        r1, r2 = await primera, await segunda
        d = (await c.get(f"/api/v1/events/{evento_id}/availability")).json()
    assert (r1.json()["resultado"], r2.json()["resultado"]) == ("creado", "actualizado")
    from datetime import datetime

    assert datetime.fromisoformat(d["inicia_en"]) == nueva.inicia_en


async def test_eventos_distintos_en_paralelo(api, evento_id, engine):
    otro = next(_ids)
    try:

        class PorEvento(CatalogoFalso):
            def obtener_configuracion(self, eid):
                time.sleep(0.5 if eid == evento_id else 0)
                return cfg(eid)

        async with api(PorEvento(None)) as c:
            lenta = asyncio.create_task(c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth()))
            await asyncio.sleep(0.1)
            inicio = time.monotonic()
            rapida = await c.put(f"/api/v1/events/{otro}/inventory", headers=auth())
            demora = time.monotonic() - inicio
            await lenta
        assert rapida.status_code == 200 and demora < 0.35
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = :e"), {"e": otro})


# --- GET /availability (6.3) ---------------------------------------------------------------


async def test_disponibilidad_publica(api, evento_id, engine):
    # Cambia la base por SQL, sin pasar por los casos de uso: sin caché, para leerlo de la base.
    async with api(CatalogoFalso(cfg(evento_id)), cache=SinCache()) as c:
        await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE inventario_sector SET cantidad_reservada = 30, cantidad_vendida = 70 WHERE sector_evento_id = :s"
                ),
                {"s": str(int(evento_id) * 10 + 2)},
            )
        r = await c.get(f"/api/v1/events/{evento_id}/availability")
    assert r.status_code == 200
    assert r.headers["Cache-Control"] == "no-store"
    d = r.json()
    assert d["evento_id"] == evento_id and isinstance(d["evento_id"], str) and d["a_la_venta"] is True
    platea, campo = d["sectores"]
    assert platea["tipo_sector"] == "NUMERADO" and platea["precio"] == "15000.00" and platea["disponibles"] == 10
    assert [(a["fila"], a["numero"]) for a in platea["asientos"]] == [(f, n) for f in "AB" for n in range(1, 6)]
    assert all(a["estado"] == "DISPONIBLE" for a in platea["asientos"])
    assert campo["asientos"] is None and campo["disponibles"] == 100 and campo["precio"] == "8000.00"


async def test_disponibilidad_cerrada_en_la_ultima_hora(api, evento_id):
    """El cierre fijo es una hora antes del inicio: a 30 minutos del inicio ya no está a la venta."""
    inicia = datetime.now(UTC) + timedelta(minutes=30)
    async with api(CatalogoFalso(cfg(evento_id, inicia_en=inicia))) as c:
        await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        d = (await c.get(f"/api/v1/events/{evento_id}/availability")).json()

    assert d["a_la_venta"] is False
    assert datetime.fromisoformat(d["ventas_hasta"].replace("Z", "+00:00")) == inicia - timedelta(hours=1)


async def test_cambio_de_asiento_se_ve_enseguida(api, evento_id, engine):
    """Sin caché, un cambio hecho directo en la base se ve en la consulta siguiente. Con la caché,
    los cambios de los casos de uso reescriben la copia: test_cache_disponibilidad.py."""
    async with api(CatalogoFalso(cfg(evento_id)), cache=SinCache()) as c:
        await c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth())
        antes = (await c.get(f"/api/v1/events/{evento_id}/availability")).json()
        primero = antes["sectores"][0]["asientos"][0]["asiento_evento_id"]
        with engine.begin() as conn:
            reserva = conn.execute(
                text(
                    "INSERT INTO reserva (evento_id, usuario_id, estado, vence_en, clave_idempotencia, hash_solicitud,"
                    " creado_en, actualizado_en) VALUES (:e, gen_random_uuid(), 'PENDIENTE', now() + interval '10 minute',"
                    " gen_random_uuid(), 'h', now(), now()) RETURNING id"
                ),
                {"e": evento_id},
            ).scalar()
            conn.execute(
                text(
                    "UPDATE inventario_asiento SET estado = 'RESERVADO', reserva_id = :r,"
                    " retencion_vence_en = now() + interval '10 minute' WHERE asiento_evento_id = :a"
                ),
                {"a": primero, "r": reserva},
            )
        despues = (await c.get(f"/api/v1/events/{evento_id}/availability")).json()
    assert antes["sectores"][0]["asientos"][0]["estado"] == "DISPONIBLE"
    assert despues["sectores"][0]["asientos"][0]["estado"] == "RESERVADO"


async def test_disponibilidad_de_evento_desconocido(api):
    async with api() as c:
        r = await c.get("/api/v1/events/999999999/availability")
    assert r.status_code == 404 and r.json()["code"] == "EVENT_NOT_FOUND"


async def test_disponibilidad_id_no_numerico(api):
    """`abc` es un id con formato de catalog: un evento que sales no tiene responde 404."""
    async with api() as c:
        r = await c.get("/api/v1/events/abc/availability")
    assert r.status_code == 404 and r.json()["code"] == "EVENT_NOT_FOUND"


@pytest.mark.parametrize("evento", ["x" * 37, "e.1", "e%201"])
async def test_disponibilidad_id_con_formato_invalido(api, evento):
    async with api() as c:
        r = await c.get(f"/api/v1/events/{evento}/availability")
    assert r.status_code == 422


async def test_notificacion_con_id_de_texto(api, engine):
    """Ids con el formato de catalog (`e-1`, `s-1`) y owner `o-1`, en la API y en la base."""
    from dataclasses import replace as reemplazar

    c_e1 = reemplazar(cfg(71_999), evento_id="e-1", owner_id="o-1")
    try:
        async with api(CatalogoFalso(c_e1)) as c:
            r = await c.put("/api/v1/events/e-1/inventory", headers=auth())
            d = await c.get("/api/v1/events/e-1/availability")
        assert r.status_code == 200 and r.json()["evento_id"] == "e-1"
        assert d.status_code == 200 and d.json()["evento_id"] == "e-1"
        assert all(isinstance(s["sector_evento_id"], str) for s in d.json()["sectores"])
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT owner_id FROM estado_venta_evento WHERE evento_id = 'e-1'")).scalar() == "o-1"
            )
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM estado_venta_evento WHERE evento_id = 'e-1'"))


async def test_consulta_durante_una_sincronizacion(api, evento_id):
    """Mientras se crea un evento grande, las consultas ven 404 o el evento completo, nunca a medias."""
    grande = config(
        evento_id,
        sectores=(
            sector_numerado(int(evento_id) * 10 + 1, filas="ABCDEFGHIJ", por_fila=50),
            sector_general(int(evento_id) * 10 + 2),
        ),
    )
    async with api(CatalogoFalso(grande)) as c:
        sync = asyncio.create_task(c.put(f"/api/v1/events/{evento_id}/inventory", headers=auth()))
        vistos = []
        while not sync.done():
            r = await c.get(f"/api/v1/events/{evento_id}/availability")
            vistos.append(r)
        await sync
        vistos.append(await c.get(f"/api/v1/events/{evento_id}/availability"))
    for r in vistos:
        assert r.status_code in (200, 404)
        if r.status_code == 200:
            sectores = r.json()["sectores"]
            assert len(sectores) == 2 and len(sectores[0]["asientos"]) == 500
    assert vistos[-1].status_code == 200
