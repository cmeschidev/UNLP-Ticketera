"""Repositorio SQL de reservas, outbox y registro de intentos (PostgreSQL).

Bloqueo pesimista con un orden global en todo sales (design D2):
`reserva` → `estado_venta_evento` (`FOR SHARE`) → `inventario_asiento` (por id) →
`inventario_sector` (por id). `lock_timeout` acota la espera; superarlo, o un deadlock, se informa
como `ReservaOcupada` (503 `RESERVATION_BUSY`).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime

from sqlalchemy import Engine, and_, func, insert, or_, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from structlog.contextvars import get_contextvars

from sales.domain.errores import AsientosNoDisponibles, CupoInsuficiente, ReservaOcupada
from sales.domain.inventario import InventarioDeEvento
from sales.domain.invitados import Dueño, TokenInvitado
from sales.domain.puertos import IntentoDeReserva
from sales.domain.reservas import EventoDeDominio, ItemReserva, PlanDeReserva, Reserva
from sales.domain.valores import EstadoAsiento, EstadoReserva, Precio, TipoSector
from sales.infrastructure.models import (
    EstadoVentaEventoRow,
    IntentoReservaRow,
    InventarioAsientoRow,
    InventarioSectorRow,
    ItemReservaRow,
    OutboxRow,
    ReservaRow,
    TokenInvitadoRow,
)
from sales.infrastructure.sql import SqlInventario
from ticketera_logging import get_logger

log = get_logger("sales.reservas.sql")

LOCK_PREFIX = "sales:reserva:"
LOCK_INVITADO_PREFIX = "sales:invitado:"
LOCK_TIMEOUT_MS = 5_000
# lock_not_available (lock_timeout) y deadlock_detected.
SQLSTATES_REINTENTABLES = {"55P03", "40P01"}


def _sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


class SqlReservas:
    def __init__(self, s: Session) -> None:
        self.s = s
        self._asientos: dict[int, int] = {}  # asiento_evento_id -> inventario_asiento.id
        self._sectores: dict[int, int] = {}  # sector_evento_id -> inventario_sector.id

    # --- creación ------------------------------------------------------------------------------

    def _advisory_lock(self, clave: str) -> None:
        self.s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": clave})

    def bloquear_clave(self, dueño: Dueño, clave: uuid.UUID) -> None:
        self._advisory_lock(f"{LOCK_PREFIX}{dueño.clave}:{clave}")

    def buscar_por_clave(self, dueño: Dueño, clave: uuid.UUID) -> Reserva | None:
        de_dueño = (
            ReservaRow.invitado_id == dueño.invitado_id
            if dueño.es_invitado
            else ReservaRow.usuario_id == dueño.usuario_id
        )
        row = self.s.execute(
            select(ReservaRow).where(de_dueño, ReservaRow.clave_idempotencia == clave)
        ).scalar_one_or_none()
        return self._reserva(row) if row else None

    # --- invitados (etapa2-sales-reserva-invitado) ----------------------------------------------

    def guardar_token(self, token: TokenInvitado) -> None:
        self.s.execute(
            insert(TokenInvitadoRow).values(
                id=token.id, hash_token=token.hash, creado_en=token.creado_en, vence_en=token.vence_en
            )
        )

    def token_por_hash(self, hash_token: str) -> TokenInvitado | None:
        row = self.s.execute(
            select(TokenInvitadoRow).where(TokenInvitadoRow.hash_token == hash_token)
        ).scalar_one_or_none()
        return TokenInvitado(row.id, row.hash_token, row.creado_en, row.vence_en) if row else None

    def bloquear_invitado(self, invitado_id: uuid.UUID) -> None:
        self._advisory_lock(f"{LOCK_INVITADO_PREFIX}{invitado_id}")

    def reservas_activas_de_invitado(self, invitado_id: uuid.UUID, ahora: datetime) -> int:
        """Usa el índice parcial `ix_sales_reserva_invitado_activas`."""
        return self.s.execute(
            select(func.count())
            .select_from(ReservaRow)
            .where(
                ReservaRow.invitado_id == invitado_id,
                or_(
                    and_(ReservaRow.estado == EstadoReserva.PENDIENTE.value, ReservaRow.vence_en > ahora),
                    ReservaRow.estado == EstadoReserva.PROCESANDO_PAGO.value,
                ),
            )
        ).scalar_one()

    def inventario_para_reservar(self, evento_id: str) -> InventarioDeEvento | None:
        encontrado = self.s.execute(
            select(EstadoVentaEventoRow.evento_id)
            .where(EstadoVentaEventoRow.evento_id == evento_id)
            .with_for_update(read=True)
        ).scalar_one_or_none()
        if encontrado is None:
            return None
        return SqlInventario(self.s).obtener(evento_id)

    def apartar(self, plan: PlanDeReserva) -> None:
        ids_asientos = sorted(ln.asiento.asiento_evento_id for ln in plan.lineas if ln.asiento is not None)
        if ids_asientos:
            filas = self.s.execute(
                select(InventarioAsientoRow.id, InventarioAsientoRow.asiento_evento_id, InventarioAsientoRow.estado)
                .where(InventarioAsientoRow.asiento_evento_id.in_(ids_asientos))
                .order_by(InventarioAsientoRow.id)
                .with_for_update()
            ).all()
            self._asientos = {f.asiento_evento_id: f.id for f in filas}
            ocupados = [f.asiento_evento_id for f in filas if f.estado != EstadoAsiento.DISPONIBLE.value]
            ocupados += [a for a in ids_asientos if a not in self._asientos]
            if ocupados:
                raise AsientosNoDisponibles(ocupados)

        cantidades = plan.cantidades_por_sector
        filas = self.s.execute(
            select(InventarioSectorRow.id, InventarioSectorRow.sector_evento_id).where(
                InventarioSectorRow.sector_evento_id.in_(cantidades)
            )
        ).all()
        self._sectores = {f.sector_evento_id: f.id for f in filas}
        ahora_sql = text("now()")
        for sector_evento_id, sector_id in sorted(self._sectores.items(), key=lambda kv: kv[1]):
            n = cantidades[sector_evento_id]
            actualizado = self.s.execute(
                update(InventarioSectorRow)
                .where(
                    InventarioSectorRow.id == sector_id,
                    InventarioSectorRow.cantidad_reservada + InventarioSectorRow.cantidad_vendida + n
                    <= InventarioSectorRow.capacidad,
                )
                .values(cantidad_reservada=InventarioSectorRow.cantidad_reservada + n, actualizado_en=ahora_sql)
                .returning(InventarioSectorRow.id)
            ).scalar_one_or_none()
            if actualizado is None:
                raise CupoInsuficiente([sector_evento_id])

    def guardar_nueva(self, reserva: Reserva) -> Reserva:
        try:
            reserva_id = self.s.execute(
                insert(ReservaRow)
                .values(
                    evento_id=reserva.evento_id,
                    usuario_id=reserva.usuario_id,
                    invitado_id=reserva.invitado_id,
                    estado=reserva.estado.value,
                    vence_en=reserva.vence_en,
                    clave_idempotencia=reserva.clave,
                    hash_solicitud=reserva.hash_solicitud,
                    creado_en=reserva.creada_en,
                    actualizado_en=reserva.creada_en,
                )
                .returning(ReservaRow.id)
            ).scalar_one()
        except IntegrityError as exc:
            # Solo posible si dos solicitudes con la misma clave esquivaron el advisory lock: reintentable.
            raise ReservaOcupada("otra solicitud con la misma clave se está procesando") from exc
        self.s.execute(
            insert(ItemReservaRow),
            [
                {
                    "reserva_id": reserva_id,
                    "inventario_sector_id": self._sectores[i.sector_evento_id],
                    "inventario_asiento_id": self._asientos[i.asiento_evento_id] if i.asiento_evento_id else None,
                    "cantidad": i.cantidad,
                    "precio_unitario": i.precio_unitario.valor,
                    "creado_en": reserva.creada_en,
                }
                for i in reserva.items
            ],
        )
        ids_internos = sorted(self._asientos[i.asiento_evento_id] for i in reserva.items if i.asiento_evento_id)
        if ids_internos:
            self.s.execute(
                update(InventarioAsientoRow)
                .where(InventarioAsientoRow.id.in_(ids_internos))
                .values(
                    estado=EstadoAsiento.RESERVADO.value,
                    reserva_id=reserva_id,
                    retencion_vence_en=reserva.vence_en,
                    actualizado_en=reserva.creada_en,
                )
            )
        return replace(reserva, id=reserva_id)

    # --- lectura y vencimiento -----------------------------------------------------------------

    def obtener(self, reserva_id: int) -> Reserva | None:
        row = self.s.get(ReservaRow, reserva_id)
        return self._reserva(row) if row else None

    def reservas_de_usuario(self, usuario_id, estados, limite, offset=0):
        """Solo reservas del dueño en los estados pedidos. Orden estable por fecha de creación;
        usa el índice `ix_sales_reserva_usuario (usuario_id, creado_en DESC)` (sin migración)."""
        filas = (
            self.s.execute(
                select(ReservaRow)
                .where(
                    ReservaRow.usuario_id == usuario_id,
                    ReservaRow.estado.in_([e.value for e in estados]),
                )
                .order_by(ReservaRow.creado_en.desc(), ReservaRow.id.desc())
                .limit(limite)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return [self._reserva(f) for f in filas]

    def bloquear_reserva(self, reserva_id: int) -> Reserva | None:
        row = self.s.execute(
            select(ReservaRow).where(ReservaRow.id == reserva_id).with_for_update()
        ).scalar_one_or_none()
        return self._reserva(row) if row else None

    def ids_vencidas(self, ahora: datetime, limite: int) -> list[int]:
        return list(
            self.s.execute(
                select(ReservaRow.id)
                .where(ReservaRow.estado == EstadoReserva.PENDIENTE.value, ReservaRow.vence_en <= ahora)
                .order_by(ReservaRow.vence_en)
                .limit(limite)
                .with_for_update(skip_locked=True)
            ).scalars()
        )

    def liberar_inventario(self, reserva: Reserva, ahora: datetime) -> None:
        """Asientos y después sectores, en orden de id. El `CHECK` rechaza una cantidad negativa:
        sería un bug y tiene que fallar."""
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
                    estado=EstadoAsiento.DISPONIBLE.value,
                    reserva_id=None,
                    retencion_vence_en=None,
                    actualizado_en=ahora,
                )
            )
        por_sector = self.s.execute(
            select(ItemReservaRow.inventario_sector_id, ItemReservaRow.cantidad).where(
                ItemReservaRow.reserva_id == reserva.id
            )
        ).all()
        totales: dict[int, int] = {}
        for sector_id, cantidad in por_sector:
            totales[sector_id] = totales.get(sector_id, 0) + cantidad
        for sector_id in sorted(totales):
            self.s.execute(
                update(InventarioSectorRow)
                .where(InventarioSectorRow.id == sector_id)
                .values(
                    cantidad_reservada=InventarioSectorRow.cantidad_reservada - totales[sector_id], actualizado_en=ahora
                )
            )

    def guardar_estado(self, reserva: Reserva, ahora: datetime) -> None:
        self.s.execute(
            update(ReservaRow)
            .where(ReservaRow.id == reserva.id)
            .values(estado=reserva.estado.value, confirmada_en=reserva.confirmada_en, actualizado_en=ahora)
        )

    def registrar_evento(self, evento: EventoDeDominio) -> None:
        self.s.execute(
            insert(OutboxRow).values(
                id=evento.id,
                tipo=evento.tipo,
                version=evento.version,
                ocurrido_en=evento.ocurrido_en,
                request_id=(get_contextvars().get("request_id") or None),
                datos=evento.datos,
                publicado_en=None,
                creado_en=evento.ocurrido_en,
            )
        )

    # --- mapeo ---------------------------------------------------------------------------------

    def _reserva(self, row: ReservaRow) -> Reserva:
        filas = self.s.execute(
            select(
                ItemReservaRow.id,
                ItemReservaRow.cantidad,
                ItemReservaRow.precio_unitario,
                InventarioSectorRow.sector_evento_id,
                InventarioSectorRow.nombre,
                InventarioSectorRow.tipo_sector,
                InventarioAsientoRow.asiento_evento_id,
                InventarioAsientoRow.fila,
                InventarioAsientoRow.numero,
            )
            .join(InventarioSectorRow, InventarioSectorRow.id == ItemReservaRow.inventario_sector_id)
            .outerjoin(InventarioAsientoRow, InventarioAsientoRow.id == ItemReservaRow.inventario_asiento_id)
            .where(ItemReservaRow.reserva_id == row.id)
            .order_by(ItemReservaRow.id)
        ).all()
        return Reserva(
            id=row.id,
            evento_id=row.evento_id,
            usuario_id=row.usuario_id,
            estado=EstadoReserva(row.estado),
            creada_en=row.creado_en,
            vence_en=row.vence_en,
            clave=row.clave_idempotencia,
            hash_solicitud=row.hash_solicitud,
            confirmada_en=row.confirmada_en,
            invitado_id=row.invitado_id,
            items=tuple(
                ItemReserva(
                    sector_evento_id=f.sector_evento_id,
                    sector_nombre=f.nombre,
                    tipo_sector=TipoSector(f.tipo_sector),
                    cantidad=f.cantidad,
                    precio_unitario=Precio.de(f.precio_unitario),
                    asiento_evento_id=f.asiento_evento_id,
                    fila=f.fila,
                    numero=f.numero,
                    id=f.id,
                )
                for f in filas
            ),
        )


class UnidadDeTrabajoReservasSql:
    """`with uow() as repo:` abre una transacción con `lock_timeout`; COMMIT al salir bien y
    ROLLBACK ante una excepción. Un lock no obtenido a tiempo o un deadlock → `ReservaOcupada`."""

    repo_cls: type[SqlReservas] = SqlReservas

    def __init__(self, engine: Engine, *, lock_timeout_ms: int = LOCK_TIMEOUT_MS) -> None:
        self.engine = engine
        self.lock_timeout_ms = lock_timeout_ms

    @contextmanager
    def __call__(self) -> Iterator[SqlReservas]:
        try:
            with Session(self.engine, expire_on_commit=False) as s, s.begin():
                s.execute(text(f"SET LOCAL lock_timeout = {int(self.lock_timeout_ms)}"))
                yield self.repo_cls(s)
        except DBAPIError as exc:
            if _sqlstate(exc) in SQLSTATES_REINTENTABLES:
                raise ReservaOcupada("la base no pudo bloquear el inventario a tiempo; reintentar") from exc
            raise


class RegistroDeIntentosSql:
    """`intento_reserva` en su propia transacción: el ROLLBACK de la reserva no borra la evidencia, y
    una falla del registro no revierte una reserva confirmada."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def registrar(self, intento: IntentoDeReserva) -> None:
        try:
            with Session(self.engine) as s, s.begin():
                s.execute(
                    insert(IntentoReservaRow).values(
                        clave_idempotencia=intento.clave,
                        evento_id=intento.evento_id,
                        usuario_id=intento.usuario_id,
                        invitado_id=intento.invitado_id,
                        reserva_id=intento.reserva_id,
                        resultado=intento.resultado.value,
                        codigo_error=intento.codigo_error,
                        detalle_error=intento.detalle_error,
                        duracion_ms=intento.duracion_ms,
                        creado_en=text("now()"),
                    )
                )
        except Exception as exc:  # noqa: BLE001  (el monitoreo nunca rompe la reserva)
            log.error("intento_reserva_no_registrado", error_type=type(exc).__name__, resultado=intento.resultado.value)
