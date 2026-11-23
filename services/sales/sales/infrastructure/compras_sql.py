"""Repositorio SQL de órdenes y tickets (change etapa1-sales-checkout, design D1–D3 y D12).

Extiende el repositorio de reservas: las operaciones de compra corren en la misma transacción y
respetan el orden global de locks de sales: reserva → orden → `estado_venta_evento` →
`inventario_asiento` (por id) → `inventario_sector` (por id).
"""

import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime

from sqlalchemy import Engine, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sales.domain.compras import DatosDeEvento, EstadoOrden, Orden, Ticket
from sales.domain.errores import ClaveIdempotenciaReutilizada, ReservaOcupada
from sales.domain.puertos import TicketVista
from sales.domain.reservas import Reserva
from sales.domain.valores import EstadoAsiento, EstadoReserva, EstadoVenta, Precio
from sales.infrastructure.models import (
    EstadoVentaEventoRow,
    InventarioAsientoRow,
    InventarioSectorRow,
    ItemReservaRow,
    OrdenRow,
    ReservaRow,
    TicketRow,
)
from sales.infrastructure.reservas_sql import SqlReservas, UnidadDeTrabajoReservasSql


def _orden(row: OrdenRow, evento_id: int) -> Orden:
    return Orden(
        id=row.id,
        reserva_id=row.reserva_id,
        evento_id=evento_id,
        usuario_id=row.usuario_id,
        estado=EstadoOrden(row.estado),
        monto_total=Precio.de(row.monto_total),
        clave=row.clave_idempotencia,
        hash_solicitud=row.hash_solicitud,
        creada_en=row.creado_en,
        moneda=row.moneda,
        intento_pago_id=row.intento_pago_id,
        checkout_url=row.checkout_url,
        pagada_en=row.pagada_en,
    )


def _select_orden():
    return select(OrdenRow, ReservaRow.evento_id).join(ReservaRow, ReservaRow.id == OrdenRow.reserva_id)


class SqlCompras(SqlReservas):
    # --- evento y órdenes ----------------------------------------------------------------------

    def datos_evento(self, evento_id: int) -> DatosDeEvento | None:
        row = self.s.execute(
            select(EstadoVentaEventoRow).where(EstadoVentaEventoRow.evento_id == evento_id).with_for_update(read=True)
        ).scalar_one_or_none()
        if row is None:
            return None
        return DatosDeEvento(
            row.evento_id, row.nombre, row.owner_id, EstadoVenta(row.estado), row.inicia_en, row.finaliza_en
        )

    def _una_orden(self, consulta) -> Orden | None:
        fila = self.s.execute(consulta).first()
        return _orden(fila[0], fila[1]) if fila else None

    def orden_por_clave(self, usuario_id: uuid.UUID, clave: uuid.UUID) -> Orden | None:
        return self._una_orden(
            _select_orden().where(OrdenRow.usuario_id == usuario_id, OrdenRow.clave_idempotencia == clave)
        )

    def orden_de_reserva(self, reserva_id: int) -> Orden | None:
        return self._una_orden(_select_orden().where(OrdenRow.reserva_id == reserva_id))

    def orden(self, orden_id: int) -> Orden | None:
        return self._una_orden(_select_orden().where(OrdenRow.id == orden_id))

    def bloquear_orden(self, orden_id: int) -> Orden | None:
        return self._una_orden(_select_orden().where(OrdenRow.id == orden_id).with_for_update(of=OrdenRow))

    def guardar_orden_nueva(self, orden: Orden) -> Orden:
        try:
            with self.s.begin_nested():
                orden_id = self.s.execute(
                    insert(OrdenRow)
                    .values(
                        reserva_id=orden.reserva_id,
                        usuario_id=orden.usuario_id,
                        estado=orden.estado.value,
                        monto_total=orden.monto_total.valor,
                        moneda=orden.moneda,
                        clave_idempotencia=orden.clave,
                        hash_solicitud=orden.hash_solicitud,
                        creado_en=orden.creada_en,
                        actualizado_en=orden.creada_en,
                    )
                    .returning(OrdenRow.id)
                ).scalar_one()
        except IntegrityError as exc:
            restriccion = getattr(getattr(exc.orig, "diag", None), "constraint_name", "") or ""
            if restriccion == "uq_orden_usuario_clave":
                # La misma K2 se usó a la vez para otra reserva del mismo usuario.
                raise ClaveIdempotenciaReutilizada("la clave ya se usó para el checkout de otra reserva") from exc
            # uq_orden_reserva: imposible con la reserva bloqueada; se informa como reintentable.
            raise ReservaOcupada("otra solicitud está creando la orden de esta reserva") from exc
        return replace(orden, id=orden_id)

    def vincular_intento(self, orden_id: int, intento_id: str, checkout_url: str) -> bool:
        vinculada = self.s.execute(
            update(OrdenRow)
            .where(
                OrdenRow.id == orden_id,
                OrdenRow.intento_pago_id.is_(None),
                OrdenRow.estado == EstadoOrden.PENDIENTE.value,
            )
            .values(intento_pago_id=intento_id, checkout_url=checkout_url, actualizado_en=text("now()"))
            .returning(OrdenRow.id)
        ).scalar_one_or_none()
        return vinculada is not None

    def guardar_estado_orden(self, orden: Orden, ahora: datetime) -> None:
        self.s.execute(
            update(OrdenRow)
            .where(OrdenRow.id == orden.id)
            .values(estado=orden.estado.value, pagada_en=orden.pagada_en, actualizado_en=ahora)
        )

    def ordenes_en_curso(self, limite: int) -> list[int]:
        return list(
            self.s.execute(
                select(OrdenRow.id)
                .join(ReservaRow, ReservaRow.id == OrdenRow.reserva_id)
                .where(
                    OrdenRow.estado == EstadoOrden.PENDIENTE.value,
                    ReservaRow.estado == EstadoReserva.PROCESANDO_PAGO.value,
                )
                .order_by(OrdenRow.creado_en, OrdenRow.id)
                .limit(limite)
            ).scalars()
        )

    # --- confirmación ----------------------------------------------------------------------------

    def confirmar_inventario(self, reserva: Reserva, ahora: datetime) -> None:
        """Asientos y después sectores, en orden de id. La suma reservada + vendida de cada sector no
        cambia, así que el `CHECK` de no sobreventa se sigue cumpliendo."""
        ids_asientos = list(
            self.s.execute(
                select(InventarioAsientoRow.id)
                .where(InventarioAsientoRow.reserva_id == reserva.id)
                .order_by(InventarioAsientoRow.id)
                .with_for_update()
            ).scalars()
        )
        if ids_asientos:
            self.s.execute(
                update(InventarioAsientoRow)
                .where(InventarioAsientoRow.id.in_(ids_asientos))
                .values(
                    estado=EstadoAsiento.VENDIDO.value, reserva_id=None, retencion_vence_en=None, actualizado_en=ahora
                )
            )
        totales: dict[int, int] = {}
        for sector_id, cantidad in self.s.execute(
            select(ItemReservaRow.inventario_sector_id, ItemReservaRow.cantidad).where(
                ItemReservaRow.reserva_id == reserva.id
            )
        ).all():
            totales[sector_id] = totales.get(sector_id, 0) + cantidad
        for sector_id in sorted(totales):
            n = totales[sector_id]
            self.s.execute(
                update(InventarioSectorRow)
                .where(InventarioSectorRow.id == sector_id)
                .values(
                    cantidad_reservada=InventarioSectorRow.cantidad_reservada - n,
                    cantidad_vendida=InventarioSectorRow.cantidad_vendida + n,
                    actualizado_en=ahora,
                )
            )

    def guardar_tickets(self, tickets: Sequence[Ticket]) -> None:
        if not tickets:
            return
        self.s.execute(
            insert(TicketRow),
            [
                {
                    "orden_id": t.orden_id,
                    "item_reserva_id": t.item_reserva_id,
                    "evento_id": t.evento_id,
                    "sector_evento_id": t.sector_evento_id,
                    "asiento_evento_id": t.asiento_evento_id,
                    "usuario_id": t.usuario_id,
                    "codigo_ticket": t.codigo,
                    "estado": t.estado.value,
                    "precio_pagado": t.precio_pagado.valor,
                    "creado_en": t.creado_en,
                    "actualizado_en": t.creado_en,
                }
                for t in tickets
            ],
        )


class UnidadDeTrabajoComprasSql(UnidadDeTrabajoReservasSql):
    """Igual que la de reservas (`lock_timeout`, `ReservaOcupada`), con las operaciones de compra."""

    repo_cls = SqlCompras


def _select_tickets():
    return (
        select(
            TicketRow.codigo_ticket,
            TicketRow.estado,
            TicketRow.orden_id,
            TicketRow.evento_id,
            EstadoVentaEventoRow.nombre.label("evento_nombre"),
            EstadoVentaEventoRow.inicia_en.label("evento_inicia_en"),
            EstadoVentaEventoRow.finaliza_en.label("evento_finaliza_en"),
            TicketRow.usuario_id,
            TicketRow.sector_evento_id,
            InventarioSectorRow.nombre.label("sector_nombre"),
            TicketRow.asiento_evento_id,
            InventarioAsientoRow.fila,
            InventarioAsientoRow.numero,
            TicketRow.precio_pagado,
            TicketRow.creado_en,
        )
        .join(ItemReservaRow, ItemReservaRow.id == TicketRow.item_reserva_id)
        .join(InventarioSectorRow, InventarioSectorRow.id == ItemReservaRow.inventario_sector_id)
        .outerjoin(InventarioAsientoRow, InventarioAsientoRow.id == ItemReservaRow.inventario_asiento_id)
        .join(EstadoVentaEventoRow, EstadoVentaEventoRow.evento_id == TicketRow.evento_id)
    )


def _ticket(f) -> TicketVista:
    return TicketVista(
        codigo=f.codigo_ticket,
        estado=f.estado,
        orden_id=f.orden_id,
        evento_id=f.evento_id,
        evento_nombre=f.evento_nombre,
        evento_inicia_en=f.evento_inicia_en,
        sector_evento_id=f.sector_evento_id,
        sector_nombre=f.sector_nombre,
        asiento_evento_id=f.asiento_evento_id,
        fila=f.fila,
        numero=f.numero,
        precio_pagado=str(Precio.de(f.precio_pagado)),
        creado_en=f.creado_en,
        usuario_id=f.usuario_id,
        evento_finaliza_en=f.evento_finaliza_en,
    )


class SqlLecturaCompras:
    def __init__(self, s: Session) -> None:
        self.s = s

    def obtener_orden(self, orden_id: int) -> Orden | None:
        fila = self.s.execute(_select_orden().where(OrdenRow.id == orden_id)).first()
        return _orden(fila[0], fila[1]) if fila else None

    def tickets_de_orden(self, orden_id: int) -> list[TicketVista]:
        filas = self.s.execute(
            _select_tickets().where(TicketRow.orden_id == orden_id).order_by(TicketRow.item_reserva_id, TicketRow.id)
        ).all()
        return [_ticket(f) for f in filas]

    def tickets_de_usuario(self, usuario_id: uuid.UUID, limite: int) -> list[TicketVista]:
        filas = self.s.execute(
            _select_tickets()
            .where(TicketRow.usuario_id == usuario_id)
            .order_by(TicketRow.creado_en.desc(), TicketRow.orden_id.desc(), TicketRow.item_reserva_id, TicketRow.id)
            .limit(limite)
        ).all()
        return [_ticket(f) for f in filas]

    def ticket_por_codigo(self, codigo: uuid.UUID) -> TicketVista | None:
        """Por el `UNIQUE(codigo_ticket)` existente (etapa1-sales-tickets, design D1)."""
        fila = self.s.execute(_select_tickets().where(TicketRow.codigo_ticket == codigo)).first()
        return _ticket(fila) if fila else None


class LecturaDeComprasSql:
    """`with lectura() as repo:` abre una transacción de solo lectura."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @contextmanager
    def __call__(self) -> Iterator[SqlLecturaCompras]:
        with Session(self.engine) as s, s.begin():
            s.execute(text("SET TRANSACTION READ ONLY"))
            yield SqlLecturaCompras(s)
