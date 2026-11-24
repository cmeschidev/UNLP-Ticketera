"""Menú de usuario compartido por las interfaces Reflex de tiketeAR.

Cada servicio conserva su header y agrega el menú como último elemento:

    from ticketera_ui import menu_usuario

    rx.el.header(logo, links_propios, menu_usuario(), class_name="tk-encabezado")
"""

from ticketera_ui.componente import ETIQUETA_ICONO, ETIQUETA_LOGIN, menu_usuario
from ticketera_ui.config import MenuConfig, MenuConfigError
from ticketera_ui.entradas import Entrada, Seccion, SesionMenu, entradas_menu
from ticketera_ui.estado import MenuUsuarioState

__all__ = [
    "ETIQUETA_ICONO",
    "ETIQUETA_LOGIN",
    "Entrada",
    "MenuConfig",
    "MenuConfigError",
    "MenuUsuarioState",
    "Seccion",
    "SesionMenu",
    "entradas_menu",
    "menu_usuario",
]
