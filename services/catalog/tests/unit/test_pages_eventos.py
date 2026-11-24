"""Página pública `/events`: estados, encabezado, cookies y render seguro (tarea 4.1)."""

import json
from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote

import pytest
import reflex as rx
from fakes import RepositorioEventosEnMemoria
from reflex.istate.data import ReflexURL

import catalog.catalog as app_module
import catalog.container as container_module
import ticketera_auth
from catalog.application.errors import CatalogoNoDisponible
from catalog.container import Container
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector
from catalog.presentation.pages.eventos import (
    MENSAJE_NO_DISPONIBLE,
    EventosState,
    _tarjeta,
    encabezado,
    encabezado_sesion,
    encabezado_visitante,
    eventos_page,
)
from catalog.settings import CatalogSettings
from ticketera_auth import KeysUnavailable, StaticKeyProvider, TokenSource, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-ui-eventos")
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
            CatalogSettings(),
            load_config({}),
            key_provider=key_provider or StaticKeyProvider(KEYPAIR.jwks),
        )
        if repositorio is not None:
            c.__dict__["repositorio_eventos"] = repositorio
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return c

    return _usar


def state(cookie=""):
    s = SimpleNamespace(estado="cargando", eventos=[], total=0, con_sesion=False)
    s.router = SimpleNamespace(
        headers=SimpleNamespace(cookie=cookie),
        url=ReflexURL("http://localhost:3002/events"),
    )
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
            Sector(id="s-1", nombre="Platea numerada", es_numerado=True, capacidad=100, precio=Decimal("100.00"))
        ],
    )


async def test_carga_con_eventos_y_llama_directamente_al_caso_de_uso(usar_container):
    repositorio = RepositorioEventosEnMemoria([evento(), evento("e-2", "Ópera", publicado=False)])
    usar_container(repositorio)
    s = state()

    assert await EventosState.on_load.fn(s) is None

    assert s.estado == "ok"
    assert s.total == 1
    assert repositorio.llamadas == [(1, 20)]
    assert s.eventos == [
        {
            "id": "e-1",
            "nombre": "Concierto de primavera",
            "fecha_inicio": "2026-12-15",
            "hora_inicio": "20:00:00",
            "lugar": "Teatro Argentino",
            "precio_desde": "100.00",
            "sectores": "Platea numerada: 100.00",
            "imagen": "/shared/eventos/concierto.svg",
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

    for texto in ("Eventos", "Fecha", "Hora", "Lugar", "Precio"):
        assert texto in render
    assert "RadixThemesText" in render
    assert "RadixThemesHeading" in render
    assert "tk-pagina" in render
    assert "tk-tarjeta" in render


def test_cuatro_estados_visibles_en_el_render(usar_container):
    usar_container()
    render = str(eventos_page())

    assert "RadixThemesSpinner" in render  # cargando
    assert "tk-tarjeta" in render  # con eventos
    assert "No hay eventos publicados" in render  # vacío
    assert jsx(MENSAJE_NO_DISPONIBLE) in render  # error genérico


def test_encabezado_visitante(usar_container):
    c = usar_container()
    render = str(encabezado_visitante())

    assert "Inicio" in render and "Registrarse" in render and "/login" in render
    assert f"{c.auth_config.identity_ui_url}/login" in render
    assert f"{c.auth_config.identity_ui_url}/registro" in render


def test_encabezado_con_sesion(usar_container):
    c = usar_container()
    render = str(encabezado_sesion())

    assert jsx("Cerrar sesión") in render
    assert f"{c.auth_config.identity_ui_url}/cuenta" in render

    logout = (
        f"{c.auth_config.identity_public_url}/api/v1/auth/logout"
        f"?next={quote(c.auth_config.identity_ui_url + '/login', safe='')}"
    )
    assert f'action:"{logout}"' in render
    assert 'method:"post"' in render


def test_encabezado_reutiliza_logo_y_clases(usar_container):
    usar_container()
    render = str(encabezado())

    assert "Inicio" in render and "/shared/brand/logo.svg" in render
    assert "tk-encabezado" in render and "tk-logo" in render and "tk-link" in render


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
    monkeypatch.setattr("catalog.presentation.pages.inicio.resolve_page_session", spy)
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

    tarjeta = _tarjeta(rx.Var.create(s.eventos[0]))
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
