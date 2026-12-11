"""Agregado `Notificacion`: un aviso a una persona y su ciclo de entrega.

```
pendiente --(enviado)--> enviada (final)
    |  ^
    |  └--(falla transitoria con intentos disponibles: reintento con backoff)
    └--(falla definitiva, o intentos agotados)--> fallida (final)
```

Toda notificación pasa por la cola (`pendiente`) antes de entregarse, sea de un evento o de un envío
directo. Los parámetros secretos viajan cifrados en `secretos_cifrados` y se borran al llegar a un estado
final (`enviada` o `fallida`).
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from notifications.domain.canales import Canal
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
    user_id: str | None
    plantilla: str
    parametros: dict[str, Any]
    origen: Origen
    creada_en: datetime
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    canal: Canal = Canal.EMAIL
    # email o teléfono del pedido directo; en los de evento es None (el email se resuelve en identity)
    destino: str | None = None
    plantilla_version: int | None = None
    secretos_cifrados: bytes | None = None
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
        parametros: dict[str, Any],
        stream: str,
        event_id: str,
        event_type: str,
        ahora: datetime,
        canal: Canal = Canal.EMAIL,
        secretos_cifrados: bytes | None = None,
    ) -> "Notificacion":
        return cls(
            user_id=user_id,
            plantilla=plantilla,
            parametros=parametros,
            origen=Origen.EVENTO,
            creada_en=ahora,
            canal=canal,
            secretos_cifrados=secretos_cifrados,
            stream=stream,
            event_id=event_id,
            event_type=event_type,
            proximo_intento_en=ahora,
        )

    @classmethod
    def directa(
        cls,
        *,
        plantilla: str,
        parametros: dict[str, Any],
        cliente: str,
        canal: Canal,
        destino: str,
        ahora: datetime,
        user_id: str | None = None,
        secretos_cifrados: bytes | None = None,
    ) -> "Notificacion":
        return cls(
            user_id=user_id,
            plantilla=plantilla,
            parametros=parametros,
            origen=Origen.DIRECTO,
            creada_en=ahora,
            canal=canal,
            destino=destino,
            secretos_cifrados=secretos_cifrados,
            cliente=cliente,
            proximo_intento_en=ahora,
        )

    @property
    def final(self) -> bool:
        return self.estado is not EstadoNotificacion.PENDIENTE

    def _exigir_pendiente(self, accion: str) -> None:
        if self.final:
            raise TransicionInvalida(f"No se puede {accion} una notificación {self.estado.value}")

    def _cerrar(self, estado: EstadoNotificacion) -> None:
        """Pasa a un estado final: sin próximo intento y sin secretos guardados."""
        self.estado = estado
        self.proximo_intento_en = None
        self.secretos_cifrados = None

    def marcar_enviada(self, ahora: datetime, *, plantilla_version: int | None = None) -> None:
        self._exigir_pendiente("enviar")
        self.intentos += 1
        self.enviada_en = ahora
        self.ultimo_error = None
        if plantilla_version is not None:
            self.plantilla_version = plantilla_version
        self._cerrar(EstadoNotificacion.ENVIADA)

    def registrar_falla_transitoria(
        self, error: str, ahora: datetime, *, base_segundos: int, max_intentos: int
    ) -> None:
        """Programa un reintento con backoff; al agotar los intentos queda `fallida`."""
        self._exigir_pendiente("reintentar")
        self.intentos += 1
        self.ultimo_error = error
        if self.intentos >= max_intentos:
            self._cerrar(EstadoNotificacion.FALLIDA)
        else:
            self.proximo_intento_en = ahora + backoff(base_segundos, self.intentos)

    def registrar_falla_definitiva(self, error: str) -> None:
        self._exigir_pendiente("marcar como fallida")
        self.intentos += 1
        self.ultimo_error = error
        self._cerrar(EstadoNotificacion.FALLIDA)
