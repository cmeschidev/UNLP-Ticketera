import asyncio

import httpx
import pytest
from fakes import Servicios, TokensFalsos, estado

from dashboard.domain import panel as p
from dashboard.infrastructure.cache import CacheDeConsultas
from dashboard.infrastructure.fuente_http import FuenteHttp
from dashboard.settings import ServicioConfigurado

SALES = ServicioConfigurado("sales", "http://sales:8003")


def fuente(servicios: Servicios, tokens=None, *, timeout=0.3, mailpit="http://mailpit:8025"):
    return FuenteHttp(
        tokens or TokensFalsos(),
        CacheDeConsultas(25),
        timeout_segundos=timeout,
        mailpit_url=mailpit,
        transport=servicios.transporte(),
    )


async def test_salud_ok_con_dependencias():
    s = await fuente(Servicios()).salud(SALES)
    assert (s.disponible, s.salud, s.motivo) == (True, "ok", None)
    assert [(d.nombre, d.tipo.value, d.estado.value) for d in s.dependencias] == [
        ("postgres", "base", "ok"),
        ("redis", "redis", "ok"),
    ]


async def test_salud_503_con_cuerpo_es_degradado():
    sv = Servicios()
    sv.salud["sales"] = (503, {"status": "unavailable", "database": False, "redis": True})
    s = await fuente(sv).salud(SALES)
    assert (s.disponible, s.salud) == (True, "degradado")
    assert [d.estado.value for d in s.dependencias] == ["caido", "ok"]


async def test_salud_sin_campos_no_inventa_dependencias():
    sv = Servicios()
    sv.salud["sales"] = (200, {"status": "ok"})
    assert (await fuente(sv).salud(SALES)).dependencias == ()


@pytest.mark.parametrize(
    ("respuesta", "motivo"),
    [
        (httpx.ConnectError("rechazada"), p.ERROR_CONEXION),
        ((500, {"x": 1}), "error HTTP 500"),
        ((503, "no es json"), "error HTTP 503"),
    ],
)
async def test_salud_no_disponible(respuesta, motivo):
    sv = Servicios()
    sv.salud["sales"] = respuesta
    s = await fuente(sv).salud(SALES)
    assert (s.disponible, s.motivo) == (False, motivo)


async def test_salud_timeout():
    sv = Servicios()
    sv.demora["sales"] = 2
    s = await fuente(sv, timeout=0.1).salud(SALES)
    assert (s.disponible, s.motivo) == (False, p.TIMEOUT)


async def test_estadisticas_validas_con_el_token():
    sv = Servicios()
    sv.estadisticas["sales"] = (200, estado("sales"))
    e = await fuente(sv).estadisticas(SALES)
    assert e.disponibles and e.version == "0.3.0" and len(e.indicadores) == 2
    assert sv.autorizaciones == ["Bearer t-1"]


@pytest.mark.parametrize(
    ("respuesta", "motivo"),
    [
        ((404, {}), p.SIN_ESTADISTICAS),
        ((403, {}), "error HTTP 403"),
        ((500, {}), "error HTTP 500"),
        ((200, "no es json"), p.FORMATO_INVALIDO),
        ((200, {"servicio": "sales"}), p.FORMATO_INVALIDO),
        ((200, estado("sales", salud="regular")), p.FORMATO_INVALIDO),
        (httpx.ConnectError("rechazada"), p.ERROR_CONEXION),
    ],
)
async def test_estadisticas_no_disponibles(respuesta, motivo):
    sv = Servicios()
    sv.estadisticas["sales"] = respuesta
    e = await fuente(sv).estadisticas(SALES)
    assert (e.disponibles, e.motivo, e.indicadores) == (False, motivo, ())


async def test_estadisticas_401_reintenta_con_token_nuevo():
    sv = Servicios()
    respuestas = iter([(401, {}), (200, estado("sales"))])
    sv.estadisticas = type("Seq", (dict,), {"get": lambda self, k, d=None: next(respuestas)})()
    tokens = TokensFalsos()
    e = await fuente(sv, tokens).estadisticas(SALES)
    assert e.disponibles
    assert sv.autorizaciones == ["Bearer t-1", "Bearer t-2"] and tokens.invalidados == ["t-1"]


async def test_sin_token_de_servicio():
    sv = Servicios()
    sv.estadisticas["sales"] = (200, estado("sales"))
    e = await fuente(sv, TokensFalsos(caido=True)).estadisticas(SALES)
    assert (e.disponibles, e.motivo) == (False, p.SIN_TOKEN)
    assert sv.consultas[("sales", "/api/v1/estadisticas")] == 0


async def test_estadisticas_timeout():
    sv = Servicios()
    sv.demora["sales"] = 2
    e = await fuente(sv, timeout=0.1).estadisticas(SALES)
    assert (e.disponibles, e.motivo) == (False, p.TIMEOUT)


@pytest.mark.parametrize(
    ("respuesta", "estado_mail", "motivo"),
    [
        ((200, "ok"), "ok", None),
        ((503, "no"), "caido", "error HTTP 503"),
        (httpx.ConnectError("x"), "caido", p.ERROR_CONEXION),
    ],
)
async def test_mail(respuesta, estado_mail, motivo):
    sv = Servicios()
    sv.mailpit = respuesta
    m = await fuente(sv).mail()
    assert (m.estado, m.motivo) == (estado_mail, motivo)


async def test_mail_sin_chequeo():
    sv = Servicios()
    m = await fuente(sv, mailpit=None).mail()
    assert m.estado == "sin_chequeo" and sum(sv.consultas.values()) == 0


async def test_las_consultas_pasan_por_la_cache():
    sv = Servicios()
    f = fuente(sv)
    await asyncio.gather(*(f.salud(SALES) for _ in range(10)))
    await f.salud(SALES)
    assert sv.consultas[("sales", "/health/ready")] == 1
    await f.salud(SALES, refrescar=True)
    assert sv.consultas[("sales", "/health/ready")] == 2


async def test_los_no_disponibles_tambien_se_cachean():
    sv = Servicios()
    sv.salud["sales"] = (500, {})
    f = fuente(sv)
    await f.salud(SALES)
    await f.salud(SALES)
    assert sv.consultas[("sales", "/health/ready")] == 1
