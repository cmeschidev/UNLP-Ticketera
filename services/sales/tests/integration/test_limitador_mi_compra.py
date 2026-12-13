"""Límites de "Ver mi compra" contra el Redis de testcontainers (etapa2-sales-compra-confirmada, D6)."""

import itertools
from concurrent.futures import ThreadPoolExecutor

import pytest
import redis

from sales.domain.errores import DemasiadosIntentos
from sales.infrastructure.limitador_redis import LimitadorMiCompra, Limite
from sales.infrastructure.redis_client import crear_cliente_redis

pytestmark = pytest.mark.integration

_n = itertools.count(1)


def ip() -> str:
    return f"10.9.0.{next(_n)}"


def email() -> str:
    return f"persona{next(_n)}@example.com"


@pytest.fixture
def r(redis_url):
    return crear_cliente_redis(redis_url, timeout_seconds=0.5)


@pytest.fixture
def limitador(r):
    return LimitadorMiCompra(r, Limite(5, 900))


def test_cinco_fallos_y_el_sexto_es_429(r, limitador):
    una_ip = ip()
    for _ in range(5):
        limitador.intentar(una_ip, email(), None)
    with pytest.raises(DemasiadosIntentos) as e:
        limitador.intentar(una_ip, email(), None)
    assert e.value.code == "TOO_MANY_ATTEMPTS"
    assert 0 < e.value.segundos <= 900
    assert e.value.segundos == r.ttl(f"sales:ratelimit:micompra:ip:{una_ip}")


def test_mismo_email_desde_varias_ip(limitador):
    mail = email()
    for _ in range(5):
        limitador.intentar(ip(), mail, None)
    with pytest.raises(DemasiadosIntentos):
        limitador.intentar(ip(), mail.upper(), None)


def test_por_orden_cuando_no_hay_email(limitador):
    for _ in range(5):
        limitador.intentar(ip(), None, 77_001)
    with pytest.raises(DemasiadosIntentos):
        limitador.intentar(ip(), None, 77_001)
    limitador.intentar(ip(), None, 77_002)


def test_los_aciertos_no_cuentan(limitador):
    una_ip = ip()
    for _ in range(10):
        limitador.devolver(limitador.intentar(una_ip, email(), None))


def test_el_email_no_se_guarda_en_claro(r, limitador):
    mail = email()
    limitador.intentar(ip(), mail, None)
    claves = [k.decode() if isinstance(k, bytes) else k for k in r.scan_iter("sales:ratelimit:micompra:*")]
    assert claves and not [k for k in claves if mail in k]


def test_fallos_simultaneos(limitador):
    una_ip = ip()

    def intento(_):
        try:
            limitador.intentar(una_ip, email(), None)
            return "404"
        except DemasiadosIntentos:
            return "429"

    with ThreadPoolExecutor(10) as pool:
        resultados = list(pool.map(intento, range(10)))
    assert resultados.count("404") == 5 and resultados.count("429") == 5


class RedisCaido:
    def pipeline(self, transaction=False):
        raise redis.ConnectionError("sin Redis")


def test_redis_caido_deja_pasar():
    from structlog.testing import capture_logs

    caido = LimitadorMiCompra(RedisCaido(), Limite(1, 60))
    with capture_logs() as logs:
        for _ in range(3):
            caido.devolver(caido.intentar("10.9.9.9", "x@example.com", None))
    assert {e["event"] for e in logs} == {"limite_no_disponible"}
