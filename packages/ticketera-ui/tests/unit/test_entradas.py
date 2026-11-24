"""Regla del menú: qué ve cada combinación de roles, en qué orden y adónde lleva."""

import pytest

from ticketera_ui import MenuConfig, SesionMenu, entradas_menu
from ticketera_ui.entradas import url_login

CONFIG = MenuConfig.from_env({})


def etiquetas(secciones, nombre=None):
    return [e.etiqueta for s in secciones if nombre in (None, s.nombre) for e in s.entradas]


def destino(secciones, etiqueta):
    return next(e.href for s in secciones for e in s.entradas if e.etiqueta == etiqueta)


def menu(*roles, config=CONFIG):
    return entradas_menu(SesionMenu.de(True, roles), config)


def test_visitante_no_tiene_secciones():
    assert entradas_menu(SesionMenu(), CONFIG) == []


@pytest.mark.parametrize(
    "roles", [("customer",), ("event_owner",), ("event_owner", "customer"), ("notifications:send",), ()]
)
def test_sin_administrar_solo_perfil_y_cerrar_sesion(roles):
    s = menu(*roles)

    assert etiquetas(s) == ["Perfil", "Cerrar sesión"]
    assert destino(s, "Perfil") == "http://localhost:3001/cuenta"


def test_admin_con_otros_roles_no_suma_entradas():
    assert etiquetas(menu("admin", "event_owner", "customer")) == etiquetas(menu("admin"))


def test_admin_ve_todos_los_servicios_sin_mailpit():
    s = menu("admin")
    servicios = next(x for x in s if x.nombre == "servicios")

    assert servicios.titulo == "Servicios"
    assert etiquetas(s, "servicios") == ["Identity", "Catálogo", "Ventas", "Pagos", "Notificaciones"]
    assert {e.href for e in servicios.entradas} == {
        "http://localhost:3001/admin/usuarios",
        "http://localhost:3002/",
        "http://localhost:3003/",
        "http://localhost:3004/simulador",
        "http://localhost:3005/envios",
    }
    assert not any("mailpit" in e.etiqueta.lower() or ":8025" in e.href for x in s for e in x.entradas)


def test_admin_con_dashboard_disponible():
    config = MenuConfig.from_env({"TICKETERA_MENU_DASHBOARD": "true"})

    assert etiquetas(menu("admin", config=config), "servicios")[-1] == "Dashboard"
    assert destino(menu("admin", config=config), "Dashboard") == "http://localhost:3006/"


def test_administrador_de_un_solo_servicio():
    assert etiquetas(menu("sales:admin"), "servicios") == ["Ventas"]


def test_administrador_de_dos_servicios():
    assert etiquetas(menu("payments:admin", "identity:admin"), "servicios") == ["Identity", "Pagos"]


def test_cliente_no_ve_servicios():
    assert not [x for x in menu("customer") if x.nombre == "servicios"]


def test_orden_de_las_secciones():
    assert [x.nombre for x in menu("admin", "event_owner")] == ["servicios", "cuenta"]


def test_entradas_sin_repetir_con_varios_roles():
    e = etiquetas(menu("admin", "event_owner", "customer", "sales:admin"))
    assert len(e) == len(set(e))


def test_cerrar_sesion_es_un_post_a_identity():
    cerrar = next(e for x in menu("customer") for e in x.entradas if e.etiqueta == "Cerrar sesión")

    assert cerrar.es_logout
    assert cerrar.href == "http://localhost:8001/api/v1/auth/logout?next=http%3A%2F%2Flocalhost%3A3001%2Flogin"


def test_urls_configuradas():
    config = MenuConfig.from_env({"TICKETERA_SALES_UI_URL": "https://ventas.ejemplo.test"})

    assert destino(menu("admin", config=config), "Ventas") == "https://ventas.ejemplo.test/"


LOGIN = "http://localhost:3001/login"
EVENTO = "http://localhost:3003/eventos/e-1?x=1&y=2"
EVENTO_CODIFICADO = "http%3A%2F%2Flocalhost%3A3003%2Feventos%2Fe-1%3Fx%3D1%26y%3D2"


@pytest.mark.parametrize(
    ("pagina", "esperada"),
    [
        (EVENTO, f"{LOGIN}?next={EVENTO_CODIFICADO}"),
        ("", LOGIN),
        (LOGIN, LOGIN),
        (f"{LOGIN}/", LOGIN),
        (f"{LOGIN}?error=credenciales&next={EVENTO_CODIFICADO}", f"{LOGIN}?next={EVENTO_CODIFICADO}"),
        ("http://localhost:3001/registro", LOGIN),
        ("http://localhost:3002/login", f"{LOGIN}?next=http%3A%2F%2Flocalhost%3A3002%2Flogin"),
    ],
)
def test_url_login_vuelve_a_la_pagina_salvo_desde_el_login_o_el_registro(pagina, esperada):
    assert url_login(CONFIG, pagina) == esperada
