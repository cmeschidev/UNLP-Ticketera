"""Repositorios SQL y unidad de trabajo.

- Entrega: `tomar_pendiente` usa `FOR UPDATE SKIP LOCKED`, así dos procesos nunca toman la misma
  notificación y una lenta no bloquea a las demás.
- Una notificación por evento y destinatario: `UNIQUE (event_id, plantilla, user_id)`; el duplicado se
  traduce a `EventoDuplicado`.
- Envío directo: `INSERT ... ON CONFLICT DO NOTHING` y luego `SELECT ... FOR UPDATE` de la clave, así
  un pedido simultáneo con la misma clave espera al primero y lee su respuesta.
- Plantillas: el alta choca en la PK (`PlantillaDuplicada`) y la modificación es optimista
  (`UPDATE ... WHERE nombre = :n AND version = :v`; sin filas afectadas → `VersionDesactualizada`).

La unidad de trabajo confirma al salir del bloque sin errores y deshace si hubo una excepción.
"""

from datetime import UTC, datetime

from sqlalchemy import Engine, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from notifications.domain.canales import Canal
from notifications.domain.notificacion import EstadoNotificacion, Notificacion, Origen
from notifications.domain.plantillas import Plantilla
from notifications.domain.puertos import (
    ConteoCanal,
    EventoDuplicado,
    FiltroEnvios,
    FiltroPlantillas,
    PlantillaDuplicada,
    RegistroIdempotencia,
    VersionDesactualizada,
)
from notifications.infrastructure.models import IdempotenciaEnvioRow, NotificacionRow, PlantillaRow
from notifications.infrastructure.plantillas_json import (
    variables_a_json,
    variables_de_json,
    variantes_a_json,
    variantes_de_json,
)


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
        plantilla_version=n.plantilla_version,
        canal=n.canal.value,
        destino=n.destino,
        parametros=dict(n.parametros),
        secretos_cifrados=n.secretos_cifrados,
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
        canal=Canal(f.canal),
        destino=f.destino,
        plantilla_version=f.plantilla_version,
        secretos_cifrados=bytes(f.secretos_cifrados) if f.secretos_cifrados is not None else None,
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
        if filtro.canal is not None:
            stmt = stmt.where(NotificacionRow.canal == filtro.canal.value)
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

    def contar_por_canal(self, desde: datetime) -> dict[Canal, ConteoCanal]:
        fila = NotificacionRow
        pendiente = fila.estado == EstadoNotificacion.PENDIENTE.value
        reciente = fila.creada_en >= desde

        def cuantos(condicion) -> object:
            return func.count().filter(condicion)

        filas = self.s.execute(
            select(
                fila.canal,
                cuantos(pendiente),
                cuantos(and_(reciente, fila.estado == EstadoNotificacion.ENVIADA.value)),
                cuantos(and_(reciente, fila.estado == EstadoNotificacion.FALLIDA.value)),
            )
            .where(or_(pendiente, reciente))
            .group_by(fila.canal)
        ).all()
        return {Canal(canal): ConteoCanal(p, e, f) for canal, p, e, f in filas}

    def pendiente_mas_antiguo(self) -> datetime | None:
        return self.s.execute(
            select(func.min(NotificacionRow.creada_en)).where(
                NotificacionRow.estado == EstadoNotificacion.PENDIENTE.value
            )
        ).scalar_one_or_none()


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


def _plantilla_de_fila(f: PlantillaRow) -> Plantilla:
    email, sms = variantes_de_json(f.variantes)
    return Plantilla(
        nombre=f.nombre,
        descripcion=f.descripcion,
        variables=variables_de_json(f.variables),
        email=email,
        sms=sms,
        activa=f.activa,
        sistema=f.sistema,
        version=f.version,
        actualizada_en=f.actualizada_en,
        actualizada_por=f.actualizada_por,
        creada_en=f.creada_en,
    )


class SqlPlantillas:
    def __init__(self, session: Session) -> None:
        self.s = session

    def listar(self, filtro: FiltroPlantillas) -> list[Plantilla]:
        stmt = select(PlantillaRow).order_by(PlantillaRow.nombre)
        if filtro.activa is not None:
            stmt = stmt.where(PlantillaRow.activa == filtro.activa)
        if filtro.canal is not None:
            stmt = stmt.where(PlantillaRow.variantes.has_key(filtro.canal.value))
        return [_plantilla_de_fila(f) for f in self.s.execute(stmt).scalars().all()]

    def por_nombre(self, nombre: str) -> Plantilla | None:
        fila = self.s.get(PlantillaRow, nombre)
        return _plantilla_de_fila(fila) if fila else None

    def agregar(self, p: Plantilla) -> None:
        ahora = p.actualizada_en or datetime.now(UTC)
        resultado = self.s.execute(
            insert(PlantillaRow)
            .values(
                nombre=p.nombre,
                descripcion=p.descripcion,
                variables=variables_a_json(p.variables),
                variantes=variantes_a_json(p),
                activa=p.activa,
                sistema=p.sistema,
                version=p.version,
                creada_en=p.creada_en or ahora,
                actualizada_en=ahora,
                actualizada_por=p.actualizada_por,
            )
            .on_conflict_do_nothing(index_elements=["nombre"])
            .returning(PlantillaRow.nombre)  # con psycopg, `rowcount` de un INSERT ... ON CONFLICT no es confiable
        )
        if resultado.scalar_one_or_none() is None:
            raise PlantillaDuplicada(p.nombre)

    def actualizar(self, p: Plantilla, version_leida: int) -> None:
        resultado = self.s.execute(
            update(PlantillaRow)
            .where(PlantillaRow.nombre == p.nombre, PlantillaRow.version == version_leida)
            .values(
                descripcion=p.descripcion,
                variables=variables_a_json(p.variables),
                variantes=variantes_a_json(p),
                activa=p.activa,
                version=p.version,
                actualizada_en=p.actualizada_en or datetime.now(UTC),
                actualizada_por=p.actualizada_por,
            )
            .execution_options(synchronize_session=False)
        )
        if resultado.rowcount == 0:
            raise VersionDesactualizada(p.nombre)


class SqlUnitOfWork:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def __enter__(self) -> "SqlUnitOfWork":
        self.session = Session(self.engine, expire_on_commit=False)
        self.session.begin()
        self.notificaciones = SqlNotificaciones(self.session)
        self.idempotencia = SqlIdempotencia(self.session)
        self.plantillas = SqlPlantillas(self.session)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self.session.commit()
            elif self.session.in_transaction():
                self.session.rollback()
        finally:
            self.session.close()
