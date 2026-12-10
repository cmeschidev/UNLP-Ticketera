"""Validación del destinatario por canal."""

import pytest

from notifications.domain.canales import Canal, validar_destino
from notifications.domain.errores import DestinoInvalido


@pytest.mark.parametrize(
    ("email", "esperado"),
    [
        ("cliente@ticketera.local", "cliente@ticketera.local"),
        ("  Ana@Example.COM ", "Ana@example.com"),
        ("a.b+c@sub.dominio.com.ar", "a.b+c@sub.dominio.com.ar"),
    ],
)
def test_email_valido(email, esperado):
    assert validar_destino(Canal.EMAIL, email=email) == esperado


@pytest.mark.parametrize(
    "email", ["sin-arroba", "a@b", "a b@c.com", "a@@c.com", "@c.com", "a@c..com", "x" * 320 + "@a.com"]
)
def test_email_invalido(email):
    with pytest.raises(DestinoInvalido) as exc:
        validar_destino(Canal.EMAIL, email=email)
    assert exc.value.campo == "destinatario.email"


def test_email_ausente_o_solo_telefono():
    for kwargs in ({}, {"email": "  "}, {"telefono": "+5492215550101"}):
        with pytest.raises(DestinoInvalido, match="necesita destinatario.email"):
            validar_destino(Canal.EMAIL, **kwargs)


@pytest.mark.parametrize("telefono", ["+5492215550101", "+12025550123", "+44201234567"])
def test_telefono_e164(telefono):
    assert validar_destino(Canal.SMS, telefono=f" {telefono} ") == telefono


@pytest.mark.parametrize(
    "telefono", ["221-555-0101", "5492215550101", "+0123456789", "+1234567", "+1234567890123456", "+54 9 221"]
)
def test_telefono_invalido(telefono):
    with pytest.raises(DestinoInvalido, match="E.164") as exc:
        validar_destino(Canal.SMS, telefono=telefono)
    assert exc.value.campo == "destinatario.telefono"


def test_telefono_ausente():
    with pytest.raises(DestinoInvalido, match="necesita destinatario.telefono"):
        validar_destino(Canal.SMS, email="a@b.com")
