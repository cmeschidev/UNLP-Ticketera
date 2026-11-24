"""Agregado `Evento`; su `Sector` local vive en `catalog.domain.sector`.

El dominio valida la forma de los datos y las reglas de publicación con fecha y hora completas
en `America/Argentina/Buenos_Aires`. La transición de estado (`publicar`) es independiente de su
persistencia: el caso de uso del siguiente PR coordinará la secuencia validar → UPDATE condicional
y decidirá los permisos. Aquí no se decide autorización ni se abre una transacción de base.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from catalog.domain.errors import DatoInvalido, EventoYaPublicado, PublicacionInvalida
from catalog.domain.sector import Sector

ZONA_REFERENCIA = ZoneInfo("America/Argentina/Buenos_Aires")

NOMBRE_MAX = 200
LUGAR_MAX = 200
DIRECCION_MAX = 300


def _validar_texto(valor: str, campo: str, maximo: int) -> str:
    if not isinstance(valor, str):
        raise DatoInvalido(campo, f"El {campo} debe ser texto")
    texto = valor.strip()
    if not 1 <= len(texto) <= maximo:
        raise DatoInvalido(campo, f"El {campo} debe tener entre 1 y {maximo} caracteres")
    return texto


def _validar_opcional(valor: str | None, campo: str, maximo: int | None = None) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise DatoInvalido(campo, f"El {campo} debe ser texto")
    texto = valor.strip()
    if maximo is not None and len(texto) > maximo:
        raise DatoInvalido(campo, f"El {campo} no puede superar {maximo} caracteres")
    return texto or None


def _validar_id(valor: str, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise DatoInvalido(campo, f"El {campo} es obligatorio")
    return valor.strip()


def _validar_inicio_venta(valor: datetime) -> datetime:
    if not isinstance(valor, datetime):
        raise DatoInvalido("inicio_venta", "Debe ser una fecha y hora")
    if valor.tzinfo is None or valor.utcoffset() is None:
        raise DatoInvalido("inicio_venta", "Debe incluir zona horaria")
    return valor


@dataclass(frozen=True)
class DatosEdicionEvento:
    """Campos editables de un borrador, sin incluir identificadores ni estado."""

    nombre: str
    descripcion: str | None
    lugar: str
    direccion: str | None
    fecha_inicio: date
    hora_inicio: time
    inicio_venta: datetime


@dataclass
class Evento:
    """Evento del catálogo, con sus sectores como entidades locales."""

    id: str
    nombre: str
    descripcion: str | None
    fecha_inicio: date
    hora_inicio: time
    lugar: str
    direccion: str | None
    inicio_venta: datetime
    owner_id: str
    publicado: bool
    sectores: list[Sector] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.id = _validar_id(self.id, "id")
        self.owner_id = _validar_id(self.owner_id, "owner_id")
        self.nombre = _validar_texto(self.nombre, "nombre", NOMBRE_MAX)
        self.lugar = _validar_texto(self.lugar, "lugar", LUGAR_MAX)
        self.descripcion = _validar_opcional(self.descripcion, "descripcion")
        self.direccion = _validar_opcional(self.direccion, "direccion", DIRECCION_MAX)
        if not isinstance(self.fecha_inicio, date):
            raise DatoInvalido("fecha_inicio", "Debe ser una fecha")
        if not isinstance(self.hora_inicio, time):
            raise DatoInvalido("hora_inicio", "Debe ser una hora")
        self.inicio_venta = _validar_inicio_venta(self.inicio_venta)
        if not isinstance(self.publicado, bool):
            raise DatoInvalido("publicado", "Debe ser booleano")
        if not isinstance(self.sectores, (list, tuple)):
            raise DatoInvalido("sectores", "Debe ser una lista de sectores")
        self.sectores = list(self.sectores)
        for sector in self.sectores:
            if not isinstance(sector, Sector):
                raise DatoInvalido("sectores", "Cada sector debe ser un Sector")

    @classmethod
    def crear_borrador(
        cls,
        *,
        nombre: str,
        descripcion: str | None,
        lugar: str,
        direccion: str | None,
        fecha_inicio: date,
        hora_inicio: time,
        inicio_venta: datetime,
        owner_id: str,
    ) -> Evento:
        """Crea un borrador completo, sin sectores y con un ID UUID4 nuevo."""
        return cls(
            id=str(uuid4()),
            nombre=nombre,
            descripcion=descripcion,
            fecha_inicio=fecha_inicio,
            hora_inicio=hora_inicio,
            lugar=lugar,
            direccion=direccion,
            inicio_venta=inicio_venta,
            owner_id=owner_id,
            publicado=False,
            sectores=[],
        )

    def editar_basico(self, datos: DatosEdicionEvento) -> None:
        """Reemplaza los campos editables de un borrador, conservando su identidad."""
        if self.publicado:
            raise EventoYaPublicado()

        nombre = _validar_texto(datos.nombre, "nombre", NOMBRE_MAX)
        lugar = _validar_texto(datos.lugar, "lugar", LUGAR_MAX)
        descripcion = _validar_opcional(datos.descripcion, "descripcion")
        direccion = _validar_opcional(datos.direccion, "direccion", DIRECCION_MAX)
        if not isinstance(datos.fecha_inicio, date):
            raise DatoInvalido("fecha_inicio", "Debe ser una fecha")
        if not isinstance(datos.hora_inicio, time):
            raise DatoInvalido("hora_inicio", "Debe ser una hora")
        inicio_venta = _validar_inicio_venta(datos.inicio_venta)

        self.nombre = nombre
        self.lugar = lugar
        self.descripcion = descripcion
        self.direccion = direccion
        self.fecha_inicio = datos.fecha_inicio
        self.hora_inicio = datos.hora_inicio
        self.inicio_venta = inicio_venta

    def _inicio_local(self) -> datetime:
        """Compone el instante local y detecta horas inexistentes por cambio de horario."""
        hora = self.hora_inicio.replace(tzinfo=None, fold=0)
        local = datetime.combine(self.fecha_inicio, hora, tzinfo=ZONA_REFERENCIA)
        ida_y_vuelta = local.astimezone(UTC).astimezone(ZONA_REFERENCIA)
        if ida_y_vuelta.date() != local.date() or ida_y_vuelta.time().replace(tzinfo=None, fold=0) != hora:
            raise PublicacionInvalida("hora_inicio", "La hora indicada no existe en la zona horaria de referencia")
        return local

    def validar_publicacion(self, *, ahora: datetime | None = None) -> None:
        """Verifica las reglas de publicación antes de cualquier escritura."""
        if self.publicado:
            raise EventoYaPublicado()
        if not self.nombre.strip():
            raise PublicacionInvalida("nombre", "El nombre es obligatorio para publicar")
        if not self.lugar.strip():
            raise PublicacionInvalida("lugar", "El lugar es obligatorio para publicar")

        inicio_local = self._inicio_local()
        inicio_utc = inicio_local.astimezone(UTC)
        referencia = ahora if ahora is not None else datetime.now(ZONA_REFERENCIA)
        if referencia.tzinfo is None or referencia.utcoffset() is None:
            referencia = referencia.replace(tzinfo=ZONA_REFERENCIA)

        if self.fecha_inicio < referencia.astimezone(ZONA_REFERENCIA).date():
            raise PublicacionInvalida("fecha_inicio", "La fecha de inicio ya pasó")
        if inicio_local <= referencia:
            raise PublicacionInvalida("hora_inicio", "El inicio debe ser posterior al momento actual")
        if self.inicio_venta > inicio_utc:
            raise PublicacionInvalida("inicio_venta", "La venta no puede comenzar después del inicio")

    def publicar(self, *, ahora: datetime | None = None) -> None:
        """Ejecuta la transición de dominio; la persistencia la decide el caso de uso."""
        self.validar_publicacion(ahora=ahora)
        self.publicado = True

    def esta_publicado(self) -> bool:
        """Filtro de publicados: el catálogo solo muestra eventos publicados."""
        return self.publicado

    @property
    def precio_desde(self) -> Decimal | None:
        """Precio mínimo de sus sectores, o `None` si no tiene sectores."""
        if not self.sectores:
            return None
        return min(sector.precio for sector in self.sectores)
