"""Autorización pura: el alcance global solo se deriva de un `admin` autenticado."""

import pytest

from catalog.application.alcance_owner import (
    alcance_para_gestion,
    exigir_event_owner,
    exigir_gestion,
    owner_id_para_alta,
    owner_id_para_listado,
)
from catalog.application.errors import SinPermiso
from ticketera_auth import Principal, PrincipalKind, TokenSource


def principal(user_id="u-1", roles=(), *, kind=PrincipalKind.USUARIO):
    return Principal(
        user_id=user_id,
        roles=frozenset(roles),
        jti="j-1",
        source=TokenSource.HEADER,
        kind=kind,
    )


@pytest.mark.parametrize("roles", [("admin",), ("admin", "event_owner"), ("customer", "admin")])
def test_admin_obtiene_alcance_global(roles):
    assert alcance_para_gestion(principal(roles=roles)) is None


@pytest.mark.parametrize("roles", [("event_owner",), ("event_owner", "customer")])
def test_owner_obtiene_solo_su_alcance(roles):
    assert alcance_para_gestion(principal("u-owner", roles)) == "u-owner"


def test_roles_de_servicio_no_habilitan_alcance_global():
    pseudo_admin = principal("svc:catalog", ("admin",), kind=PrincipalKind.SERVICIO)

    with pytest.raises(SinPermiso):
        alcance_para_gestion(pseudo_admin)


@pytest.mark.parametrize("roles", [("customer",), ("identity:admin",), ("identity:event_owner",), ()])
def test_roles_insuficientes_no_pueden_gestionar(roles):
    with pytest.raises(SinPermiso):
        exigir_gestion(principal(roles=roles))


def test_admin_sin_event_owner_no_puede_crear_ni_listar():
    admin = principal("u-admin", ("admin",))

    with pytest.raises(SinPermiso):
        exigir_event_owner(admin)
    with pytest.raises(SinPermiso):
        owner_id_para_alta(admin)
    with pytest.raises(SinPermiso):
        owner_id_para_listado(admin)


def test_admin_con_event_owner_lista_solo_sus_eventos():
    admin_owner = principal("u-admin-owner", ("admin", "event_owner"))

    assert alcance_para_gestion(admin_owner) is None
    assert owner_id_para_alta(admin_owner) == "u-admin-owner"
    assert owner_id_para_listado(admin_owner) == "u-admin-owner"


def test_identidad_vacia_no_produce_alcance():
    with pytest.raises(SinPermiso):
        owner_id_para_alta(principal("", ("event_owner",)))
