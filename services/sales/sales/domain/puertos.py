"""Puertos del dominio de sales: lo que el dominio y la aplicación necesitan de afuera."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from sales.domain.configuracion import ConfiguracionDeVenta
from sales.domain.inventario import InventarioDeEvento


class CatalogoDeEventos(Protocol):
    def obtener_configuracion(self, evento_id: int) -> ConfiguracionDeVenta:
        """Configuración de venta vigente, con todos sus asientos.

        Lanza `EventoNoEncontrado`, `CatalogoNoDisponible`, `CatalogoRechazo` o
        `ConfiguracionInvalida`.
        """
        ...


class RepositorioInventario(Protocol):
    def bloquear_evento(self, evento_id: int) -> None:
        """Serializa las escrituras del inventario de un evento hasta el fin de la transacción.
        Lanza `CatalogoNoDisponible` si no se obtiene el lock a tiempo."""
        ...

    def obtener(self, evento_id: int) -> InventarioDeEvento | None: ...

    def crear(self, config: ConfiguracionDeVenta, ahora: datetime) -> bool:
        """Crea el inventario inicial. Devuelve False si el evento ya existía (no cambia nada)."""
        ...

    def actualizar(self, config: ConfiguracionDeVenta, ahora: datetime) -> None:
        """Actualiza estado, nombre, owner, fechas y nombres de sectores."""
        ...


# Unidad de trabajo: un contexto que abre una transacción, hace COMMIT al salir bien y ROLLBACK
# ante una excepción.
UnidadDeTrabajo = Callable[[], AbstractContextManager[RepositorioInventario]]


class Reloj(Protocol):
    def ahora(self) -> datetime: ...
