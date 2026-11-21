import pytest

from ticketera_dbtools import cli, role_exists

pytestmark = pytest.mark.integration


def _schema_count(conn) -> int:
    return conn.execute("SELECT count(*) FROM pg_namespace").fetchone()[0]


def test_aprovisiona_cada_servicio_de_services(admin_conn, admin_url, service_name, monkeypatch, capsys, schema_exists):
    a, b = service_name(), service_name()
    monkeypatch.setenv("SERVICES", f"{a}, {b}")

    assert cli.main(["--admin-url", admin_url, "provision-all"]) == cli.EXIT_OK

    for svc in (a, b):
        assert role_exists(admin_conn, svc)
        assert schema_exists(svc)
    out = capsys.readouterr().out
    assert f"{a}: creado" in out and f"{b}: creado" in out

    assert cli.main(["--admin-url", admin_url, "provision-all"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert f"{a}: ya existía" in out and f"{b}: ya existía" in out


def test_services_vacio_no_crea_nada(admin_conn, admin_url, monkeypatch):
    monkeypatch.setenv("SERVICES", "")
    before = _schema_count(admin_conn)

    assert cli.main(["--admin-url", admin_url, "provision-all"]) == cli.EXIT_OK

    assert _schema_count(admin_conn) == before


def test_nombre_invalido_no_modifica_la_base(admin_conn, admin_url, service_name, monkeypatch, capsys, schema_exists):
    valido = service_name()
    monkeypatch.setenv("SERVICES", f"{valido},Mal-Nombre")

    assert cli.main(["--admin-url", admin_url, "provision-all"]) == cli.EXIT_USAGE

    assert "Mal-Nombre" in capsys.readouterr().err
    assert not role_exists(admin_conn, valido)
    assert not schema_exists(valido)
