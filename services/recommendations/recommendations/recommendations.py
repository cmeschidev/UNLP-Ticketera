"""App Reflex de recommendations: API FastAPI montada en :8006 (la interfaz llega en un incremento
siguiente; por ahora solo la página raíz compartida en :3006)."""

import reflex as rx

from recommendations.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from recommendations.presentation.api.app import create_app
from ticketera_logging import configure_logging
from ticketera_ui import RaizState, pagina_raiz

configure_logging("recommendations")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(pagina_raiz, route="/", title="tiketeAR", on_load=RaizState.on_load)
