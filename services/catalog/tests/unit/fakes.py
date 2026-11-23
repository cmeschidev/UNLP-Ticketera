"""Implementaciones en memoria de los puertos del catálogo, para tests unitarios."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from catalog.domain.evento import Evento


class RepositorioEventosEnMemoria:
    """Implementa `RepositorioEventos` sobre una lista de eventos.

    Respeta el contrato del puerto: filtra publicados, ordena por `fecha_inicio` e `id`,
    cuenta solo publicados y devuelve la página pedida. Registra los parámetros recibidos
    en `llamadas` para comprobar la normalización del caso de uso. Si se construye con
    `error`, lo lanza al consultar para probar la propagación de fallos.
    """

    def __init__(self, eventos: Iterable[Evento] = (), *, error: Exception | None = None) -> None:
        self._eventos = list(eventos)
        self.error = error
        self.llamadas: list[tuple[int, int]] = []

    def listar_publicados(self, page: int, size: int) -> tuple[Sequence[Evento], int]:
        self.llamadas.append((page, size))
        if self.error is not None:
            raise self.error
        publicados = [evento for evento in self._eventos if evento.esta_publicado()]
        ordenados = sorted(publicados, key=lambda evento: (evento.fecha_inicio, evento.id))
        inicio = (page - 1) * size
        return tuple(ordenados[inicio : inicio + size]), len(publicados)
