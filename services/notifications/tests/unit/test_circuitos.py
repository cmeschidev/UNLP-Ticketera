"""Estado de los circuitos que informan las estadísticas, con breakers en memoria."""

from types import SimpleNamespace

import pybreaker
import pytest

from notifications.domain.canales import Canal
from notifications.presentation.api.estadisticas import (
    CIRCUITO_ABIERTO,
    CIRCUITO_EN_PRUEBA,
    SIN_DATOS_DEL_CIRCUITO,
    circuitos,
)
from ticketera_estadisticas import EstadoDependencia, TipoDependencia


class BreakerQueExplota:
    """Leer su estado falla: prueba que sin Redis no se consulta."""

    @property
    def current_state(self):
        raise AssertionError("no se debía leer el circuito")


def breaker(estado: str = pybreaker.STATE_CLOSED) -> pybreaker.CircuitBreaker:
    b = pybreaker.CircuitBreaker(state_storage=pybreaker.CircuitMemoryStorage(estado))
    return b


def contenedor(smtp, sms, identity) -> SimpleNamespace:
    return SimpleNamespace(
        canales={Canal.EMAIL: SimpleNamespace(breaker=smtp), Canal.SMS: SimpleNamespace(breaker=sms)},
        directorio=SimpleNamespace(breaker=identity),
    )


def test_todos_cerrados():
    deps = circuitos(contenedor(breaker(), breaker(), breaker()), redis_disponible=True)
    assert [(d.nombre, d.tipo, d.estado, d.detalle) for d in deps] == [
        ("smtp", TipoDependencia.SMTP, EstadoDependencia.OK, None),
        ("sms", TipoDependencia.OTRO, EstadoDependencia.OK, None),
        ("identity", TipoDependencia.OTRO, EstadoDependencia.OK, None),
    ]


@pytest.mark.parametrize(
    ("estado", "esperado", "detalle"),
    [
        (pybreaker.STATE_OPEN, EstadoDependencia.CAIDO, CIRCUITO_ABIERTO),
        (pybreaker.STATE_HALF_OPEN, EstadoDependencia.OK, CIRCUITO_EN_PRUEBA),
    ],
)
def test_circuito_del_smtp(estado, esperado, detalle):
    smtp, *_ = circuitos(contenedor(breaker(estado), breaker(), breaker()), redis_disponible=True)
    assert (smtp.estado, smtp.detalle) == (esperado, detalle)


def test_sin_redis_no_se_leen():
    b = BreakerQueExplota()
    deps = circuitos(contenedor(b, b, b), redis_disponible=False)
    assert [(d.nombre, d.estado, d.detalle) for d in deps] == [
        ("smtp", EstadoDependencia.OK, SIN_DATOS_DEL_CIRCUITO),
        ("sms", EstadoDependencia.OK, SIN_DATOS_DEL_CIRCUITO),
        ("identity", EstadoDependencia.OK, SIN_DATOS_DEL_CIRCUITO),
    ]


def test_sin_breaker_se_informa_cerrado():
    deps = circuitos(SimpleNamespace(canales={}, directorio=SimpleNamespace()), redis_disponible=True)
    assert [d.estado for d in deps] == [EstadoDependencia.OK] * 3
