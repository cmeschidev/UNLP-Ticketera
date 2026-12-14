"""API sin base: OpenAPI, sesión, preferencias y vistas con repos en memoria.

La identidad sale del token: dos usuarios ven/guardans sus propias preferencias y el cuerpo
nunca puede pedir otro usuario.
"""

from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from fakes import RelojFalso, RepoPreferencias, RepoVistas
from recommendations.application.casos import Dependencias
from recommendations.container import Container
from recommendations.presentation.api.app import create_app
from recommendations.settings import RecommendationsSettings

from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token

KEYPAIR = generate_keypair("k-recommendations")
AHORA = datetime(2026, 12, 13, 15, 30, tzinfo=UTC)
U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"


@pytest.fixture
def entorno():
    prefs, vistas = RepoPreferencias(), RepoVistas()

    @contextmanager
    def uow():
        yield SimpleNamespace(preferencias=prefs, vistas=vistas)

    c = Container(
        RecommendationsSettings(),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
    )
    c.__dict__["deps"] = Dependencias(uow=uow, reloj=RelojFalso(AHORA))
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return transport, prefs, vistas


def token(u=U1):
    return issue_token(KEYPAIR, sub=u, roles=["customer"])


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


async def test_openapi_y_sesion(entorno):
    transport, *_ = entorno
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cliente:
        spec = (await cliente.get("/openapi.json")).json()
        assert spec["info"]["title"] == "tiketeAR - recommendations"
        assert set(spec["paths"]["/api/v1/preferencias"]) == {"get", "put"}
        assert set(spec["paths"]["/api/v1/vistas"]) == {"post"}
        sesion = await cliente.get("/api/v1/sesion", headers=bearer(token()))
    assert sesion.status_code == 200
    assert sesion.json()["user_id"] == U1


async def test_preferencias_aisladas_por_usuario(entorno):
    transport, prefs, _ = entorno
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cliente:
        antes = await cliente.get("/api/v1/preferencias", headers=bearer(token()))
        assert antes.json() == {"usuario_id": U1, "provincia": None, "ciudad": None, "tipos": []}

        guardado = await cliente.put(
            "/api/v1/preferencias",
            json={"provincia": "Buenos Aires", "ciudad": "La Plata", "tipos": ["jazz"]},
            headers=bearer(token()),
        )
        otro = await cliente.get("/api/v1/preferencias", headers=bearer(token(U2)))

    assert guardado.status_code == 200
    assert guardado.json()["ciudad"] == "La Plata"
    assert otro.json()["usuario_id"] == U2
    assert otro.json()["ciudad"] is None  # no ve lo del otro
    assert prefs.por_usuario(U1).provincia == "Buenos Aires"


async def test_preferencias_rechazan_token_de_servicio_y_tipo_invalido(entorno):
    transport, *_ = entorno
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cliente:
        servicio = await cliente.get(
            "/api/v1/preferencias",
            headers=bearer(issue_service_token(KEYPAIR, "recommendations", roles=["catalog:reader"])),
        )
        invalido = await cliente.put("/api/v1/preferencias", json={"tipos": ["reggaeton"]}, headers=bearer(token()))
        sin_token = await cliente.get("/api/v1/preferencias")
    assert servicio.status_code == 403
    assert invalido.status_code == 422
    assert sin_token.status_code == 401


async def test_vistas_dedup_en_el_mismo_minuto(entorno):
    transport, _, vistas = entorno
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as cliente:
        r1 = await cliente.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token()))
        r2 = await cliente.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token(U2)))
        r3 = await cliente.post("/api/v1/vistas", json={"evento_id": "e-1"}, headers=bearer(token()))
    assert (r1.status_code, r2.status_code, r3.status_code) == (200, 200, 200)
    assert r1.json()["evento_id"] == "e-1"
    assert len(vistas.datos) == 2  # u1 y u2; la segunda de u1 en el mismo minuto no duplica
