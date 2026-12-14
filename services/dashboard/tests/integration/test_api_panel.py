"""API del panel con la app servida y los servicios falsos en el transporte de httpx (sin Docker)."""

import time

import httpx
import pytest
from fakes import Servicios, TokensFalsos, estado

from dashboard.container import Container
from dashboard.presentation.api.app import create_app
from dashboard.settings import load_settings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-dashboard")
NOMBRES = ["identity", "catalog", "sales", "payments", "notifications"]  # publican estadísticas
POR_DEFECTO = [*NOMBRES, "recommendations"]


@pytest.fixture
def servicios():
    sv = Servicios()
    for nombre in NOMBRES:
        sv.estadisticas[nombre] = (200, estado(nombre))
    return sv


def cliente(servicios, tokens=None, **env):
    c = Container(
        load_settings({"DASHBOARD_TIMEOUT_SEGUNDOS": "0.3", **env}),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        service_tokens=tokens or TokensFalsos(),
        transport=servicios.transporte(),
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(c)), base_url="http://dashboard:8007")


def auth(*roles):
    return {"Authorization": f"Bearer {issue_token(KEYPAIR, sub='u-1', roles=list(roles))}"}


async def test_panel_completo(servicios):
    async with cliente(servicios) as c:
        r = await c.get("/api/v1/panel", headers=auth("admin"))
    assert r.status_code == 200
    cuerpo = r.json()
    assert [s["nombre"] for s in cuerpo["servicios"]] == POR_DEFECTO
    assert cuerpo["mail"]["estado"] == "ok"
    sales = cuerpo["servicios"][2]
    assert sales["disponible"] and sales["salud"] == "ok" and sales["version"] == "0.3.0"
    assert [d["nombre"] for d in sales["dependencias"]] == ["postgres", "redis", "gateway-mp"]
    assert [i["clave"] for i in sales["indicadores"]] == ["eventos", "proximos"]
    assert sales["indicadores_motivo"] is None and sales["salud_obtenida_en"] and cuerpo["generado_en"]


async def test_servicio_que_todavia_no_publica_estadisticas(servicios):
    servicios.estadisticas.pop("catalog")
    async with cliente(servicios) as c:
        catalog = (await c.get("/api/v1/panel", headers=auth("admin"))).json()["servicios"][1]
    assert catalog["disponible"] and catalog["salud"] == "ok"
    assert catalog["indicadores"] == [] and catalog["indicadores_motivo"] == "todavía no publica estadísticas"


async def test_servicio_lento_no_frena_a_los_demas(servicios):
    servicios.demora["catalog"] = 5
    async with cliente(servicios) as c:
        inicio = time.monotonic()
        cuerpo = (await c.get("/api/v1/panel", headers=auth("admin"))).json()
        demora = time.monotonic() - inicio
    assert demora < 2
    catalog = cuerpo["servicios"][1]
    assert (catalog["disponible"], catalog["motivo"]) == (False, "timeout")
    assert all(s["disponible"] for s in cuerpo["servicios"] if s["nombre"] != "catalog")


async def test_formato_invalido(servicios):
    servicios.estadisticas["sales"] = (200, {"servicio": "sales"})
    async with cliente(servicios) as c:
        sales = (await c.get("/api/v1/panel", headers=auth("admin"))).json()["servicios"][2]
    assert sales["disponible"] and sales["salud"] == "ok"
    assert sales["indicadores_motivo"] == "formato inválido"


async def test_identity_caida_sin_token_de_servicio(servicios):
    import httpx as _h

    servicios.salud["identity"] = _h.ConnectError("identity no responde")
    async with cliente(servicios, TokensFalsos(caido=True)) as c:
        cuerpo = (await c.get("/api/v1/panel", headers=auth("admin"))).json()
    identity, *otros = cuerpo["servicios"]
    assert (identity["disponible"], identity["motivo"]) == (False, "error de conexión")
    assert all(s["disponible"] and s["indicadores_motivo"] == "sin token de servicio" for s in otros)


async def test_cache_y_refresco(servicios):
    async with cliente(servicios) as c:
        primero = (await c.get("/api/v1/panel", headers=auth("admin"))).json()
        segundo = (await c.get("/api/v1/panel", headers=auth("admin"))).json()
        assert servicios.consultas[("sales", "/health/ready")] == 1
        assert segundo["servicios"][2]["salud_obtenida_en"] == primero["servicios"][2]["salud_obtenida_en"]
        await c.get("/api/v1/panel", params={"refrescar": "true"}, headers=auth("admin"))
    assert servicios.consultas[("sales", "/health/ready")] == 2
    assert servicios.consultas[("sales", "/api/v1/estadisticas")] == 2


async def test_paneles_simultaneos_una_consulta_por_servicio(servicios):
    import asyncio

    servicios.demora["catalog"] = 0.1
    async with cliente(servicios) as c:
        respuestas = await asyncio.gather(*(c.get("/api/v1/panel", headers=auth("admin")) for _ in range(10)))
    assert all(r.status_code == 200 for r in respuestas)
    assert servicios.consultas[("catalog", "/health/ready")] == 1
    assert servicios.consultas[("catalog", "/api/v1/estadisticas")] == 1


async def test_sin_sesion_401(servicios):
    async with cliente(servicios) as c:
        r = await c.get("/api/v1/panel")
    assert r.status_code == 401 and sum(servicios.consultas.values()) == 0


@pytest.mark.parametrize("roles", [("event_owner",), ("sales:admin",), ("customer",)])
async def test_otros_roles_403_sin_consultar(servicios, roles):
    async with cliente(servicios) as c:
        r = await c.get("/api/v1/panel", headers=auth(*roles))
    assert r.status_code == 403 and sum(servicios.consultas.values()) == 0


async def test_servicio_agregado_por_configuracion(servicios):
    servicios.estadisticas["recommendations"] = (200, estado("recommendations"))
    lista = "sales=http://sales:8003,recommendations=http://recommendations:8006"
    async with cliente(servicios, DASHBOARD_SERVICIOS=lista) as c:
        cuerpo = (await c.get("/api/v1/panel", headers=auth("admin"))).json()
    assert [s["nombre"] for s in cuerpo["servicios"]] == ["sales", "recommendations"]


async def test_recommendations_por_defecto_sin_redis_ni_estadisticas(servicios):
    import asyncio

    # Su /health/ready solo informa la base, y todavía no publica estadísticas (404).
    servicios.salud["recommendations"] = (200, {"status": "ok", "database": True})
    servicios.demora["recommendations"] = 0.05
    async with cliente(servicios) as c:
        respuestas = await asyncio.gather(*(c.get("/api/v1/panel", headers=auth("admin")) for _ in range(2)))
    assert all(r.status_code == 200 for r in respuestas)
    for r in respuestas:
        rec = r.json()["servicios"][5]
        assert rec["nombre"] == "recommendations" and rec["disponible"] and rec["salud"] == "ok"
        assert [(d["nombre"], d["estado"]) for d in rec["dependencias"]] == [("postgres", "ok")]
        assert rec["indicadores"] == [] and rec["indicadores_motivo"] == "todavía no publica estadísticas"
    assert servicios.consultas[("recommendations", "/health/ready")] == 1
    assert servicios.consultas[("recommendations", "/api/v1/estadisticas")] == 1


async def test_health(servicios):
    async with cliente(servicios) as c:
        assert (await c.get("/health")).json() == {"status": "ok"}
        assert (await c.get("/health/ready")).status_code == 200
    assert sum(servicios.consultas.values()) == 0
