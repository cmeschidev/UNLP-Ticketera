"""Código de compra (etapa2-sales-compra-confirmada, design D1)."""

import pytest

from sales.domain.codigo_compra import ALFABETO, LARGO, CodigosDeCompra, es_valido, formatear, normalizar

CODIGOS = CodigosDeCompra("clave-de-prueba")


def test_diez_simbolos_del_alfabeto_sin_ambiguos():
    codigo = CODIGOS.codigo(55)
    assert len(codigo) == LARGO and all(c in ALFABETO for c in codigo)
    assert not set("0O1IL") & set(ALFABETO) and len(ALFABETO) == 31


def test_mismo_codigo_para_la_misma_orden_y_distinto_para_otra():
    assert CODIGOS.codigo(55) == CodigosDeCompra("clave-de-prueba").codigo(55)
    assert len({CODIGOS.codigo(n) for n in range(1, 500)}) == 499


def test_otra_clave_da_otro_codigo():
    assert CodigosDeCompra("otra-clave").codigo(55) != CODIGOS.codigo(55)


def test_formato_en_grupos():
    assert formatear("K7QFM2XP9R") == "K7QF-M2XP-9R"


@pytest.mark.parametrize("entrada", ["k7qf-m2xp-9r", " K7QF M2XP 9R ", "K7QFM2XP9R", "k7qfm2xp-9R"])
def test_normalizacion(entrada):
    assert normalizar(entrada) == "K7QFM2XP9R"


@pytest.mark.parametrize(
    ("codigo", "valido"), [("K7QF-M2XP-9R", True), ("K7QF-M2XP-9", False), ("K7QF-M2XP-9O", False)]
)
def test_validez(codigo, valido):
    assert es_valido(codigo) is valido


def test_el_hash_no_contiene_el_codigo_y_no_depende_del_formato():
    codigo = CODIGOS.codigo(55)
    h = CODIGOS.hash(codigo)
    assert len(h) == 64 and codigo not in h.upper()
    assert CODIGOS.hash(formatear(codigo).lower()) == h == CODIGOS.hash_de_orden(55)
    assert CodigosDeCompra("otra-clave").hash(codigo) != h
