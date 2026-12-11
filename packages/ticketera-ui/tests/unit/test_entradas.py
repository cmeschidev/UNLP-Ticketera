"""Reglas por combinación de roles: URL de inicio y entradas del menú, en orden y con su destino."""

import pytest

from ticketera_ui import MenuConfig, SesionMenu, entradas_menu, url_entrada, url_inicio
from ticketera_ui.entradas import url_login

CONFIG = MenuConfig.from_env({})
CON_MIS_EVENTOS = MenuConfig.from_env({"TICKETERA_MENU_MIS_EVENTOS": "true"})

ENTRADA = "http://localhost:3002/events"
ADMINISTRACION = "http://localhost:3001/admin/usuarios"
MIS_EVENTOS = "http://localhost:3002/owner/events"
MIS_ENTRADAS = "http://localhost:3003/mis-entradas"
SIN_PAGINA = ("catalog:admin", "sales:admin", "payments:admin", "notifications:admin", "dashboard:admin")

# --- URL de inicio ---------------------------------------------------------------------------------


def test_entrada_unica():
    assert url_entrada(CONFIG) == ENTRADA


@pytest.mark.parametrize(
    ("roles", "esperada"),
    [
        (("admin",), ADMINISTRACION),
        (("admin", "customer"), ADMINISTRACION),
        (("admin", "event_owner", "customer"), ADMINISTRACION),
        (("admin", "payments:admin"), ADMINISTRACION),
        (("identity:admin",), ADMINISTRACION),
        (("identity:admin", "customer"), ADMINISTRACION),
        (("identity:admin", "event_owner"), ADMINISTRACION),
        (("identity:admin", "payments:admin"), ADMINISTRACION),
        (("event_owner",), MIS_EVENTOS),
        (("event_owner", "customer"), MIS_EVENTOS),
        (("notifications:admin", "sales:admin", "event_owner"), MIS_EVENTOS),
        (("customer",), MIS_ENTRADAS),
        (("identity:role_manager", "customer"), MIS_ENTRADAS),
        (("notifications:send",), ENTRADA),
        ((), ENTRADA),
    ],
)
def test_url_inicio(roles, esperada):
    assert url_inicio(roles, CON_MIS_EVENTOS) == esperada


@pytest.mark.parametrize("rol", SIN_PAGINA)
@pytest.mark.parametrize(
    ("otros", "esperada"), [((), ENTRADA), (("customer",), MIS_ENTRADAS), (("event_owner",), MIS_EVENTOS)]
)
def test_url_inicio_de_un_servicio_sin_pagina_para_el_rol(rol, otros, esperada):
    assert url_inicio((rol, *otros), CON_MIS_EVENTOS) == esperada


def test_url_inicio_con_varios_servicios_sin_pagina():
    assert url_inicio(SIN_PAGINA, CON_MIS_EVENTOS) == ENTRADA


@pytest.mark.parametrize("roles", [("event_owner",), ("event_owner", "customer"), ("event_owner", "sales:admin")])
def test_url_inicio_del_owner_sin_su_pagina(roles):
    assert url_inicio(roles, CONFIG) == ENTRADA


@pytest.mark.parametrize(
    ("roles", "esperada"),
    [
        (("admin",), "https://cuentas.test/admin/usuarios"),
        (("event_owner",), "https://eventos.test/owner/events"),
        (("customer",), "https://ventas.test/mis-entradas"),
        ((), "https://eventos.test/events"),
    ],
)
def test_url_inicio_con_urls_configuradas(roles, esperada):
    config = MenuConfig.from_env(
        {
            "TICKETERA_IDENTITY_UI_URL": "https://cuentas.test",
            "TICKETERA_CATALOG_UI_URL": "https://eventos.test/",
            "TICKETERA_SALES_UI_URL": "https://ventas.test",
            "TICKETERA_MENU_MIS_EVENTOS": "true",
        }
    )
    assert url_inicio(roles, config) == esperada


# --- Menú ------------------------------------------------------------------------------------------


def etiquetas(secciones, nombre=None):
    return [e.etiqueta for s in secciones if nombre in (None, s.nombre) for e in s.entradas]


def destino(secciones, etiqueta):
    return next(e.href for s in secciones for e in s.entradas if e.etiqueta == etiqueta)


def menu(*roles, config=CONFIG):
    return entradas_menu(SesionMenu.de(True, roles), config)


def test_visitante_no_tiene_secciones():
    assert entradas_menu(SesionMenu(), CONFIG) == []


@pytest.mark.parametrize(
    "roles",
    [
        ("event_owner",),
        ("notifications:send",),
        ("sales:admin", "payments:admin", "notifications:admin"),
        (),
    ],
)
def test_sin_administrar_solo_perfil_y_cerrar_sesion(roles):
    s = menu(*roles)

    assert etiquetas(s) == ["Perfil", "Cerrar sesión"]
    assert destino(s, "Perfil") == "http://localhost:3001/cuenta"


def test_cliente_ve_mis_entradas():
    s = menu("customer")

    assert etiquetas(s) == ["Mis entradas", "Perfil", "Cerrar sesión"]
    assert destino(s, "Mis entradas") == MIS_ENTRADAS


@pytest.mark.parametrize("roles", [("event_owner",), ("event_owner", "sales:admin")])
def test_owner_ve_mis_eventos_si_la_pagina_esta_disponible(roles):
    s = menu(*roles, config=CON_MIS_EVENTOS)

    assert etiquetas(s) == ["Mis eventos", "Perfil", "Cerrar sesión"]
    assert destino(s, "Mis eventos") == MIS_EVENTOS


def test_admin_con_otros_roles():
    s = menu("admin", "event_owner", config=CON_MIS_EVENTOS)

    assert [x.nombre for x in s] == ["servicios", "propias", "cuenta"]
    assert etiquetas(s, "propias") == ["Mis eventos"] and etiquetas(s, "cuenta") == ["Perfil", "Cerrar sesión"]


@pytest.mark.parametrize("roles", [("admin",), ("event_owner",), ("admin", "event_owner")])
def test_sin_customer_no_ve_mis_entradas(roles):
    assert "Mis entradas" not in etiquetas(menu(*roles, config=CON_MIS_EVENTOS))


def test_mis_entradas_depende_solo_de_customer():
    """La exclusión de roles la garantiza identity: el menú no la repite."""
    assert "Mis entradas" in etiquetas(menu("customer", "catalog:admin"))


def test_administrador_de_un_servicio_que_es_cliente():
    s = menu("identity:admin", "customer")

    assert etiquetas(s) == ["Usuarios", "Mis entradas", "Perfil", "Cerrar sesión"]


@pytest.mark.parametrize("roles", [("admin",), ("customer",), ("event_owner", "customer"), ("sales:admin", "customer")])
def test_sin_reservas_ni_saldo_en_el_menu(roles):
    assert not {"Mis reservas", "Mi saldo"} & set(etiquetas(menu(*roles, config=CON_MIS_EVENTOS)))


def test_admin_ve_los_servicios_sin_ventas_ni_mailpit():
    s = menu("admin")
    servicios = next(x for x in s if x.nombre == "servicios")

    assert servicios.titulo == "Servicios"
    assert [(e.etiqueta, e.href) for e in servicios.entradas] == [
        ("Usuarios", ADMINISTRACION),
        ("Catálogo", ENTRADA),
        ("Pagos", "http://localhost:3004/simulador"),
        ("Notificaciones", "http://localhost:3005/envios"),
    ]
    assert not any("mailpit" in e.etiqueta.lower() or ":8025" in e.href for x in s for e in x.entradas)


def test_admin_con_dashboard_disponible():
    config = MenuConfig.from_env({"TICKETERA_MENU_DASHBOARD": "true"})

    assert etiquetas(menu("admin", config=config), "servicios")[-1] == "Dashboard"
    assert destino(menu("admin", config=config), "Dashboard") == "http://localhost:3006/"


@pytest.mark.parametrize(
    ("roles", "esperadas"),
    [
        (("identity:admin",), ["Usuarios"]),
        (("catalog:admin",), ["Catálogo"]),
        (("payments:admin", "identity:admin"), ["Usuarios"]),
        (("catalog:admin", "identity:admin"), ["Usuarios", "Catálogo"]),
        (("sales:admin",), []),
        (("payments:admin",), []),
        (("notifications:admin",), []),
        (("dashboard:admin",), []),
    ],
)
def test_administrador_de_un_servicio(roles, esperadas):
    assert etiquetas(menu(*roles), "servicios") == esperadas


def test_dashboard_para_su_administrador():
    config = MenuConfig.from_env({"TICKETERA_MENU_DASHBOARD": "true"})

    assert etiquetas(menu("dashboard:admin", config=config), "servicios") == ["Dashboard"]
    assert url_inicio(("dashboard:admin",), config) == ENTRADA


def test_cliente_no_ve_servicios():
    assert not [x for x in menu("customer") if x.nombre == "servicios"]


def test_orden_de_las_secciones():
    s = menu("admin", "event_owner", config=CON_MIS_EVENTOS)

    assert [x.nombre for x in s] == ["servicios", "propias", "cuenta"]
    assert [x.nombre for x in menu("admin", "event_owner")] == ["servicios", "cuenta"]


def test_entradas_sin_repetir_con_varios_roles():
    e = etiquetas(menu("admin", "event_owner", "customer", "identity:admin", config=CON_MIS_EVENTOS))
    assert len(e) == len(set(e))


def test_cerrar_sesion_es_un_post_a_identity():
    cerrar = next(e for x in menu("customer") for e in x.entradas if e.etiqueta == "Cerrar sesión")

    assert cerrar.es_logout
    assert cerrar.href == "http://localhost:8001/api/v1/auth/logout?next=http%3A%2F%2Flocalhost%3A3002%2Fevents"


def test_urls_configuradas():
    config = MenuConfig.from_env(
        {
            "TICKETERA_PAYMENTS_UI_URL": "https://pagos.ejemplo.test",
            "TICKETERA_SALES_UI_URL": "https://ventas.ejemplo.test",
        }
    )

    assert destino(menu("admin", config=config), "Pagos") == "https://pagos.ejemplo.test/simulador"
    assert destino(menu("customer", config=config), "Mis entradas") == "https://ventas.ejemplo.test/mis-entradas"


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


@pytest.mark.parametrize(
    "pagina",
    [
        ENTRADA,
        f"{ENTRADA}/",
        f"{ENTRADA}?page=2&orden=fecha",
        f"{ENTRADA}#evento-3",
        "http://localhost:3001/",
        "http://localhost:3002/",
        "http://localhost:3003",
        "http://localhost:3004/?auth_refreshed=1",
        "http://localhost:3005/",
    ],
)
def test_url_login_sin_next_desde_la_entrada_y_las_raices(pagina):
    assert url_login(CONFIG, pagina) == LOGIN


@pytest.mark.parametrize(
    ("pagina", "codificada"),
    [
        ("http://localhost:3003/events", "http%3A%2F%2Flocalhost%3A3003%2Fevents"),
        ("http://localhost:3002/events/e-1", "http%3A%2F%2Flocalhost%3A3002%2Fevents%2Fe-1"),
        ("http://localhost:3002/owner/events", "http%3A%2F%2Flocalhost%3A3002%2Fowner%2Fevents"),
        ("https://otro.test/", "https%3A%2F%2Fotro.test%2F"),
    ],
)
def test_url_login_con_next_desde_otras_paginas(pagina, codificada):
    assert url_login(CONFIG, pagina) == f"{LOGIN}?next={codificada}"


def test_url_login_desde_el_registro_conserva_el_next():
    pagina = f"http://localhost:3001/registro?next={EVENTO_CODIFICADO}"

    assert url_login(CONFIG, pagina) == f"{LOGIN}?next={EVENTO_CODIFICADO}"


def test_url_login_con_urls_configuradas_con_prefijo():
    config = MenuConfig.from_env({"TICKETERA_CATALOG_UI_URL": "https://tk.test/catalogo/"})

    for pagina in ("https://tk.test/catalogo/events?page=2", "https://tk.test/catalogo/", "https://tk.test/catalogo"):
        assert url_login(config, pagina) == LOGIN
    for pagina in ("https://tk.test/events", "https://tk.test/", ENTRADA):
        assert url_login(config, pagina).startswith(f"{LOGIN}?next=")
