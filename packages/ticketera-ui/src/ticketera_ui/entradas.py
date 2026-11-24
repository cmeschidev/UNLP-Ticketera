"""Regla del menú de usuario: qué entradas ve cada persona, en qué orden y adónde llevan.

Es una función pura (sin Reflex ni red) para poder probarla por combinación de roles.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, quote, urlsplit

from ticketera_ui.config import MenuConfig

ADMIN = "admin"


@dataclass(frozen=True)
class Entrada:
    etiqueta: str
    href: str
    es_logout: bool = False  # se dibuja como formulario nativo POST, no como link


@dataclass(frozen=True)
class Seccion:
    nombre: str  # servicios | cuenta
    entradas: tuple[Entrada, ...]
    titulo: str = ""


@dataclass(frozen=True)
class SesionMenu:
    con_sesion: bool = False
    roles: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def de(cls, con_sesion: bool, roles: Iterable[str] = ()) -> "SesionMenu":
        return cls(con_sesion, frozenset(roles))


def url_logout(config: MenuConfig) -> str:
    destino = quote(config.ui("identity") + "/login", safe="")
    return f"{config.identity_api_url}/api/v1/auth/logout?next={destino}"


def url_login(config: MenuConfig, pagina: str = "") -> str:
    """Página de login de identity, con `next` para volver a `pagina` después de ingresar.

    Desde el propio login o el registro se conserva el `next` que ya traían: volver a esas páginas
    después de ingresar no tendría sentido. Sin `next`, identity decide el destino.
    """
    login = config.ui("identity") + "/login"
    destino = pagina
    if pagina.split("?", 1)[0].rstrip("/") in (login, config.ui("identity") + "/registro"):
        destino = parse_qs(urlsplit(pagina).query).get("next", [""])[0]
    return f"{login}?next={quote(destino, safe='')}" if destino else login


def _administra(roles: frozenset[str], servicio: str) -> bool:
    return ADMIN in roles or f"{servicio}:admin" in roles


def entradas_menu(sesion: SesionMenu, config: MenuConfig) -> list[Seccion]:
    """Secciones del menú con sesión; sin sesión no hay secciones (el ícono lleva al login).

    Solo perfil y cierre de sesión, más "Servicios" para administradores: los links propios de
    clientes y owners van en el header o las páginas de cada servicio.
    """
    if not sesion.con_sesion:
        return []
    roles = sesion.roles
    ui = config.ui
    secciones: list[Seccion] = []

    destinos = [
        ("identity", "Identity", "/admin/usuarios", True),
        ("catalog", "Catálogo", "/", True),
        ("sales", "Ventas", "/", True),
        ("payments", "Pagos", "/simulador", True),
        ("notifications", "Notificaciones", "/envios", True),
        ("dashboard", "Dashboard", "/", config.dashboard_disponible),
    ]
    servicios = tuple(
        Entrada(etiqueta, ui(servicio) + ruta)
        for servicio, etiqueta, ruta, disponible in destinos
        if disponible and _administra(roles, servicio)
    )
    if servicios:
        secciones.append(Seccion("servicios", servicios, titulo="Servicios"))

    secciones.append(
        Seccion(
            "cuenta",
            (
                Entrada("Perfil", ui("identity") + "/cuenta"),
                Entrada("Cerrar sesión", url_logout(config), es_logout=True),
            ),
        )
    )
    return secciones
