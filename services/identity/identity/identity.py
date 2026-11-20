"""App Reflex de identity: interfaz en :3001 y API FastAPI montada en :8001."""

import reflex as rx

from ticketera_logging import configure_logging

from identity.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from identity.presentation.api.app import create_app
from identity.presentation.pages.admin_usuarios import AdminUsuariosState, admin_usuarios_page
from identity.presentation.pages.cuenta import CuentaState, IndexState, cuenta_page, index_page
from identity.presentation.pages.login import login_page
from identity.presentation.pages.registro import registro_page

configure_logging("identity")

app = rx.App(api_transformer=create_app())
app.add_page(index_page, route="/", title="Ticketera", on_load=IndexState.on_load)
app.add_page(login_page, route="/login", title="Iniciar sesión | Ticketera")
app.add_page(registro_page, route="/registro", title="Crear cuenta | Ticketera")
app.add_page(cuenta_page, route="/cuenta", title="Mi cuenta | Ticketera", on_load=CuentaState.on_load)
app.add_page(
    admin_usuarios_page, route="/admin/usuarios", title="Usuarios | Ticketera", on_load=AdminUsuariosState.on_load
)
