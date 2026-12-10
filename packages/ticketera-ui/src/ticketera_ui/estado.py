"""Estado del menú de usuario: resuelve la sesión desde la cookie, sin redirigir.

El componente dispara `MenuUsuarioState.cargar` al montarse, así que ningún servicio tiene que
tocar sus `on_load`. Al navegador solo llegan si hay sesión, los roles, las URLs
de la entrada, login y logout y las entradas ya calculadas: nunca el token ni el valor de la cookie.
"""

from functools import lru_cache

import reflex as rx

from ticketera_auth import (
    ACCESS_TOKEN_COOKIE,
    JwksKeyProvider,
    Principal,
    TokenSource,
    TokenValidator,
    get_auth_config,
)
from ticketera_auth.validation import parse_cookie_header
from ticketera_logging import get_logger
from ticketera_ui.config import MenuConfig
from ticketera_ui.entradas import SesionMenu, entradas_menu, url_entrada, url_login, url_logout

log = get_logger("ticketera_ui.menu")


@lru_cache(maxsize=1)
def obtener_config() -> MenuConfig:
    return MenuConfig.from_env(auth=get_auth_config())


@lru_cache(maxsize=1)
def obtener_validador() -> TokenValidator:
    """Un validador por proceso, creado al primer uso (importar la app no consulta el JWKS)."""
    auth = get_auth_config()
    return TokenValidator(JwksKeyProvider.from_config(auth), issuer=auth.issuer)


def items_menu(sesion: SesionMenu, config: MenuConfig) -> list[dict[str, str]]:
    """Aplana las secciones en filas para dibujarlas con un solo `rx.foreach`.

    `tipo` es `titulo`, `link`, `logout` o `separador`.
    """
    filas: list[dict[str, str]] = []
    for i, seccion in enumerate(entradas_menu(sesion, config)):
        if i:
            filas.append({"tipo": "separador", "etiqueta": "", "href": ""})
        if seccion.titulo:
            filas.append({"tipo": "titulo", "etiqueta": seccion.titulo, "href": ""})
        for e in seccion.entradas:
            tipo = "logout" if e.es_logout else "link"
            filas.append({"tipo": tipo, "etiqueta": e.etiqueta, "href": e.href})
    return filas


async def resolver_sesion(cookie_header: str | None, validador: TokenValidator) -> SesionMenu:
    token = parse_cookie_header(cookie_header).get(ACCESS_TOKEN_COOKIE)
    if not token:
        return SesionMenu()
    try:
        resultado = await validador.validate(token, TokenSource.COOKIE)
    except Exception as exc:  # noqa: BLE001 - el menú nunca rompe la página: queda como visitante
        log.warning("menu_sesion_no_resuelta", error_type=type(exc).__name__)
        return SesionMenu()
    if not isinstance(resultado, Principal) or resultado.is_service:
        return SesionMenu()
    return SesionMenu.de(True, resultado.roles)


class MenuUsuarioState(rx.State):
    con_sesion: bool = False
    roles: list[str] = []
    # Por defecto, las URLs de la configuración al compilar: el logo, el ícono (login sin `next`) y el
    # cierre de sesión sirven aunque `cargar` no llegue a correr.
    entrada_url: str = url_entrada(MenuConfig.from_env())
    login_url: str = url_login(MenuConfig.from_env())
    logout_action: str = url_logout(MenuConfig.from_env())
    items: list[dict[str, str]] = []

    @rx.event
    async def cargar(self):
        config = obtener_config()
        sesion = await resolver_sesion(self.router.headers.cookie, obtener_validador())
        self.con_sesion = sesion.con_sesion
        self.roles = sorted(sesion.roles)
        self.entrada_url = url_entrada(config)
        self.login_url = url_login(config, str(self.router.url))
        self.logout_action = url_logout(config)
        self.items = items_menu(sesion, config)


class RaizState(rx.State):
    """`/` de cada interfaz: lleva a la entrada sin mirar la sesión ni consultar a identity."""

    @rx.event
    def on_load(self):
        return rx.redirect(url_entrada(obtener_config()))
