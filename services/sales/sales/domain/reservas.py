"""Reservas temporales de entradas (design D1–D7).

- `ClaveIdempotencia` (K1) y `SolicitudDeReserva`: la solicitud normalizada y su `hash_solicitud`
  canónico, para reconocer un reintento con el mismo contenido aunque los ítems vengan en otro
  orden.
- `ValidadorDeSolicitud`: decide, con el inventario del evento, si la solicitud se puede intentar
  y arma el `PlanDeReserva` con los precios vigentes. También hace el pre-chequeo sin lock de
  disponibilidad, para fallar rápido.
- Agregado `Reserva` con sus `ItemReserva`: total, estado efectivo, vencimiento y las transiciones
  del pago (`iniciar_pago`, `confirmar`, `vencer_pago`, change etapa1-sales-checkout).
- Eventos de dominio `ReservaCreada` y `ReservaVencida` (se registran en el outbox).

El dueño de una reserva es un usuario o un comprador invitado (`Dueño`, change
etapa2-sales-reserva-invitado).
"""

import hashlib
import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal

from sales.domain.errores import (
    AsientosNoDisponibles,
    ClaveIdempotenciaInvalida,
    ClaveIdempotenciaRequerida,
    CupoInsuficiente,
    DemasiadasEntradas,
    EventoNoALaVenta,
    ReservaNoPagable,
    SolicitudInvalida,
    TransicionInvalida,
)
from sales.domain.inventario import AsientoInventario, InventarioDeEvento, SectorInventario
from sales.domain.invitados import Dueño
from sales.domain.valores import CENTAVO, EstadoAsiento, EstadoReserva, Precio, TipoSector, es_id_catalogo


@dataclass(frozen=True)
class ClaveIdempotencia:
    """K1: un UUID por intento lógico de reserva, generado por el cliente."""

    valor: uuid.UUID

    @classmethod
    def desde_header(cls, raw: str | None) -> "ClaveIdempotencia":
        if raw is None or not raw.strip():
            raise ClaveIdempotenciaRequerida("falta el header Idempotency-Key")
        try:
            return cls(uuid.UUID(raw.strip()))
        except ValueError:
            raise ClaveIdempotenciaInvalida("Idempotency-Key debe ser un UUID") from None

    def __str__(self) -> str:
        return str(self.valor)


@dataclass(frozen=True)
class ItemSolicitado:
    """Un ítem tal como lo pide el cliente: un asiento de un sector numerado, o una cantidad de un
    sector general."""

    sector_evento_id: str
    asiento_evento_id: str | None = None
    cantidad: int | None = None


def _id_valido(valor: object) -> bool:
    return es_id_catalogo(valor)


@dataclass(frozen=True)
class SolicitudDeReserva:
    """Solicitud normalizada: asientos `(sector, asiento)` y generales `(sector, cantidad)`, ordenados."""

    evento_id: str
    asientos: tuple[tuple[str, str], ...]  # (sector, asiento)
    generales: tuple[tuple[str, int], ...]  # (sector, cantidad)

    @classmethod
    def desde_items(cls, evento_id: str, items: Iterable[ItemSolicitado]) -> "SolicitudDeReserva":
        items = list(items)
        if not items:
            raise SolicitudInvalida("la reserva necesita al menos un ítem")
        asientos: dict[str, str] = {}
        generales: dict[str, int] = {}
        for it in items:
            if not _id_valido(it.sector_evento_id):
                raise SolicitudInvalida(f"sector inválido: {it.sector_evento_id!r}")
            if it.asiento_evento_id is not None:
                if not _id_valido(it.asiento_evento_id):
                    raise SolicitudInvalida(f"asiento inválido: {it.asiento_evento_id!r}")
                if it.cantidad not in (None, 1):
                    raise SolicitudInvalida("un ítem con asiento tiene cantidad 1")
                if it.asiento_evento_id in asientos:
                    raise SolicitudInvalida(f"el asiento {it.asiento_evento_id} está repetido")
                asientos[it.asiento_evento_id] = it.sector_evento_id
            else:
                if it.cantidad is None:
                    raise SolicitudInvalida(
                        f"el ítem del sector {it.sector_evento_id} necesita un asiento o una cantidad"
                    )
                if isinstance(it.cantidad, bool) or not isinstance(it.cantidad, int) or it.cantidad < 1:
                    raise SolicitudInvalida("la cantidad debe ser un entero mayor o igual a 1")
                if it.sector_evento_id in generales:
                    raise SolicitudInvalida(f"el sector {it.sector_evento_id} está repetido")
                generales[it.sector_evento_id] = it.cantidad
        return cls(
            evento_id=evento_id,
            asientos=tuple(sorted((s, a) for a, s in asientos.items())),
            generales=tuple(sorted(generales.items())),
        )

    @property
    def total_entradas(self) -> int:
        return len(self.asientos) + sum(c for _, c in self.generales)

    @property
    def ids_asientos(self) -> tuple[str, ...]:
        return tuple(sorted(a for _, a in self.asientos))

    @property
    def ids_sectores_generales(self) -> tuple[str, ...]:
        return tuple(s for s, _ in self.generales)

    @property
    def hash(self) -> str:
        """SHA-256 del JSON canónico (orden de los ítems indiferente)."""
        canonico = {
            "evento_id": self.evento_id,
            "asientos": list(self.ids_asientos),
            "generales": [[s, c] for s, c in self.generales],
        }
        datos = json.dumps(canonico, separators=(",", ":"), sort_keys=True)
        return hashlib.sha256(datos.encode()).hexdigest()


@dataclass(frozen=True)
class LineaDePlan:
    sector: SectorInventario
    cantidad: int
    asiento: AsientoInventario | None = None


@dataclass(frozen=True)
class PlanDeReserva:
    """Lo que la transacción intentará apartar, con los precios vigentes de cada sector."""

    evento_id: str
    lineas: tuple[LineaDePlan, ...]

    @property
    def cantidades_por_sector(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for linea in self.lineas:
            out[linea.sector.sector_evento_id] = out.get(linea.sector.sector_evento_id, 0) + linea.cantidad
        return out


class ValidadorDeSolicitud:
    """Valida una solicitud contra el inventario del evento, antes de tomar locks."""

    def __init__(self, max_entradas: int) -> None:
        self.max_entradas = max_entradas

    def planificar(
        self, inventario: InventarioDeEvento, solicitud: SolicitudDeReserva, ahora: datetime
    ) -> PlanDeReserva:
        """Lanza `EventoNoALaVenta`, `DemasiadasEntradas` o `SolicitudInvalida`."""
        if not inventario.a_la_venta(ahora):
            raise EventoNoALaVenta(f"el evento {inventario.evento_id} no está a la venta")
        if solicitud.total_entradas > self.max_entradas:
            raise DemasiadasEntradas(f"una reserva admite como máximo {self.max_entradas} entradas")
        sectores = {s.sector_evento_id: s for s in inventario.sectores}
        lineas: list[LineaDePlan] = []
        for sector_id, asiento_id in solicitud.asientos:
            sector = sectores.get(sector_id)
            if sector is None or sector.tipo is not TipoSector.NUMERADO:
                raise SolicitudInvalida(f"el sector {sector_id} no es un sector numerado del evento")
            asiento = next((a for a in sector.asientos if a.asiento_evento_id == asiento_id), None)
            if asiento is None:
                raise SolicitudInvalida(f"el asiento {asiento_id} no pertenece al sector {sector_id}")
            lineas.append(LineaDePlan(sector, 1, asiento))
        for sector_id, cantidad in solicitud.generales:
            sector = sectores.get(sector_id)
            if sector is None or sector.tipo is not TipoSector.GENERAL:
                raise SolicitudInvalida(f"el sector {sector_id} no es un sector general del evento")
            lineas.append(LineaDePlan(sector, cantidad))
        return PlanDeReserva(inventario.evento_id, tuple(lineas))

    @staticmethod
    def prechequear(plan: PlanDeReserva) -> None:
        """Pre-chequeo sin lock (puede estar desactualizado; la transacción decide). Lanza
        `AsientosNoDisponibles` o `CupoInsuficiente` para fallar rápido."""
        ocupados = [
            ln.asiento.asiento_evento_id
            for ln in plan.lineas
            if ln.asiento is not None and ln.asiento.estado is not EstadoAsiento.DISPONIBLE
        ]
        if ocupados:
            raise AsientosNoDisponibles(ocupados)
        sin_cupo = [
            ln.sector.sector_evento_id
            for ln in plan.lineas
            if ln.asiento is None and ln.sector.disponibles < ln.cantidad
        ]
        if sin_cupo:
            raise CupoInsuficiente(sin_cupo)


@dataclass(frozen=True)
class ItemReserva:
    sector_evento_id: str
    sector_nombre: str
    tipo_sector: TipoSector
    cantidad: int
    precio_unitario: Precio
    asiento_evento_id: str | None = None
    fila: str | None = None
    numero: int | None = None
    id: int | None = None  # id de `item_reserva` (None antes de guardarse)

    @property
    def subtotal(self) -> Decimal:
        return (self.precio_unitario.valor * self.cantidad).quantize(CENTAVO)


@dataclass(frozen=True)
class Reserva:
    """Agregado raíz: una reserva de un único evento. Su dueño es un usuario (`usuario_id`) o un
    comprador invitado (`invitado_id`), nunca los dos."""

    id: int | None
    evento_id: str
    usuario_id: uuid.UUID | None
    estado: EstadoReserva
    creada_en: datetime
    vence_en: datetime
    clave: uuid.UUID
    hash_solicitud: str
    items: tuple[ItemReserva, ...] = field(default=())
    confirmada_en: datetime | None = None
    invitado_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        Dueño(self.usuario_id, self.invitado_id)  # valida que tenga exactamente un dueño

    @property
    def dueño(self) -> Dueño:
        return Dueño(self.usuario_id, self.invitado_id)

    @classmethod
    def nueva(
        cls,
        plan: PlanDeReserva,
        dueño: Dueño | uuid.UUID,
        clave: ClaveIdempotencia,
        hash_solicitud: str,
        ahora: datetime,
        ttl: timedelta,
    ) -> "Reserva":
        if not isinstance(dueño, Dueño):
            dueño = Dueño.de_usuario(dueño)
        items = tuple(
            ItemReserva(
                sector_evento_id=ln.sector.sector_evento_id,
                sector_nombre=ln.sector.nombre,
                tipo_sector=ln.sector.tipo,
                cantidad=ln.cantidad,
                precio_unitario=ln.sector.precio,
                asiento_evento_id=ln.asiento.asiento_evento_id if ln.asiento else None,
                fila=ln.asiento.fila if ln.asiento else None,
                numero=ln.asiento.numero if ln.asiento else None,
            )
            for ln in plan.lineas
        )
        return cls(
            None,
            plan.evento_id,
            dueño.usuario_id,
            EstadoReserva.PENDIENTE,
            ahora,
            ahora + ttl,
            clave.valor,
            hash_solicitud,
            items,
            invitado_id=dueño.invitado_id,
        )

    @property
    def total(self) -> Decimal:
        return sum((i.subtotal for i in self.items), Decimal("0.00")).quantize(CENTAVO)

    def vencida(self, ahora: datetime) -> bool:
        return self.estado is EstadoReserva.PENDIENTE and ahora >= self.vence_en

    def estado_efectivo(self, ahora: datetime) -> EstadoReserva:
        """Una `PENDIENTE` se informa `VENCIDA` desde `vence_en`, aunque la tarea no haya corrido."""
        return EstadoReserva.VENCIDA if self.vencida(ahora) else self.estado

    def vencer(self, ahora: datetime) -> "Reserva":
        if not self.vencida(ahora):
            raise TransicionInvalida(f"la reserva {self.id} no está PENDIENTE y vencida")
        return replace(self, estado=EstadoReserva.VENCIDA)

    # --- pago (etapa1-sales-checkout, design D1–D3) --------------------------------------------

    def iniciar_pago(self, ahora: datetime) -> "Reserva":
        """`PENDIENTE` vigente → `PROCESANDO_PAGO`. Una reserva vencida (aunque la tarea no haya
        corrido) o en otro estado no se puede pagar."""
        if self.estado is not EstadoReserva.PENDIENTE or self.vencida(ahora):
            raise ReservaNoPagable(f"la reserva {self.id} no está pendiente y vigente")
        return replace(self, estado=EstadoReserva.PROCESANDO_PAGO)

    def confirmar(self, ahora: datetime) -> "Reserva":
        if self.estado is not EstadoReserva.PROCESANDO_PAGO:
            raise TransicionInvalida(f"la reserva {self.id} no está PROCESANDO_PAGO")
        return replace(self, estado=EstadoReserva.CONFIRMADA, confirmada_en=ahora)

    def vencer_pago(self) -> "Reserva":
        if self.estado is not EstadoReserva.PROCESANDO_PAGO:
            raise TransicionInvalida(f"la reserva {self.id} no está PROCESANDO_PAGO")
        return replace(self, estado=EstadoReserva.VENCIDA)


@dataclass(frozen=True)
class EventoDeDominio:
    """Evento de dominio de sales, tal como se guarda en el outbox (design D7)."""

    tipo: str
    datos: dict
    ocurrido_en: datetime
    version: int = 1
    id: uuid.UUID = field(default_factory=uuid.uuid4)


def reserva_creada(reserva: Reserva, ahora: datetime) -> EventoDeDominio:
    """El `invitado_id` es interno de sales: el evento solo dice si el dueño es un invitado."""
    return EventoDeDominio(
        tipo="ReservaCreada",
        ocurrido_en=ahora,
        datos={
            "reserva_id": reserva.id,
            "evento_id": reserva.evento_id,
            "usuario_id": str(reserva.usuario_id) if reserva.usuario_id else None,
            "invitado": reserva.invitado_id is not None,
            "vence_en": reserva.vence_en.isoformat(),
            "items": [
                {
                    "sector_evento_id": i.sector_evento_id,
                    "asiento_evento_id": i.asiento_evento_id,
                    "cantidad": i.cantidad,
                    "precio_unitario": str(i.precio_unitario),
                }
                for i in reserva.items
            ],
        },
    )


def reserva_vencida(reserva: Reserva, ahora: datetime) -> EventoDeDominio:
    return EventoDeDominio(
        tipo="ReservaVencida",
        ocurrido_en=ahora,
        datos={"reserva_id": reserva.id, "evento_id": reserva.evento_id},
    )
