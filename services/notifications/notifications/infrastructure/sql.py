"""Repositorios SQL y unidad de trabajo.

- Entrega: `tomar_pendiente` usa `FOR UPDATE SKIP LOCKED`, así dos procesos nunca toman la misma
  notificación y una lenta no bloquea a las demás.
- Una notificación por evento: `UNIQUE (event_id, plantilla)`; el duplicado se traduce a `EventoDuplicado`.
- Envío directo: `INSERT ... ON CONFLICT DO NOTHING` y luego `SELECT ... FOR UPDATE` de la clave, así
  un pedido simultáneo con la misma clave espera al primero y lee su respuesta.

La unidad de trabajo confirma al salir del bloque sin errores y deshace si hubo una excepción.
"""

from datetime import UTC, datetime

from sqlalchemy import Engine, and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from notifications.domain.notificacion import EstadoNotificacion, Notificacion, Origen
from notifications.domain.puertos import EventoDuplicado, FiltroEnvios, RegistroIdempotencia
from notifications.infrastructure.models import IdempotenciaEnvioRow, NotificacionRow


class RelojDelSistema:
    def ahora(self) -> datetime:
        return datetime.now(UTC)


def _a_fila(n: Notificacion) -> NotificacionRow:
    return NotificacionRow(
        id=n.id,
        origen=n.origen.value,
        stream=n.stream,
        event_id=n.event_id,
        event_type=n.event_type,
        cliente=n.cliente,
        user_id=n.user_id,
        plantilla=n.plantilla,
        parametros=dict(n.parametros),
        estado=n.estado.value,
        intentos=n.intentos,
        proximo_intento_en=n.proximo_intento_en,
        ultimo_error=(n.ultimo_error or None) and n.ultimo_error[:500],
        creada_en=n.creada_en,
        enviada_en=n.enviada_en,
    )


def _a_dominio(f: NotificacionRow) -> Notificacion:
    return Notificacion(
        id=f.id,
        user_id=f.user_id,
        plantilla=f.plantilla,
        parametros=dict(f.parametros),
        origen=Origen(f.origen),
        creada_en=f.creada_en,
        stream=f.stream,
        event_id=f.event_id,
        event_type=f.event_type,
        cliente=f.cliente,
        estado=EstadoNotificacion(f.estado),
        intentos=f.intentos,
        proximo_intento_en=f.proximo_intento_en,
        ultimo_error=f.ultimo_error,
        enviada_en=f.enviada_en,
    )


class SqlNotificaciones:
    def __init__(self, session: Session) -> None:
        self.s = session

    def agregar(self, n: Notificacion) -> None:
        self.s.add(_a_fila(n))
        try:
            self.s.flush()
        except IntegrityError as exc:
            if "uq_notificacion_evento" in str(exc.orig):
                raise EventoDuplicado(n.event_id) from exc
            raise

    def guardar(self, n: Notificacion) -> None:
        self.s.merge(_a_fila(n))
        self.s.flush()

    def por_id(self, notificacion_id: str) -> Notificacion | None:
        fila = self.s.get(NotificacionRow, notificacion_id)
        return _a_dominio(fila) if fila else None

    def tomar_pendiente(self, ahora: datetime) -> Notificacion | None:
        fila = self.s.execute(
            select(NotificacionRow)
            .where(NotificacionRow.estado == EstadoNotificacion.PENDIENTE.value)
            .where(NotificacionRow.proximo_intento_en <= ahora)
            .order_by(NotificacionRow.creada_en)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()
        return _a_dominio(fila) if fila else None

    def listar(self, filtro: FiltroEnvios) -> tuple[list[Notificacion], str | None]:
        stmt = select(NotificacionRow)
        if filtro.estado is not None:
            stmt = stmt.where(NotificacionRow.estado == filtro.estado.value)
        if filtro.plantilla:
            stmt = stmt.where(NotificacionRow.plantilla == filtro.plantilla)
        if filtro.user_id:
            stmt = stmt.where(NotificacionRow.user_id == filtro.user_id)
        if filtro.desde:
            cursor = self.s.get(NotificacionRow, filtro.desde)
            if cursor is not None:
                stmt = stmt.where(
                    or_(
                        NotificacionRow.creada_en < cursor.creada_en,
                        and_(NotificacionRow.creada_en == cursor.creada_en, NotificacionRow.id < cursor.id),
                    )
                )
        stmt = stmt.order_by(NotificacionRow.creada_en.desc(), NotificacionRow.id.desc()).limit(filtro.limite + 1)
        filas = list(self.s.execute(stmt).scalars().all())
        siguiente = filas[filtro.limite - 1].id if len(filas) > filtro.limite else None
        return [_a_dominio(f) for f in filas[: filtro.limite]], siguiente


class SqlIdempotencia:
    def __init__(self, session: Session) -> None:
        self.s = session

    def reservar(self, cliente: str, clave: str, hash_cuerpo: str) -> RegistroIdempotencia:
        self.s.execute(
            insert(IdempotenciaEnvioRow)
            .values(cliente=cliente, clave=clave, hash_cuerpo=hash_cuerpo, creada_en=datetime.now(UTC))
            .on_conflict_do_nothing(index_elements=["cliente", "clave"])
        )
        fila = self.s.execute(
            select(IdempotenciaEnvioRow)
            .where(IdempotenciaEnvioRow.cliente == cliente, IdempotenciaEnvioRow.clave == clave)
            .with_for_update()
        ).scalar_one()
        self.s.refresh(fila)
        return RegistroIdempotencia(fila.cliente, fila.clave, fila.hash_cuerpo, fila.notificacion_id, fila.respuesta)

    def completar(self, cliente: str, clave: str, notificacion_id: str, respuesta: dict) -> None:
        fila = self.s.get(IdempotenciaEnvioRow, (cliente, clave))
        fila.notificacion_id = notificacion_id
        fila.respuesta = respuesta
        self.s.add(fila)
        self.s.flush()


class SqlUnitOfWork:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def __enter__(self) -> "SqlUnitOfWork":
        self.session = Session(self.engine, expire_on_commit=False)
        self.session.begin()
        self.notificaciones = SqlNotificaciones(self.session)
        self.idempotencia = SqlIdempotencia(self.session)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self.session.commit()
            elif self.session.in_transaction():
                self.session.rollback()
        finally:
            self.session.close()
