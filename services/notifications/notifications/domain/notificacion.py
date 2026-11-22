"""Agregado `Notificacion`: un aviso a una persona y su ciclo de entrega.

```
pendiente --(enviado)--> enviada (final)
    |  ^
    |  └--(falla transitoria con intentos disponibles: reintento con backoff)
    └--(falla definitiva, o intentos agotados)--> fallida (final)
```
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from notifications.domain.errores import TransicionInvalida


class EstadoNotificacion(StrEnum):
    PENDIENTE = "pendiente"
    ENVIADA = "enviada"
    FALLIDA = "fallida"


class Origen(StrEnum):
    EVENTO = "evento"
    DIRECTO = "directo"


def backoff(base_segundos: int, intentos: int) -> timedelta:
    """Espera antes del próximo intento: `base · 2^(intentos-1)` (30 s, 1 min, 2 min, 4 min...)."""
    return timedelta(seconds=base_segundos * 2 ** max(intentos - 1, 0))


@dataclass
class Notificacion:
    user_id: str
    plantilla: str
    parametros: dict[str, str]
    origen: Origen
    creada_en: datetime
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    # origen evento
    stream: str | None = None
    event_id: str | None = None
    event_type: str | None = None
    # origen directo
    cliente: str | None = None
    estado: EstadoNotificacion = EstadoNotificacion.PENDIENTE
    intentos: int = 0
    proximo_intento_en: datetime | None = None
    ultimo_error: str | None = None
    enviada_en: datetime | None = None

    @classmethod
    def por_evento(
        cls,
        *,
        user_id: str,
        plantilla: str,
        parametros: dict[str, str],
        stream: str,
        event_id: str,
        event_type: str,
        ahora: datetime,
    ) -> "Notificacion":
        return cls(
            user_id=user_id,
            plantilla=plantilla,
            parametros=parametros,
            origen=Origen.EVENTO,
            creada_en=ahora,
            stream=stream,
            event_id=event_id,
            event_type=event_type,
            proximo_intento_en=ahora,
        )

    @classmethod
    def directa(
        cls, *, user_id: str, plantilla: str, parametros: dict[str, str], cliente: str, ahora: datetime
    ) -> "Notificacion":
        return cls(
            user_id=user_id,
            plantilla=plantilla,
            parametros=parametros,
            origen=Origen.DIRECTO,
            creada_en=ahora,
            cliente=cliente,
            proximo_intento_en=ahora,
        )

    @property
    def final(self) -> bool:
        return self.estado is not EstadoNotificacion.PENDIENTE

    def _exigir_pendiente(self, accion: str) -> None:
        if self.final:
            raise TransicionInvalida(f"No se puede {accion} una notificación {self.estado.value}")

    def marcar_enviada(self, ahora: datetime) -> None:
        self._exigir_pendiente("enviar")
        self.intentos += 1
        self.estado = EstadoNotificacion.ENVIADA
        self.enviada_en = ahora
        self.proximo_intento_en = None
        self.ultimo_error = None

    def registrar_falla_transitoria(
        self, error: str, ahora: datetime, *, base_segundos: int, max_intentos: int
    ) -> None:
        """Programa un reintento con backoff; al agotar los intentos queda `fallida`."""
        self._exigir_pendiente("reintentar")
        self.intentos += 1
        self.ultimo_error = error
        if self.intentos >= max_intentos:
            self.estado = EstadoNotificacion.FALLIDA
            self.proximo_intento_en = None
        else:
            self.proximo_intento_en = ahora + backoff(base_segundos, self.intentos)

    def registrar_falla_definitiva(self, error: str) -> None:
        self._exigir_pendiente("marcar como fallida")
        self.intentos += 1
        self.ultimo_error = error
        self.estado = EstadoNotificacion.FALLIDA
        self.proximo_intento_en = None
