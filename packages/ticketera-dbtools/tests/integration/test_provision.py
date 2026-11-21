import psycopg
import pytest
from psycopg import errors

from ticketera_dbtools import cli, provision, role_exists

pytestmark = pytest.mark.integration


def test_crea_rol_y_schema_con_el_mismo_dueno(admin_conn, admin_url, service_name, connect_service):
    svc = service_name()

    assert provision(admin_conn, svc) is True

    assert role_exists(admin_conn, svc)
    owner = admin_conn.execute(
        "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = %s", (svc,)
    ).fetchone()
    assert owner == (svc,)
    with connect_service(svc) as conn:
        assert conn.execute("SELECT current_user, current_schema()").fetchone() == (svc, svc)


def test_cli_provision_informa_database_url(admin_url, service_name, capsys):
    svc = service_name()

    assert cli.main(["--admin-url", admin_url, "provision", svc, "--password", "clave"]) == cli.EXIT_OK

    out = capsys.readouterr().out
    assert f"{svc}: creado" in out
    url = next(line.removeprefix("DATABASE_URL=") for line in out.splitlines() if line.startswith("DATABASE_URL="))
    assert url.startswith(f"postgresql+psycopg://{svc}:clave@")
    with psycopg.connect(url.replace("+psycopg", "", 1)) as conn:
        assert conn.execute("SELECT current_user").fetchone() == (svc,)


def test_contrasena_desde_variable_de_entorno(admin_conn, admin_url, service_name, monkeypatch, connect_service):
    svc = service_name()
    monkeypatch.setenv(f"{svc.upper()}_DB_PASSWORD", "desde_env")

    provision(admin_conn, svc)

    with connect_service(svc, "desde_env"):
        pass
    with pytest.raises(psycopg.OperationalError):
        connect_service(svc, svc)


def test_reaprovisionar_conserva_datos_y_contrasena(admin_conn, admin_url, service_name, connect_service):
    svc = service_name()
    provision(admin_conn, svc, "original")
    with connect_service(svc, "original") as conn:
        conn.execute("CREATE TABLE item (id int PRIMARY KEY, nombre text)")
        conn.execute("INSERT INTO item VALUES (1, 'uno'), (2, 'dos')")

    assert provision(admin_conn, svc) is False

    with connect_service(svc, "original") as conn:
        assert conn.execute("SELECT id, nombre FROM item ORDER BY id").fetchall() == [(1, "uno"), (2, "dos")]


def test_reaprovisionar_con_password_explicita_la_cambia(admin_conn, admin_url, service_name, connect_service):
    svc = service_name()
    provision(admin_conn, svc, "vieja")

    provision(admin_conn, svc, "nueva")

    with connect_service(svc, "nueva"):
        pass


def test_tabla_sin_schema_explicito_queda_en_el_schema_propio(admin_conn, admin_url, service_name, connect_service):
    svc = service_name()
    provision(admin_conn, svc)

    with connect_service(svc) as conn:
        conn.execute("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)")

    schemas = admin_conn.execute(
        "SELECT schemaname FROM pg_tables WHERE tablename = 'alembic_version'"
    ).fetchall()
    assert schemas == [(svc,)]


def test_acceso_a_otro_schema_denegado(admin_conn, admin_url, service_name, connect_service):
    identity, eventos = service_name(), service_name()
    provision(admin_conn, identity)
    provision(admin_conn, eventos)
    with connect_service(identity) as conn:
        conn.execute("CREATE TABLE usuario (id int)")
        conn.execute("INSERT INTO usuario VALUES (1)")

    with connect_service(eventos) as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(f"SELECT * FROM {identity}.usuario")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(f"INSERT INTO {identity}.usuario VALUES (2)")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(f"CREATE TABLE {identity}.intrusa (id int)")


def test_creacion_en_public_denegada(admin_conn, admin_url, service_name, connect_service):
    svc = service_name()
    provision(admin_conn, svc)

    with connect_service(svc) as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("CREATE TABLE public.intrusa (id int)")
