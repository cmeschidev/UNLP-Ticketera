"""App Reflex de payments: interfaz en :3004 y API FastAPI montada en :8004."""

import reflex as rx

from ticketera_logging import configure_logging

from payments.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from payments.presentation.api.app import create_app
from payments.presentation.pages.inicio import InicioState, inicio_page

configure_logging("payments")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
)
app.add_page(inicio_page, route="/", title="Pagos | Ticketera", on_load=InicioState.on_load)
