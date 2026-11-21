import psycopg
import pytest

from ticketera_dbtools import build_database_url, provision
from ticketera_dbtools.provision import connect_admin, to_libpq_url

pytestmark = pytest.mark.integration


def service_code(database_url: str, value: str) -> list[str]:
    """Simula el código de un servicio: solo conoce su DATABASE_URL."""
    with psycopg.connect(to_libpq_url(database_url), autocommit=True) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS nota (texto text)")
        conn.execute("INSERT INTO nota VALUES (%s)", (value,))
        return [row[0] for row in conn.execute("SELECT texto FROM nota ORDER BY texto")]


@pytest.fixture(scope="module")
def dedicated_admin_url(postgres_factory):
    container = postgres_factory()
    yield container.get_connection_url()
    container.stop()


def test_cambiar_database_url_mueve_el_servicio_a_otra_instancia(admin_url, dedicated_admin_url, service_name):
    svc = service_name()
    with connect_admin(dedicated_admin_url) as conn:
        provision(conn, svc)
    with connect_admin(admin_url) as conn:
        provision(conn, svc)
    shared_url = build_database_url(admin_url, svc, svc)
    dedicated_url = build_database_url(dedicated_admin_url, svc, svc)
    assert shared_url != dedicated_url

    assert service_code(shared_url, "compartida") == ["compartida"]
    assert service_code(dedicated_url, "dedicada") == ["dedicada"]

    with psycopg.connect(to_libpq_url(shared_url)) as conn:
        assert conn.execute("SELECT texto FROM nota").fetchall() == [("compartida",)]
