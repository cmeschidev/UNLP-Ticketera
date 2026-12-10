"""App Reflex de notifications: interfaz en :3005 y API FastAPI montada en :8005."""

import reflex as rx

from notifications.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from notifications.presentation.api.app import create_app
from notifications.presentation.pages.envios import EnviosState, envios_page
from notifications.presentation.pages.fake_sms import FakeSmsState, fake_sms_page
from notifications.presentation.pages.plantillas import (
    EditorPlantillaState,
    PlantillasState,
    editor_page,
    plantillas_page,
)
from notifications.settings import load_settings
from ticketera_logging import configure_logging
from ticketera_ui import RaizState, pagina_raiz

configure_logging("notifications")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(pagina_raiz, route="/", title="tiketeAR", on_load=RaizState.on_load)
app.add_page(envios_page, route="/envios", title="Envíos | Notificaciones | tiketeAR", on_load=EnviosState.on_load)
app.add_page(
    plantillas_page,
    route="/plantillas",
    title="Plantillas | Notificaciones | tiketeAR",
    on_load=PlantillasState.on_load,
)
app.add_page(
    editor_page,
    route="/plantillas/nueva",
    title="Nueva plantilla | Notificaciones | tiketeAR",
    on_load=EditorPlantillaState.on_load,
)
app.add_page(
    editor_page,
    route="/plantillas/[nombre]",
    title="Plantilla | Notificaciones | tiketeAR",
    on_load=EditorPlantillaState.on_load,
)
if load_settings().sms_simulador:
    app.add_page(fake_sms_page, route="/fake-sms", title="Bandeja SMS | tiketeAR", on_load=FakeSmsState.on_load)
