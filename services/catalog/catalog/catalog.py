"""App Reflex de catalog: interfaz en :3002 y API FastAPI montada en :8002."""

import reflex as rx

from catalog.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from catalog.presentation.api.app import create_app
from catalog.presentation.pages.eventos import EventosState, eventos_page
from catalog.presentation.pages.inicio import InicioState, inicio_page
from catalog.presentation.pages.owner_events import (
    FormularioEventoState,
    MisEventosState,
    detalle_evento_page,
    mis_eventos_page,
    nuevo_evento_page,
)
from ticketera_logging import configure_logging

configure_logging("catalog")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(inicio_page, route="/", title="Catálogo de eventos | tiketeAR", on_load=InicioState.on_load)
app.add_page(eventos_page, route="/events", title="Eventos | tiketeAR", on_load=EventosState.on_load)
app.add_page(
    mis_eventos_page,
    route="/owner/events",
    title="Mis eventos | tiketeAR",
    on_load=MisEventosState.on_load,
)
# La ruta estática debe registrarse antes que la dinámica para que "/nuevo" no se tome como id.
app.add_page(
    nuevo_evento_page,
    route="/owner/events/nuevo",
    title="Nuevo evento | tiketeAR",
    on_load=FormularioEventoState.on_load_nuevo,
)
app.add_page(
    detalle_evento_page,
    route="/owner/events/[evento_id]",
    title="Detalle del evento | tiketeAR",
    on_load=FormularioEventoState.on_load_detalle,
)
