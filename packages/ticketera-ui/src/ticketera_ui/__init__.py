"""Menú de usuario y navegación compartidos por las interfaces Reflex de tiketeAR.

Cada servicio conserva su header: empieza con el logo y agrega el menú como último elemento:

    from ticketera_ui import logo_inicio, menu_usuario

    rx.el.header(logo_inicio(), links_propios, menu_usuario(), class_name="tk-encabezado")
"""

from ticketera_ui.componente import ETIQUETA_ICONO, ETIQUETA_LOGIN, menu_usuario
from ticketera_ui.config import MenuConfig, MenuConfigError
from ticketera_ui.entradas import (
    Entrada,
    Seccion,
    SesionMenu,
    entradas_menu,
    url_entrada,
    url_inicio,
    url_mis_entradas,
)
from ticketera_ui.estado import MenuUsuarioState, RaizState
from ticketera_ui.navegacion import ETIQUETA_LOGO, TEXTO_ENTRADA, logo_inicio, pagina_raiz

__all__ = [
    "ETIQUETA_ICONO",
    "ETIQUETA_LOGIN",
    "ETIQUETA_LOGO",
    "TEXTO_ENTRADA",
    "Entrada",
    "MenuConfig",
    "MenuConfigError",
    "MenuUsuarioState",
    "RaizState",
    "Seccion",
    "SesionMenu",
    "entradas_menu",
    "logo_inicio",
    "menu_usuario",
    "pagina_raiz",
    "url_entrada",
    "url_inicio",
    "url_mis_entradas",
]
