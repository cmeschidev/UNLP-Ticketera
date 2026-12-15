"""Repositorios SQL y unidad de trabajo (PostgreSQL).

- Email único: índice único; el `IntegrityError` se traduce a `EmailDuplicado` (409).
- Roles: `INSERT ... ON CONFLICT DO NOTHING RETURNING` / `DELETE`, y el evento se registra solo
  si cambió una fila. Estado: `UPDATE ... WHERE activo = <anterior>`.
- Refresh tokens: `SELECT ... FOR UPDATE` sobre el token (bloqueo pesimista).
- Roles, estado y solicitudes de una cuenta: la fila del usuario se bloquea primero
  (`FOR NO KEY UPDATE`: serializa estas operaciones sin frenar los logins, cuya sesión tiene una
  clave foránea al usuario).
- El outbox se escribe en la misma transacción que el cambio, en el stream de su agregado.
- Tokens de recuperación: uno por cuenta (upsert), y se consumen con un `UPDATE ... RETURNING`
  condicional, así un token sirve una sola vez aunque lleguen dos confirmaciones a la vez.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Engine, delete, exists, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from structlog.contextvars import get_contextvars

from identity.domain.cliente_servicio import ClienteDeServicio
from identity.domain.events import EventoDominio
from identity.domain.recuperacion import TokenRecuperacion
from identity.domain.repositories import EmailDuplicado, FiltroSolicitudes, FiltroUsuarios
from identity.domain.sesion import RefreshToken, SesionRefresh
from identity.domain.solicitud_rol import EVENTOS_SOLICITUD, EstadoSolicitud, SolicitudRol
from identity.domain.usuario import Usuario
from identity.domain.values import Email
from identity.infrastructure.models import (
    ClienteServicioRolRow,
    ClienteServicioRow,
    OutboxRow,
    RefreshTokenRow,
    SesionRefreshRow,
    SolicitudRolRow,
    TokenRecuperacionRow,
    UsuarioRolRow,
    UsuarioRow,
)

# Streams de eventos de dominio: `<servicio>.<agregado>` (ADR-0004).
STREAM_USUARIO = "identity.usuario"
STREAM_SOLICITUD_ROL = "identity.solicitud_rol"
# Clave del advisory lock que serializa la sincronización de clientes de servicio entre réplicas.
LOCK_SINCRONIZAR_CLIENTES = 0x7C5E_0001


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class SqlUsuarios:
    def __init__(self, session: Session) -> None:
        self.s = session

    def _insert_row(self, usuario: Usuario):
        return insert(UsuarioRow).values(
            id=usuario.id,
            email=usuario.email.valor,
            nombre=usuario.nombre,
            password_hash=usuario.password_hash,
            activo=usuario.activo,
            creado_en=usuario.creado_en,
            version=usuario.version,
        )

    def _insert_roles(self, usuario: Usuario) -> None:
        if usuario.roles:
            self.s.execute(
                insert(UsuarioRolRow)
                .values([{"usuario_id": usuario.id, "rol": r} for r in sorted(usuario.roles)])
                .on_conflict_do_nothing()
            )

    def agregar(self, usuario: Usuario) -> None:
        try:
            with self.s.begin_nested():  # savepoint: la transacción sigue usable después del error
                self.s.execute(self._insert_row(usuario))
        except IntegrityError:
            raise EmailDuplicado() from None
        self._insert_roles(usuario)

    def agregar_si_no_existe(self, usuario: Usuario) -> bool:
        # RETURNING y no rowcount: SQLAlchemy solo garantiza rowcount para UPDATE y DELETE.
        insertado = self.s.execute(
            self._insert_row(usuario).on_conflict_do_nothing(index_elements=["email"]).returning(UsuarioRow.id)
        ).first()
        if insertado is None:
            return False
        self._insert_roles(usuario)
        return True

    def _roles(self, usuario_ids: Sequence[str]) -> dict[str, set[str]]:
        roles: dict[str, set[str]] = {uid: set() for uid in usuario_ids}
        if usuario_ids:
            rows = self.s.execute(
                select(UsuarioRolRow.usuario_id, UsuarioRolRow.rol).where(UsuarioRolRow.usuario_id.in_(usuario_ids))
            )
            for uid, rol in rows:
                roles[uid].add(rol)
        return roles

    @staticmethod
    def _to_domain(row: UsuarioRow, roles: set[str]) -> Usuario:
        return Usuario(
            id=row.id,
            email=Email(row.email),
            nombre=row.nombre,
            password_hash=row.password_hash,
            roles=roles,
            activo=row.activo,
            creado_en=row.creado_en,
            version=row.version,
        )

    def _one(self, condition) -> Usuario | None:
        row = self.s.execute(select(UsuarioRow).where(condition)).scalar_one_or_none()
        if row is None:
            return None
        return self._to_domain(row, self._roles([row.id])[row.id])

    def por_id(self, usuario_id: str) -> Usuario | None:
        return self._one(UsuarioRow.id == usuario_id)

    def por_id_bloqueado(self, usuario_id: str) -> Usuario | None:
        row = self.s.execute(
            select(UsuarioRow)
            .where(UsuarioRow.id == usuario_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        return self._to_domain(row, self._roles([row.id])[row.id]) if row else None

    def por_ids(self, usuario_ids: Sequence[str]) -> list[Usuario]:
        rows = self.s.execute(select(UsuarioRow).where(UsuarioRow.id.in_(usuario_ids))).scalars().all()
        roles = self._roles([r.id for r in rows])
        return [self._to_domain(r, roles[r.id]) for r in rows]

    def por_email(self, email: Email) -> Usuario | None:
        return self._one(UsuarioRow.email == email.valor)

    def listar(self, filtro: FiltroUsuarios) -> tuple[list[Usuario], int]:
        conditions = []
        if filtro.email:
            conditions.append(UsuarioRow.email.like(f"%{_escape_like(filtro.email)}%", escape="\\"))
        if filtro.rol:
            conditions.append(
                exists().where(UsuarioRolRow.usuario_id == UsuarioRow.id, UsuarioRolRow.rol == filtro.rol)
            )
        total = self.s.execute(select(func.count()).select_from(UsuarioRow).where(*conditions)).scalar_one()
        rows = (
            self.s.execute(
                select(UsuarioRow)
                .where(*conditions)
                .order_by(UsuarioRow.creado_en, UsuarioRow.id)
                .offset((filtro.page - 1) * filtro.size)
                .limit(filtro.size)
            )
            .scalars()
            .all()
        )
        roles = self._roles([r.id for r in rows])
        return [self._to_domain(r, roles[r.id]) for r in rows], total

    def agregar_rol(self, usuario_id: str, rol: str) -> bool:
        insertado = self.s.execute(
            insert(UsuarioRolRow)
            .values(usuario_id=usuario_id, rol=rol)
            .on_conflict_do_nothing()
            .returning(UsuarioRolRow.rol)
        ).first()
        return insertado is not None

    def quitar_rol(self, usuario_id: str, rol: str) -> bool:
        result = self.s.execute(
            delete(UsuarioRolRow).where(UsuarioRolRow.usuario_id == usuario_id, UsuarioRolRow.rol == rol)
        )
        return result.rowcount == 1

    def cambiar_activo(self, usuario_id: str, activo: bool) -> bool:
        result = self.s.execute(
            update(UsuarioRow)
            .where(UsuarioRow.id == usuario_id, UsuarioRow.activo.is_(not activo))
            .values(activo=activo, version=UsuarioRow.version + 1)
        )
        return result.rowcount == 1

    def cambiar_password(self, usuario_id: str, password_hash: str) -> None:
        self.s.execute(
            update(UsuarioRow)
            .where(UsuarioRow.id == usuario_id)
            .values(password_hash=password_hash, version=UsuarioRow.version + 1)
        )

    def contar_por_estado(self) -> tuple[int, int]:
        filas = self.s.execute(select(UsuarioRow.activo, func.count()).group_by(UsuarioRow.activo)).all()
        por_estado = {activo: n for activo, n in filas}
        return por_estado.get(True, 0), por_estado.get(False, 0)

    def contar_activos_por_rol(self) -> list[tuple[str, int]]:
        filas = self.s.execute(
            select(UsuarioRolRow.rol, func.count())
            .join(UsuarioRow, UsuarioRow.id == UsuarioRolRow.usuario_id)
            .where(UsuarioRow.activo.is_(True))
            .group_by(UsuarioRolRow.rol)
            .order_by(UsuarioRolRow.rol)
        ).all()
        return [(rol, n) for rol, n in filas]

    def contactos_admin(self) -> list[Usuario]:
        con_rol = exists().where(
            UsuarioRolRow.usuario_id == UsuarioRow.id, UsuarioRolRow.rol.in_(("admin", "identity:admin"))
        )
        rows = (
            self.s.execute(select(UsuarioRow).where(UsuarioRow.activo.is_(True), con_rol).order_by(UsuarioRow.email))
            .scalars()
            .all()
        )
        roles = self._roles([r.id for r in rows])
        return [self._to_domain(r, roles[r.id]) for r in rows]


class SqlSesiones:
    def __init__(self, session: Session) -> None:
        self.s = session

    def agregar(self, sesion: SesionRefresh, token: RefreshToken) -> None:
        self.s.execute(
            insert(SesionRefreshRow).values(
                id=sesion.id, usuario_id=sesion.usuario_id, creada_en=sesion.creada_en, revocada_en=sesion.revocada_en
            )
        )
        self._insert_token(token)

    def _insert_token(self, token: RefreshToken) -> None:
        self.s.execute(
            insert(RefreshTokenRow).values(
                id=token.id,
                sesion_id=token.sesion_id,
                token_hash=token.token_hash,
                emitido_en=token.emitido_en,
                vence_en=token.vence_en,
                rotado_en=token.rotado_en,
                reemplazado_por=token.reemplazado_por,
            )
        )

    def token_para_renovar(self, token_hash: str) -> tuple[SesionRefresh, RefreshToken] | None:
        token = self.s.execute(
            select(RefreshTokenRow).where(RefreshTokenRow.token_hash == token_hash).with_for_update()
        ).scalar_one_or_none()
        if token is None:
            return None
        sesion = self.s.execute(select(SesionRefreshRow).where(SesionRefreshRow.id == token.sesion_id)).scalar_one()
        return (
            SesionRefresh(
                id=sesion.id, usuario_id=sesion.usuario_id, creada_en=sesion.creada_en, revocada_en=sesion.revocada_en
            ),
            RefreshToken(
                id=token.id,
                sesion_id=token.sesion_id,
                token_hash=token.token_hash,
                emitido_en=token.emitido_en,
                vence_en=token.vence_en,
                rotado_en=token.rotado_en,
                reemplazado_por=token.reemplazado_por,
            ),
        )

    def guardar_renovacion(self, sesion: SesionRefresh, token: RefreshToken, nuevo: RefreshToken | None) -> None:
        if nuevo is not None:
            self._insert_token(nuevo)
        self.s.execute(
            update(RefreshTokenRow)
            .where(RefreshTokenRow.id == token.id)
            .values(rotado_en=token.rotado_en, reemplazado_por=token.reemplazado_por)
        )
        if sesion.revocada_en is not None:
            self.s.execute(
                update(SesionRefreshRow)
                .where(SesionRefreshRow.id == sesion.id, SesionRefreshRow.revocada_en.is_(None))
                .values(revocada_en=sesion.revocada_en)
            )

    def revocar_por_token(self, token_hash: str, ahora: datetime) -> bool:
        sesion_id = select(RefreshTokenRow.sesion_id).where(RefreshTokenRow.token_hash == token_hash).scalar_subquery()
        result = self.s.execute(
            update(SesionRefreshRow)
            .where(SesionRefreshRow.id == sesion_id, SesionRefreshRow.revocada_en.is_(None))
            .values(revocada_en=ahora)
        )
        return result.rowcount == 1

    def revocar_de_usuario(self, usuario_id: str, ahora: datetime) -> int:
        result = self.s.execute(
            update(SesionRefreshRow)
            .where(SesionRefreshRow.usuario_id == usuario_id, SesionRefreshRow.revocada_en.is_(None))
            .values(revocada_en=ahora)
        )
        return result.rowcount

    def borrar_vencidos(self, antes_de: datetime) -> int:
        """Borra los refresh tokens vencidos antes de `antes_de` y las sesiones que quedan vacías."""
        result = self.s.execute(delete(RefreshTokenRow).where(RefreshTokenRow.vence_en < antes_de))
        self.s.execute(
            delete(SesionRefreshRow).where(~exists().where(RefreshTokenRow.sesion_id == SesionRefreshRow.id))
        )
        return result.rowcount


class SqlClientes:
    """Clientes de servicio. `client_id` es clave primaria: un cliente nunca existe dos veces."""

    def __init__(self, session: Session) -> None:
        self.s = session

    def bloquear_para_sincronizar(self) -> None:
        self.s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_SINCRONIZAR_CLIENTES})

    def _a_dominio(self, rows: Sequence[ClienteServicioRow]) -> list[ClienteDeServicio]:
        roles: dict[str, set[str]] = {r.client_id: set() for r in rows}
        if rows:
            for client_id, rol in self.s.execute(
                select(ClienteServicioRolRow.client_id, ClienteServicioRolRow.rol).where(
                    ClienteServicioRolRow.client_id.in_(list(roles))
                )
            ):
                roles[client_id].add(rol)
        return [
            ClienteDeServicio(
                client_id=r.client_id,
                secret_hash=r.secret_hash,
                roles=frozenset(roles[r.client_id]),
                activo=r.activo,
                creado_en=r.creado_en,
                actualizado_en=r.actualizado_en,
            )
            for r in rows
        ]

    def por_id(self, client_id: str) -> ClienteDeServicio | None:
        row = self.s.execute(
            select(ClienteServicioRow).where(ClienteServicioRow.client_id == client_id)
        ).scalar_one_or_none()
        return self._a_dominio([row])[0] if row else None

    def todos(self) -> list[ClienteDeServicio]:
        rows = self.s.execute(select(ClienteServicioRow).order_by(ClienteServicioRow.client_id)).scalars().all()
        return self._a_dominio(rows)

    def guardar(self, cliente: ClienteDeServicio) -> None:
        valores = {
            "client_id": cliente.client_id,
            "secret_hash": cliente.secret_hash,
            "activo": cliente.activo,
            "creado_en": cliente.creado_en,
            "actualizado_en": cliente.actualizado_en,
        }
        stmt = insert(ClienteServicioRow).values(**valores)
        self.s.execute(
            stmt.on_conflict_do_update(
                index_elements=["client_id"],
                set_={k: stmt.excluded[k] for k in ("secret_hash", "activo", "actualizado_en")},
            )
        )
        self.s.execute(delete(ClienteServicioRolRow).where(ClienteServicioRolRow.client_id == cliente.client_id))
        if cliente.roles:
            self.s.execute(
                insert(ClienteServicioRolRow).values(
                    [{"client_id": cliente.client_id, "rol": r} for r in sorted(cliente.roles)]
                )
            )


class SqlSolicitudes:
    def __init__(self, session: Session) -> None:
        self.s = session

    @staticmethod
    def _valores(s: SolicitudRol) -> dict:
        return {
            "id": s.id,
            "usuario_id": s.usuario_id,
            "rol": s.rol,
            "servicio": s.servicio,
            "resumen": s.resumen,
            "link": s.link,
            "referencia": s.referencia,
            "estado": s.estado.value,
            "creada_en": s.creada_en,
            "actualizada_en": s.actualizada_en,
            "decidida_por": s.decidida_por,
            "decidida_en": s.decidida_en,
        }

    @staticmethod
    def _a_dominio(row: SolicitudRolRow) -> SolicitudRol:
        return SolicitudRol(
            id=row.id,
            usuario_id=row.usuario_id,
            rol=row.rol,
            servicio=row.servicio,
            resumen=row.resumen,
            link=row.link,
            referencia=row.referencia,
            estado=EstadoSolicitud(row.estado),
            creada_en=row.creada_en,
            actualizada_en=row.actualizada_en,
            decidida_por=row.decidida_por,
            decidida_en=row.decidida_en,
        )

    def _buscar(self, *condiciones) -> list[SolicitudRol]:
        stmt = select(SolicitudRolRow).where(*condiciones).order_by(SolicitudRolRow.creada_en, SolicitudRolRow.id)
        rows = self.s.execute(stmt.execution_options(populate_existing=True)).scalars().all()
        return [self._a_dominio(r) for r in rows]

    def agregar(self, solicitud: SolicitudRol) -> bool:
        insertada = self.s.execute(
            insert(SolicitudRolRow)
            .values(**self._valores(solicitud))
            .on_conflict_do_nothing(index_elements=["usuario_id", "rol"], index_where=text("estado = 'pendiente'"))
            .returning(SolicitudRolRow.id)
        ).first()
        return insertada is not None

    def usuario_de(self, solicitud_id: str) -> str | None:
        return self.s.execute(
            select(SolicitudRolRow.usuario_id).where(SolicitudRolRow.id == solicitud_id)
        ).scalar_one_or_none()

    def por_id(self, solicitud_id: str) -> SolicitudRol | None:
        return next(iter(self._buscar(SolicitudRolRow.id == solicitud_id)), None)

    def pendiente(self, usuario_id: str, rol: str) -> SolicitudRol | None:
        return next(
            iter(
                self._buscar(
                    SolicitudRolRow.usuario_id == usuario_id,
                    SolicitudRolRow.rol == rol,
                    SolicitudRolRow.estado == EstadoSolicitud.PENDIENTE.value,
                )
            ),
            None,
        )

    def pendientes_de(self, usuario_id: str) -> list[SolicitudRol]:
        return self._buscar(
            SolicitudRolRow.usuario_id == usuario_id, SolicitudRolRow.estado == EstadoSolicitud.PENDIENTE.value
        )

    def guardar(self, solicitud: SolicitudRol) -> None:
        valores = self._valores(solicitud)
        self.s.execute(update(SolicitudRolRow).where(SolicitudRolRow.id == valores.pop("id")).values(**valores))

    def listar(self, filtro: FiltroSolicitudes) -> tuple[list[SolicitudRol], int]:
        condiciones = []
        if filtro.servicio:
            condiciones.append(SolicitudRolRow.servicio == filtro.servicio)
        if filtro.estado:
            condiciones.append(SolicitudRolRow.estado == filtro.estado.value)
        if filtro.rol:
            condiciones.append(SolicitudRolRow.rol == filtro.rol)
        if filtro.usuario_id:
            condiciones.append(SolicitudRolRow.usuario_id == filtro.usuario_id)
        total = self.s.execute(select(func.count()).select_from(SolicitudRolRow).where(*condiciones)).scalar_one()
        orden = (SolicitudRolRow.creada_en, SolicitudRolRow.id)
        if filtro.estado is not EstadoSolicitud.PENDIENTE:
            orden = tuple(c.desc() for c in orden)
        rows = (
            self.s.execute(
                select(SolicitudRolRow)
                .where(*condiciones)
                .order_by(*orden)
                .offset((filtro.page - 1) * filtro.size)
                .limit(filtro.size)
            )
            .scalars()
            .all()
        )
        return [self._a_dominio(r) for r in rows], total

    def contar_pendientes(self) -> int:
        return self.s.execute(
            select(func.count())
            .select_from(SolicitudRolRow)
            .where(SolicitudRolRow.estado == EstadoSolicitud.PENDIENTE.value)
        ).scalar_one()


def stream_de(event_type: str) -> str:
    """Un stream por agregado: entre los dos no hay orden garantizado."""
    return STREAM_SOLICITUD_ROL if event_type in EVENTOS_SOLICITUD else STREAM_USUARIO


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
    def __init__(self, session: Session) -> None:
        self.s = session

    def registrar(self, evento: EventoDominio) -> None:
        request_id = get_contextvars().get("request_id")
        self.s.execute(
            insert(OutboxRow).values(
                event_id=evento.event_id,
                event_type=evento.event_type,
                version=evento.version,
                stream=stream_de(evento.event_type),
                payload=outbox_payload(evento, request_id),
                occurred_at=evento.occurred_at,
                request_id=request_id,
            )
        )

    def contar_sin_publicar(self) -> int:
        return self.s.execute(
            select(func.count()).select_from(OutboxRow).where(OutboxRow.published_at.is_(None))
        ).scalar_one()


class SqlRecuperaciones:
    def __init__(self, session: Session) -> None:
        self.s = session

    def guardar(self, token: TokenRecuperacion) -> None:
        valores = {
            "token_hash": token.token_hash,
            "creado_en": token.creado_en,
            "vence_en": token.vence_en,
            "usado_en": token.usado_en,
        }
        self.s.execute(
            insert(TokenRecuperacionRow)
            .values(usuario_id=token.usuario_id, **valores)
            .on_conflict_do_update(index_elements=[TokenRecuperacionRow.usuario_id], set_=valores)
        )

    def anular(self, usuario_id: str, token_hash: str) -> bool:
        result = self.s.execute(
            delete(TokenRecuperacionRow).where(
                TokenRecuperacionRow.usuario_id == usuario_id, TokenRecuperacionRow.token_hash == token_hash
            )
        )
        return result.rowcount == 1

    def consumir(self, token_hash: str, ahora: datetime) -> str | None:
        return self.s.execute(
            update(TokenRecuperacionRow)
            .where(
                TokenRecuperacionRow.token_hash == token_hash,
                TokenRecuperacionRow.usado_en.is_(None),
                TokenRecuperacionRow.vence_en > ahora,
            )
            .values(usado_en=ahora)
            .returning(TokenRecuperacionRow.usuario_id)
        ).scalar_one_or_none()

    def borrar_viejos(self, antes_de: datetime) -> int:
        result = self.s.execute(
            delete(TokenRecuperacionRow).where(
                func.coalesce(TokenRecuperacionRow.usado_en, TokenRecuperacionRow.vence_en) < antes_de
            )
        )
        return result.rowcount


class SqlUnitOfWork:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def __enter__(self) -> "SqlUnitOfWork":
        self.session = Session(self.engine, expire_on_commit=False)
        self.session.begin()
        self.usuarios = SqlUsuarios(self.session)
        self.sesiones = SqlSesiones(self.session)
        self.clientes = SqlClientes(self.session)
        self.solicitudes = SqlSolicitudes(self.session)
        self.recuperaciones = SqlRecuperaciones(self.session)
        self.outbox = SqlOutbox(self.session)
        return self

    def __exit__(self, *exc: object) -> None:
        try:
            if self.session.in_transaction():
                self.session.rollback()
        finally:
            self.session.close()

    def commit(self) -> None:
        self.session.commit()
