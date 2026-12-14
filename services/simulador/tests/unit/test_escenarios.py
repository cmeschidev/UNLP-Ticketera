import random
import re
from contextlib import contextmanager
from dataclasses import dataclass, field

import pytest

from simulador import escenarios as e
from simulador.busqueda import Buscador
from simulador.config import Config

CONFIG = Config(
    identity_api="http://identity:8001",
    catalog_api="http://catalog:8002",
    sales_api="http://sales:8003",
    corrida="prueba1",
)


@dataclass
class RespuestaFalsa:
    status_code: int
    cuerpo: object = None
    resultado: str | None = None  # "ok" o el motivo de la falla
    nombre: str = ""

    def json(self):
        if self.cuerpo is None:
            raise ValueError("sin JSON")
        return self.cuerpo

    def success(self):
        self.resultado = "ok"

    def failure(self, motivo):
        self.resultado = motivo

    def renombrar(self, nombre):
        self.nombre = nombre


@dataclass
class ClienteFalso:
    """Devuelve las respuestas programadas por (método, ruta) en orden y registra cada pedido."""

    respuestas: dict = field(default_factory=dict)
    pedidos: list = field(default_factory=list)

    def programar(self, metodo, ruta, *respuestas):
        self.respuestas.setdefault((metodo, ruta), []).extend(respuestas)

    @contextmanager
    def pedir(self, metodo, url, *, nombre, params=None, json=None, headers=None):
        ruta = re.sub(r"^https?://[^/]+", "", url)
        cola = self.respuestas.get((metodo, ruta)) or [RespuestaFalsa(200, {"items": []})]
        r = cola.pop(0) if len(cola) > 1 else cola[0]
        r = RespuestaFalsa(r.status_code, r.cuerpo)
        r.nombre = nombre
        self.pedidos.append(
            {
                "metodo": metodo,
                "url": url,
                "nombre": nombre,
                "params": params,
                "json": json,
                "headers": headers,
                "respuesta": r,
            }
        )
        yield r


def pagina(*ids):
    return RespuestaFalsa(200, {"items": [{"id": i, "nombre": f"Evento {i}"} for i in ids], "page": 1, "size": 20})


@pytest.fixture
def cliente():
    return ClienteFalso()


@pytest.fixture
def navegacion(cliente):
    return e.Navegacion(cliente, CONFIG, Buscador(["Abel Pintos"], 0.0, "prueba1", random.Random(1)), random.Random(1))


# Visitante


def test_portada(cliente, navegacion):
    cliente.programar("GET", "/api/v1/events", pagina("e-1", "e-2"))
    assert navegacion.portada() == ["e-1", "e-2"]
    (p,) = cliente.pedidos
    assert p["url"] == "http://catalog:8002/api/v1/events" and p["params"] == {"page": 1, "size": 20}
    assert p["nombre"] == e.PORTADA and p["respuesta"].resultado == "ok"


def test_pagina_siguiente(cliente, navegacion):
    navegacion.pagina_siguiente()
    (p,) = cliente.pedidos
    assert p["nombre"] == e.PAGINA and 2 <= p["params"]["page"] <= 5


def test_busqueda_con_texto_del_buscador(cliente, navegacion):
    navegacion.buscar()
    (p,) = cliente.pedidos
    assert p["nombre"] == e.BUSQUEDA and p["params"] == {"q": "Abel Pintos", "size": 20}


def test_busqueda_sin_resultados_no_es_falla_y_no_pide_detalle(cliente):
    nav = e.Navegacion(cliente, CONFIG, Buscador([], 1.0, "prueba1", random.Random(1)), random.Random(1))
    assert nav.buscar() == []
    (p,) = cliente.pedidos
    assert p["params"]["q"].startswith("zzz-prueba1-") and p["respuesta"].resultado == "ok"


def test_detalle_usa_un_id_del_listado(cliente, navegacion):
    cliente.programar("GET", "/api/v1/events", pagina("e-1", "e-2", "e-3"))
    cliente.programar("GET", "/api/v1/events/e-2/availability", RespuestaFalsa(200, {"sectores": []}))
    cliente.programar("GET", "/api/v1/events/e-1/availability", RespuestaFalsa(200, {"sectores": []}))
    cliente.programar("GET", "/api/v1/events/e-3/availability", RespuestaFalsa(200, {"sectores": []}))
    evento = navegacion.detalle()
    listado, detalle = cliente.pedidos
    assert listado["nombre"] == e.PORTADA
    assert detalle["url"] == f"http://sales:8003/api/v1/events/{evento}/availability"
    assert evento in {"e-1", "e-2", "e-3"} and detalle["nombre"] == e.DETALLE
    assert detalle["respuesta"].resultado == "ok"


def test_listado_vacio_no_es_falla_y_no_pide_detalle(cliente, navegacion):
    assert navegacion.detalle() is None
    (p,) = cliente.pedidos
    assert p["respuesta"].resultado == "ok"


def test_detalle_404_es_falla(cliente, navegacion):
    cliente.programar("GET", "/api/v1/events", pagina("e-1"))
    cliente.programar("GET", "/api/v1/events/e-1/availability", RespuestaFalsa(404, {"code": "EVENT_NOT_FOUND"}))
    navegacion.detalle()
    assert cliente.pedidos[-1]["respuesta"].resultado == "HTTP 404"


@pytest.mark.parametrize(("status", "motivo"), [(500, "HTTP 500"), (0, "sin respuesta")])
def test_error_o_timeout_es_falla_sin_excepcion(cliente, navegacion, status, motivo):
    cliente.programar("GET", "/api/v1/events", RespuestaFalsa(status))
    assert navegacion.portada() == []
    assert cliente.pedidos[0]["respuesta"].resultado == motivo


def test_respuesta_sin_items_es_falla(cliente, navegacion):
    cliente.programar("GET", "/api/v1/events", RespuestaFalsa(200, {"otra": 1}))
    assert navegacion.portada() == []
    assert cliente.pedidos[0]["respuesta"].resultado == "respuesta sin items"


# Cliente nuevo


def alta_ok(cliente, token="t-1"):
    cliente.programar("POST", "/api/v1/auth/register", RespuestaFalsa(201, {"id": "u-1"}))
    cliente.programar("POST", "/api/v1/auth/login", RespuestaFalsa(200, {"access_token": token}))


def test_alta_y_mis_entradas_con_token(cliente):
    alta_ok(cliente)
    cliente.programar("GET", "/api/v1/tickets", RespuestaFalsa(200, []))
    c = e.ClienteNuevo(cliente, CONFIG)
    c.alta()
    assert c.mis_entradas() == 200
    registro, login, entradas = cliente.pedidos
    assert [p["nombre"] for p in cliente.pedidos] == [e.REGISTRO, e.LOGIN, e.MIS_ENTRADAS]
    assert registro["json"]["email"] == c.email and registro["json"]["nombre"] == "Sim prueba1"
    assert login["json"] == {"email": c.email, "password": c.password}
    assert entradas["headers"] == {"Authorization": "Bearer t-1"}
    assert all(p["respuesta"].resultado == "ok" for p in cliente.pedidos)


def test_emails_de_la_corrida_y_distintos():
    emails = {e.nuevo_email("prueba1") for _ in range(200)}
    assert len(emails) == 200
    assert all(re.fullmatch(r"sim-prueba1-\d+-[0-9a-f]{6}@example\.com", m) for m in emails)


def test_corridas_distintas_no_chocan():
    a, b = e.nuevo_email("a1"), e.nuevo_email("b2")
    assert a.startswith("sim-a1-") and b.startswith("sim-b2-")


@pytest.mark.parametrize("status", [409, 500, 0])
def test_registro_rechazado_detiene_al_usuario(cliente, status):
    cliente.programar("POST", "/api/v1/auth/register", RespuestaFalsa(status))
    with pytest.raises(e.UsuarioDetenido):
        e.ClienteNuevo(cliente, CONFIG).alta()
    (p,) = cliente.pedidos
    assert p["respuesta"].resultado in {"HTTP 409", "HTTP 500", "sin respuesta"}


def test_login_429_detiene_al_usuario(cliente):
    cliente.programar("POST", "/api/v1/auth/register", RespuestaFalsa(201, {}))
    cliente.programar("POST", "/api/v1/auth/login", RespuestaFalsa(429, {"code": "TOO_MANY_ATTEMPTS"}))
    with pytest.raises(e.UsuarioDetenido):
        e.ClienteNuevo(cliente, CONFIG).alta()
    assert cliente.pedidos[-1]["respuesta"].resultado == "HTTP 429"


def test_token_vencido_reintenta_una_vez(cliente):
    cliente.programar("POST", "/api/v1/auth/register", RespuestaFalsa(201, {"id": "u-1"}))
    cliente.programar(
        "POST",
        "/api/v1/auth/login",
        RespuestaFalsa(200, {"access_token": "t-1"}),
        RespuestaFalsa(200, {"access_token": "t-2"}),
    )
    c = e.ClienteNuevo(cliente, CONFIG)
    c.alta()
    cliente.programar("GET", "/api/v1/tickets", RespuestaFalsa(401), RespuestaFalsa(200, []))
    assert c.mis_entradas() == 200
    primero, login, segundo = cliente.pedidos[2:]
    assert primero["respuesta"].resultado == "ok" and primero["respuesta"].nombre == e.MIS_ENTRADAS_401
    assert login["nombre"] == e.LOGIN
    assert segundo["headers"] == {"Authorization": "Bearer t-2"} and segundo["respuesta"].resultado == "ok"


def test_falla_si_el_reintento_tambien_falla(cliente):
    alta_ok(cliente)
    c = e.ClienteNuevo(cliente, CONFIG)
    c.alta()
    cliente.programar("GET", "/api/v1/tickets", RespuestaFalsa(401), RespuestaFalsa(401))
    assert c.mis_entradas() == 401
    tickets = [p for p in cliente.pedidos if "tickets" in p["url"]]
    assert len(tickets) == 2
    assert tickets[0]["respuesta"].resultado == "ok"
    assert tickets[1]["respuesta"].resultado == "HTTP 401"


def test_otro_error_en_mis_entradas_es_falla_sin_reintento(cliente):
    alta_ok(cliente)
    c = e.ClienteNuevo(cliente, CONFIG)
    c.alta()
    cliente.programar("GET", "/api/v1/tickets", RespuestaFalsa(503))
    assert c.mis_entradas() == 503
    assert [p["nombre"] for p in cliente.pedidos].count(e.LOGIN) == 1
    assert cliente.pedidos[-1]["respuesta"].resultado == "HTTP 503"
