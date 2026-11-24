"""Regla del menú de usuario: qué entradas ve cada persona, en qué orden y adónde llevan.

Es una función pura (sin Reflex ni red) para poder probarla por combinación de roles.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import quote

from ticketera_ui.config import MenuConfig

ADMIN = "admin"
CUSTOMER = "customer"
EVENT_OWNER = "event_owner"


@dataclass(frozen=True)
class Entrada:
    etiqueta: str
    href: str = ""  # vacío: solo texto (la línea del email)
    es_logout: bool = False  # se dibuja como formulario nativo POST, no como link


@dataclass(frozen=True)
class Seccion:
    nombre: str  # usuario | rol | servicios | cuenta
    entradas: tuple[Entrada, ...]
    titulo: str = ""


@dataclass(frozen=True)
class SesionMenu:
    con_sesion: bool = False
    email: str = ""
    roles: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def de(cls, con_sesion: bool, email: str = "", roles: Iterable[str] = ()) -> "SesionMenu":
        return cls(con_sesion, email, frozenset(roles))


def url_logout(config: MenuConfig) -> str:
    destino = quote(config.ui("identity") + "/login", safe="")
    return f"{config.identity_api_url}/api/v1/auth/logout?next={destino}"


def url_login(config: MenuConfig) -> str:
    return f"{config.identity_api_url}/api/v1/auth/login/form"


def url_registro(config: MenuConfig) -> str:
    return config.ui("identity") + "/registro"


def _administra(roles: frozenset[str], servicio: str) -> bool:
    return ADMIN in roles or f"{servicio}:admin" in roles


def entradas_menu(sesion: SesionMenu, config: MenuConfig) -> list[Seccion]:
    """Secciones del menú con sesión; sin sesión no hay secciones (se muestra el login)."""
    if not sesion.con_sesion:
        return []
    roles = sesion.roles
    ui = config.ui
    secciones: list[Seccion] = []

    if sesion.email:
        secciones.append(Seccion("usuario", (Entrada(f"Sesión iniciada como {sesion.email}"),)))

    por_rol: list[Entrada] = []
    if CUSTOMER in roles:
        por_rol.append(Entrada("Mis entradas", ui("sales") + "/mis-entradas"))
    if EVENT_OWNER in roles:
        if config.mis_eventos_disponible:
            por_rol.append(Entrada("Mis eventos", ui("catalog") + "/owner/events"))
        por_rol.append(Entrada("Mi saldo", ui("payments") + "/owner/saldo"))
    if por_rol:
        secciones.append(Seccion("rol", tuple(por_rol)))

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
