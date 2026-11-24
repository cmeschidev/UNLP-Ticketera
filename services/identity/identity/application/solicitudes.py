"""Casos de uso de solicitudes de roles: los de los servicios y los de los administradores.

Toda operación que cambia una solicitud bloquea primero la fila del usuario y después lee la
solicitud, igual que las que cambian roles o estado de la cuenta: así compiten en orden.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from identity.application.errors import (
    Conflicto,
    DatosInvalidos,
    NoEncontrado,
    NoPermitido,
    SolicitudYaDecidida,
)
from identity.application.use_cases import TAMANIO_MAXIMO_PAGINA, _buscar_bloqueado, _CasoDeUso, _rol
from identity.domain.errors import DatoInvalido
from identity.domain.permisos import Actor, puede_administrar_rol
from identity.domain.repositories import FiltroSolicitudes, UnitOfWork
from identity.domain.solicitud_rol import EstadoSolicitud, SolicitudNoPendiente, SolicitudRol
from identity.domain.usuario import Usuario
from identity.domain.values import Rol
from ticketera_logging import get_logger

log = get_logger("identity.application")


@dataclass(frozen=True)
class SolicitudView:
    """Lo que ve el servicio que la pidió."""

    id: str
    user_id: str
    rol: str
    servicio: str
    resumen: str
    link: str
    referencia: str | None
    estado: str
    creada_en: datetime
    actualizada_en: datetime
    decidida_en: datetime | None

    @classmethod
    def de(cls, s: SolicitudRol) -> "SolicitudView":
        return cls(**_campos(s))


@dataclass(frozen=True)
class SolicitudAdminView(SolicitudView):
    """Lo que ve un administrador."""

    email: str
    nombre: str
    decidida_por: str | None
    puede_decidir: bool
    decidida_por_email: str | None = None  # solo en el listado

    @classmethod
    def con(
        cls, s: SolicitudRol, usuario: Usuario, actor: Actor, decisor: Usuario | None = None
    ) -> "SolicitudAdminView":
        return cls(
            **_campos(s),
            email=usuario.email.valor,
            nombre=usuario.nombre,
            decidida_por=s.decidida_por,
            puede_decidir=s.pendiente and puede_administrar_rol(actor, s.rol, usuario.id, usuario.roles),
            decidida_por_email=decisor.email.valor if decisor else None,
        )


def _campos(s: SolicitudRol) -> dict:
    return {
        "id": s.id,
        "user_id": s.usuario_id,
        "rol": s.rol,
        "servicio": s.servicio,
        "resumen": s.resumen,
        "link": s.link,
        "referencia": s.referencia,
        "estado": s.estado.value,
        "creada_en": s.creada_en,
        "actualizada_en": s.actualizada_en,
        "decidida_en": s.decidida_en,
    }


@dataclass(frozen=True)
class PaginaSolicitudes:
    items: Sequence[SolicitudView]
    page: int
    size: int
    total: int


@dataclass(frozen=True)
class SolicitudCreada:
    solicitud: SolicitudView
    nueva: bool  # `False` si fue un reenvío


@dataclass(frozen=True)
class RolQuitado:
    user_id: str
    rol: str
    revocado: bool


def _filtro(
    *,
    page: int,
    size: int,
    estado: str | None = None,
    rol: str | None = None,
    servicio: str | None = None,
    usuario_id: str | None = None,
) -> FiltroSolicitudes:
    return FiltroSolicitudes(
        servicio=servicio,
        estado=EstadoSolicitud(estado) if estado else None,
        rol=rol or None,
        usuario_id=usuario_id or None,
        page=max(1, page),
        size=min(max(1, size), TAMANIO_MAXIMO_PAGINA),
    )


# --- Servicios -----------------------------------------------------------------------------------


class _CasoDeServicio(_CasoDeUso):
    def _rol_administrado(self, servicio: str, raw: str) -> Rol:
        rol = _rol(raw)
        if rol.valor not in self.deps.roles_administrados.get(servicio, frozenset()):
            raise NoPermitido("El servicio no puede administrar ese rol")
        return rol


class SolicitarRol(_CasoDeServicio):
    """Crea la solicitud, o actualiza la que el mismo servicio ya tiene pendiente."""

    def __call__(
        self, *, servicio: str, usuario_id: str, rol: str, resumen: str, link: str, referencia: str | None = None
    ) -> SolicitudCreada:
        rol_vo = self._rol_administrado(servicio, rol)
        datos = {
            "resumen": resumen,
            "link": link,
            "referencia": referencia,
            "origenes": self.deps.origenes_permitidos,
            "ahora": self.deps.clock.ahora(),
        }
        try:
            with self.deps.uow() as uow:
                usuario = _buscar_bloqueado(uow, usuario_id)
                if not usuario.activo:
                    raise Conflicto("La cuenta está inactiva")
                if usuario.tiene_rol(rol_vo.valor):
                    raise Conflicto("El usuario ya tiene ese rol")
                solicitud, evento = SolicitudRol.crear(usuario_id=usuario.id, rol=rol_vo, servicio=servicio, **datos)
                if uow.solicitudes.agregar(solicitud):
                    uow.outbox.registrar(evento)
                    uow.commit()
                    log.info("solicitud_rol_creada", solicitud_id=solicitud.id, rol=solicitud.rol, servicio=servicio)
                    return SolicitudCreada(SolicitudView.de(solicitud), nueva=True)
                pendiente = uow.solicitudes.pendiente(usuario.id, rol_vo.valor)
                if pendiente is None or pendiente.servicio != servicio:
                    raise Conflicto("Otro servicio ya tiene una solicitud pendiente de ese rol")
                pendiente.reenviar(**datos)
                uow.solicitudes.guardar(pendiente)
                uow.commit()
                return SolicitudCreada(SolicitudView.de(pendiente), nueva=False)
        except DatoInvalido as exc:
            raise DatosInvalidos({exc.campo: exc.mensaje}) from None


def _propia(uow: UnitOfWork, servicio: str, solicitud_id: str) -> SolicitudRol:
    """La solicitud del servicio. Una ajena no se distingue de una que no existe."""
    solicitud = uow.solicitudes.por_id(solicitud_id)
    if solicitud is None or solicitud.servicio != servicio:
        raise NoEncontrado("No existe la solicitud")
    return solicitud


class CancelarSolicitud(_CasoDeUso):
    def __call__(self, *, servicio: str, solicitud_id: str) -> SolicitudView:
        with self.deps.uow() as uow:
            _propia(uow, servicio, solicitud_id)
            _bloquear_usuario_de(uow, solicitud_id)
            solicitud = _propia(uow, servicio, solicitud_id)
            try:
                evento = solicitud.cancelar(ahora=self.deps.clock.ahora())
            except SolicitudNoPendiente as exc:
                raise SolicitudYaDecidida(exc.estado.value) from None
            if evento is not None:
                uow.solicitudes.guardar(solicitud)
                uow.outbox.registrar(evento)
            uow.commit()
            return SolicitudView.de(solicitud)


class ConsultarSolicitudPropia(_CasoDeUso):
    def __call__(self, *, servicio: str, solicitud_id: str) -> SolicitudView:
        with self.deps.uow() as uow:
            return SolicitudView.de(_propia(uow, servicio, solicitud_id))


class ListarSolicitudesPropias(_CasoDeUso):
    def __call__(
        self,
        *,
        servicio: str,
        estado: str | None = None,
        rol: str | None = None,
        usuario_id: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> PaginaSolicitudes:
        filtro = _filtro(page=page, size=size, estado=estado, rol=rol, usuario_id=usuario_id, servicio=servicio)
        with self.deps.uow() as uow:
            items, total = uow.solicitudes.listar(filtro)
            return PaginaSolicitudes([SolicitudView.de(s) for s in items], filtro.page, filtro.size, total)


class QuitarRolPorServicio(_CasoDeServicio):
    """Baja directa de un rol que el servicio tiene habilitado, sin aprobación ni solicitud."""

    def __call__(self, *, servicio: str, actor_id: str, usuario_id: str, rol: str) -> RolQuitado:
        rol_vo = self._rol_administrado(servicio, rol)
        with self.deps.uow() as uow:
            usuario = _buscar_bloqueado(uow, usuario_id)
            evento = usuario.revocar_rol(rol_vo, por=actor_id, ahora=self.deps.clock.ahora())
            revocado = evento is not None and uow.usuarios.quitar_rol(usuario.id, rol_vo.valor)
            if revocado:
                uow.outbox.registrar(evento)
            uow.commit()
        if revocado:
            log.info("rol_quitado_por_servicio", afectado_id=usuario_id, rol=rol_vo.valor, servicio=servicio)
        return RolQuitado(usuario_id, rol_vo.valor, revocado)


# --- Administradores -----------------------------------------------------------------------------


def _bloquear_usuario_de(uow: UnitOfWork, solicitud_id: str) -> Usuario:
    usuario_id = uow.solicitudes.usuario_de(solicitud_id)
    usuario = uow.usuarios.por_id_bloqueado(usuario_id) if usuario_id else None
    if usuario is None:
        raise NoEncontrado("No existe la solicitud")
    return usuario


class _DecidirSolicitud(_CasoDeUso):
    def __call__(self, *, actor: Actor, solicitud_id: str) -> SolicitudAdminView:
        with self.deps.uow() as uow:
            usuario = _bloquear_usuario_de(uow, solicitud_id)
            solicitud = uow.solicitudes.por_id(solicitud_id)
            if solicitud is None:
                raise NoEncontrado("No existe la solicitud")
            if not puede_administrar_rol(actor, solicitud.rol, usuario.id, usuario.roles):
                raise NoPermitido("No podés decidir esta solicitud")
            try:
                self._decidir(uow, actor, usuario, solicitud)
            except SolicitudNoPendiente as exc:
                raise SolicitudYaDecidida(exc.estado.value) from None
            uow.commit()
            log.info("solicitud_rol_decidida", solicitud_id=solicitud.id, estado=solicitud.estado.value)
            return SolicitudAdminView.con(solicitud, usuario, actor)

    def _decidir(self, uow: UnitOfWork, actor: Actor, usuario: Usuario, solicitud: SolicitudRol) -> None:
        raise NotImplementedError


class AprobarSolicitud(_DecidirSolicitud):
    def _decidir(self, uow: UnitOfWork, actor: Actor, usuario: Usuario, solicitud: SolicitudRol) -> None:
        ahora = self.deps.clock.ahora()
        evento = solicitud.aprobar(por=actor.id, ahora=ahora)
        uow.solicitudes.guardar(solicitud)
        uow.outbox.registrar(evento)
        asignado = usuario.asignar_rol(Rol.crear(solicitud.rol), por=actor.id, ahora=ahora)
        if asignado is not None and uow.usuarios.agregar_rol(usuario.id, solicitud.rol):
            uow.outbox.registrar(asignado)


class RechazarSolicitud(_DecidirSolicitud):
    def _decidir(self, uow: UnitOfWork, actor: Actor, usuario: Usuario, solicitud: SolicitudRol) -> None:
        evento = solicitud.rechazar(por=actor.id, ahora=self.deps.clock.ahora())
        uow.solicitudes.guardar(solicitud)
        uow.outbox.registrar(evento)


class ConsultarSolicitud(_CasoDeUso):
    def __call__(self, *, actor: Actor, solicitud_id: str) -> SolicitudAdminView:
        with self.deps.uow() as uow:
            solicitud = uow.solicitudes.por_id(solicitud_id)
            usuario = uow.usuarios.por_id(solicitud.usuario_id) if solicitud else None
            if usuario is None:
                raise NoEncontrado("No existe la solicitud")
            return SolicitudAdminView.con(solicitud, usuario, actor)


class ListarSolicitudes(_CasoDeUso):
    def __call__(
        self, *, actor: Actor, estado: str | None = None, rol: str | None = None, page: int = 1, size: int = 20
    ) -> PaginaSolicitudes:
        filtro = _filtro(page=page, size=size, estado=estado, rol=rol)
        with self.deps.uow() as uow:
            items, total = uow.solicitudes.listar(filtro)
            ids = {s.usuario_id for s in items} | {s.decidida_por for s in items if s.decidida_por}
            usuarios = {u.id: u for u in uow.usuarios.por_ids(list(ids))}
            vistas = [
                SolicitudAdminView.con(s, usuarios[s.usuario_id], actor, usuarios.get(s.decidida_por)) for s in items
            ]
            return PaginaSolicitudes(vistas, filtro.page, filtro.size, total)


class ContarSolicitudesPendientes(_CasoDeUso):
    def __call__(self) -> int:
        with self.deps.uow() as uow:
            return uow.solicitudes.contar_pendientes()
