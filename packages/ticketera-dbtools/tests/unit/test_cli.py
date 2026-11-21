"""Casos del comando que no requieren base de datos."""

import psycopg
import pytest

from ticketera_dbtools import cli

ADMIN_URL = "postgresql://postgres:secreto@localhost:1/ticketera"


@pytest.fixture(autouse=True)
def _entorno_limpio(monkeypatch):
    for var in ("POSTGRES_ADMIN_URL", "SERVICES", "IDENTITY_DB_PASSWORD"):
        monkeypatch.delenv(var, raising=False)


def _fail_connect(*args, **kwargs):
    raise AssertionError("no debería conectarse a la base")


@pytest.fixture
def sin_conexion(monkeypatch):
    monkeypatch.setattr(cli, "connect_admin", _fail_connect)


def test_help_lista_los_subcomandos(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for command in ("provision", "provision-all", "deprovision", "url"):
        assert command in out


def test_url_imprime_database_url(sin_conexion, capsys):
    assert cli.main(["--admin-url", ADMIN_URL, "url", "identity"]) == cli.EXIT_OK
    assert capsys.readouterr().out.strip() == "postgresql+psycopg://identity:identity@localhost:1/ticketera"


def test_url_con_password_de_entorno(sin_conexion, monkeypatch, capsys):
    monkeypatch.setenv("POSTGRES_ADMIN_URL", ADMIN_URL)
    monkeypatch.setenv("IDENTITY_DB_PASSWORD", "desde_env")
    assert cli.main(["url", "identity"]) == cli.EXIT_OK
    assert "identity:desde_env@" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["provision", "url", "deprovision"])
def test_nombre_invalido_termina_con_error_de_uso(sin_conexion, command, capsys):
    argv = ["--admin-url", ADMIN_URL, command, "x; DROP"]
    if command == "deprovision":
        argv.append("--yes")
    assert cli.main(argv) == cli.EXIT_USAGE
    assert "x; DROP" in capsys.readouterr().err


def test_deprovision_sin_yes_se_rechaza(sin_conexion, capsys):
    assert cli.main(["--admin-url", ADMIN_URL, "deprovision", "eventos"]) == cli.EXIT_USAGE
    assert "--yes" in capsys.readouterr().err


def test_falta_admin_url(sin_conexion, capsys):
    assert cli.main(["provision", "identity"]) == cli.EXIT_USAGE
    assert "POSTGRES_ADMIN_URL" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["", " , "])
def test_provision_all_vacio_no_hace_nada(sin_conexion, monkeypatch, value, capsys):
    monkeypatch.setenv("SERVICES", value)
    assert cli.main(["--admin-url", ADMIN_URL, "provision-all"]) == cli.EXIT_OK
    assert "vacío" in capsys.readouterr().out


def test_provision_all_sin_variable_no_hace_nada(sin_conexion):
    assert cli.main(["--admin-url", ADMIN_URL, "provision-all"]) == cli.EXIT_OK


def test_provision_all_nombre_invalido_indica_cual(sin_conexion, monkeypatch, capsys):
    monkeypatch.setenv("SERVICES", "identity,Mal-Nombre")
    assert cli.main(["--admin-url", ADMIN_URL, "provision-all"]) == cli.EXIT_USAGE
    assert "Mal-Nombre" in capsys.readouterr().err


def test_error_de_conexion_termina_con_error_de_base(monkeypatch, capsys):
    def _refused(*args, **kwargs):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(cli, "connect_admin", _refused)
    assert cli.main(["--admin-url", ADMIN_URL, "provision", "identity"]) == cli.EXIT_DB_ERROR
    assert "error de base de datos" in capsys.readouterr().err
