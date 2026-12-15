"""App Reflex de identity: interfaz en :3001 y API FastAPI montada en :8001."""

import reflex as rx

from identity.infrastructure import models  # noqa: F401  (tablas para reflex db makemigrations)
from identity.presentation.api.app import create_app
from identity.presentation.pages.admin_estado import AdminEstadoState, admin_estado_page
from identity.presentation.pages.admin_solicitudes import AdminSolicitudesState, admin_solicitudes_page
from identity.presentation.pages.admin_usuarios import AdminUsuariosState, admin_usuarios_page
from identity.presentation.pages.cuenta import CuentaState, cuenta_page
from identity.presentation.pages.login import LoginState, login_page
from identity.presentation.pages.recuperacion import recuperar_page, restablecer_page
from identity.presentation.pages.registro import registro_page
from ticketera_logging import configure_logging
from ticketera_ui import RaizState, pagina_raiz

configure_logging("identity")

app = rx.App(
    api_transformer=create_app(),
    stylesheets=["/shared/styles/ticketera.css"],
    head_components=[rx.el.link(rel="icon", href="/shared/brand/favicon.svg", type="image/svg+xml")],
    theme=rx.theme(appearance="dark", accent_color="blue", gray_color="slate"),
)
app.add_page(pagina_raiz, route="/", title="tiketeAR", on_load=RaizState.on_load)
app.add_page(login_page, route="/login", title="Iniciar sesión | tiketeAR", on_load=LoginState.on_load)
app.add_page(registro_page, route="/registro", title="Crear cuenta | tiketeAR")
app.add_page(recuperar_page, route="/recuperar", title="Recuperar contraseña | tiketeAR")
app.add_page(restablecer_page, route="/restablecer", title="Restablecer contraseña | tiketeAR")
app.add_page(cuenta_page, route="/cuenta", title="Mi cuenta | tiketeAR", on_load=CuentaState.on_load)
app.add_page(
    admin_usuarios_page, route="/admin/usuarios", title="Usuarios | tiketeAR", on_load=AdminUsuariosState.on_load
)
app.add_page(
    admin_solicitudes_page,
    route="/admin/solicitudes",
    title="Solicitudes de roles | tiketeAR",
    on_load=AdminSolicitudesState.on_load,
)
app.add_page(
    admin_estado_page, route="/admin/estado", title="Estado de identity | tiketeAR", on_load=AdminEstadoState.on_load
)
