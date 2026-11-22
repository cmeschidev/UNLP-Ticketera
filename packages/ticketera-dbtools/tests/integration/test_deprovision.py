import pytest

from ticketera_dbtools import cli, provision, role_exists

pytestmark = pytest.mark.integration


def test_deprovision_con_confirmacion_no_afecta_otros_schemas(
    admin_conn, admin_url, service_name, connect_service, schema_exists
):
    eventos, identity = service_name(), service_name()
    provision(admin_conn, eventos)
    provision(admin_conn, identity)
    with connect_service(eventos) as conn:
        conn.execute("CREATE TABLE evento (id int)")
    with connect_service(identity) as conn:
        conn.execute("CREATE TABLE usuario (id int)")
        conn.execute("INSERT INTO usuario VALUES (1)")

    assert cli.main(["--admin-url", admin_url, "deprovision", eventos, "--yes"]) == cli.EXIT_OK

    assert not schema_exists(eventos)
    assert not role_exists(admin_conn, eventos)
    with connect_service(identity) as conn:
        assert conn.execute("SELECT id FROM usuario").fetchall() == [(1,)]


def test_deprovision_sin_confirmacion_se_rechaza(admin_conn, admin_url, service_name, schema_exists):
    eventos = service_name()
    provision(admin_conn, eventos)

    assert cli.main(["--admin-url", admin_url, "deprovision", eventos]) == cli.EXIT_USAGE

    assert schema_exists(eventos)
    assert role_exists(admin_conn, eventos)


def test_deprovision_de_un_servicio_inexistente(admin_url, service_name, capsys):
    svc = service_name()

    assert cli.main(["--admin-url", admin_url, "deprovision", svc, "--yes"]) == cli.EXIT_OK

    assert f"{svc}: no existía" in capsys.readouterr().out
