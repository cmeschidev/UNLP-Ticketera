"""App Reflex de sales: interfaz en :3003 y API FastAPI montada en :8003."""

import reflex as rx

from ticketera_logging import configure_logging

from sales.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from sales.presentation.api.app import create_app
from sales.presentation.pages.evento import EventoDisponibilidadState, evento_page
from sales.presentation.pages.inicio import InicioState, inicio_page
from sales.presentation.pages.reserva import ReservaState, reserva_page

configure_logging("sales")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(inicio_page, route="/", title="Ventas | tiketeAR", on_load=InicioState.on_load)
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
