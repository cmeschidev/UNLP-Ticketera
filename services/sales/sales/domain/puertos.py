"""Puertos del dominio de sales: lo que el dominio y la aplicación necesitan de afuera."""

import uuid
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sales.domain.configuracion import ConfiguracionDeVenta
from sales.domain.inventario import InventarioDeEvento
from sales.domain.reservas import EventoDeDominio, PlanDeReserva, Reserva
from sales.domain.valores import ResultadoIntento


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


# --- Reservas -------------------------------------------------------------------------------


class RepositorioReservas(Protocol):
    """Operaciones de una transacción de reservas. El orden global de locks es: reserva →
    estado_venta_evento → inventario_asiento (por id) → inventario_sector (por id) (design D2)."""

    def bloquear_clave(self, usuario_id: uuid.UUID, clave: uuid.UUID) -> None:
        """Advisory lock transaccional `sales:reserva:<usuario>:<clave>`."""
        ...

    def buscar_por_clave(self, usuario_id: uuid.UUID, clave: uuid.UUID) -> Reserva | None: ...

    def inventario_para_reservar(self, evento_id: int) -> InventarioDeEvento | None:
        """Inventario del evento con `FOR SHARE` sobre `estado_venta_evento`."""
        ...

    def apartar(self, plan: PlanDeReserva) -> None:
        """Bloquea los asientos (`FOR UPDATE`) y descuenta el cupo de los sectores con `UPDATE`
        condicional. Lanza `AsientosNoDisponibles` o `CupoInsuficiente`."""
        ...

    def guardar_nueva(self, reserva: Reserva) -> Reserva:
        """Inserta la reserva y sus ítems y pasa sus asientos a `RESERVADO`. Devuelve la reserva con id."""
        ...

    def obtener(self, reserva_id: int) -> Reserva | None: ...

    def bloquear_reserva(self, reserva_id: int) -> Reserva | None:
        """`SELECT ... FOR UPDATE` de la reserva."""
        ...

    def ids_vencidas(self, ahora: datetime, limite: int) -> list[int]:
        """Ids de reservas `PENDIENTE` con `vence_en <= ahora` (`FOR UPDATE SKIP LOCKED`)."""
        ...

    def liberar_inventario(self, reserva: Reserva, ahora: datetime) -> None:
        """Asientos `RESERVADO` de la reserva → `DISPONIBLE` y resta de `cantidad_reservada`."""
        ...

    def guardar_estado(self, reserva: Reserva, ahora: datetime) -> None: ...

    def registrar_evento(self, evento: EventoDeDominio) -> None:
        """Inserta el evento en el outbox, en esta misma transacción."""
        ...


UnidadDeTrabajoReservas = Callable[[], AbstractContextManager[RepositorioReservas]]


@dataclass(frozen=True)
class LocksTomados:
    claves: tuple[str, ...] = ()
    token: str = ""


class LocksRapidos(Protocol):
    """Locks cortos (Redis) para fallar rápido. Nunca son la garantía: si no están, se sigue."""

    def adquirir(
        self, asientos: Sequence[int], sectores: Sequence[int], token: str, espera_sector_ms: int
    ) -> LocksTomados:
        """Asiento tomado por otro token → `AsientosNoDisponibles` (sin esperar). Sector tomado →
        espera acotada y, si se agota, sigue sin ese lock. Redis caído → sigue sin locks."""
        ...

    def liberar(self, tomados: LocksTomados) -> None:
        """Borra solo las claves que siguen teniendo el token. Nunca lanza."""
        ...


@dataclass(frozen=True)
class IntentoDeReserva:
    clave: uuid.UUID
    evento_id: int
    usuario_id: uuid.UUID
    resultado: ResultadoIntento
    duracion_ms: int
    reserva_id: int | None = None
    codigo_error: str | None = None
    detalle_error: dict | None = None


class RegistroDeIntentos(Protocol):
    def registrar(self, intento: IntentoDeReserva) -> None:
        """En su propia transacción. Nunca lanza: una falla solo se loguea."""
        ...
