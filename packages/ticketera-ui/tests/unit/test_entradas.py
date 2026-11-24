"""Regla del menú: qué ve cada combinación de roles, en qué orden y adónde lleva."""

from ticketera_ui import MenuConfig, SesionMenu, entradas_menu

CONFIG = MenuConfig.from_env({})


def etiquetas(secciones, nombre=None):
    return [e.etiqueta for s in secciones if nombre in (None, s.nombre) for e in s.entradas]


def destino(secciones, etiqueta):
    return next(e.href for s in secciones for e in s.entradas if e.etiqueta == etiqueta)


def menu(*roles, email="u@ticketera.local", config=CONFIG):
    return entradas_menu(SesionMenu.de(True, email, roles), config)


def test_visitante_no_tiene_secciones():
    assert entradas_menu(SesionMenu(), CONFIG) == []


def test_cliente():
    s = menu("customer", email="cliente@ticketera.local")

    assert etiquetas(s) == ["Sesión iniciada como cliente@ticketera.local", "Mis entradas", "Perfil", "Cerrar sesión"]
    assert destino(s, "Mis entradas") == "http://localhost:3003/mis-entradas"
    assert destino(s, "Perfil") == "http://localhost:3001/cuenta"


def test_event_owner_sin_gestion_de_eventos_disponible():
    s = menu("event_owner", "customer")

    assert etiquetas(s, "rol") == ["Mis entradas", "Mi saldo"]
    assert destino(s, "Mi saldo") == "http://localhost:3004/owner/saldo"


def test_event_owner_con_gestion_de_eventos_disponible():
    config = MenuConfig.from_env({"TICKETERA_MENU_MIS_EVENTOS": "true"})
    s = menu("event_owner", "customer", config=config)

    assert etiquetas(s, "rol") == ["Mis entradas", "Mis eventos", "Mi saldo"]
    assert destino(s, "Mis eventos") == "http://localhost:3002/owner/events"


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


def test_usuario_sin_roles_de_negocio():
    assert etiquetas(menu("notifications:send")) == [
        "Sesión iniciada como u@ticketera.local",
        "Perfil",
        "Cerrar sesión",
    ]


def test_sin_email_se_omite_la_linea():
    s = menu("customer", email="")

    assert [x.nombre for x in s] == ["rol", "cuenta"]


def test_orden_de_las_secciones():
    assert [x.nombre for x in menu("admin", "event_owner")] == ["usuario", "rol", "servicios", "cuenta"]


def test_entradas_sin_repetir_con_varios_roles():
    e = etiquetas(menu("admin", "event_owner", "customer", "sales:admin"))
    assert len(e) == len(set(e))


def test_cerrar_sesion_es_un_post_a_identity():
    cerrar = next(e for x in menu("customer") for e in x.entradas if e.etiqueta == "Cerrar sesión")

    assert cerrar.es_logout
    assert cerrar.href == "http://localhost:8001/api/v1/auth/logout?next=http%3A%2F%2Flocalhost%3A3001%2Flogin"


def test_urls_configuradas():
    config = MenuConfig.from_env({"TICKETERA_SALES_UI_URL": "https://ventas.ejemplo.test"})

    assert destino(menu("customer", config=config), "Mis entradas") == "https://ventas.ejemplo.test/mis-entradas"
