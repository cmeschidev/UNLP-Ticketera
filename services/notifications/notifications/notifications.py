"""App Reflex de notifications: interfaz en :3005 y API FastAPI montada en :8005."""

import reflex as rx

from notifications.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from notifications.presentation.api.app import create_app
from notifications.presentation.pages.envios import EnviosState, envios_page
from notifications.presentation.pages.inicio import InicioState, inicio_page
from ticketera_logging import configure_logging

configure_logging("notifications")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(inicio_page, route="/", title="Notificaciones | tiketeAR", on_load=InicioState.on_load)
app.add_page(envios_page, route="/envios", title="Envíos | Notificaciones | tiketeAR", on_load=EnviosState.on_load)
