"""App Reflex de sales: interfaz en :3003 y API FastAPI montada en :8003."""

import reflex as rx

from sales.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from sales.presentation.api.app import create_app
from sales.presentation.pages.compra import CompraState, compra_page
from sales.presentation.pages.entrada import EntradaState, entrada_page
from sales.presentation.pages.evento import EventoDisponibilidadState, evento_page
from sales.presentation.pages.mi_compra import MiCompraState, mi_compra_page
from sales.presentation.pages.mis_entradas import MisEntradasState, mis_entradas_page
from sales.presentation.pages.mis_reservas import MisReservasState, mis_reservas_page
from sales.presentation.pages.reserva import ReservaState, reserva_page
from ticketera_logging import configure_logging
from ticketera_ui import RaizState, pagina_raiz

configure_logging("sales")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(pagina_raiz, route="/", title="tiketeAR", on_load=RaizState.on_load)
app.add_page(
    evento_page,
    route="/eventos/[evento_id]",
    title="Evento | tiketeAR",
    on_load=EventoDisponibilidadState.on_load,
)
app.add_page(
    reserva_page,
    route="/reservas/[reserva_id]",
    title="Reserva | tiketeAR",
    on_load=ReservaState.on_load,
)
app.add_page(
    compra_page,
    route="/compra/[orden_id]",
    title="Compra | tiketeAR",
    on_load=CompraState.on_load,
)
app.add_page(
    mi_compra_page,
    route="/mi-compra",
    title="Ver mi compra | tiketeAR",
    on_load=MiCompraState.on_load,
)
app.add_page(
    mis_entradas_page,
    route="/mis-entradas",
    title="Mis entradas | tiketeAR",
    on_load=MisEntradasState.on_load,
)
app.add_page(
    mis_reservas_page,
    route="/mis-reservas",
    title="Mis reservas | tiketeAR",
    on_load=MisReservasState.on_load,
)
app.add_page(
    entrada_page,
    route="/entradas",
    title="Entrada | tiketeAR",
    on_load=EntradaState.on_load,
)
