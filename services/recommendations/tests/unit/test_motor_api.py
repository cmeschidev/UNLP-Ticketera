"""Caso de uso y endpoint del motor: cold start anónimo, degradación y 503 de catalog."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fakes import ProveedorFalso, RelojFalso, RepoPreferencias, RepoVistas, VentasFalsas, evento_fake

from recommendations.application.motor import DependenciasMotor, ObtenerRecomendaciones
from recommendations.container import Container
from recommendations.domain.errores import CatalogoNoDisponible
from recommendations.domain.eventos import CompraHistorial
from recommendations.domain.preferencias import DatosPreferencia, Preferencia, Vista
from recommendations.presentation.api.app import create_app
from recommendations.settings import RecommendationsSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_service_token, issue_token

KEYPAIR = generate_keypair("k-motor")
AHORA = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
VENTA = datetime(2026, 12, 1, tzinfo=UTC)
U1 = "11111111-1111-4111-8111-111111111111"


def escenario():
    jazz = evento_fake("e-jazz", nombre="Jazz LP", inicio=AHORA + timedelta(days=5), inicio_venta=VENTA)
    rock = evento_fake(
        "e-rock",
        nombre="Rock LP",
        inicio=AHORA + timedelta(days=6),
        inicio_venta=VENTA,
        tipo="concierto",
        owner_id="o-2",
    )
    prefs = RepoPreferencias()
    prefs.guardar(
        Preferencia.nueva(U1, DatosPreferencia(provincia="Buenos Aires", ciudad="La Plata", tipos=("jazz",))), AHORA
    )
    vistas = RepoVistas()
    vistas.registrar(Vista(U1, "e-jazz", AHORA - timedelta(hours=1)))  # vista reciente: alimenta «porque viste»

    @contextmanager
    def uow():
        yield SimpleNamespace(preferencias=prefs, vistas=vistas)

    proveedor = ProveedorFalso([jazz, rock])
    ventas = VentasFalsas(
        historial=[CompraHistorial("e-ya", 2, AHORA)],
        vendidos={"e-jazz": 10, "e-rock": 90},
    )
    deps = DependenciasMotor(uow=uow, reloj=RelojFalso(AHORA), proveedor=proveedor, ventas=ventas)
    return deps, proveedor, ventas


async def test_anonimo_no_pide_historial_y_sales_caido_degrada():
    deps, proveedor, ventas = escenario()
    ventas.falla = True
    r = await ObtenerRecomendaciones(deps).ejecutar(usuario_id=None, limite=5)
    assert ventas.pedidos_historial == []
    assert r.avisos == ("sales_no_disponible",)
    assert [x.evento.id for x in r.populares]  # sin populares arranca por proximidad


async def test_con_usuario_usa_historial_y_vistas():
    deps, proveedor, ventas = escenario()
    r = await ObtenerRecomendaciones(deps).ejecutar(usuario_id=U1, limite=5)
    assert ventas.pedidos_historial == [U1]
    assert proveedor.pedidos and len(proveedor.pedidos) == 1  # una sola pasada a catalog
    assert [x.evento.id for x in r.porque_viste] == ["e-rock"]  # similar a lo visto (jazz) por lugar/zona


async def test_zona_sin_elegibles_cae_a_la_pasada_global():
    """Ciudad guardada con tilde que catalog no matchea: la pasada global evita listas vacías."""
    from recommendations.domain.eventos import ResultadoCandidatos

    deps, proveedor, ventas = escenario()
    todos = list(proveedor.eventos)

    class ProveedorPorZona:
        pedidos = []

        async def obtener_eventos(self, desde, maximo, *, desde_futuro=None, provincia=None, ciudad=None):
            self.pedidos.append((provincia, ciudad))
            if provincia or ciudad:
                return ResultadoCandidatos(eventos=[])  # como el filtro con tilde sin matches
            return ResultadoCandidatos(eventos=todos)

    deps = DependenciasMotor(
        uow=deps.uow, reloj=deps.reloj, proveedor=ProveedorPorZona(), ventas=ventas, cache=deps.cache
    )
    r = await ObtenerRecomendaciones(deps).ejecutar(usuario_id=U1, limite=5, provincia="Córdoba", ciudad="Córdoba")
    assert r.populares  # degradó a la lista global en vez de devolver todo vacío


async def test_catalogo_caido_propaga():
    deps, proveedor, ventas = escenario()
    proveedor.falla = True
    with pytest.raises(CatalogoNoDisponible):
        await ObtenerRecomendaciones(deps).ejecutar(usuario_id=U1, limite=5)


@pytest.fixture
def entorno_api():
    deps, proveedor, ventas = escenario()
    c = Container(
        RecommendationsSettings(),
        load_config({}),
        key_provider=StaticKeyProvider(KEYPAIR.jwks),
        proveedor=proveedor,
        ventas=ventas,
    )
    c.__dict__["motor_deps"] = deps
    return c, proveedor, ventas


async def _cliente(c):
    transport = httpx.ASGITransport(app=create_app(c, run_lifespan=False))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


async def test_endpoint_anonimo_y_con_sesion(entorno_api):
    c, proveedor, ventas = entorno_api
    async with await _cliente(c) as cliente:
        anon = await cliente.get("/api/v1/recommendations")
        sesion = await cliente.get(
            "/api/v1/recommendations",
            headers={"Authorization": f"Bearer {issue_token(KEYPAIR, sub=U1, roles=['customer'])}"},
        )
    assert anon.status_code == 200
    claves = [e["clave"] for e in anon.json()["estrategias"]]
    assert claves == ["populares_en_tu_zona", "recomendados_para_vos", "porque_viste"]
    assert anon.json()["avisos"] == []
    primera = anon.json()["estrategias"][1]["recomendaciones"][0]
    assert primera["evento"]["id"] == "e-rock"  # anónimo: manda la popularidad
    assert (
        sesion.json()["estrategias"][1]["recomendaciones"][0]["evento"]["id"] == "e-jazz"
    )  # con sesión: tipo guardado
    assert sesion.json()["estrategias"][2]["recomendaciones"][0]["evento"]["id"] == "e-rock"


async def test_endpoint_token_de_servicio_es_anonimo_y_catalogo_caido_es_503(entorno_api):
    c, proveedor, ventas = entorno_api
    async with await _cliente(c) as cliente:
        servicio = await cliente.get(
            "/api/v1/recommendations",
            headers={
                "Authorization": f"Bearer {issue_service_token(KEYPAIR, 'recommendations', roles=['catalog:reader'])}"
            },
        )
        proveedor.falla = True
        caido = await cliente.get("/api/v1/recommendations")
    assert servicio.status_code == 200
    assert ventas.pedidos_historial == []  # el token de servicio no pide historial de nadie
    assert caido.status_code == 503
