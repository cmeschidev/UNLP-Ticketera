"""Token de checkout de un comprador invitado (HMAC)."""

import pytest

from payments.infrastructure.firma_checkout import LARGO_TOKEN, FirmaHmac

SECRETO = "s" * 32


def test_mismo_intento_mismo_token():
    firma = FirmaHmac(SECRETO)
    token = firma.firmar("i-1")
    assert token == firma.firmar("i-1") == FirmaHmac(SECRETO).firmar("i-1")
    assert len(token) == LARGO_TOKEN and token.replace("-", "").replace("_", "").isalnum()
    assert firma.verificar("i-1", token)


def test_otro_intento_u_otro_secreto_dan_otro_token():
    firma = FirmaHmac(SECRETO)
    assert firma.firmar("i-1") != firma.firmar("i-2")
    assert FirmaHmac("t" * 32).firmar("i-1") != firma.firmar("i-1")
    assert not firma.verificar("i-2", firma.firmar("i-1"))
    assert not FirmaHmac("t" * 32).verificar("i-1", firma.firmar("i-1"))


@pytest.mark.parametrize("token", [None, "", "x", "tok-i-1"])
def test_token_invalido(token):
    assert not FirmaHmac(SECRETO).verificar("i-1", token)


def test_token_alterado():
    firma = FirmaHmac(SECRETO)
    token = firma.firmar("i-1")
    alterado = ("A" if token[0] != "A" else "B") + token[1:]
    assert not firma.verificar("i-1", alterado)


def test_sin_secreto():
    with pytest.raises(ValueError):
        FirmaHmac("")
