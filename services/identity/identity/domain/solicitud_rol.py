"""Agregado `SolicitudRol`: el pedido de un servicio para que se apruebe un rol a un usuario.

El servicio dueño del rol validó sus condiciones y guarda los datos; la solicitud lleva solo un
resumen, un link al detalle y una referencia. Cada transición devuelve su evento, o `None` si no
hay cambio. Los eventos nunca llevan el resumen, el link ni datos personales.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from urllib.parse import urlsplit

from identity.domain.errors import DatoInvalido, DomainError
from identity.domain.events import EventoDominio
from identity.domain.values import Rol

SOLICITUD_CREADA = "SolicitudRolCreada"
SOLICITUD_APROBADA = "SolicitudRolAprobada"
SOLICITUD_RECHAZADA = "SolicitudRolRechazada"
SOLICITUD_CANCELADA = "SolicitudRolCancelada"
EVENTOS_SOLICITUD = frozenset({SOLICITUD_CREADA, SOLICITUD_APROBADA, SOLICITUD_RECHAZADA, SOLICITUD_CANCELADA})

RESUMEN_MAX = 500
LINK_MAX = 2048
REFERENCIA_MAX = 100


class EstadoSolicitud(StrEnum):
    PENDIENTE = "pendiente"
    APROBADA = "aprobada"
    RECHAZADA = "rechazada"
    CANCELADA = "cancelada"


class SolicitudNoPendiente(DomainError):
    """La solicitud ya tiene un estado final."""

    def __init__(self, estado: EstadoSolicitud) -> None:
        super().__init__(f"La solicitud ya está {estado}")
        self.estado = estado


def validar_resumen(raw: str) -> str:
    resumen = (raw or "").strip()
    if not 1 <= len(resumen) <= RESUMEN_MAX:
        raise DatoInvalido("resumen", f"El resumen debe tener entre 1 y {RESUMEN_MAX} caracteres")
    return resumen


def validar_referencia(raw: str | None) -> str | None:
    if raw is None:
        return None
    referencia = raw.strip()
    if not 1 <= len(referencia) <= REFERENCIA_MAX:
        raise DatoInvalido("referencia", f"La referencia debe tener entre 1 y {REFERENCIA_MAX} caracteres")
    return referencia


def validar_link(raw: str, origenes: Iterable[str]) -> str:
    """URL absoluta `http(s)` cuyo origen está permitido, sin espacios, controles ni barras invertidas."""
    link = raw or ""
    error = DatoInvalido("link", "El link debe ser una URL absoluta de un origen permitido")
    if not link or len(link) > LINK_MAX or "\\" in link or any(c.isspace() or not c.isprintable() for c in link):
        raise error
    try:
        partes = urlsplit(link)
    except ValueError:
        raise error from None
    origen = f"{partes.scheme}://{partes.netloc}".lower()
    if partes.scheme not in ("http", "https") or not partes.netloc or origen not in set(origenes):
        raise error
    return link


@dataclass
class SolicitudRol:
    id: str
    usuario_id: str
    rol: str
    servicio: str
    resumen: str
    link: str
    referencia: str | None
    estado: EstadoSolicitud
    creada_en: datetime
    actualizada_en: datetime
    decidida_por: str | None = None
    decidida_en: datetime | None = None

    @classmethod
    def crear(
        cls,
        *,
        usuario_id: str,
        rol: Rol,
        servicio: str,
        resumen: str,
        link: str,
        referencia: str | None,
        origenes: Iterable[str],
        ahora: datetime,
    ) -> tuple["SolicitudRol", EventoDominio]:
        solicitud = cls(
            id=str(uuid.uuid4()),
            usuario_id=usuario_id,
            rol=rol.valor,
            servicio=servicio,
            resumen=validar_resumen(resumen),
            link=validar_link(link, origenes),
            referencia=validar_referencia(referencia),
            estado=EstadoSolicitud.PENDIENTE,
            creada_en=ahora,
            actualizada_en=ahora,
        )
        return solicitud, solicitud._evento(SOLICITUD_CREADA, ahora)

    def _evento(self, tipo: str, ahora: datetime, **extra: str) -> EventoDominio:
        datos = {
            "solicitud_id": self.id,
            "user_id": self.usuario_id,
            "rol": self.rol,
            "servicio": self.servicio,
            "referencia": self.referencia,
        }
        return EventoDominio(tipo, ahora, {**datos, **extra})

    @property
    def pendiente(self) -> bool:
        return self.estado is EstadoSolicitud.PENDIENTE

    def _exigir_pendiente(self) -> None:
        if not self.pendiente:
            raise SolicitudNoPendiente(self.estado)

    def reenviar(
        self, *, resumen: str, link: str, referencia: str | None, origenes: Iterable[str], ahora: datetime
    ) -> None:
        self._exigir_pendiente()
        nuevos = validar_resumen(resumen), validar_link(link, origenes), validar_referencia(referencia)
        self.resumen, self.link, self.referencia = nuevos
        self.actualizada_en = ahora

    def _decidir(self, estado: EstadoSolicitud, tipo: str, por: str, ahora: datetime) -> EventoDominio:
        self._exigir_pendiente()
        self.estado = estado
        self.decidida_por = por
        self.decidida_en = self.actualizada_en = ahora
        return self._evento(tipo, ahora, decidida_por=por)

    def aprobar(self, *, por: str, ahora: datetime) -> EventoDominio:
        return self._decidir(EstadoSolicitud.APROBADA, SOLICITUD_APROBADA, por, ahora)

    def rechazar(self, *, por: str, ahora: datetime) -> EventoDominio:
        return self._decidir(EstadoSolicitud.RECHAZADA, SOLICITUD_RECHAZADA, por, ahora)

    def cancelar(self, *, ahora: datetime) -> EventoDominio | None:
        """La cancela el servicio que la pidió. Repetirla no cambia nada."""
        if self.estado is EstadoSolicitud.CANCELADA:
            return None
        self._exigir_pendiente()
        self.estado = EstadoSolicitud.CANCELADA
        self.actualizada_en = ahora
        return self._evento(SOLICITUD_CANCELADA, ahora)
