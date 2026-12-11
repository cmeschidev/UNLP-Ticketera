"""Headers de sales: logo con link a la entrada, "Mis reservas" y, al final, el menú de usuario."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.container import Container
from sales.presentation.pages.compra import CompraState, compra_page
from sales.presentation.pages.entrada import EntradaState, entrada_page
from sales.presentation.pages.evento import EventoDisponibilidadState, _cargar_sesion_header, encabezado, evento_page
from sales.presentation.pages.mis_entradas import MisEntradasState, mis_entradas_page
from sales.presentation.pages.mis_reservas import MisReservasState, mis_reservas_page
from sales.presentation.pages.reserva import ReservaState, reserva_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token
from ticketera_ui import ETIQUETA_ICONO

PAGINAS = [evento_page, reserva_page, compra_page, mis_entradas_page, mis_reservas_page, entrada_page]
STATES = [EventoDisponibilidadState, ReservaState, CompraState, EntradaState, MisEntradasState, MisReservasState]


def header_de(pagina):
    """El header compilado de la página, sin el resto del contenido."""
    return str(pagina().children[0])


def test_customer_con_reservas_pendientes():
    render = str(encabezado(True, ["customer"], 2))

    assert "/shared/brand/logo.svg" in render and "tk-encabezado" in render
    assert "menu_usuario_state.entrada_url" in render
    assert f'"aria-label":"{ETIQUETA_ICONO}"' in render
    assert render.index("tk-logo") < render.index("Mis reservas") < render.index("tk-menu-usuario-raiz")


@pytest.mark.parametrize(
    "argumentos",
    [
        (),
        (True, ["customer"], 0),
        (True, ["admin"], 2),
        (True, ["event_owner"], 3),
        (True, ["admin", "event_owner"], 1),
    ],
)
def test_sin_reservas_solo_logo_y_menu(argumentos):
    render = str(encabezado(*argumentos))

    assert "Mis reservas" not in render
    assert "tk-logo" in render and "tk-menu-usuario-raiz" in render


@pytest.mark.parametrize("pagina", PAGINAS)
def test_header_de_cada_pagina(pagina):
    render = header_de(pagina)

    assert "menu_usuario_state.entrada_url" in render and "tk-menu-usuario-raiz" in render
    assert "Mis reservas" in render  # condicionado por el estado
    assert "Inicio" not in render and "Mis entradas" not in render


@pytest.mark.parametrize("state", STATES)
def test_los_states_no_guardan_siguiente_ni_tiene_entradas(state):
    assert "siguiente" not in state.base_vars and "tiene_entradas" not in state.base_vars


@pytest.mark.parametrize("pagina", PAGINAS)
def test_sin_links_de_sesion_propios(pagina):
    render = header_de(pagina)

    assert "Mi cuenta" not in render
    assert render.count("Iniciar sesi") == 2  # nombre y título del ícono del menú
    assert "Ingresar" not in render and "Registrarse" not in render


async def test_el_header_no_consulta_las_entradas(monkeypatch):
    keypair = generate_keypair("k-header")
    c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(keypair.jwks))
    usuario = uuid4()
    pedidos = []

    def listar(uid):
        pedidos.append(uid)
        return [SimpleNamespace(estado_efectivo=e) for e in ("PENDIENTE", "PROCESANDO_PAGO", "CONFIRMADA")]

    def prohibido():
        raise AssertionError("el header no consulta las entradas")

    c.listar_reservas_del_usuario = lambda: SimpleNamespace(ejecutar=listar)
    c.consultar_tickets = prohibido
    monkeypatch.setattr(container_module, "get_container", lambda: c)
    token = issue_token(keypair, sub=str(usuario), roles=["customer"])
    s = SimpleNamespace(
        router=SimpleNamespace(
            headers=SimpleNamespace(cookie=f"access_token={token}"), url=ReflexURL("http://localhost:3003/eventos/e-1")
        )
    )

    await _cargar_sesion_header(s)

    assert s.con_sesion and s.roles == ["customer"] and s.reservas_pendientes == 2 and pedidos == [usuario]
