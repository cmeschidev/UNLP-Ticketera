"""1.1: agregado `ClienteDeServicio`."""

from datetime import UTC, datetime, timedelta

import pytest

from identity.domain.cliente_servicio import ClienteDeServicio
from identity.domain.errors import DatoInvalido, RolInvalido

AHORA = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def crear(**kwargs) -> ClienteDeServicio:
    datos = {"client_id": "sales", "secret_hash": "h1", "roles": ["payments:client"], "ahora": AHORA} | kwargs
    return ClienteDeServicio.crear(**datos)


def test_creacion_valida():
    cliente = crear(roles=["payments:client", "catalog:reader"])

    assert cliente.client_id == "sales"
    assert cliente.roles == {"payments:client", "catalog:reader"}
    assert cliente.activo and cliente.creado_en == AHORA
    assert cliente.sub == "svc:sales"


@pytest.mark.parametrize("rol", ["admin", "event_owner", "customer"])
def test_rol_de_negocio_rechazado(rol):
    with pytest.raises(RolInvalido):
        crear(roles=["payments:client", rol])


@pytest.mark.parametrize("rol", ["payments", "Payments:Client", "payments:", ":client"])
def test_rol_mal_formado_rechazado(rol):
    with pytest.raises(RolInvalido):
        crear(roles=[rol])


@pytest.mark.parametrize("client_id", ["Sales", "sales_api", "", "svc:sales", "a" * 65, "sales "])
def test_client_id_invalido(client_id):
    with pytest.raises(DatoInvalido) as exc:
        crear(client_id=client_id)
    assert exc.value.campo == "client_id"


def test_reconfigurar_sin_cambios():
    cliente = crear()

    assert cliente.reconfigurar(roles=["payments:client"], secret_hash=None, ahora=AHORA + timedelta(days=1)) is False
    assert cliente.actualizado_en == AHORA


def test_reconfigurar_roles_y_secreto():
    cliente = crear()
    despues = AHORA + timedelta(days=1)

    assert cliente.reconfigurar(roles=["catalog:reader"], secret_hash="h2", ahora=despues) is True
    assert cliente.roles == {"catalog:reader"} and cliente.secret_hash == "h2" and cliente.actualizado_en == despues


def test_reconfigurar_reactiva():
    cliente = crear()
    cliente.desactivar(ahora=AHORA)

    assert cliente.reconfigurar(roles=["payments:client"], secret_hash=None, ahora=AHORA) is True
    assert cliente.activo


def test_desactivar_es_idempotente():
    cliente = crear()

    assert cliente.desactivar(ahora=AHORA) is True
    assert cliente.desactivar(ahora=AHORA) is False
    assert not cliente.activo
