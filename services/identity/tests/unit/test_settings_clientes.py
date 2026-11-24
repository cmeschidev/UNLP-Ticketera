"""2.1: configuración de los clientes de servicio por variables de entorno."""

import pytest

from identity.settings import SettingsError, env_prefix, load_settings

SECRETO = "s" * 16


def env(**extra) -> dict[str, str]:
    return {
        "SERVICE_CLIENTS": "sales,payments-simulador",
        "SERVICE_CLIENT_SALES_SECRET": SECRETO,
        "SERVICE_CLIENT_SALES_ROLES": "payments:client, catalog:reader",
        "SERVICE_CLIENT_PAYMENTS_SIMULADOR_SECRET": "x" * 20,
        "SERVICE_CLIENT_PAYMENTS_SIMULADOR_ROLES": "payments:client",
    } | extra


def test_defaults_sin_variables():
    s = load_settings({})

    assert s.service_clients == ()
    assert s.service_token_ttl_seconds == 300


def test_clientes_declarados():
    s = load_settings(env(SERVICE_TOKEN_TTL_SECONDS="120"))

    sales, simulador = s.service_clients
    assert sales.client_id == "sales" and sales.roles == {"payments:client", "catalog:reader"}
    assert simulador.client_id == "payments-simulador" and simulador.secret == "x" * 20
    assert s.service_token_ttl_seconds == 120


def test_el_secreto_no_sale_en_el_repr():
    s = load_settings(env())

    assert SECRETO not in repr(s)


def test_prefijo_de_las_variables():
    assert env_prefix("payments-simulador") == "SERVICE_CLIENT_PAYMENTS_SIMULADOR"


@pytest.mark.parametrize(
    ("cambios", "variable"),
    [
        ({"SERVICE_CLIENT_SALES_SECRET": ""}, "SERVICE_CLIENT_SALES_SECRET"),
        ({"SERVICE_CLIENT_SALES_SECRET": "corto123"}, "SERVICE_CLIENT_SALES_SECRET"),
        ({"SERVICE_CLIENT_SALES_ROLES": "admin"}, "SERVICE_CLIENT_SALES_ROLES"),
        ({"SERVICE_CLIENT_SALES_ROLES": "payments"}, "SERVICE_CLIENT_SALES_ROLES"),
        ({"SERVICE_CLIENT_SALES_ROLES": ""}, "SERVICE_CLIENT_SALES_ROLES"),
        ({"SERVICE_CLIENTS": "Sales_API"}, "SERVICE_CLIENTS"),
        ({"SERVICE_CLIENTS": "sales,sales"}, "SERVICE_CLIENTS"),
        ({"SERVICE_TOKEN_TTL_SECONDS": "abc"}, "SERVICE_TOKEN_TTL_SECONDS"),
        ({"SERVICE_TOKEN_TTL_SECONDS": "0"}, "SERVICE_TOKEN_TTL_SECONDS"),
    ],
)
def test_configuracion_invalida_nombra_la_variable(cambios, variable):
    with pytest.raises(SettingsError) as exc:
        load_settings(env(**cambios))

    assert variable in str(exc.value)
    assert SECRETO not in str(exc.value)


# --- Roles administrados -------------------------------------------------------------------------

GESTOR = {"SERVICE_CLIENT_SALES_ROLES": "payments:client,identity:role_manager"}


def test_sin_la_variable_no_administra_ningun_rol():
    assert all(c.managed_roles == frozenset() for c in load_settings(env(**GESTOR)).service_clients)


@pytest.mark.parametrize(
    ("valor", "esperados"),
    [
        ("event_owner", {"event_owner"}),
        (" event_owner , sales:vendedor ,", {"event_owner", "sales:vendedor"}),
        ("event_owner,event_owner", {"event_owner"}),
        ("", set()),
    ],
)
def test_roles_administrados(valor, esperados):
    sales, simulador = load_settings(env(**GESTOR, SERVICE_CLIENT_SALES_MANAGED_ROLES=valor)).service_clients

    assert sales.managed_roles == esperados and simulador.managed_roles == frozenset()


@pytest.mark.parametrize(
    "cambios",
    [
        {**GESTOR, "SERVICE_CLIENT_SALES_MANAGED_ROLES": "admin"},
        {**GESTOR, "SERVICE_CLIENT_SALES_MANAGED_ROLES": "event_owner,admin"},
        {**GESTOR, "SERVICE_CLIENT_SALES_MANAGED_ROLES": "superuser"},
        {**GESTOR, "SERVICE_CLIENT_SALES_MANAGED_ROLES": "Catalog:X"},
        {"SERVICE_CLIENT_SALES_MANAGED_ROLES": "event_owner"},  # sin identity:role_manager
    ],
)
def test_roles_administrados_invalidos_nombran_la_variable(cambios):
    with pytest.raises(SettingsError, match="SERVICE_CLIENT_SALES_MANAGED_ROLES"):
        load_settings(env(**cambios))
