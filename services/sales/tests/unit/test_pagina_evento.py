"""Página `/eventos/[evento_id]`: el State real (`Handler.fn`) sobre un objeto que imita al State."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from fabricas import config
from sales.container import Container
from sales.domain.inventario import InventarioDeEvento
from sales.domain.valores import EstadoAsiento, EstadoVenta
from sales.presentation.pages.evento import EventoDisponibilidadState, evento_id_de_url, evento_page
from sales.settings import SalesSettings
from ticketera_auth import load_config

UI = "http://localhost:3003"


def inventario(**cambios) -> InventarioDeEvento:
    return replace(InventarioDeEvento.desde_configuracion(config()), **cambios)


@pytest.fixture
def usar(monkeypatch):
    def _usar(evento: InventarioDeEvento | None = None, error: Exception | None = None):
        @contextmanager
        def lectura():
            if error:
                raise error
            yield SimpleNamespace(obtener=lambda eid: evento if evento and eid == evento.evento_id else None)

        c = Container(SalesSettings(), load_config({}))
        c.__dict__["lectura"] = lectura
        monkeypatch.setattr(container_module, "get_container", lambda: c)

    return _usar


def state(url: str):
    s = SimpleNamespace(estado="cargando", nombre="", fechas="", ventana="", aviso="", aviso_color="gray", sectores=[])
    s.router = SimpleNamespace(url=ReflexURL(url), headers=SimpleNamespace(cookie=""))
    return s


async def cargar(url: str):
    s = state(url)
    resultado = await EventoDisponibilidadState.on_load.fn(s)
    assert resultado is None  # nunca redirige (página pública, también sin sesión)
    return s


def test_la_pagina_se_construye():
    assert evento_page() is not None


@pytest.mark.parametrize(
    ("url", "esperado"),
    [
        (f"{UI}/eventos/101", 101),
        (f"{UI}/eventos/101/", 101),
        (f"{UI}/eventos/abc", None),
        (f"{UI}/eventos/0", None),
        (f"{UI}/eventos/-3", None),
        (f"{UI}/otra/101", None),
        (f"{UI}/eventos/{2**63}", None),
    ],
)
def test_evento_id_de_url(url, esperado):
    assert evento_id_de_url(url) == esperado


async def test_evento_a_la_venta(usar):
    inv = inventario()
    platea, campo = inv.sectores
    asientos = list(platea.asientos)
    asientos[3] = replace(asientos[3], estado=EstadoAsiento.RESERVADO)
    asientos[5] = replace(asientos[5], estado=EstadoAsiento.VENDIDO)
    inv = replace(
        inv,
        sectores=(
            replace(platea, asientos=tuple(asientos), cantidad_reservada=1, cantidad_vendida=1),
            replace(campo, cantidad_vendida=50),
        ),
    )
    usar(inv)
    s = await cargar(f"{UI}/eventos/101")

    assert s.estado == "ok" and s.nombre == "Recital X"
    assert (s.aviso, s.aviso_color) == ("A la venta", "green")
    assert "h" in s.fechas and s.ventana.startswith("Venta: del ")
    platea_v, campo_v = s.sectores
    assert (platea_v.nombre, platea_v.tipo, platea_v.precio, platea_v.numerado) == ("Platea", "Numerado", "$ 15.000,00", True)
    assert platea_v.disponibles == "8 disponibles de 10"
    assert [f.fila for f in platea_v.filas] == ["A", "B"]
    fila_a = platea_v.filas[0].asientos
    assert [a.numero for a in fila_a] == [1, 2, 3, 4, 5]
    assert (fila_a[3].estado, fila_a[3].simbolo, fila_a[3].etiqueta) == ("RESERVADO", "◐", "Fila A, asiento 4: Reservado")
    vendido = platea_v.filas[1].asientos[0]
    assert (vendido.estado, vendido.simbolo, vendido.etiqueta) == ("VENDIDO", "●", "Fila B, asiento 1: Vendido")
    assert fila_a[0].simbolo == "○" and fila_a[0].etiqueta.endswith("Disponible")
    assert (campo_v.tipo, campo_v.disponibles, campo_v.numerado, campo_v.filas) == ("General", "150 disponibles de 200", False, [])
    assert campo_v.porcentaje == 75


@pytest.mark.parametrize(
    ("estado", "aviso"),
    [
        (EstadoVenta.CANCELADO, "Evento cancelado"),
        (EstadoVenta.SUSPENDIDO, "Evento suspendido"),
        (EstadoVenta.PENDIENTE, "Ventas no habilitadas"),
    ],
)
async def test_evento_que_no_esta_a_la_venta(usar, estado, aviso):
    usar(inventario(estado=estado))
    s = await cargar(f"{UI}/eventos/101")
    assert s.estado == "ok" and s.aviso == aviso and len(s.sectores) == 2  # igual muestra la disponibilidad


async def test_ventas_no_iniciadas_y_cerradas(usar):
    from datetime import UTC, datetime

    from sales.domain.valores import VentanaDeVentas

    ahora = datetime.now(UTC)
    base = inventario()
    usar(replace(base, ventas=VentanaDeVentas(ahora + timedelta(days=1), base.inicia_en)))
    assert (await cargar(f"{UI}/eventos/101")).aviso == "Ventas no iniciadas"

    inicia = ahora - timedelta(hours=1)
    usar(replace(base, inicia_en=inicia, finaliza_en=inicia + timedelta(hours=3), ventas=VentanaDeVentas(inicia - timedelta(days=5), inicia)))
    assert (await cargar(f"{UI}/eventos/101")).aviso == "Ventas cerradas"


@pytest.mark.parametrize("url", [f"{UI}/eventos/999999", f"{UI}/eventos/abc"])
async def test_evento_inexistente(usar, url):
    usar(inventario())
    assert (await cargar(url)).estado == "no_encontrado"


async def test_base_caida_muestra_un_aviso(usar):
    usar(error=OSError("sin base"))
    assert (await cargar(f"{UI}/eventos/101")).estado == "error"


def test_sin_accion_de_reserva():
    """El árbol de la página no tiene botones, formularios ni manejadores de click."""
    import json

    def recorrer(componente):
        yield componente
        for hijo in getattr(componente, "children", []) or []:
            yield from recorrer(hijo)

    pagina = evento_page()
    nombres = {type(c).__name__.lower() for c in recorrer(pagina)}
    assert not any(n in nombres for n in ("button", "form", "iconbutton"))
    render = json.dumps(pagina.render(), default=str).lower()
    assert "reserv" not in render.replace("reservado", "")
    assert "on_click" not in render and "onclick" not in render
