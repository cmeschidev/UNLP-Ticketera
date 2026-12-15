"""Página pública `/events`: estados, encabezado, cookies y render seguro (tarea 4.1)."""

import json
from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import reflex as rx
from fakes import RepositorioEventosEnMemoria
from reflex.istate.data import ReflexURL

import catalog.catalog as app_module
import catalog.container as container_module
import ticketera_auth
from catalog.application.errors import CatalogoNoDisponible
from catalog.container import Container
from catalog.domain.evento import ZONA_REFERENCIA, Evento
from catalog.domain.sector import Sector
from catalog.presentation.pages.eventos import (
    MENSAJE_NO_DISPONIBLE,
    EventosState,
    boleto,
    encabezado,
    eventos_page,
)
from catalog.settings import CatalogSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, TokenSource, load_config
from ticketera_auth.testing import generate_keypair, issue_token
from ticketera_ui import ETIQUETA_ICONO

KEYPAIR = generate_keypair("k-ui-eventos")
HOY = datetime(2026, 12, 3, 12, 0, tzinfo=ZONA_REFERENCIA)  # jueves
NOMBRE_HOSTIL = "<script>alert(1)</script>"


def jsx(texto: str) -> str:
    """Representación literal de Reflex en JSX (los acentos se escapan como `\\uXXXX`)."""
    return json.dumps(texto, ensure_ascii=True)[1:-1]


def componentes(componente):
    """Recorre el árbol de componentes de Reflex desde la raíz."""
    yield componente
    for hijo in getattr(componente, "children", ()) or ():
        if hasattr(hijo, "children"):
            yield from componentes(hijo)


def valor_literal(var):
    """Valor de una Var construida desde un objeto literal (`rx.Var.create`)."""
    original = getattr(var, "_original", var)
    objeto = getattr(original, "_object", None)
    clave = getattr(original, "_key", None)
    valores = getattr(objeto, "_var_value", None)
    nombre = getattr(clave, "_var_value", None)
    return valores.get(nombre) if isinstance(valores, dict) and isinstance(nombre, str) else None


class SinClaves:
    async def get_key(self, kid):
        raise KeysUnavailable("identity no responde")


class ValidadorEspia:
    def __init__(self, real):
        self.real = real
        self.llamadas: list[tuple[str, TokenSource]] = []

    async def validate(self, token, source=TokenSource.HEADER):
        self.llamadas.append((token, source))
        return await self.real.validate(token, source)


@pytest.fixture
def usar_container(monkeypatch):
    def _usar(repositorio=None, key_provider=None):
        c = Container(
            CatalogSettings(cache_habilitada=False),
            load_config({}),
            key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks),
        )
        if repositorio is not None:
            c.__dict__["repositorio_eventos"] = repositorio
        c.__dict__["reloj"] = lambda: HOY
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return c

    return _usar


def state(cookie="", url="http://localhost:3002/events"):
    s = SimpleNamespace(
        estado="cargando",
        mensaje_busqueda="",
        q="",
        desde="",
        hasta="",
        con_busqueda=False,
        hero=[],
        fin_de_semana=[],
        semana=[],
        eventos=[],
        total=0,
        pagina=1,
        cargando_mas=False,
        con_sesion=False,
        roles=[],
        reservas_pendientes=0,
    )
    s.router = SimpleNamespace(headers=SimpleNamespace(cookie=cookie), url=ReflexURL(url))
    return s


def evento(evento_id="e-1", nombre="Concierto de primavera", publicado=True):
    return Evento(
        id=evento_id,
        nombre=nombre,
        descripcion=None,
        fecha_inicio=date(2026, 12, 15),
        hora_inicio=time(20, 0),
        lugar="Teatro Argentino",
        direccion=None,
        inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
        owner_id="o-1",
        publicado=publicado,
        sectores=[
            Sector(
                id="s-1",
                nombre="Platea numerada",
                es_numerado=True,
                capacidad=100,
                precio=Decimal("100.00"),
                asientos_por_fila=10,
            )
        ],
    )


async def test_carga_con_eventos_y_llama_directamente_al_caso_de_uso(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(), evento("e-2", "Ópera", publicado=False)])
    usar_container(repositorio)
    s = state()

    assert await EventosState.on_load.fn(s) is None

    assert s.estado == "ok"
    assert s.total == 1
    # próximos, fin de semana y semana: las tres con el caso de uso, sin HTTP interno
    assert repositorio.llamadas == [(1, 20), (1, 20), (1, 20)]
    assert s.eventos == [
        {
            "id": "e-1",
            "nombre": "Concierto de primavera",
            "lugar": "Teatro Argentino",
            "fecha_inicio": "2026-12-15",
            "dia": "15",
            "mes_anio": "DIC 2026",
            "fecha_larga": "mar 15 dic · 20:00",
            "hora": "20:00",
            "precio": "Desde $ 100",
            "clase_tipo": "tk-boleto--marca",
            "etiqueta_tipo": "",
            "poster": "/shared/eventos/poster-respaldo.svg",
            "hero": "/shared/eventos/hero-respaldo.svg",
            "con_hero": False,
            "ciudad": "",
            "provincia": "",
            "url": "http://localhost:3003/eventos/e-1",
        }
    ]


async def test_estado_vacio(usar_container):
    usar_container(RepositorioEventosEnMemoria())
    s = state()

    await EventosState.on_load.fn(s)

    assert s.estado == "vacio"
    assert s.eventos == []
    assert s.total == 0


@pytest.mark.parametrize(
    "error",
    [
        CatalogoNoDisponible(),
        RuntimeError("DSN=postgres://user:secret@db SELECT * FROM evento; password=hunter2"),
    ],
    ids=["catalogo_no_disponible", "fallo_inesperado"],
)
async def test_estado_error_no_filtra_detalles(usar_container, error):
    usar_container(RepositorioEventosEnMemoria(error=error))
    s = state()

    await EventosState.on_load.fn(s)

    assert s.estado == "no_disponible"
    assert s.eventos == []
    assert s.total == 0
    assert "secret" not in repr(s)
    assert "SELECT" not in repr(s)
    assert "hunter2" not in repr(s)
    assert jsx(MENSAJE_NO_DISPONIBLE) in str(eventos_page())


def test_etiquetas_y_tarjetas_usan_componentes_de_texto(usar_container):
    usar_container()
    render = str(eventos_page())

    for texto in ("Eventos", "Este fin de semana", "Esta semana", "Buscar", jsx("Ver más eventos")):
        assert texto in render, texto
    assert jsx("Próximos eventos") in render
    assert "RadixThemesText" in render
    assert "RadixThemesHeading" in render
    assert "tk-pagina" in render
    assert "tk-boleto" in render


def test_la_landing_va_sin_fondo_de_trama(usar_container):
    usar_container()
    render = str(eventos_page())

    assert 'className:"tk-pagina tk-pagina--landing"' in render


def test_cuatro_estados_visibles_en_el_render(usar_container):
    usar_container()
    render = str(eventos_page())

    assert "RadixThemesSpinner" in render  # cargando
    assert "tk-boleto" in render  # con eventos
    assert "No hay eventos publicados" in render  # vacío
    assert jsx(MENSAJE_NO_DISPONIBLE) in render  # error genérico
    assert jsx("Probá con menos palabras o sin las fechas.") in render  # sin resultados


def test_encabezado_con_logo_mis_reservas_y_menu(usar_container):
    usar_container()
    render = str(encabezado())

    assert "/shared/brand/logo.svg" in render and "menu_usuario_state.entrada_url" in render
    assert "tk-encabezado" in render and "tk-logo" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("tk-logo") < render.index("/mis-reservas") < render.index("tk-menu-usuario-raiz")
    for quitado in ("Inicio", "Mis entradas", "/mis-entradas", jsx("Configuración"), "/admin/usuarios"):
        assert quitado not in render, quitado


class SalesFalso:
    """Reemplaza a `httpx.AsyncClient`: registra las rutas pedidas a sales."""

    def __init__(self, reservas=(), error=None):
        self.reservas, self.error, self.rutas = list(reservas), error, []

    def __call__(self, **_):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def get(self, url, **_):
        if "/api/v1/recommendations" not in url and "/api/v1/preferencias" not in url and "/api/v1/vistas" not in url:
            self.rutas.append(url.split("/api/v1/", 1)[1])
        if self.error:
            raise self.error
        return SimpleNamespace(status_code=200, json=lambda: [{"estado": e} for e in self.reservas])


async def abrir(monkeypatch, sales, roles=("customer",), con_cookie=True):
    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", sales)
    cookie = f"access_token={issue_token(KEYPAIR, sub='u-1', roles=list(roles))}" if con_cookie else ""
    s = state(cookie=cookie)
    await EventosState.on_load.fn(s)
    return s, EventosState.computed_vars["mostrar_mis_reservas"]._fget(s)


@pytest.mark.parametrize(
    ("reservas", "visible"),
    [(["PENDIENTE", "CONFIRMADA"], True), (["PROCESANDO_PAGO"], True), (["CONFIRMADA"], False), ([], False)],
)
async def test_mis_reservas_de_un_cliente_sin_consultar_las_entradas(usar_container, monkeypatch, reservas, visible):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    sales = SalesFalso(reservas)

    _, mostrar = await abrir(monkeypatch, sales)

    assert mostrar is visible and sales.rutas == ["reservations/mine"]


async def test_sales_no_disponible_muestra_el_catalogo_sin_mis_reservas(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([evento()]))

    s, mostrar = await abrir(monkeypatch, SalesFalso(error=RuntimeError("sales caído")))

    assert s.estado == "ok" and s.con_sesion and mostrar is False


@pytest.mark.parametrize(("roles", "con_cookie"), [(("admin",), True), (("event_owner",), True), ((), False)])
async def test_sin_rol_de_cliente_no_se_consulta_a_sales(usar_container, monkeypatch, roles, con_cookie):
    usar_container(RepositorioEventosEnMemoria([evento()]))
    sales = SalesFalso(["PENDIENTE"])

    _, mostrar = await abrir(monkeypatch, sales, roles, con_cookie)

    assert mostrar is False and sales.rutas == []


def test_encabezado_de_la_landing_es_sticky(usar_container):
    usar_container()
    render = str(encabezado())
    assert "tk-encabezado--sticky" in render

    from pathlib import Path

    css = (Path(__file__).parents[4] / "assets" / "styles" / "ticketera.css").read_text(encoding="utf-8")
    regla = css.split(".tk-encabezado--sticky")[1].split("}")[0]
    assert "position: sticky" in regla and "top: 0" in regla and "z-index" in regla


def test_encabezado_sin_links_de_sesion_propios(usar_container):
    usar_container()
    render = str(eventos_page())

    assert "Mi cuenta" not in render
    assert render.count("Iniciar sesi") == 2  # nombre y título del ícono del menú
    assert jsx("Cerrar sesión") not in render  # el del menú llega con el estado, al montarse
    assert "Ingresar" not in render and "Registrarse" not in render


async def test_valida_la_cookie_con_el_validador_del_contenedor(usar_container):
    c = usar_container()
    espia = ValidadorEspia(c.validator)
    c.validator = espia
    token = issue_token(KEYPAIR, sub="u-1", roles=["customer"])
    s = state(cookie=f"theme=dark; access_token={token}")

    await EventosState.on_load.fn(s)

    assert espia.llamadas == [(token, TokenSource.COOKIE)]
    assert s.con_sesion is True


@pytest.mark.parametrize(
    "cookie",
    [
        "",
        "access_token=basura",
        f"access_token={issue_token(KEYPAIR, ttl_seconds=-120)}",
    ],
    ids=["sin_cookie", "token_invalido", "token_vencido"],
)
async def test_cookie_invalida_o_vencida_muestra_visitante(usar_container, cookie):
    usar_container()
    s = state(cookie=cookie)

    await EventosState.on_load.fn(s)

    assert s.con_sesion is False


async def test_identity_no_disponible_muestra_visitante(usar_container):
    usar_container(RepositorioEventosEnMemoria([evento()]), SinClaves())
    token = issue_token(KEYPAIR, sub="u-1", roles=["customer"])
    s = state(cookie=f"access_token={token}")

    await EventosState.on_load.fn(s)

    assert s.con_sesion is False
    assert s.estado == "ok"  # la página pública sigue mostrando el catálogo


async def test_no_llama_a_resolve_page_session_ni_redirige(usar_container, monkeypatch):
    usar_container()
    spy = Mock(side_effect=AssertionError("resolve_page_session no debe llamarse"))
    monkeypatch.setattr(ticketera_auth, "resolve_page_session", spy)
    s = state()

    assert await EventosState.on_load.fn(s) is None
    spy.assert_not_called()


async def test_xss_se_vincula_como_texto_y_no_como_html(usar_container):
    """Comprueba que el dato hostil se enlaza a un Heading/Text, no a un componente Html.

    El escape final en el DOM (y que el script no se ejecute) se verifica en el E2E de 5.1;
    este unitario comprueba la propiedad concreta de que Reflex recibe el valor como texto.
    """
    usar_container(RepositorioEventosEnMemoria([evento(nombre=NOMBRE_HOSTIL)]))
    s = state()

    await EventosState.on_load.fn(s)
    assert s.eventos[0]["nombre"] == NOMBRE_HOSTIL

    tarjeta = boleto(rx.Var.create(s.eventos[0]))
    consumidores = [
        nodo
        for nodo in componentes(tarjeta)
        if getattr(nodo, "tag", None) in {"Heading", "Text"}
        and any(valor_literal(hijo.contents) == NOMBRE_HOSTIL for hijo in nodo.children)
    ]
    assert consumidores, "el nombre hostil debe estar enlazado a un componente de texto"

    inseguros = [
        nodo
        for nodo in componentes(eventos_page())
        if type(nodo).__name__ == "Html" or "dangerouslySetInnerHTML" in str(nodo)
    ]
    assert not inseguros, "la página no debe usar renderizado HTML crudo"


def test_ruta_events_registrada_sin_tocar_la_raiz():
    rutas = set(app_module.app._page_routes)

    assert "events" in rutas
    assert "index" in rutas
