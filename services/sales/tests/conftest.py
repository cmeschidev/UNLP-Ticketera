"""Hace importable `fabricas` (datos de prueba compartidos) desde unit/ e integration/.

Los tests unitarios no tienen Redis: ahí el contenedor arma la caché de la disponibilidad como
`SinCache`, para no esperar timeouts ni resolver el host `redis` en cada test. Los que prueban la
caché del contenedor la piden con `@pytest.mark.cache_real`.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

UNIT = Path(__file__).parent / "unit"


def pytest_configure(config):
    config.addinivalue_line("markers", "cache_real: usa la caché que arma el contenedor según la configuración")


@pytest.fixture(autouse=True)
def _sin_cache_en_el_contenedor(request, monkeypatch):
    if UNIT not in Path(str(request.node.path)).parents or request.node.get_closest_marker("cache_real"):
        return
    from sales.container import Container
    from sales.domain.puertos import SinCache

    monkeypatch.setattr(
        Container, "cache_inventario", property(lambda self: self._cache if self._cache is not None else SinCache())
    )
