"""Repositorios SQL y unidad de trabajo (PostgreSQL).

- Intentos: `SELECT ... FOR UPDATE` para las transiciones (bloqueo pesimista); `orden_id` único.
- Ledger: `UNIQUE (origen_tipo, origen_id)` en `transaccion`; el balance y la inmutabilidad los
  refuerzan triggers de la base.
- Retenciones: `INSERT ... ON CONFLICT DO NOTHING` y luego `FOR UPDATE`.
- Liquidaciones: advisory lock por owner.
- El outbox y la bitácora se escriben en la misma transacción que el cambio.
"""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from structlog.contextvars import get_contextvars

from payments.domain.comision import ComisionAplicada
from payments.domain.dinero import Dinero
from payments.domain.eventos import EventoDominio
from payments.domain.ledger import Transaccion
from payments.domain.liquidacion import LineaLiquidacion, Liquidacion
from payments.domain.pago import ABIERTOS, Cobro, EstadoCobro, EstadoIntento, IntentoDePago
from payments.domain.puertos import (
    ClaveDuplicada,
    CobroPendiente,
    OrdenDuplicada,
    RegistroIdempotencia,
)
from payments.domain.retencion import EstadoRetencion, RetencionDeEvento
from payments.infrastructure.models import (
    AsientoRow,
    BitacoraIntentoRow,
    CobroRow,
    IdempotenciaRow,
    IntentoPagoRow,
    LiquidacionLineaRow,
    LiquidacionRow,
    NotificacionGatewayRow,
    OutboxRow,
    RetencionEventoRow,
    TransaccionRow,
)

CERO = Decimal("0.00")


def _lock_key(texto: str) -> int:
    """Clave de advisory lock (bigint) estable para un texto."""
    return int.from_bytes(hashlib.sha256(texto.encode()).digest()[:8], "big", signed=True)


class SqlIntentos:
    def __init__(self, s: Session) -> None:
        self.s = s

    def _cobros(self, intento_ids: Sequence[str]) -> dict[str, list[Cobro]]:
        cobros: dict[str, list[Cobro]] = {i: [] for i in intento_ids}
        if intento_ids:
            rows = self.s.execute(
                select(CobroRow)
                .where(CobroRow.intento_id.in_(list(intento_ids)))
                .order_by(CobroRow.creado_en, CobroRow.id)
            ).scalars()
            for r in rows:
                cobros[r.intento_id].append(
                    Cobro(
                        r.id, r.gateway, EstadoCobro(r.estado), r.referencia, r.url_pago, r.creado_en, r.actualizado_en
                    )
                )
        return cobros

    def _a_dominio(self, r: IntentoPagoRow, cobros: list[Cobro]) -> IntentoDePago:
        monto = Dinero(r.monto, r.moneda)
        comision = ComisionAplicada(
            r.comision_porcentaje,
            Dinero(r.comision_fija, r.moneda),
            Dinero(r.comision, r.moneda),
            Dinero(r.neto, r.moneda),
        )
        return IntentoDePago(
            id=r.id,
            orden_id=r.orden_id,
            cliente_id=r.cliente_id,
            owner_id=r.owner_id,
            evento_id=r.evento_id,
            evento_nombre=r.evento_nombre,
            fin_evento=r.fin_evento,
            descripcion=r.descripcion,
            monto=monto,
            comision=comision,
            return_url=r.return_url,
            vence_en=r.vence_en,
            creado_en=r.creado_en,
            estado=EstadoIntento(r.estado),
            aprobado_en=r.aprobado_en,
            gateway_aprobado=r.gateway_aprobado,
            cobros=cobros,
        )

    def _uno(self, stmt, bloquear: bool) -> IntentoDePago | None:
        if bloquear:
            stmt = stmt.with_for_update()
        r = self.s.execute(stmt).scalar_one_or_none()
        return self._a_dominio(r, self._cobros([r.id])[r.id]) if r else None

    def agregar(self, intento: IntentoDePago) -> None:
        c = intento.comision
        try:
            with self.s.begin_nested():
                self.s.execute(
                    insert(IntentoPagoRow).values(
                        id=intento.id,
                        orden_id=intento.orden_id,
                        cliente_id=intento.cliente_id,
                        owner_id=intento.owner_id,
                        evento_id=intento.evento_id,
                        evento_nombre=intento.evento_nombre,
                        fin_evento=intento.fin_evento,
                        descripcion=intento.descripcion,
                        monto=intento.monto.monto,
                        moneda=intento.monto.moneda,
                        comision_porcentaje=c.porcentaje,
                        comision_fija=c.fija.monto,
                        comision=c.comision.monto,
                        neto=c.neto.monto,
                        return_url=intento.return_url,
                        estado=intento.estado.value,
                        vence_en=intento.vence_en,
                        creado_en=intento.creado_en,
                    )
                )
        except IntegrityError:
            raise OrdenDuplicada() from None
        self._guardar_cobros(intento)

    def _guardar_cobros(self, intento: IntentoDePago) -> None:
        for c in intento.cobros:
            stmt = insert(CobroRow).values(
                id=c.id,
                intento_id=intento.id,
                gateway=c.gateway,
                estado=c.estado.value,
                referencia=c.referencia,
                url_pago=c.url_pago,
                creado_en=c.creado_en,
                actualizado_en=c.actualizado_en,
            )
            self.s.execute(
                stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={k: stmt.excluded[k] for k in ("estado", "referencia", "url_pago", "actualizado_en")},
                )
            )

    def por_id(self, intento_id: str, *, bloquear: bool = False) -> IntentoDePago | None:
        return self._uno(select(IntentoPagoRow).where(IntentoPagoRow.id == intento_id), bloquear)

    def por_orden(self, orden_id: str) -> IntentoDePago | None:
        return self._uno(select(IntentoPagoRow).where(IntentoPagoRow.orden_id == orden_id), False)

    def por_cobro(self, gateway: str, referencia: str, *, bloquear: bool = False) -> IntentoDePago | None:
        intento_id = self.s.execute(
            select(CobroRow.intento_id).where(CobroRow.gateway == gateway, CobroRow.referencia == referencia)
        ).scalar_one_or_none()
        return self.por_id(intento_id, bloquear=bloquear) if intento_id else None

    def guardar(self, intento: IntentoDePago) -> None:
        self.s.execute(
            update(IntentoPagoRow)
            .where(IntentoPagoRow.id == intento.id)
            .values(
                estado=intento.estado.value, aprobado_en=intento.aprobado_en, gateway_aprobado=intento.gateway_aprobado
            )
        )
        self._guardar_cobros(intento)

    def ids_para_vencer(self, ahora: datetime, limite: int) -> list[str]:
        estados = [EstadoIntento.PENDIENTE.value, EstadoIntento.EN_GATEWAY.value]
        return list(
            self.s.execute(
                select(IntentoPagoRow.id)
                .where(IntentoPagoRow.estado.in_(estados), IntentoPagoRow.vence_en <= ahora)
                .order_by(IntentoPagoRow.vence_en)
                .limit(limite)
            ).scalars()
        )

    def cobros_sin_novedades(self, antes_de: datetime, limite: int) -> list[CobroPendiente]:
        rows = self.s.execute(
            select(CobroRow.intento_id, CobroRow.id, CobroRow.gateway, CobroRow.referencia)
            .join(IntentoPagoRow, IntentoPagoRow.id == CobroRow.intento_id)
            .where(
                CobroRow.estado.in_([e.value for e in ABIERTOS]),
                CobroRow.referencia.is_not(None),
                CobroRow.actualizado_en <= antes_de,
                IntentoPagoRow.estado == EstadoIntento.EN_GATEWAY.value,
            )
            .order_by(CobroRow.actualizado_en)
            .limit(limite)
        )
        return [CobroPendiente(*r) for r in rows]


class SqlIdempotencia:
    def __init__(self, s: Session) -> None:
        self.s = s

    def obtener(self, clave: str, operacion: str) -> RegistroIdempotencia | None:
        r = self.s.get(IdempotenciaRow, (clave, operacion))
        return RegistroIdempotencia(r.hash_cuerpo, r.codigo, r.respuesta) if r else None

    def guardar(self, clave: str, operacion: str, registro: RegistroIdempotencia) -> None:
        try:
            with self.s.begin_nested():
                self.s.execute(
                    insert(IdempotenciaRow).values(
                        clave=clave,
                        operacion=operacion,
                        hash_cuerpo=registro.hash_cuerpo,
                        codigo=registro.codigo,
                        respuesta=registro.respuesta,
                        creado_en=func.now(),
                    )
                )
        except IntegrityError:
            raise ClaveDuplicada() from None


class SqlLedger:
    def __init__(self, s: Session) -> None:
        self.s = s

    def registrar(self, transaccion: Transaccion) -> bool:
        insertada = self.s.execute(
            insert(TransaccionRow)
            .values(
                id=transaccion.id,
                origen_tipo=transaccion.origen_tipo,
                origen_id=transaccion.origen_id,
                descripcion=transaccion.descripcion[:300],
                creada_en=transaccion.creada_en,
            )
            .on_conflict_do_nothing(index_elements=["origen_tipo", "origen_id"])
            .returning(TransaccionRow.id)
        ).first()
        if insertada is None:
            return False
        self.s.execute(
            insert(AsientoRow).values(
                [
                    {
                        "transaccion_id": transaccion.id,
                        "cuenta": a.cuenta,
                        "debe": a.debe,
                        "haber": a.haber,
                        "evento_id": a.evento_id,
                    }
                    for a in transaccion.asientos
                ]
            )
        )
        return True

    def saldo(self, cuenta: str, *, evento_id: str | None = None) -> Decimal:
        stmt = select(func.coalesce(func.sum(AsientoRow.haber - AsientoRow.debe), 0)).where(AsientoRow.cuenta == cuenta)
        if evento_id is not None:
            stmt = stmt.where(AsientoRow.evento_id == evento_id)
        return Decimal(self.s.execute(stmt).scalar_one()).quantize(CERO)

    def saldos_por_evento(self, cuenta: str) -> dict[str, Decimal]:
        rows = self.s.execute(
            select(AsientoRow.evento_id, func.sum(AsientoRow.haber - AsientoRow.debe))
            .where(AsientoRow.cuenta == cuenta)
            .group_by(AsientoRow.evento_id)
            .order_by(AsientoRow.evento_id)
        )
        return {e: Decimal(v).quantize(CERO) for e, v in rows if e is not None and v != 0}

    def saldos(self) -> dict[str, Decimal]:
        rows = self.s.execute(
            select(AsientoRow.cuenta, func.sum(AsientoRow.haber - AsientoRow.debe))
            .group_by(AsientoRow.cuenta)
            .order_by(AsientoRow.cuenta)
        )
        return {c: Decimal(v).quantize(CERO) for c, v in rows}

    def owners_con_disponible(self) -> list[str]:
        rows = self.s.execute(
            select(AsientoRow.cuenta)
            .where(AsientoRow.cuenta.like("owner:%:disponible"))
            .group_by(AsientoRow.cuenta)
            .having(func.sum(AsientoRow.haber - AsientoRow.debe) > 0)
            .order_by(AsientoRow.cuenta)
        )
        return [c.removeprefix("owner:").removesuffix(":disponible") for c in rows.scalars()]


class SqlRetenciones:
    def __init__(self, s: Session) -> None:
        self.s = s

    @staticmethod
    def _a_dominio(r: RetencionEventoRow) -> RetencionDeEvento:
        return RetencionDeEvento(
            r.evento_id,
            r.owner_id,
            r.evento_nombre,
            r.fin_evento,
            r.libera_en,
            EstadoRetencion(r.estado),
            r.version,
            r.creada_en,
            r.actualizada_en,
        )

    def asegurar(self, retencion: RetencionDeEvento) -> tuple[RetencionDeEvento, bool]:
        creada = self.s.execute(
            insert(RetencionEventoRow)
            .values(
                evento_id=retencion.evento_id,
                owner_id=retencion.owner_id,
                evento_nombre=retencion.evento_nombre,
                fin_evento=retencion.fin_evento,
                libera_en=retencion.libera_en,
                estado=retencion.estado.value,
                version=retencion.version,
                creada_en=retencion.creada_en,
                actualizada_en=retencion.actualizada_en,
            )
            .on_conflict_do_nothing(index_elements=["evento_id"])
            .returning(RetencionEventoRow.evento_id)
        ).first()
        return self.por_evento(retencion.evento_id, bloquear=True), creada is not None

    def por_evento(self, evento_id: str, *, bloquear: bool = False) -> RetencionDeEvento | None:
        stmt = select(RetencionEventoRow).where(RetencionEventoRow.evento_id == evento_id)
        if bloquear:
            stmt = stmt.with_for_update()
        r = self.s.execute(stmt).scalar_one_or_none()
        return self._a_dominio(r) if r else None

    def guardar(self, r: RetencionDeEvento) -> None:
        self.s.execute(
            update(RetencionEventoRow)
            .where(RetencionEventoRow.evento_id == r.evento_id)
            .values(
                fin_evento=r.fin_evento,
                libera_en=r.libera_en,
                estado=r.estado.value,
                version=r.version,
                actualizada_en=r.actualizada_en,
            )
        )

    def ids_liberables(self, ahora: datetime, limite: int) -> list[str]:
        return list(
            self.s.execute(
                select(RetencionEventoRow.evento_id)
                .where(
                    RetencionEventoRow.estado == EstadoRetencion.RETENIDA.value, RetencionEventoRow.libera_en <= ahora
                )
                .order_by(RetencionEventoRow.libera_en)
                .limit(limite)
            ).scalars()
        )

    def listar(self, estado: EstadoRetencion | None = None) -> list[RetencionDeEvento]:
        stmt = select(RetencionEventoRow).order_by(RetencionEventoRow.libera_en)
        if estado is not None:
            stmt = stmt.where(RetencionEventoRow.estado == estado.value)
        return [self._a_dominio(r) for r in self.s.execute(stmt).scalars()]


class SqlLiquidaciones:
    def __init__(self, s: Session) -> None:
        self.s = s

    def bloquear_owner(self, owner_id: str) -> None:
        self.s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _lock_key(f"liquidacion:{owner_id}")})

    def agregar(self, liq: Liquidacion) -> None:
        self.s.execute(
            insert(LiquidacionRow).values(
                id=liq.id, owner_id=liq.owner_id, monto=liq.monto, estado=liq.estado, creada_en=liq.creada_en
            )
        )
        self.s.execute(
            insert(LiquidacionLineaRow).values(
                [{"liquidacion_id": liq.id, "evento_id": li.evento_id, "monto": li.monto} for li in liq.lineas]
            )
        )

    def listar(self, owner_id: str | None = None) -> list[Liquidacion]:
        stmt = select(LiquidacionRow).order_by(LiquidacionRow.creada_en.desc(), LiquidacionRow.id)
        if owner_id is not None:
            stmt = stmt.where(LiquidacionRow.owner_id == owner_id)
        rows = list(self.s.execute(stmt).scalars())
        lineas: dict[str, list[LineaLiquidacion]] = {r.id: [] for r in rows}
        if rows:
            for li in self.s.execute(
                select(LiquidacionLineaRow)
                .where(LiquidacionLineaRow.liquidacion_id.in_(list(lineas)))
                .order_by(LiquidacionLineaRow.evento_id)
            ).scalars():
                lineas[li.liquidacion_id].append(LineaLiquidacion(li.evento_id, li.monto))
        return [Liquidacion(r.owner_id, tuple(lineas[r.id]), r.creada_en, r.estado, r.id) for r in rows]

    def total_liquidado(self, owner_id: str) -> Decimal:
        total = self.s.execute(
            select(func.coalesce(func.sum(LiquidacionRow.monto), 0)).where(LiquidacionRow.owner_id == owner_id)
        ).scalar_one()
        return Decimal(total).quantize(CERO)


class SqlBitacora:
    def __init__(self, s: Session) -> None:
        self.s = s

    def registrar(self, intento_id: str | None, tipo: str, detalle: Mapping[str, Any], *, ts: datetime) -> None:
        self.s.execute(
            insert(BitacoraIntentoRow).values(intento_id=intento_id, tipo=tipo, detalle=dict(detalle), ts=ts)
        )

    def notificacion(
        self, *, gateway: str, referencia: str | None, firma_valida: bool, intento_id: str | None, ts: datetime
    ) -> None:
        self.s.execute(
            insert(NotificacionGatewayRow).values(
                gateway=gateway,
                referencia=(referencia or None) and referencia[:64],
                firma_valida=firma_valida,
                intento_id=intento_id,
                recibida_en=ts,
            )
        )


def outbox_payload(evento: EventoDominio, request_id: str | None) -> dict:
    return {
        "event_id": evento.event_id,
        "event_type": evento.event_type,
        "version": evento.version,
        "occurred_at": evento.occurred_at.isoformat(),
        "request_id": request_id,
        "data": evento.data,
    }


class SqlOutbox:
    def __init__(self, s: Session) -> None:
        self.s = s

    def registrar(self, evento: EventoDominio) -> None:
        request_id = get_contextvars().get("request_id")
        self.s.execute(
            insert(OutboxRow).values(
                event_id=evento.event_id,
                event_type=evento.event_type,
                version=evento.version,
                stream=evento.stream,
                payload=outbox_payload(evento, request_id),
                occurred_at=evento.occurred_at,
                request_id=request_id,
                intento_id=evento.data.get("intento_id"),
            )
        )


class SqlUnitOfWork:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def __enter__(self) -> "SqlUnitOfWork":
        self.session = Session(self.engine, expire_on_commit=False)
        self.session.begin()
        s = self.session
        self.intentos = SqlIntentos(s)
        self.idempotencia = SqlIdempotencia(s)
        self.ledger = SqlLedger(s)
        self.retenciones = SqlRetenciones(s)
        self.liquidaciones = SqlLiquidaciones(s)
        self.bitacora = SqlBitacora(s)
        self.outbox = SqlOutbox(s)
        return self

    def __exit__(self, *exc: object) -> None:
        try:
            if self.session.in_transaction():
                self.session.rollback()
        finally:
            self.session.close()

    def commit(self) -> None:
        self.session.commit()
