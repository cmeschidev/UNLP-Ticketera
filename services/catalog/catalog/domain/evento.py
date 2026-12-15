"""Agregado `Evento`; su `Sector` local vive en `catalog.domain.sector`.

El dominio valida la forma de los datos y la regla temporal estricta (`inicio_venta < inicio`) en
alta, edición y publicación, con fecha y hora completas en `America/Argentina/Buenos_Aires`.
La transición de estado (`publicar`) es independiente de su
persistencia: los casos de uso coordinan la secuencia validar → UPDATE condicional y deciden los
permisos. Aquí no se decide autorización ni se abre una transacción de base.

El tipo y las dos rutas de imagen son opcionales en el agregado; publicar exige el tipo. Las rutas
de imagen son relativas a los assets de catalog y se validan con una lista de permitidos.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from decimal import Decimal
from enum import StrEnum
from uuid import uuid4
from zoneinfo import ZoneInfo

from catalog.domain.errors import (
    DatoInvalido,
    EventoYaPublicado,
    PublicacionInvalida,
    SectorDuplicado,
    SectorNoPertenece,
)
from catalog.domain.sector import DatosSector, Sector

ZONA_REFERENCIA = ZoneInfo("America/Argentina/Buenos_Aires")

NOMBRE_MAX = 200
LUGAR_MAX = 200
DESCRIPCION_MAX = 1000
DIRECCION_MAX = 300
CIUDAD_MAX = 100
PROVINCIA_MAX = 100

MENSAJE_VENTA_ANTERIOR = "El inicio de venta debe ser anterior a la fecha y hora del evento"
MENSAJE_FIN_INCOMPLETO = "Completá la fecha y la hora de fin del evento"
MENSAJE_FIN_POSTERIOR = "El fin del evento debe ser posterior a su inicio"
MENSAJE_TIPO_OBLIGATORIO = "Elegí el tipo del evento antes de publicarlo"
MENSAJE_SECTORES_OBLIGATORIOS = "El evento debe tener al menos un sector válido para publicarse"

IMAGEN_MAX = 200
# Segmentos en minúscula separados por "/", con extensión de imagen: sin esquema, sin "/" inicial,
# sin "\" y sin "..". Se permite lo conocido en lugar de prohibir lo raro.
_RUTA_IMAGEN = re.compile(r"[a-z0-9_-]+(?:/[a-z0-9_-]+)*\.(?:jpg|png|webp|svg)")


class TipoEvento(StrEnum):
    """Lista fija de tipos de evento; cada uno tiene su color de talón en la landing."""

    CONCIERTO = "concierto"
    JAZZ = "jazz"
    TEATRO = "teatro"
    ELECTRONICA = "electronica"
    FOLK = "folk"
    DANZA = "danza"


def validar_tipo(valor: TipoEvento | str | None) -> TipoEvento | None:
    """Convierte el tipo a `TipoEvento`, o `None`; un valor fuera de la lista es `DatoInvalido`."""
    if valor is None:
        return None
    try:
        return TipoEvento(valor)
    except ValueError:
        raise DatoInvalido("tipo", "El tipo de evento no es válido") from None


def validar_ruta_imagen(valor: str | None, campo: str) -> str | None:
    """Acepta solo rutas relativas a los assets de catalog, como `eventos/jazz-tile.jpg`."""
    if valor is None:
        return None
    if not isinstance(valor, str) or len(valor) > IMAGEN_MAX or not _RUTA_IMAGEN.fullmatch(valor):
        raise DatoInvalido(campo, "La imagen debe ser una ruta relativa dentro de los assets de catalog")
    return valor


def inicio_utc_de(fecha_inicio: date, hora_inicio: time) -> datetime:
    """Compone el inicio en la zona de referencia y lo devuelve en UTC."""
    hora = hora_inicio.replace(tzinfo=None, fold=0)
    return datetime.combine(fecha_inicio, hora, tzinfo=ZONA_REFERENCIA).astimezone(UTC)


def _validar_venta_anterior(
    inicio_venta: datetime,
    fecha_inicio: date,
    hora_inicio: time,
    error: type[DatoInvalido] | type[PublicacionInvalida],
) -> None:
    """Exige `inicio_venta < inicio`; se rechazan la igualdad y la venta posterior."""
    if inicio_venta >= inicio_utc_de(fecha_inicio, hora_inicio):
        raise error("inicio_venta", MENSAJE_VENTA_ANTERIOR)


def _validar_fin(
    fecha_fin: date | None,
    hora_fin: time | None,
    fecha_inicio: date,
    hora_inicio: time,
) -> tuple[date | None, time | None]:
    """Exige que el fin esté completo y sea estrictamente posterior al inicio.

    Ambos campos son opcionales para conservar los eventos anteriores al fin; si uno está, el otro
    también. El fin se compone en `America/Argentina/Buenos_Aires`, como el inicio.
    """
    if fecha_fin is None and hora_fin is None:
        return None, None
    if fecha_fin is None or hora_fin is None:
        raise DatoInvalido("fecha_fin", MENSAJE_FIN_INCOMPLETO)
    if not isinstance(fecha_fin, date) or isinstance(fecha_fin, datetime):
        raise DatoInvalido("fecha_fin", "Debe ser una fecha")
    if not isinstance(hora_fin, time):
        raise DatoInvalido("hora_fin", "Debe ser una hora")
    if inicio_utc_de(fecha_fin, hora_fin) <= inicio_utc_de(fecha_inicio, hora_inicio):
        raise DatoInvalido("hora_fin", MENSAJE_FIN_POSTERIOR)
    return fecha_fin, hora_fin


def normalizar_texto_obligatorio(
    valor: str,
    campo: str,
    maximo: int,
    *,
    permitir_saltos: bool = False,
) -> str:
    """Normaliza y valida un texto obligatorio; la reutilizan dominio, API e interfaz.

    Se normaliza en NFC y se recortan los extremos. Se rechazan NUL, caracteres de control y
    contenido sin letras ni números. Los saltos de línea solo se admiten en la descripción.
    No se sanitiza ni se filtra puntuación legítima: la defensa contra inyección sigue siendo SQL
    enlazado y renderizado como texto.
    """
    if not isinstance(valor, str):
        raise DatoInvalido(campo, f"El {campo} debe ser texto")
    texto = unicodedata.normalize("NFC", valor)
    if permitir_saltos:
        texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = texto.strip()
    if not texto:
        raise DatoInvalido(campo, f"El {campo} es obligatorio")
    if len(texto) > maximo:
        raise DatoInvalido(campo, f"El {campo} no puede superar {maximo} caracteres")
    permitidos = {"\n"} if permitir_saltos else set()
    if any(unicodedata.category(caracter) == "Cc" and caracter not in permitidos for caracter in texto):
        raise DatoInvalido(campo, f"El {campo} contiene caracteres no permitidos")
    if not any(caracter.isalnum() for caracter in texto):
        raise DatoInvalido(campo, f"El {campo} debe incluir letras o números")
    return texto


def _validar_texto(valor: str, campo: str, maximo: int) -> str:
    return normalizar_texto_obligatorio(valor, campo, maximo)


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
    tipo: TipoEvento | str | None = None
    fecha_fin: date | None = None
    hora_fin: time | None = None
    ciudad: str | None = None
    provincia: str | None = None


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
    tipo: TipoEvento | None = None
    imagen_hero: str | None = None
    imagen_tile: str | None = None
    fecha_fin: date | None = None
    hora_fin: time | None = None
    ciudad: str | None = None
    provincia: str | None = None

    def __post_init__(self) -> None:
        self.id = _validar_id(self.id, "id")
        self.owner_id = _validar_id(self.owner_id, "owner_id")
        self.nombre = _validar_texto(self.nombre, "nombre", NOMBRE_MAX)
        self.lugar = _validar_texto(self.lugar, "lugar", LUGAR_MAX)
        self.descripcion = _validar_opcional(self.descripcion, "descripcion")
        self.direccion = _validar_opcional(self.direccion, "direccion", DIRECCION_MAX)
        self.ciudad = _validar_opcional(self.ciudad, "ciudad", CIUDAD_MAX)
        self.provincia = _validar_opcional(self.provincia, "provincia", PROVINCIA_MAX)
        if not isinstance(self.fecha_inicio, date):
            raise DatoInvalido("fecha_inicio", "Debe ser una fecha")
        if not isinstance(self.hora_inicio, time):
            raise DatoInvalido("hora_inicio", "Debe ser una hora")
        self.fecha_fin, self.hora_fin = _validar_fin(self.fecha_fin, self.hora_fin, self.fecha_inicio, self.hora_inicio)
        self.inicio_venta = _validar_inicio_venta(self.inicio_venta)
        if not isinstance(self.publicado, bool):
            raise DatoInvalido("publicado", "Debe ser booleano")
        if not isinstance(self.sectores, (list, tuple)):
            raise DatoInvalido("sectores", "Debe ser una lista de sectores")
        self.sectores = list(self.sectores)
        for sector in self.sectores:
            if not isinstance(sector, Sector):
                raise DatoInvalido("sectores", "Cada sector debe ser un Sector")
        self.tipo = validar_tipo(self.tipo)
        self.imagen_hero = validar_ruta_imagen(self.imagen_hero, "imagen_hero")
        self.imagen_tile = validar_ruta_imagen(self.imagen_tile, "imagen_tile")

    @classmethod
    def crear_borrador(
        cls,
        *,
        nombre: str,
        descripcion: str,
        lugar: str,
        direccion: str,
        fecha_inicio: date,
        hora_inicio: time,
        inicio_venta: datetime,
        owner_id: str,
        tipo: TipoEvento | str | None = None,
        sectores: Sequence[DatosSector] | None = None,
        fecha_fin: date | None = None,
        hora_fin: time | None = None,
        ciudad: str | None = None,
        provincia: str | None = None,
    ) -> Evento:
        """Crea un borrador completo, con un ID UUID4 nuevo y los sectores indicados."""
        evento = cls(
            id=str(uuid4()),
            nombre=normalizar_texto_obligatorio(nombre, "nombre", NOMBRE_MAX),
            descripcion=normalizar_texto_obligatorio(descripcion, "descripcion", DESCRIPCION_MAX, permitir_saltos=True),
            fecha_inicio=fecha_inicio,
            hora_inicio=hora_inicio,
            lugar=normalizar_texto_obligatorio(lugar, "lugar", LUGAR_MAX),
            direccion=normalizar_texto_obligatorio(direccion, "direccion", DIRECCION_MAX),
            inicio_venta=inicio_venta,
            owner_id=owner_id,
            publicado=False,
            sectores=[],
            tipo=tipo,
            fecha_fin=fecha_fin,
            hora_fin=hora_fin,
            ciudad=_validar_opcional(ciudad, "ciudad", CIUDAD_MAX),
            provincia=_validar_opcional(provincia, "provincia", PROVINCIA_MAX),
        )
        _validar_venta_anterior(evento.inicio_venta, fecha_inicio, hora_inicio, DatoInvalido)
        if sectores:
            evento.reemplazar_sectores(sectores)
        return evento

    def reemplazar_sectores(self, datos: Sequence[DatosSector]) -> None:
        """Reemplaza la configuración de sectores de un borrador.

        Un `id` ausente crea un sector nuevo; un `id` presente solo se conserva si pertenece al
        evento. Los ids repetidos o ajenos se rechazan antes de mutar el agregado, de modo que una
        lista inválida no deja el evento a medio actualizar.
        """
        if self.publicado:
            raise EventoYaPublicado()
        if not isinstance(datos, (list, tuple)):
            raise DatoInvalido("sectores", "Debe ser una lista de sectores")

        ids = [dato.id for dato in datos if isinstance(dato, DatosSector) and dato.id is not None]
        if len(ids) != len(set(ids)):
            raise SectorDuplicado()
        existentes = {sector.id for sector in self.sectores}
        for dato in datos:
            if not isinstance(dato, DatosSector):
                raise DatoInvalido("sectores", "Cada sector debe tener datos válidos")
            if dato.id is not None and dato.id not in existentes:
                raise SectorNoPertenece()

        nuevos: list[Sector] = []
        for dato in datos:
            nuevo_id = str(uuid4()) if dato.id is None else dato.id
            nuevos.append(
                Sector(
                    id=nuevo_id,
                    nombre=dato.nombre,
                    es_numerado=dato.es_numerado,
                    capacidad=dato.capacidad,
                    precio=dato.precio,
                    asientos_por_fila=dato.asientos_por_fila,
                )
            )
        self.sectores = nuevos

    def editar_basico(self, datos: DatosEdicionEvento) -> None:
        """Reemplaza los campos editables de un borrador, conservando su identidad."""
        if self.publicado:
            raise EventoYaPublicado()

        nombre = normalizar_texto_obligatorio(datos.nombre, "nombre", NOMBRE_MAX)
        lugar = normalizar_texto_obligatorio(datos.lugar, "lugar", LUGAR_MAX)
        descripcion = normalizar_texto_obligatorio(
            datos.descripcion, "descripcion", DESCRIPCION_MAX, permitir_saltos=True
        )
        direccion = normalizar_texto_obligatorio(datos.direccion, "direccion", DIRECCION_MAX)
        if not isinstance(datos.fecha_inicio, date):
            raise DatoInvalido("fecha_inicio", "Debe ser una fecha")
        if not isinstance(datos.hora_inicio, time):
            raise DatoInvalido("hora_inicio", "Debe ser una hora")
        inicio_venta = _validar_inicio_venta(datos.inicio_venta)
        _validar_venta_anterior(inicio_venta, datos.fecha_inicio, datos.hora_inicio, DatoInvalido)
        fecha_fin, hora_fin = _validar_fin(datos.fecha_fin, datos.hora_fin, datos.fecha_inicio, datos.hora_inicio)
        tipo = validar_tipo(datos.tipo)
        ciudad = _validar_opcional(datos.ciudad, "ciudad", CIUDAD_MAX)
        provincia = _validar_opcional(datos.provincia, "provincia", PROVINCIA_MAX)

        self.nombre = nombre
        self.lugar = lugar
        self.descripcion = descripcion
        self.direccion = direccion
        self.fecha_inicio = datos.fecha_inicio
        self.hora_inicio = datos.hora_inicio
        self.inicio_venta = inicio_venta
        self.tipo = tipo
        self.fecha_fin = fecha_fin
        self.hora_fin = hora_fin
        self.ciudad = ciudad
        self.provincia = provincia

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
        textos = (
            (self.nombre, "nombre", NOMBRE_MAX, False),
            (self.descripcion, "descripcion", DESCRIPCION_MAX, True),
            (self.lugar, "lugar", LUGAR_MAX, False),
            (self.direccion, "direccion", DIRECCION_MAX, False),
        )
        for valor, campo, maximo, saltos in textos:
            if valor is None:
                continue  # filas anteriores al cambio: no se inventa contenido
            try:
                normalizar_texto_obligatorio(valor, campo, maximo, permitir_saltos=saltos)
            except DatoInvalido as exc:
                raise PublicacionInvalida(campo, exc.mensaje) from exc
        if self.tipo is None:
            raise PublicacionInvalida("tipo", MENSAJE_TIPO_OBLIGATORIO)
        if not self.sectores:
            raise PublicacionInvalida("sectores", MENSAJE_SECTORES_OBLIGATORIOS)

        inicio_local = self._inicio_local()
        referencia = ahora if ahora is not None else datetime.now(ZONA_REFERENCIA)
        if referencia.tzinfo is None or referencia.utcoffset() is None:
            referencia = referencia.replace(tzinfo=ZONA_REFERENCIA)

        if self.fecha_inicio < referencia.astimezone(ZONA_REFERENCIA).date():
            raise PublicacionInvalida("fecha_inicio", "La fecha de inicio ya pasó")
        if inicio_local <= referencia:
            raise PublicacionInvalida("hora_inicio", "El inicio debe ser posterior al momento actual")
        _validar_venta_anterior(self.inicio_venta, self.fecha_inicio, self.hora_inicio, PublicacionInvalida)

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
