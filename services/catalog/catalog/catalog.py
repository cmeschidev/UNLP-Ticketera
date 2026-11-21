"""App Reflex de catalog: interfaz en :3002 y API FastAPI montada en :8002."""

import reflex as rx

from ticketera_logging import configure_logging

from catalog.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from catalog.presentation.api.app import create_app
from catalog.presentation.pages.inicio import InicioState, inicio_page

configure_logging("catalog")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
)
app.add_page(inicio_page, route="/", title="Catálogo de eventos | Ticketera", on_load=InicioState.on_load)
