"""App Reflex de sales: interfaz en :3003 y API FastAPI montada en :8003."""

import reflex as rx

from ticketera_logging import configure_logging

from sales.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from sales.presentation.api.app import create_app
from sales.presentation.pages.inicio import InicioState, inicio_page

configure_logging("sales")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
)
app.add_page(inicio_page, route="/", title="Ventas | Ticketera", on_load=InicioState.on_load)
