"""App Reflex del dashboard: interfaz en :3007 y API FastAPI montada en :8007."""

import reflex as rx

from dashboard.presentation.api.app import create_app
from dashboard.presentation.pages.panel import PanelState, panel_page
from ticketera_logging import configure_logging

configure_logging("dashboard")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(panel_page, route="/", title="Estado del sistema | tiketeAR", on_load=PanelState.on_load)
