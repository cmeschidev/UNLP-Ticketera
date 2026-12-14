"""Casos de uso de historial/estadísticas para recommendations, con repo falso."""

import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from sales.application.historial import ConsultarHistorialCompras, ConsultarVendidosPorEvento
from sales.domain.puertos import CompraResumen


class RepoFalso:
    def __init__(self, compras, vendidos):
        self._compras = compras
        self._vendidos = vendidos
        self.pedidos: list[uuid.UUID] = []

    def compras_de_usuario(self, usuario_id):
        self.pedidos.append(usuario_id)
        return list(self._compras)

    def vendidos_por_evento(self):
        return list(self._vendidos)


def lectura(repo):
    @contextmanager
    def _lectura():
        yield repo

    return _lectura


def test_consultar_historial_devuelve_el_resumen_del_repo():
    usuario = uuid.UUID("11111111-1111-4111-8111-111111111111")
    resumen = CompraResumen("e-1", 3, datetime(2026, 12, 1, tzinfo=UTC))
    repo = RepoFalso([resumen], [])

    resultado = ConsultarHistorialCompras(lectura(repo)).ejecutar(usuario)

    assert resultado == [resumen]
    assert repo.pedidos == [usuario]


def test_consultar_vendidos_devuelve_el_agregado():
    repo = RepoFalso([], [("e-1", 42), ("e-2", 7)])

    assert ConsultarVendidosPorEvento(lectura(repo)).ejecutar() == [("e-1", 42), ("e-2", 7)]
