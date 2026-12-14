"""Límites por IP de los invitados contra el Redis de testcontainers (design D5 de etapa2-sales-reserva-invitado)."""

import itertools

import pytest

from sales.domain.errores import DemasiadosPedidos
from sales.infrastructure.limitador_redis import LimitadorRedis, Limite
from sales.infrastructure.redis_client import crear_cliente_redis

pytestmark = pytest.mark.integration

_ips = (f"10.0.0.{n}" for n in itertools.count(1))


@pytest.fixture
def r(redis_url):
    return crear_cliente_redis(redis_url, timeout_seconds=0.2)


@pytest.fixture
def limitador(r):
    return LimitadorRedis(r, {"reservas": Limite(3, 600), "tokens": Limite(2, 3600)})


def test_deja_pasar_hasta_el_limite(r, limitador):
    ip = next(_ips)
    for _ in range(3):
        limitador.consumir("reservas", ip)
    with pytest.raises(DemasiadosPedidos) as e:
        limitador.consumir("reservas", ip)
    assert e.value.code == "TOO_MANY_REQUESTS"
    assert 0 < e.value.segundos <= 600
    assert e.value.segundos == r.ttl("sales:ratelimit:invitado:reservas:ip:" + ip)  # Retry-After = TTL


def test_la_ventana_no_se_renueva_con_cada_pedido(r, limitador):
    ip = next(_ips)
    limitador.consumir("tokens", ip)
    clave = LimitadorRedis.clave("tokens", ip)
    r.expire(clave, 100)
    limitador.consumir("tokens", ip)
    assert r.ttl(clave) <= 100  # EXPIRE NX: el segundo pedido no extiende la ventana


def test_ventanas_independientes_por_recurso_y_por_ip(limitador):
    ip, otra = next(_ips), next(_ips)
    for _ in range(2):
        limitador.consumir("tokens", ip)
    with pytest.raises(DemasiadosPedidos):
        limitador.consumir("tokens", ip)
    limitador.consumir("reservas", ip)  # otro recurso
    limitador.consumir("tokens", otra)  # otra IP
