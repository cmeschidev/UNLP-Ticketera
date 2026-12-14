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

from sqlalchemy import Engine, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sales.domain.comprador import DatosDeComprador, DatosDeCuenta, VerificacionComprador
from sales.domain.compras import DatosDeEvento, EstadoOrden, Orden, Ticket
from sales.domain.confirmaciones import Canal, EnvioDeConfirmacion, EstadoEnvio
from sales.domain.errores import ClaveIdempotenciaReutilizada, ReservaOcupada
from sales.domain.invitados import Dueño, TokenInvitado
from sales.domain.puertos import CompraResumen, TicketVista
from sales.domain.reservas import Reserva
from sales.domain.valores import EstadoAsiento, EstadoReserva, EstadoVenta, Precio
from sales.infrastructure.models import (
    EnvioConfirmacionRow,
    EstadoVentaEventoRow,
    InventarioAsientoRow,
    InventarioSectorRow,
    ItemReservaRow,
    OrdenRow,
    ReservaRow,
    TicketRow,
    TokenInvitadoRow,
    VerificacionCompradorRow,
)
from sales.infrastructure.reservas_sql import SqlReservas, UnidadDeTrabajoReservasSql


def _orden(row: OrdenRow, evento_id: str) -> Orden:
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
        invitado_id=row.invitado_id,
        comprador=_comprador(row),
        cuenta=_cuenta(row),
        codigo_compra_hash=row.codigo_compra_hash,
    )


def _comprador(row: OrdenRow) -> DatosDeComprador | None:
    if row.invitado_id is None or row.comprador_email is None:
        return None
    return DatosDeComprador(row.comprador_nombre, row.comprador_apellido, row.comprador_email, row.comprador_telefono)


def _cuenta(row: OrdenRow) -> DatosDeCuenta | None:
    """Los datos de la cuenta de un usuario van en las mismas columnas, sin apellido ni teléfono
    (etapa2-sales-compra-confirmada, design D5)."""
    if row.invitado_id is not None or row.comprador_email is None:
        return None
    return DatosDeCuenta(row.comprador_nombre or "", row.comprador_email)


def _envio(row: EnvioConfirmacionRow) -> EnvioDeConfirmacion:
    return EnvioDeConfirmacion(
        orden_id=row.orden_id,
        canal=Canal(row.canal),
        estado=EstadoEnvio(row.estado),
        intentos=row.intentos,
        proximo_intento_en=row.proximo_intento_en,
        creado_en=row.creado_en,
        enviado_en=row.enviado_en,
        ultimo_error=row.ultimo_error,
    )


def _verificacion(row: VerificacionCompradorRow) -> VerificacionComprador:
    return VerificacionComprador(
        reserva_id=row.reserva_id,
        datos=DatosDeComprador(row.nombre, row.apellido, row.email, row.telefono),
        actualizado_en=row.actualizado_en,
        hash_codigo=row.hash_codigo,
        codigo_vence_en=row.codigo_vence_en,
        intentos_fallidos=row.intentos_fallidos,
        enviado_en=row.enviado_en,
        verificado_en=row.verificado_en,
    )


def _select_orden():
    return select(OrdenRow, ReservaRow.evento_id).join(ReservaRow, ReservaRow.id == OrdenRow.reserva_id)


class SqlCompras(SqlReservas):
    # --- evento y órdenes ----------------------------------------------------------------------

    def datos_evento(self, evento_id: str) -> DatosDeEvento | None:
        row = self.s.execute(
            select(EstadoVentaEventoRow).where(EstadoVentaEventoRow.evento_id == evento_id).with_for_update(read=True)
        ).scalar_one_or_none()
        if row is None:
            return None
        return DatosDeEvento(
            row.evento_id,
            row.nombre,
            row.owner_id,
            EstadoVenta(row.estado),
            row.inicia_en,
            row.finaliza_en,
            lugar=row.lugar,
            imagen_hero=row.imagen_hero,
        )

    def _una_orden(self, consulta) -> Orden | None:
        fila = self.s.execute(consulta).first()
        return _orden(fila[0], fila[1]) if fila else None

    def orden_por_clave(self, dueño: Dueño, clave: uuid.UUID) -> Orden | None:
        columna, valor = (
            (OrdenRow.invitado_id, dueño.invitado_id) if dueño.es_invitado else (OrdenRow.usuario_id, dueño.usuario_id)
        )
        return self._una_orden(_select_orden().where(columna == valor, OrdenRow.clave_idempotencia == clave))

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
                        invitado_id=orden.invitado_id,
                        comprador_nombre=orden.nombre_comprador,
                        comprador_apellido=orden.comprador.apellido if orden.comprador else None,
                        comprador_email=orden.email_comprador,
                        comprador_telefono=orden.telefono_comprador,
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
            if restriccion in ("uq_orden_usuario_clave", "uq_orden_invitado_clave"):
                # La misma K2 se usó a la vez para otra reserva del mismo dueño.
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
            .values(
                estado=orden.estado.value,
                pagada_en=orden.pagada_en,
                codigo_compra_hash=orden.codigo_compra_hash,
                actualizado_en=ahora,
            )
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
                    "invitado_id": t.invitado_id,
                    "codigo_ticket": t.codigo,
                    "estado": t.estado.value,
                    "precio_pagado": t.precio_pagado.valor,
                    "creado_en": t.creado_en,
                    "actualizado_en": t.creado_en,
                }
                for t in tickets
            ],
        )

    # --- verificación del comprador (etapa2-sales-checkout-invitado, design D2 y D4) ---------------

    def verificacion(self, reserva_id: int) -> VerificacionComprador | None:
        row = self.s.get(VerificacionCompradorRow, reserva_id, populate_existing=True)
        return _verificacion(row) if row else None

    def guardar_verificacion(self, verificacion: VerificacionComprador) -> None:
        d = verificacion.datos
        valores = {
            "nombre": d.nombre,
            "apellido": d.apellido,
            "email": d.email,
            "telefono": d.telefono,
            "hash_codigo": verificacion.hash_codigo,
            "codigo_vence_en": verificacion.codigo_vence_en,
            "intentos_fallidos": verificacion.intentos_fallidos,
            "enviado_en": verificacion.enviado_en,
            "verificado_en": verificacion.verificado_en,
            "actualizado_en": verificacion.actualizado_en,
        }
        self.s.execute(
            pg_insert(VerificacionCompradorRow)
            .values(reserva_id=verificacion.reserva_id, **valores)
            .on_conflict_do_update(index_elements=[VerificacionCompradorRow.reserva_id], set_=valores)
        )

    # --- envíos de confirmación (etapa2-sales-compra-confirmada, design D2 y D3) ------------------

    def registrar_envios(self, envios: Sequence[EnvioDeConfirmacion]) -> None:
        if not envios:
            return
        self.s.execute(
            pg_insert(EnvioConfirmacionRow)
            .values(
                [
                    {
                        "orden_id": e.orden_id,
                        "canal": e.canal.value,
                        "estado": e.estado.value,
                        "intentos": e.intentos,
                        "proximo_intento_en": e.proximo_intento_en,
                        "creado_en": e.creado_en,
                    }
                    for e in envios
                ]
            )
            .on_conflict_do_nothing(index_elements=["orden_id", "canal"])
        )

    def reclamar_envios(self, ahora: datetime, limite: int, lease_hasta: datetime) -> list[EnvioDeConfirmacion]:
        filas = (
            self.s.execute(
                select(EnvioConfirmacionRow)
                .where(
                    EnvioConfirmacionRow.estado == EstadoEnvio.PENDIENTE.value,
                    EnvioConfirmacionRow.proximo_intento_en <= ahora,
                )
                .order_by(EnvioConfirmacionRow.proximo_intento_en, EnvioConfirmacionRow.orden_id)
                .limit(limite)
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )
        envios = [_envio(f) for f in filas]
        for e in envios:
            self.s.execute(
                update(EnvioConfirmacionRow)
                .where(EnvioConfirmacionRow.orden_id == e.orden_id, EnvioConfirmacionRow.canal == e.canal.value)
                .values(proximo_intento_en=lease_hasta)
            )
        return envios

    def guardar_envio(self, envio: EnvioDeConfirmacion) -> None:
        self.s.execute(
            update(EnvioConfirmacionRow)
            .where(EnvioConfirmacionRow.orden_id == envio.orden_id, EnvioConfirmacionRow.canal == envio.canal.value)
            .values(
                estado=envio.estado.value,
                intentos=envio.intentos,
                proximo_intento_en=envio.proximo_intento_en,
                enviado_en=envio.enviado_en,
                ultimo_error=envio.ultimo_error,
            )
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
            EstadoVentaEventoRow.lugar.label("evento_lugar"),
            EstadoVentaEventoRow.imagen_hero.label("evento_imagen_hero"),
            EstadoVentaEventoRow.imagen_tile.label("evento_imagen_tile"),
            TicketRow.usuario_id,
            TicketRow.invitado_id,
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
        invitado_id=f.invitado_id,
        evento_lugar=f.evento_lugar,
        evento_imagen_hero=f.evento_imagen_hero,
        evento_imagen_tile=f.evento_imagen_tile,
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

    def compras_de_usuario(self, usuario_id: uuid.UUID) -> list[CompraResumen]:
        """Agregado en SQL por evento: solo tickets VALIDO de órdenes PAGADA (compras confirmadas;
        las reservas pendientes y las compras no confirmadas no cuentan). Incluye eventos pasados."""
        filas = self.s.execute(
            select(TicketRow.evento_id, func.count().label("tickets"), func.max(TicketRow.creado_en).label("ultima"))
            .join(OrdenRow, OrdenRow.id == TicketRow.orden_id)
            .where(
                TicketRow.usuario_id == usuario_id,
                TicketRow.estado == "VALIDO",
                OrdenRow.estado == EstadoOrden.PAGADA.value,
            )
            .group_by(TicketRow.evento_id)
            .order_by(func.max(TicketRow.creado_en).desc(), TicketRow.evento_id)
        ).all()
        return [CompraResumen(evento_id=f[0], tickets=int(f[1]), ultima_compra=f[2]) for f in filas]

    def vendidos_por_evento(self) -> list[tuple[str, int]]:
        """Entradas efectivamente vendidas por evento (tickets VALIDO de órdenes PAGADA)."""
        filas = self.s.execute(
            select(TicketRow.evento_id, func.count().label("vendidos"))
            .join(OrdenRow, OrdenRow.id == TicketRow.orden_id)
            .where(TicketRow.estado == "VALIDO", OrdenRow.estado == EstadoOrden.PAGADA.value)
            .group_by(TicketRow.evento_id)
            .order_by(func.count().desc(), TicketRow.evento_id)
        ).all()
        return [(str(f[0]), int(f[1])) for f in filas]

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

    def token_por_hash(self, hash_token: str) -> TokenInvitado | None:
        row = self.s.execute(
            select(TokenInvitadoRow).where(TokenInvitadoRow.hash_token == hash_token)
        ).scalar_one_or_none()
        return TokenInvitado(row.id, row.hash_token, row.creado_en, row.vence_en) if row else None

    def orden_por_codigo_compra(self, hash_codigo: str) -> Orden | None:
        """Por el `UNIQUE(codigo_compra_hash)` (etapa2-sales-compra-confirmada, design D6)."""
        fila = self.s.execute(_select_orden().where(OrdenRow.codigo_compra_hash == hash_codigo)).first()
        return _orden(fila[0], fila[1]) if fila else None


class LecturaDeComprasSql:
    """`with lectura() as repo:` abre una transacción de solo lectura."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @contextmanager
    def __call__(self) -> Iterator[SqlLecturaCompras]:
        with Session(self.engine) as s, s.begin():
            s.execute(text("SET TRANSACTION READ ONLY"))
            yield SqlLecturaCompras(s)
