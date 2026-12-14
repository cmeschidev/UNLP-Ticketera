"""Agregados del dominio: preferencias del usuario y visualizaciones de eventos.

- `Preferencia`: localidad (provincia/ciudad, opcionales) y tipos de evento de interés.
  Los tipos son la lista fija de catalog (`TipoEvento`); se duplica a propósito: este
  servicio no importa el dominio de catalog y el contrato es la API (valores estables).
- `Vista`: una visualización de un evento por un usuario. La deduplicación es por
  (usuario, evento, minuto en UTC): ver `minuto_de`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from recommendations.domain.errores import ErrorDeCampo, PreferenciaInvalida, VistaInvalida

LOCALIDAD_MAX = 100


class TipoEvento(StrEnum):
    """Tipos de evento válidos como preferencia (los mismos valores que catalog)."""

    CONCIERTO = "concierto"
    JAZZ = "jazz"
    TEATRO = "teatro"
    ELECTRONICA = "electronica"
    FOLK = "folk"
    DANZA = "danza"


def _localidad(valor: str | None, campo: str, errores: list[ErrorDeCampo]) -> str | None:
    if valor is None:
        return None
    texto = valor.strip()
    if not texto:
        return None
    if len(texto) > LOCALIDAD_MAX:
        errores.append(ErrorDeCampo(campo, f"Como mucho {LOCALIDAD_MAX} caracteres"))
        return None
    return texto


def _tipos(valores: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """Normaliza: recorta, descarta vacíos y duplicados conservando el orden."""
    resultado: list[str] = []
    for valor in valores or ():
        texto = str(valor).strip()
        if texto and texto not in resultado:
            resultado.append(texto)
    return tuple(resultado)


@dataclass(frozen=True)
class Preferencia:
    usuario_id: str
    provincia: str | None = None
    ciudad: str | None = None
    tipos: tuple[str, ...] = ()
    creada_en: datetime | None = None
    actualizada_en: datetime | None = None

    @classmethod
    def nueva(cls, usuario_id: str, datos: DatosPreferencia) -> Preferencia:
        errores: list[ErrorDeCampo] = []
        provincia = _localidad(datos.provincia, "provincia", errores)
        ciudad = _localidad(datos.ciudad, "ciudad", errores)
        tipos = _tipos(datos.tipos)
        for tipo in tipos:
            if tipo not in TipoEvento.__members__.values():
                errores.append(ErrorDeCampo("tipos", f"Tipo de evento desconocido: {tipo}"))
        if errores:
            raise PreferenciaInvalida(errores)
        return cls(usuario_id=usuario_id, provincia=provincia, ciudad=ciudad, tipos=tipos)

    @classmethod
    def vacia(cls, usuario_id: str) -> Preferencia:
        """La preferencia por defecto de quien nunca la guardó (sin zona ni tipos)."""
        return cls(usuario_id=usuario_id)


@dataclass(frozen=True)
class DatosPreferencia:
    provincia: str | None = None
    ciudad: str | None = None
    tipos: list[str] | tuple[str, ...] | None = None


def minuto_de(instante: datetime) -> datetime:
    """El minuto (UTC, sin segundos ni microsegundos) que deduplica las vistas."""
    return instante.replace(second=0, microsecond=0)


@dataclass(frozen=True)
class Vista:
    usuario_id: str
    evento_id: str
    vista_en: datetime

    @classmethod
    def nueva(cls, usuario_id: str, evento_id: str, ahora: datetime) -> Vista:
        texto = (evento_id or "").strip()
        if not texto:
            raise VistaInvalida("evento_id", "El evento es obligatorio")
        if len(texto) > 36:
            raise VistaInvalida("evento_id", "Como mucho 36 caracteres")
        return cls(usuario_id=usuario_id, evento_id=texto, vista_en=ahora)

    @property
    def minuto(self) -> datetime:
        return minuto_de(self.vista_en)
