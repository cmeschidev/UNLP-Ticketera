import json

import pytest

from ticketera_logging import configure_logging, get_logger
from ticketera_logging.masking import mask_query, mask_value


def test_campo_directo(capsys):
    configure_logging("identity")

    get_logger("identity").info("login", usuario="ana", password="secreta")

    out = capsys.readouterr().out
    assert "secreta" not in out
    [event] = [json.loads(line) for line in out.splitlines()]
    assert event["password"] == "***"
    assert event["usuario"] == "ana"


def test_campo_anidado(stdout_events):
    configure_logging("identity")

    get_logger("identity").info("datos", datos={"usuario": "ana", "Token": "eyJ.abc"})

    [event] = stdout_events()
    assert event["datos"] == {"usuario": "ana", "Token": "***"}


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "PASSWORD",
        "token",
        "access_token",
        "Refresh_Token",
        "authorization",
        "Authorization",
        "secret",
        "api_key",
    ],
)
def test_claves_sensibles_sin_distinguir_mayusculas(key):
    assert mask_value({key: "valor"}) == {key: "***"}


def test_recursivo_en_listas_y_diccionarios():
    value = {"items": [{"token": "a", "id": 1}, ["x", {"secret": "b"}]], "headers": {"Authorization": "Bearer c"}}
    assert mask_value(value) == {
        "items": [{"token": "***", "id": 1}, ["x", {"secret": "***"}]],
        "headers": {"Authorization": "***"},
    }


def test_no_modifica_el_original():
    original = {"password": "x"}
    mask_value(original)
    assert original == {"password": "x"}


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", ""),
        ("page=2", "page=2"),
        ("token=xyz&page=2", "token=***&page=2"),
        ("Access_Token=a&q=hola+mundo&api_key=", "Access_Token=***&q=hola+mundo&api_key=***"),
        ("flag&password=p", "flag&password=***"),
    ],
)
def test_mask_query(query, expected):
    assert mask_query(query) == expected
