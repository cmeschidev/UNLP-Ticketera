"""Reglas de navegación por rol: la URL de inicio de cada persona y las entradas de su menú.

Son funciones puras (sin Reflex ni red) para poder probarlas por combinación de roles. El menú y la URL
de inicio comparten la tabla de páginas de administración, así no se contradicen.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, quote, urlsplit

from ticketera_ui.config import MenuConfig

ADMIN = "admin"
EVENT_OWNER = "event_owner"
CUSTOMER = "customer"

RUTA_ENTRADA = "/events"
RUTA_MIS_EVENTOS = "/owner/events"
RUTA_MIS_ENTRADAS = "/mis-entradas"


@dataclass(frozen=True)
class PaginaAdministracion:
    """Página de "Servicios": quién la ve y para quién es además la URL de inicio."""

    servicio: str
    etiqueta: str
    ruta: str
    roles: frozenset[str]
    inicio_de: frozenset[str] = frozenset()


# En el orden del menú. `/simulador` y `/envios` solo aceptan `admin`; sales no tiene página todavía.
PAGINAS_ADMINISTRACION = (
    PaginaAdministracion(
        "identity",
        "Usuarios",
        "/admin/usuarios",
        roles=frozenset({ADMIN, "identity:admin"}),
        inicio_de=frozenset({ADMIN, "identity:admin"}),
    ),
    PaginaAdministracion("catalog", "Catálogo", RUTA_ENTRADA, roles=frozenset({ADMIN, "catalog:admin"})),
    PaginaAdministracion("payments", "Pagos", "/simulador", roles=frozenset({ADMIN})),
    PaginaAdministracion("notifications", "Notificaciones", "/envios", roles=frozenset({ADMIN})),
    PaginaAdministracion("dashboard", "Dashboard", "/", roles=frozenset({ADMIN, "dashboard:admin"})),
)


@dataclass(frozen=True)
class Entrada:
    etiqueta: str
    href: str
    es_logout: bool = False  # se dibuja como formulario nativo POST, no como link


@dataclass(frozen=True)
class Seccion:
    nombre: str  # servicios | propias | cuenta
    entradas: tuple[Entrada, ...]
    titulo: str = ""


@dataclass(frozen=True)
class SesionMenu:
    con_sesion: bool = False
    roles: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def de(cls, con_sesion: bool, roles: Iterable[str] = ()) -> "SesionMenu":
        return cls(con_sesion, frozenset(roles))


def url_entrada(config: MenuConfig) -> str:
    """Entrada única a tiketeAR: el catálogo de eventos."""
    return config.ui("catalog") + RUTA_ENTRADA


def url_mis_entradas(config: MenuConfig) -> str:
    return config.ui("sales") + RUTA_MIS_ENTRADAS


def url_inicio(roles: Iterable[str], config: MenuConfig) -> str:
    """Página a la que llega cada persona al iniciar sesión sin un destino propio."""
    roles = frozenset(roles)
    for pagina in PAGINAS_ADMINISTRACION:
        if pagina.inicio_de & roles:
            return config.ui(pagina.servicio) + pagina.ruta
    if EVENT_OWNER in roles:
        # Sin su página disponible va a la entrada aunque también sea cliente: no compra entradas.
        return config.ui("catalog") + RUTA_MIS_EVENTOS if config.mis_eventos_disponible else url_entrada(config)
    if CUSTOMER in roles:
        return url_mis_entradas(config)
    return url_entrada(config)


def url_logout(config: MenuConfig) -> str:
    return f"{config.identity_api_url}/api/v1/auth/logout?next={quote(url_entrada(config), safe='')}"


def _sin_destino(config: MenuConfig, direccion: str) -> bool:
    """La entrada y la `/` de cada interfaz no son un destino: desde ahí se va a la URL de inicio."""
    return direccion == url_entrada(config) or direccion in config.ui_urls.values()


def url_login(config: MenuConfig, pagina: str = "") -> str:
    """Página de login de identity, con `next` para volver a `pagina` después de ingresar.

    Desde el propio login o el registro se conserva el `next` que ya traían: volver a esas páginas
    después de ingresar no tendría sentido. Sin `next`, identity decide el destino.
    """
    login = config.ui("identity") + "/login"
    destino = pagina
    direccion = pagina.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if direccion in (login, config.ui("identity") + "/registro"):
        destino = parse_qs(urlsplit(pagina).query).get("next", [""])[0]
    elif _sin_destino(config, direccion):
        destino = ""
    return f"{login}?next={quote(destino, safe='')}" if destino else login


def _disponible(pagina: PaginaAdministracion, config: MenuConfig) -> bool:
    return pagina.servicio != "dashboard" or config.dashboard_disponible


def entradas_menu(sesion: SesionMenu, config: MenuConfig) -> list[Seccion]:
    """Secciones del menú con sesión; sin sesión no hay secciones (el ícono lleva al login).

    "Servicios" para administradores, la página propia de owners y clientes, perfil y cierre de sesión.
    """
    if not sesion.con_sesion:
        return []
    roles = sesion.roles
    secciones: list[Seccion] = []

    servicios = tuple(
        Entrada(p.etiqueta, config.ui(p.servicio) + p.ruta)
        for p in PAGINAS_ADMINISTRACION
        if p.roles & roles and _disponible(p, config)
    )
    if servicios:
        secciones.append(Seccion("servicios", servicios, titulo="Servicios"))

    propias: list[Entrada] = []
    if EVENT_OWNER in roles and config.mis_eventos_disponible:
        propias.append(Entrada("Mis eventos", config.ui("catalog") + RUTA_MIS_EVENTOS))
    # admin y event_owner nunca tienen customer: lo garantiza identity (roles excluyentes)
    if CUSTOMER in roles:
        propias.append(Entrada("Mis entradas", url_mis_entradas(config)))
    if propias:
        secciones.append(Seccion("propias", tuple(propias)))

    secciones.append(
        Seccion(
            "cuenta",
            (
                Entrada("Perfil", config.ui("identity") + "/cuenta"),
                Entrada("Cerrar sesión", url_logout(config), es_logout=True),
            ),
        )
    )
    return secciones
