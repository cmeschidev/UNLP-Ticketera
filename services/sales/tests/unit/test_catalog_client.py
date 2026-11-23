"""Cliente de catalog: contrato supuesto (respuestas grabadas), reintentos y circuit breaker."""

import json
from dataclasses import replace

import httpx
import pybreaker
import pytest
from fabricas import config, pagina_asientos, respuesta_catalog, sector_general, sector_numerado
from structlog.contextvars import bound_contextvars

from sales.domain.errores import CatalogoNoDisponible, CatalogoRechazo, ConfiguracionInvalida, EventoNoEncontrado
from sales.domain.valores import EstadoVenta, TipoSector
from sales.infrastructure.catalog_client import CatalogoHttp, CatalogoResiliente, crear_breaker
from sales.infrastructure.redis_client import crear_cliente_redis

BASE = "http://catalog:8002"


class Catalog:
    """Catalog simulado: sirve una configuración y sus asientos paginados; registra los pedidos."""

    def __init__(self, c, *, estado=None, cuerpo=None, fallas=None):
        self.c = c
        self.cuerpo = cuerpo if cuerpo is not None else respuesta_catalog(c, estado)
        self.fallas = list(fallas or [])  # respuestas a devolver antes de las normales
        self.pedidos: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.pedidos.append(request)
        if self.fallas:
            falla = self.fallas.pop(0)
            if isinstance(falla, Exception):
                raise falla
            return falla
        path = request.url.path
        if path == f"/api/v1/events/{self.c.evento_id}/sales-configuration":
            return httpx.Response(200, json=self.cuerpo)
        for s in self.c.sectores:
            if path == f"/api/v1/events/{self.c.evento_id}/sectors/{s.sector_evento_id}/seats":
                page, size = int(request.url.params["page"]), int(request.url.params["page_size"])
                return httpx.Response(200, json=pagina_asientos(s, page, size))
        return httpx.Response(404, json={"detail": "no existe"})


def http(catalog: Catalog, *, page_size=500, token="tok-1") -> CatalogoHttp:
    return CatalogoHttp(
        BASE, token=lambda: token, client=httpx.Client(transport=httpx.MockTransport(catalog)), page_size=page_size
    )


def resiliente(catalog: Catalog, *, intentos=3, breaker=None) -> CatalogoResiliente:
    breaker = breaker or crear_breaker(None)
    return CatalogoResiliente(http(catalog), breaker, esperar=False, intentos=intentos)


# --- contrato ------------------------------------------------------------------------------


def test_configuracion_completa():
    c = config()
    cat = Catalog(c)
    with bound_contextvars(request_id="rid-123"):
        obtenida = http(cat).obtener_configuracion("101")

    assert obtenida == c
    assert obtenida.estado is EstadoVenta.HABILITADO
    platea, campo = obtenida.sectores
    assert platea.tipo is TipoSector.NUMERADO and len(platea.asientos) == 10
    assert campo.tipo is TipoSector.GENERAL and campo.asientos == ()
    primero = cat.pedidos[0]
    assert primero.headers["Authorization"] == "Bearer tok-1"
    assert all(r.headers["X-Request-ID"] == "rid-123" for r in cat.pedidos)


def test_asientos_en_tres_paginas():
    c = config(sectores=(sector_numerado(11, filas="ABC", por_fila=10), sector_general(12)))
    cat = Catalog(c)
    obtenida = http(cat, page_size=12).obtener_configuracion("101")

    assert len(obtenida.sectores[0].asientos) == 30
    paginas = [r.url.params["page"] for r in cat.pedidos if r.url.path.endswith("/seats")]
    assert paginas == ["1", "2", "3"]


@pytest.mark.parametrize(
    ("catalog", "local"), [("suspendido", EstadoVenta.SUSPENDIDO), ("borrador", EstadoVenta.PENDIENTE)]
)
def test_estado_de_catalog(catalog, local):
    assert http(Catalog(config(), estado=catalog)).obtener_configuracion("101").estado is local


def test_evento_inexistente():
    with pytest.raises(EventoNoEncontrado):
        http(Catalog(config(evento_id=7))).obtener_configuracion("101")


def test_403_es_rechazo():
    cat = Catalog(config(), fallas=[httpx.Response(403, json={"detail": "sin rol"})])
    with pytest.raises(CatalogoRechazo) as exc:
        http(cat).obtener_configuracion("101")
    assert exc.value.status_code == 403


@pytest.mark.parametrize("campo", ["nombre", "owner_id", "inicia_en", "sectores", "ventas_hasta"])
def test_campo_faltante_es_configuracion_invalida(campo):
    cuerpo = respuesta_catalog(config())
    del cuerpo[campo]
    with pytest.raises(ConfiguracionInvalida):
        http(Catalog(config(), cuerpo=cuerpo)).obtener_configuracion("101")


def test_ids_y_owner_de_texto():
    """Ids con el formato de catalog (`e-1`, `s-1`) y un owner que no es UUID (`o-1`)."""
    c = replace(config(), evento_id="e-1", owner_id="o-1")
    obtenida = http(Catalog(c)).obtener_configuracion("e-1")
    assert (obtenida.evento_id, obtenida.owner_id) == ("e-1", "o-1")
    assert [s.sector_evento_id for s in obtenida.sectores] == [s.sector_evento_id for s in c.sectores]


@pytest.mark.parametrize("valor", ["s/1", "", "x" * 37, 11])
def test_sector_con_id_invalido_no_se_usa_en_la_url(valor):
    cuerpo = respuesta_catalog(config())
    cuerpo["sectores"][0]["sector_evento_id"] = valor
    cat = Catalog(config(), cuerpo=cuerpo)
    with pytest.raises(ConfiguracionInvalida):
        http(cat).obtener_configuracion("101")
    assert not [p for p in cat.pedidos if "/sectors/" in p.url.path]


def test_fecha_sin_zona_horaria():
    cuerpo = respuesta_catalog(config())
    cuerpo["inicia_en"] = "2026-12-20T21:00:00"
    with pytest.raises(ConfiguracionInvalida):
        http(Catalog(config(), cuerpo=cuerpo)).obtener_configuracion("101")


def test_tipo_de_sector_desconocido():
    cuerpo = respuesta_catalog(config())
    cuerpo["sectores"][1]["tipo"] = "VIP"
    with pytest.raises(ConfiguracionInvalida):
        http(Catalog(config(), cuerpo=cuerpo)).obtener_configuracion("101")


def test_capacidad_que_no_coincide_con_los_asientos():
    cuerpo = respuesta_catalog(config())
    cuerpo["sectores"][0]["capacidad"] = 12
    with pytest.raises(ConfiguracionInvalida, match="capacidad"):
        http(Catalog(config(), cuerpo=cuerpo)).obtener_configuracion("101")


def test_otro_evento_en_la_respuesta():
    cuerpo = respuesta_catalog(config())
    cuerpo["evento_id"] = 999
    with pytest.raises(ConfiguracionInvalida):
        http(Catalog(config(), cuerpo=cuerpo)).obtener_configuracion("101")


def test_cuerpo_que_no_es_json():
    cat = Catalog(config(), fallas=[httpx.Response(200, content=b"<html>")])
    with pytest.raises(ConfiguracionInvalida):
        http(cat).obtener_configuracion("101")


def test_pagina_de_asientos_que_falla():
    c = config()
    cat = Catalog(c)
    original = cat.__call__

    def segunda_pagina_falla(request):
        if request.url.path.endswith("/seats") and request.url.params["page"] == "2":
            return httpx.Response(503)
        return original(request)

    cliente = CatalogoHttp(
        BASE, token=lambda: "t", client=httpx.Client(transport=httpx.MockTransport(segunda_pagina_falla)), page_size=4
    )
    with pytest.raises(CatalogoNoDisponible):
        cliente.obtener_configuracion("101")


def test_total_que_no_coincide_con_los_items():
    c = config()
    cat = Catalog(c)

    def de_menos(request):
        r = cat(request)
        if request.url.path.endswith("/seats"):
            datos = json.loads(r.content)
            datos["items"] = datos["items"][:3]
            datos["total"] = 3
            return httpx.Response(200, json=datos)
        return r

    cliente = CatalogoHttp(BASE, token=lambda: "t", client=httpx.Client(transport=httpx.MockTransport(de_menos)))
    with pytest.raises(ConfiguracionInvalida):
        cliente.obtener_configuracion("101")


@pytest.mark.parametrize("falla", [httpx.Response(500), httpx.ConnectError("caído"), httpx.ReadTimeout("lento")])
def test_errores_de_red_o_5xx(falla):
    with pytest.raises(CatalogoNoDisponible):
        http(Catalog(config(), fallas=[falla])).obtener_configuracion("101")


# --- resiliencia ---------------------------------------------------------------------------


def test_503_transitorio_se_recupera():
    cat = Catalog(config(), fallas=[httpx.Response(503)])
    assert resiliente(cat).obtener_configuracion("101") == config()
    assert len([r for r in cat.pedidos if r.url.path.endswith("sales-configuration")]) == 2


def test_timeout_agota_los_reintentos():
    cat = Catalog(config(), fallas=[httpx.ReadTimeout("lento")] * 3)
    with pytest.raises(CatalogoNoDisponible):
        resiliente(cat).obtener_configuracion("101")
    assert len(cat.pedidos) == 3


def test_4xx_no_se_reintenta_ni_cuenta():
    breaker = crear_breaker(None)
    cat = Catalog(config(), fallas=[httpx.Response(403)] * 10)
    for _ in range(6):
        with pytest.raises(CatalogoRechazo):
            resiliente(cat, breaker=breaker).obtener_configuracion("101")
    assert len(cat.pedidos) == 6
    assert breaker.current_state == pybreaker.STATE_CLOSED


def test_evento_inexistente_no_cuenta_como_falla():
    breaker = crear_breaker(None)
    for _ in range(6):
        with pytest.raises(EventoNoEncontrado):
            resiliente(Catalog(config(evento_id=7)), breaker=breaker).obtener_configuracion("101")
    assert breaker.current_state == pybreaker.STATE_CLOSED


def test_circuito_abierto_tras_cinco_fallas():
    breaker = crear_breaker(None)
    cat = Catalog(config(), fallas=[httpx.Response(503)] * 100)
    for _ in range(5):
        with pytest.raises(CatalogoNoDisponible):
            resiliente(cat, intentos=1, breaker=breaker).obtener_configuracion("101")
    assert breaker.current_state == pybreaker.STATE_OPEN
    pedidos = len(cat.pedidos)

    with pytest.raises(CatalogoNoDisponible, match="circuito"):
        resiliente(cat, intentos=1, breaker=breaker).obtener_configuracion("101")
    assert len(cat.pedidos) == pedidos  # no llamó a catalog


def test_llamada_de_prueba_cierra_el_circuito():
    breaker = crear_breaker(None)
    breaker.open()
    breaker.half_open()
    assert resiliente(Catalog(config()), breaker=breaker).obtener_configuracion("101") == config()
    assert breaker.current_state == pybreaker.STATE_CLOSED


def test_redis_caido_al_crear_el_breaker_usa_memoria():
    caido = crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.1, decode_responses=False)
    breaker = crear_breaker(caido)
    assert isinstance(breaker._state_storage, pybreaker.CircuitMemoryStorage)
    assert resiliente(Catalog(config()), breaker=breaker).obtener_configuracion("101") == config()
