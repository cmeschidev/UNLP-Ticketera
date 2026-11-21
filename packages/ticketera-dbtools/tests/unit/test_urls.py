import pytest

from ticketera_dbtools import build_database_url, resolve_password
from ticketera_dbtools.provision import to_libpq_url

ADMIN_URL = "postgresql://postgres:secreto@localhost:5432/ticketera"


def test_resolve_password_explicita_tiene_prioridad():
    assert resolve_password("identity", "p1", env={"IDENTITY_DB_PASSWORD": "p2"}) == "p1"


def test_resolve_password_desde_variable_de_entorno():
    assert resolve_password("identity", env={"IDENTITY_DB_PASSWORD": "p2"}) == "p2"


@pytest.mark.parametrize("env", [{}, {"IDENTITY_DB_PASSWORD": ""}])
def test_resolve_password_por_defecto_es_el_nombre(env):
    assert resolve_password("identity", env=env) == "identity"


def test_build_database_url_usa_host_puerto_y_base_del_admin():
    url = build_database_url(ADMIN_URL, "identity", "clave")
    assert url == "postgresql+psycopg://identity:clave@localhost:5432/ticketera"


def test_build_database_url_acepta_admin_url_con_driver():
    url = build_database_url("postgresql+psycopg://postgres:x@db/ticketera", "eventos", "e")
    assert url == "postgresql+psycopg://eventos:e@db/ticketera"


def test_build_database_url_escapa_la_contrasena():
    url = build_database_url(ADMIN_URL, "identity", "a@b:c/d")
    assert url == "postgresql+psycopg://identity:a%40b%3Ac%2Fd@localhost:5432/ticketera"


def test_build_database_url_ipv6():
    url = build_database_url("postgresql://postgres:x@[::1]:5433/ticketera", "identity", "p")
    assert url == "postgresql+psycopg://identity:p@[::1]:5433/ticketera"


def test_to_libpq_url_rechaza_url_invalida():
    with pytest.raises(ValueError):
        to_libpq_url("no-es-una-url")
