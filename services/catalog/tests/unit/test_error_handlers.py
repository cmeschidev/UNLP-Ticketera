"""Tests unitarios de los handlers de error de la API de catalog (tarea 3.2)."""

import httpx
from fakes import RepositorioEventosEnMemoria
from fastapi.testclient import TestClient

from catalog.application.errors import CatalogoNoDisponible
from catalog.container import Container
from catalog.presentation.api.app import create_app
from catalog.settings import CatalogSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token
from ticketera_logging.context import is_valid_request_id

KEYPAIR = generate_keypair("k-catalog-errors")
DSN = "postgresql://catalog:supersecreto@db.ticketera:5432/catalog"
SQL = "SELECT password FROM usuario; DROP TABLE evento"
TOKEN_FALSO = "eyJhbGciOi.secreto.firma"
SECRETOS = (DSN, "supersecreto", SQL, "DROP TABLE", TOKEN_FALSO)


class RegistroErrores:
    def __init__(self) -> None:
        self.eventos: list[tuple[str, dict]] = []

    def error(self, evento: str, **campos) -> None:
        self.eventos.append((evento, campos))


def contenedor(repositorio=None) -> Container:
    app_container = Container(
        CatalogSettings(cache_habilitada=False),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )
    if repositorio is not None:
        app_container.repositorio_eventos = repositorio
    return app_container


def client(app_container: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(app_container, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def client_sync(app_container: Container) -> TestClient:
    # Starlette reenvía la excepción después de responder 500; el flag permite ver la respuesta.
    return TestClient(create_app(app_container, run_lifespan=False), raise_server_exceptions=False)


async def test_catalogo_no_disponible_da_503():
    repositorio = RepositorioEventosEnMemoria(error=CatalogoNoDisponible())

    async with client(contenedor(repositorio)) as c:
        respuesta = await c.get("/api/v1/events", headers={"X-Request-ID": "rid-503"})

    assert respuesta.status_code == 503
    assert respuesta.json() == {"detail": "Catálogo no disponible"}
    assert respuesta.headers["X-Request-ID"] == "rid-503"


def test_excepcion_inesperada_da_500_sin_filtrar_secretos():
    mensaje = f"DSN={DSN} SQL={SQL} token={TOKEN_FALSO}"
    repositorio = RepositorioEventosEnMemoria(error=RuntimeError(mensaje))

    with client_sync(contenedor(repositorio)) as c:
        respuesta = c.get("/api/v1/events", headers={"X-Request-ID": "rid-500"})

    assert respuesta.status_code == 500
    assert respuesta.json() == {"detail": "Error interno"}
    assert respuesta.headers["X-Request-ID"] == "rid-500"
    for secreto in SECRETOS:
        assert secreto not in respuesta.text


def test_x_request_id_se_genera_si_el_cliente_no_lo_envia():
    repositorio = RepositorioEventosEnMemoria(error=RuntimeError("fallo"))

    with client_sync(contenedor(repositorio)) as c:
        respuesta = c.get("/api/v1/events")

    identificador = respuesta.headers.get("X-Request-ID")
    assert identificador is not None
    assert is_valid_request_id(identificador)


def test_logs_no_exponen_el_contenido_de_la_excepcion(monkeypatch):
    registro = RegistroErrores()
    monkeypatch.setattr("catalog.presentation.api.app.log", registro)
    mensaje = f"DSN={DSN} SQL={SQL} token={TOKEN_FALSO}"
    repositorio = RepositorioEventosEnMemoria(error=RuntimeError(mensaje))

    with client_sync(contenedor(repositorio)) as c:
        respuesta = c.get("/api/v1/events", headers={"X-Request-ID": "rid-log"})

    assert respuesta.status_code == 500
    assert len(registro.eventos) == 1
    evento, campos = registro.eventos[0]
    assert evento == "error_inesperado"
    assert campos == {"error_type": "RuntimeError", "status_code": 500, "request_id": "rid-log"}
    for secreto in SECRETOS:
        assert secreto not in str(campos)


async def test_endpoints_existentes_conservan_su_comportamiento():
    token = issue_token(KEYPAIR, sub="u-1", roles=["customer"])

    async with client(contenedor(RepositorioEventosEnMemoria())) as c:
        salud = await c.get("/health")
        sesion = await c.get("/api/v1/sesion", headers={"Authorization": f"Bearer {token}"})
        anonima = await c.get("/api/v1/sesion")
        listado = await c.get("/api/v1/events")

    assert salud.status_code == 200
    assert sesion.status_code == 200
    assert sesion.json() == {"user_id": "u-1", "roles": ["customer"]}
    assert anonima.status_code == 401
    assert listado.status_code == 200
    assert listado.json() == {"items": [], "page": 1, "size": 20, "total": 0}
