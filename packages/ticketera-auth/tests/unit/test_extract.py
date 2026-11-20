"""Escenarios de "Fuente del access token"."""

import pytest

from ticketera_auth import ExtractedToken, Rejection, RejectionReason, TokenSource, extract_token


def test_token_en_el_header():
    assert extract_token({"authorization": "Bearer abc.def.ghi"}) == ExtractedToken("abc.def.ghi", TokenSource.HEADER)


def test_esquema_bearer_sin_distinguir_mayusculas():
    assert extract_token({"authorization": "bearer abc"}) == ExtractedToken("abc", TokenSource.HEADER)


def test_token_en_la_cookie():
    assert extract_token({"cookie": "access_token=abc.def"}) == ExtractedToken("abc.def", TokenSource.COOKIE)


def test_cookie_con_varios_valores():
    headers = {"cookie": 'theme=dark; reflex_state={"a": 1}; access_token="abc.def" ; otra=1'}
    assert extract_token(headers) == ExtractedToken("abc.def", TokenSource.COOKIE)


def test_header_y_cookie_gana_el_header():
    headers = {"authorization": "Bearer del-header", "cookie": "access_token=de-la-cookie"}
    assert extract_token(headers) == ExtractedToken("del-header", TokenSource.HEADER)


@pytest.mark.parametrize("headers", [{}, {"cookie": "theme=dark"}, {"cookie": "access_token="}, {"cookie": ""}])
def test_sin_token_es_anonimo(headers):
    assert extract_token(headers) is None


@pytest.mark.parametrize("value", ["Basic dXNlcjpwYXNz", "Bearer", "Bearer ", "abc", "", "Bearer a b"])
def test_header_con_formato_invalido_se_rechaza_sin_mirar_la_cookie(value):
    headers = {"authorization": value, "cookie": "access_token=valido"}
    assert extract_token(headers) == Rejection(RejectionReason.INVALID)


def test_repr_no_expone_el_token():
    assert "secreto" not in repr(ExtractedToken("secreto", TokenSource.COOKIE))
