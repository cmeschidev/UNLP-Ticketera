"""`CifradorFernet`: ida y vuelta, rotación de claves y clave desconocida."""

import pytest
from cryptography.fernet import Fernet

from notifications.domain.puertos import SecretoIlegible
from notifications.infrastructure.cifrado import CifradorFernet

VIEJA, NUEVA = Fernet.generate_key().decode(), Fernet.generate_key().decode()


def test_ida_y_vuelta_sin_texto_plano():
    c = CifradorFernet([VIEJA])
    cifrado = c.cifrar({"link": "http://x/token-secreto", "ñ": "á"})
    assert b"token-secreto" not in cifrado
    assert c.descifrar(cifrado) == {"link": "http://x/token-secreto", "ñ": "á"}


def test_rotacion_la_primera_cifra_y_todas_descifran():
    viejo = CifradorFernet([VIEJA]).cifrar({"link": "a"})
    rotado = CifradorFernet([NUEVA, VIEJA])
    assert rotado.descifrar(viejo) == {"link": "a"}
    assert CifradorFernet([NUEVA]).descifrar(rotado.cifrar({"link": "b"})) == {"link": "b"}


def test_clave_desconocida_o_basura_es_secreto_ilegible():
    cifrado = CifradorFernet([VIEJA]).cifrar({"link": "a"})
    with pytest.raises(SecretoIlegible):
        CifradorFernet([NUEVA]).descifrar(cifrado)
    with pytest.raises(SecretoIlegible):
        CifradorFernet([VIEJA]).descifrar(b"no-es-fernet")


def test_sin_claves():
    with pytest.raises(ValueError):
        CifradorFernet([])
