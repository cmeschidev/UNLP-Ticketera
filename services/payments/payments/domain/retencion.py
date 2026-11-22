"""Agregado `RetencionDeEvento`: lo cobrado de un evento queda retenido hasta su fin + N días.

    retenida --(libera_en pasó)--> liberada (final)
       |  ^
       v  | (admin)
    bloqueada  (evento cancelado o bloqueo manual: no se libera)
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from payments.domain.errores import TransicionInvalida


class EstadoRetencion(StrEnum):
    RETENIDA = "retenida"
    LIBERADA = "liberada"
    BLOQUEADA = "bloqueada"


@dataclass
class RetencionDeEvento:
    evento_id: str
    owner_id: str
    evento_nombre: str
    fin_evento: datetime
    libera_en: datetime
    estado: EstadoRetencion = EstadoRetencion.RETENIDA
    version: int = 0
    creada_en: datetime | None = None
    actualizada_en: datetime | None = None

    @classmethod
    def crear(
        cls, *, evento_id: str, owner_id: str, evento_nombre: str, fin_evento: datetime, dias: int, ahora: datetime
    ) -> "RetencionDeEvento":
        return cls(
            evento_id=evento_id,
            owner_id=owner_id,
            evento_nombre=evento_nombre,
            fin_evento=fin_evento,
            libera_en=fin_evento + timedelta(days=dias),
            creada_en=ahora,
            actualizada_en=ahora,
        )

    def _no_liberada(self, operacion: str) -> None:
        if self.estado is EstadoRetencion.LIBERADA:
            raise TransicionInvalida(f"La retención del evento {self.evento_id} ya se liberó: no se puede {operacion}")

    def _cambio(self, ahora: datetime) -> None:
        self.version += 1
        self.actualizada_en = ahora

    def bloquear(self, *, ahora: datetime) -> bool:
        self._no_liberada("bloquear")
        if self.estado is EstadoRetencion.BLOQUEADA:
            return False
        self.estado = EstadoRetencion.BLOQUEADA
        self._cambio(ahora)
        return True

    def desbloquear(self, *, ahora: datetime) -> bool:
        self._no_liberada("desbloquear")
        if self.estado is EstadoRetencion.RETENIDA:
            return False
        self.estado = EstadoRetencion.RETENIDA
        self._cambio(ahora)
        return True

    def cambiar_fin(self, fin_evento: datetime, *, dias: int, ahora: datetime) -> None:
        self._no_liberada("cambiar su fecha")
        self.fin_evento = fin_evento
        self.libera_en = fin_evento + timedelta(days=dias)
        self._cambio(ahora)

    def forzar_liberacion(self, *, ahora: datetime) -> None:
        """Simulador: adelanta `libera_en` al momento actual."""
        self._no_liberada("forzar su liberación")
        self.libera_en = ahora
        self._cambio(ahora)

    def liberable(self, ahora: datetime) -> bool:
        return self.estado is EstadoRetencion.RETENIDA and self.libera_en <= ahora

    def liberar(self, *, ahora: datetime) -> None:
        if not self.liberable(ahora):
            raise TransicionInvalida(f"La retención del evento {self.evento_id} no se puede liberar ({self.estado})")
        self.estado = EstadoRetencion.LIBERADA
        self._cambio(ahora)
