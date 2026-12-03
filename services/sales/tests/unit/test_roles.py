"""Quién puede comprar en sales: `customer` sin `admin` ni `event_owner`."""

import pytest

from sales.presentation.roles import puede_comprar


@pytest.mark.parametrize(
    ("roles", "compra"),
    [
        (["customer"], True),
        (["customer", "catalog:admin"], True),  # los admin de un servicio sí compran
        (["admin"], False),
        (["admin", "customer"], False),
        (["event_owner"], False),
        (["event_owner", "customer"], False),
        (["admin", "event_owner", "customer"], False),
        ([], False),
    ],
)
def test_puede_comprar(roles, compra):
    assert puede_comprar(roles) is compra
