"""Regla de permisos sobre roles: todas las combinaciones de actor, rol y cuenta."""

import pytest

from identity.domain.permisos import Actor, es_rol_de_administracion, puede_administrar_rol

YO, OTRA = "u-yo", "u-otra"
COMUNES = ["customer", "event_owner", "catalog:moderator", "payments:administrador"]
ADMINISTRACION = ["admin", "identity:admin", "payments:admin"]
CUENTAS = {
    "propia": (YO, {"customer", "identity:admin"}),
    "ajena": (OTRA, {"customer", "event_owner"}),
    "ajena_admin": (OTRA, {"customer", "admin"}),
    "ajena_identity_admin": (OTRA, {"identity:admin"}),
    "ajena_otro_admin": (OTRA, {"payments:admin"}),
}


@pytest.mark.parametrize("cuenta", CUENTAS)
@pytest.mark.parametrize("rol", COMUNES + ADMINISTRACION)
@pytest.mark.parametrize("roles", [{"admin"}, {"admin", "identity:admin"}], ids=["admin", "ambos"])
def test_admin_administra_todo(roles, rol, cuenta):
    assert puede_administrar_rol(Actor.de(YO, roles), rol, *CUENTAS[cuenta])


@pytest.mark.parametrize("cuenta", CUENTAS)
@pytest.mark.parametrize("rol", COMUNES + ADMINISTRACION)
@pytest.mark.parametrize("propio", ["", "customer", "event_owner", "payments:admin", "identity:role_manager"])
def test_sin_ser_administrador_de_identity_no_administra_nada(propio, rol, cuenta):
    assert not puede_administrar_rol(Actor.de(YO, {propio}), rol, *CUENTAS[cuenta])


@pytest.mark.parametrize("cuenta", CUENTAS)
@pytest.mark.parametrize("rol", ADMINISTRACION)
def test_identity_admin_no_toca_roles_de_administracion(rol, cuenta):
    assert not puede_administrar_rol(Actor.de(YO, {"identity:admin"}), rol, *CUENTAS[cuenta])


@pytest.mark.parametrize("rol", COMUNES)
@pytest.mark.parametrize(
    ("cuenta", "puede"),
    [
        ("propia", True),
        ("ajena", True),
        ("ajena_admin", False),
        ("ajena_identity_admin", False),
        ("ajena_otro_admin", True),
    ],
)
def test_identity_admin_con_roles_comunes(rol, cuenta, puede):
    assert puede_administrar_rol(Actor.de(YO, {"identity:admin"}), rol, *CUENTAS[cuenta]) is puede


def test_clasificacion_de_roles():
    assert all(es_rol_de_administracion(r) for r in ADMINISTRACION)
    assert not any(es_rol_de_administracion(r) for r in COMUNES)
