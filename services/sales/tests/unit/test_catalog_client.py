"""Cliente del listado público de catalog: paginación, sin token, errores, reintentos y circuit breaker
(etapa1-sales-eventos-catalog, tarea 3.1); consulta individual por id con token de servicio."""

from datetime import UTC, datetime, timedelta

import httpx
import pybreaker
import pytest
from structlog.contextvars import bound_contextvars

from sales.domain.errores import CatalogoNoDisponible, CatalogoRechazo, ConfiguracionInvalida, EventoNoEncontrado
from sales.domain.listado import ParametrosProvisorios
from sales.infrastructure.catalog_client import CatalogoHttp, CatalogoResiliente, crear_breaker
from sales.infrastructure.redis_client import crear_cliente_redis

BASE = "http://catalog:8002"
PROVISORIOS = ParametrosProvisorios(duracion=timedelta(hours=3), owner_id="owner-provisorio")


def evento_contrato(eid: str) -> dict:
    """Forma de `GET /api/v1/events/{evento_id}` de catalog para el evento del listado `eid`."""
    item = evento(eid)
    inicio = datetime.fromisoformat(f"{item['fecha_inicio']}T{item['hora_inicio']}-03:00").astimezone(UTC)
    return {
        "evento_id": eid,
        "owner_id": "o-1",
        "nombre": item["nombre"],
        "estado": "publicado",
        "inicio": inicio.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fin": None,
        "version_evento": 1,
        "inicio_venta": item["inicio_venta"],
        "moneda": "ARS",
        "sectores": [{**s, "asientos_por_fila": 10 if s["es_numerado"] else None} for s in item["sectores"]],
    }


def evento(eid: str) -> dict:
    return {
        "id": eid,
        "nombre": f"Evento {eid}",
        "fecha_inicio": "2026-12-15",
        "hora_inicio": "20:00:00",
        "lugar": "Teatro",
        "direccion": None,
        "inicio_venta": "2026-11-01T00:00:00Z",
        "precio_desde": "50.00",
        "sectores": [
            {"id": f"{eid}-p", "nombre": "Platea", "es_numerado": True, "capacidad": 20, "precio": "100.00"},
            {"id": f"{eid}-c", "nombre": "Campo", "es_numerado": False, "capacidad": 50, "precio": "50.00"},
        ],
    }


class Catalog:
    """Catalog simulado: pagina `eventos` según `page` y `size`; registra los pedidos.

    `fallas` son respuestas (o excepciones) que se devuelven antes de las normales; `fallas_por_pagina`
    falla siempre una página puntual."""

    def __init__(self, *eventos, fallas=None, fallas_por_pagina=None, cuerpo=None):
        self.eventos = list(eventos)
        self.fallas = list(fallas or [])
        self.fallas_por_pagina = fallas_por_pagina or {}
        self.cuerpo = cuerpo
        self.pedidos: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.pedidos.append(request)
        if self.fallas:
            falla = self.fallas.pop(0)
            if isinstance(falla, Exception):
                raise falla
            return falla
        if request.url.path.startswith("/api/v1/events/"):
            if self.cuerpo is not None:
                return httpx.Response(200, json=self.cuerpo)
            buscado = request.url.path.rsplit("/", 1)[-1]
            if buscado not in {e["id"] for e in self.eventos}:
                return httpx.Response(404, json={"detail": "Evento no encontrado"})
            return httpx.Response(200, json=evento_contrato(buscado))
        page, size = int(request.url.params["page"]), int(request.url.params["size"])
        if page in self.fallas_por_pagina:
            return self.fallas_por_pagina[page]
        if self.cuerpo is not None:
            return httpx.Response(200, json=self.cuerpo)
        items = self.eventos[(page - 1) * size : page * size]
        return httpx.Response(200, json={"items": items, "page": page, "size": size, "total": len(self.eventos)})


def http(catalog: Catalog, *, page_size=100, token=None) -> CatalogoHttp:
    return CatalogoHttp(
        BASE,
        provisorios=PROVISORIOS,
        page_size=page_size,
        client=httpx.Client(transport=httpx.MockTransport(catalog)),
        token=token,
    )


def resiliente(catalog: Catalog, *, intentos=3, breaker=None) -> CatalogoResiliente:
    return CatalogoResiliente(http(catalog), breaker or crear_breaker(None), esperar=False, intentos=intentos)


# --- listado -----------------------------------------------------------------------------------


def test_listado_de_una_pagina_sin_token():
    cat = Catalog(evento("e-1"), evento("e-2"))
    with bound_contextvars(request_id="req-7"):
        listado = http(cat).listar()
    assert [e["id"] for e in listado.eventos] == ["e-1", "e-2"] and listado.completo
    pedido = cat.pedidos[0]
    assert (pedido.method, pedido.url.path) == ("GET", "/api/v1/events")
    assert dict(pedido.url.params) == {"page": "1", "size": "100"}
    assert "Authorization" not in pedido.headers
    assert pedido.headers["X-Request-ID"] == "req-7"


def test_listado_en_tres_paginas():
    cat = Catalog(*(evento(f"e-{i}") for i in range(1, 8)))
    listado = http(cat, page_size=3).listar()
    assert [e["id"] for e in listado.eventos] == [f"e-{i}" for i in range(1, 8)] and listado.completo
    assert [r.url.params["page"] for r in cat.pedidos] == ["1", "2", "3"]


def test_listado_vacio():
    listado = http(Catalog()).listar()
    assert listado.eventos == () and listado.completo


@pytest.mark.parametrize("falla", [httpx.Response(503), httpx.Response(422), httpx.Response(200, text="<html>")])
def test_pagina_que_falla_deja_el_listado_incompleto(falla):
    cat = Catalog(*(evento(f"e-{i}") for i in range(1, 8)), fallas_por_pagina={2: falla})
    listado = http(cat, page_size=3).listar()
    assert [e["id"] for e in listado.eventos] == ["e-1", "e-2", "e-3"] and not listado.completo


@pytest.mark.parametrize("falla", [httpx.Response(500), httpx.ConnectError("caído"), httpx.ReadTimeout("lento")])
def test_primera_pagina_caida_es_no_disponible(falla):
    with pytest.raises(CatalogoNoDisponible):
        http(Catalog(evento("e-1"), fallas=[falla])).listar()


def test_4xx_es_rechazo():
    with pytest.raises(CatalogoRechazo) as exc:
        http(Catalog(evento("e-1"), fallas=[httpx.Response(403)])).listar()
    assert exc.value.status_code == 403


@pytest.mark.parametrize(
    "cuerpo", [{"items": []}, {"total": 1}, {"items": "x", "total": 1}, {"items": [], "total": "1"}, []]
)
def test_cuerpo_fuera_de_contrato(cuerpo):
    with pytest.raises(ConfiguracionInvalida):
        http(Catalog(cuerpo=cuerpo)).listar()


# --- obtener_configuracion sobre el listado ------------------------------------------------------


def test_obtener_configuracion_consulta_directa_por_id():
    cat = Catalog(*(evento(f"e-{i}") for i in range(1, 6)))
    c = http(cat, page_size=2).obtener_configuracion("e-4")
    assert (c.evento_id, c.owner_id, len(c.sectores[0].asientos)) == ("e-4", "o-1", 20)
    assert len(cat.pedidos) == 1  # una sola consulta, sin recorrer el listado
    assert cat.pedidos[0].url.path == "/api/v1/events/e-4"
    assert not cat.pedidos[0].url.params


def test_obtener_configuracion_trae_lugar_e_imagenes():
    cuerpo = {
        **evento_contrato("e-1"),
        "lugar": "Teatro Argentino",
        "imagen_hero": None,
        "imagen_tile": "eventos/e1-tile.webp",
    }
    c = http(Catalog(evento("e-1"), cuerpo=cuerpo)).obtener_configuracion("e-1")
    assert (c.descriptivos.lugar, c.descriptivos.imagen_hero, c.descriptivos.imagen_tile) == (
        "Teatro Argentino",
        None,
        "eventos/e1-tile.webp",
    )


def test_catalog_anterior_sin_lugar_no_informa_descriptivos():
    assert http(Catalog(evento("e-1"))).obtener_configuracion("e-1").descriptivos is None


def test_obtener_configuracion_con_token_y_renovacion_ante_401():
    class TokenFalso:
        def __init__(self):
            self.valor = "tok-viejo"
            self.renovaciones = 0

        def renovar(self):
            self.renovaciones += 1
            self.valor = "tok-nuevo"
            return self.valor

    token = TokenFalso()
    cat = Catalog(evento("e-1"), fallas=[httpx.Response(401)])
    c = http(cat, token=token).obtener_configuracion("e-1")
    assert c.evento_id == "e-1"
    assert [p.headers["Authorization"] for p in cat.pedidos] == ["Bearer tok-viejo", "Bearer tok-nuevo"]
    assert token.renovaciones == 1


def test_evento_que_no_esta_en_el_listado():
    with pytest.raises(EventoNoEncontrado):
        http(Catalog(evento("e-1"))).obtener_configuracion("e-9")


def test_evento_con_catalog_caido_es_no_disponible():
    cat = Catalog(evento("e-4"), fallas=[httpx.Response(503)])
    with pytest.raises(CatalogoNoDisponible):
        http(cat).obtener_configuracion("e-4")


def test_evento_invalido_es_configuracion_invalida():
    malo = {**evento_contrato("e-1"), "inicio_venta": "2027-01-01T00:00:00Z"}
    with pytest.raises(ConfiguracionInvalida):
        http(Catalog(evento("e-1"), cuerpo=malo)).obtener_configuracion("e-1")


# --- resiliencia --------------------------------------------------------------------------------


def test_503_transitorio_se_recupera():
    cat = Catalog(evento("e-1"), fallas=[httpx.Response(503)])
    assert [e["id"] for e in resiliente(cat).listar().eventos] == ["e-1"]
    assert len(cat.pedidos) == 2


def test_timeout_agota_los_reintentos():
    cat = Catalog(evento("e-1"), fallas=[httpx.ReadTimeout("lento")] * 3)
    with pytest.raises(CatalogoNoDisponible):
        resiliente(cat).listar()
    assert len(cat.pedidos) == 3


def test_4xx_no_se_reintenta_ni_cuenta():
    breaker = crear_breaker(None)
    cat = Catalog(evento("e-1"), fallas=[httpx.Response(403)] * 10)
    for _ in range(6):
        with pytest.raises(CatalogoRechazo):
            resiliente(cat, breaker=breaker).listar()
    assert len(cat.pedidos) == 6
    assert breaker.current_state == pybreaker.STATE_CLOSED


def test_evento_inexistente_no_cuenta_como_falla():
    breaker = crear_breaker(None)
    for _ in range(6):
        with pytest.raises(EventoNoEncontrado):
            resiliente(Catalog(evento("e-1")), breaker=breaker).obtener_configuracion("e-9")
    assert breaker.current_state == pybreaker.STATE_CLOSED


def test_circuito_abierto_tras_cinco_fallas():
    breaker = crear_breaker(None)
    cat = Catalog(evento("e-1"), fallas=[httpx.Response(503)] * 100)
    for _ in range(5):
        with pytest.raises(CatalogoNoDisponible):
            resiliente(cat, intentos=1, breaker=breaker).listar()
    assert breaker.current_state == pybreaker.STATE_OPEN
    pedidos = len(cat.pedidos)

    with pytest.raises(CatalogoNoDisponible, match="circuito"):
        resiliente(cat, intentos=1, breaker=breaker).obtener_configuracion("e-1")
    assert len(cat.pedidos) == pedidos  # no llamó a catalog


def test_llamada_de_prueba_cierra_el_circuito():
    breaker = crear_breaker(None)
    breaker.open()
    breaker.half_open()
    assert resiliente(Catalog(evento("e-1")), breaker=breaker).listar().completo
    assert breaker.current_state == pybreaker.STATE_CLOSED


def test_redis_caido_al_crear_el_breaker_usa_memoria():
    caido = crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.1, decode_responses=False)
    breaker = crear_breaker(caido)
    assert isinstance(breaker._state_storage, pybreaker.CircuitMemoryStorage)
    assert resiliente(Catalog(evento("e-1")), breaker=breaker).obtener_configuracion("e-1").evento_id == "e-1"


def test_el_container_reintenta_el_token_si_identity_no_respondio_al_arrancar():
    """Si identity no responde en el primer uso, el cliente sin token no queda guardado: la consulta
    individual siguiente vuelve a pedir el token en lugar de salir sin él hasta reiniciar sales."""
    import asyncio

    from sales.container import Container
    from sales.settings import SalesSettings
    from ticketera_auth import ServiceTokenUnavailable, load_config

    class Tokens:
        def __init__(self):
            self.pedidos = 0

        async def get_token(self):
            self.pedidos += 1
            if self.pedidos == 1:
                raise ServiceTokenUnavailable("identity todavía no responde")
            return "tok-sales"

        def invalidate(self, token):
            pass

    tokens = Tokens()
    c = Container(SalesSettings(redis_url="redis://127.0.0.1:1/0"), load_config({}), service_tokens=tokens)

    async def armar():
        return await c.catalogo(), await c.catalogo(), await c.catalogo()

    sin_token, con_token, guardado = asyncio.run(armar())
    assert sin_token.inner.token is None
    assert con_token.inner.token.valor == "tok-sales"
    assert guardado is con_token
    assert tokens.pedidos == 2
