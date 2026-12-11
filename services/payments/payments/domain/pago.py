"""Agregado `IntentoDePago` y su entidad `Cobro`.

Estados del intento (spec `payment-intents`):

    pendiente --iniciar cobro--> en_gateway --gateway aprobó--> aprobado (final)
        |                            |
        | vence_en                   +--rechazado/abandonado--> pendiente (puede reintentar)
        v
    vencido (final)

`aprobado` y `vencido` son finales y excluyentes. Las operaciones devuelven el evento de dominio
solo cuando hay un cambio de estado que lo amerita, así una confirmación repetida no publica dos
veces.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from payments.domain import eventos
from payments.domain.comision import ComisionAplicada, PoliticaDeComision
from payments.domain.dinero import Dinero
from payments.domain.errores import DatoInvalido, TransicionInvalida
from payments.domain.eventos import EventoDominio


class EstadoIntento(StrEnum):
    PENDIENTE = "pendiente"
    EN_GATEWAY = "en_gateway"
    APROBADO = "aprobado"
    VENCIDO = "vencido"


class EstadoCobro(StrEnum):
    INICIADO = "iniciado"  # creado en el gateway, el cliente todavía no actuó
    PENDIENTE = "pendiente"  # el gateway lo informa en proceso
    APROBADO = "aprobado"
    RECHAZADO = "rechazado"
    ABANDONADO = "abandonado"
    REEMPLAZADO = "reemplazado"  # el cliente eligió otro medio antes de terminar
    FALLIDO = "fallido"  # no se pudo crear en el gateway


ABIERTOS = frozenset({EstadoCobro.INICIADO, EstadoCobro.PENDIENTE})


class EstadoExterno(StrEnum):
    """Estado de un cobro según la API del gateway (la fuente de verdad)."""

    INICIADO = "iniciado"
    PENDIENTE = "pendiente"
    APROBADO = "aprobado"
    RECHAZADO = "rechazado"
    ABANDONADO = "abandonado"


class Resultado(StrEnum):
    """Qué produjo aplicar un estado del gateway (para la línea de tiempo y los logs)."""

    APROBADO = "aprobado"
    DUPLICADO = "duplicado"
    APROBADO_FUERA_DE_TERMINO = "aprobado_fuera_de_termino"
    RECHAZADO = "rechazado"
    ABANDONADO = "abandonado"
    PENDIENTE = "pendiente"
    SIN_CAMBIOS = "sin_cambios"


@dataclass
class Cobro:
    id: str
    gateway: str
    estado: EstadoCobro = EstadoCobro.INICIADO
    referencia: str | None = None
    url_pago: str | None = None
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None

    @property
    def abierto(self) -> bool:
        return self.estado in ABIERTOS


PREFIJO_INVITADO = "invitado:"
"""`cliente_id` de un comprador invitado (sin cuenta): `invitado:<orden_id>`. Su checkout se autoriza con
el token de checkout, no con la sesión."""


@dataclass
class IntentoDePago:
    id: str
    orden_id: str
    cliente_id: str
    owner_id: str
    evento_id: str
    evento_nombre: str
    fin_evento: datetime
    descripcion: str
    monto: Dinero
    comision: ComisionAplicada
    return_url: str
    vence_en: datetime
    creado_en: datetime
    estado: EstadoIntento = EstadoIntento.PENDIENTE
    aprobado_en: datetime | None = None
    gateway_aprobado: str | None = None
    cobros: list[Cobro] = field(default_factory=list)

    @classmethod
    def crear(
        cls,
        *,
        orden_id: str,
        cliente_id: str,
        owner_id: str,
        evento_id: str,
        evento_nombre: str,
        fin_evento: datetime,
        descripcion: str,
        monto: Dinero,
        return_url: str,
        politica: PoliticaDeComision,
        ahora: datetime,
        vence_en: datetime | None,
        vencimiento: timedelta,
        id: str | None = None,
    ) -> "IntentoDePago":
        if not monto.es_positivo:
            raise DatoInvalido("monto", "El monto debe ser mayor que 0")
        if cliente_id.startswith(PREFIJO_INVITADO) and not cliente_id.removeprefix(PREFIJO_INVITADO).strip():
            raise DatoInvalido("cliente_id", "Falta la orden del comprador invitado: invitado:<orden_id>")
        if vence_en is not None and vence_en <= ahora:
            raise DatoInvalido("vence_en", "vence_en debe ser posterior al momento actual")
        return cls(
            id=id or str(uuid.uuid4()),
            orden_id=orden_id,
            cliente_id=cliente_id,
            owner_id=owner_id,
            evento_id=evento_id,
            evento_nombre=evento_nombre,
            fin_evento=fin_evento,
            descripcion=descripcion,
            monto=monto,
            comision=politica.aplicar(monto),
            return_url=return_url,
            vence_en=vence_en or ahora + vencimiento,
            creado_en=ahora,
        )

    # --- consultas ---

    @property
    def es_de_invitado(self) -> bool:
        return self.cliente_id.startswith(PREFIJO_INVITADO)

    @property
    def final(self) -> bool:
        return self.estado in (EstadoIntento.APROBADO, EstadoIntento.VENCIDO)

    @property
    def cobro_activo(self) -> Cobro | None:
        return next((c for c in reversed(self.cobros) if c.abierto), None)

    def cobro(self, cobro_id: str) -> Cobro:
        try:
            return next(c for c in self.cobros if c.id == cobro_id)
        except StopIteration:
            raise TransicionInvalida(f"El intento no tiene el cobro {cobro_id}") from None

    def cobro_por_referencia(self, gateway: str, referencia: str) -> Cobro | None:
        return next((c for c in self.cobros if c.gateway == gateway and c.referencia == referencia), None)

    # --- cobros ---

    def iniciar_cobro(self, gateway: str, *, ahora: datetime, cobro_id: str | None = None) -> tuple[Cobro, bool]:
        """Abre un cobro en `gateway`. Devuelve `(cobro, nuevo)`: con un cobro abierto en el mismo
        gateway (doble clic) devuelve ese y `nuevo=False`; uno abierto en otro gateway queda
        reemplazado."""
        if self.final:
            raise TransicionInvalida(f"El intento está {self.estado}: no se puede pagar")
        activo = self.cobro_activo
        if activo is not None and activo.gateway == gateway:
            return activo, False
        if activo is not None:
            activo.estado = EstadoCobro.REEMPLAZADO
            activo.actualizado_en = ahora
        cobro = Cobro(id=cobro_id or str(uuid.uuid4()), gateway=gateway, creado_en=ahora, actualizado_en=ahora)
        self.cobros.append(cobro)
        self.estado = EstadoIntento.EN_GATEWAY
        return cobro, True

    def registrar_referencia(self, cobro_id: str, referencia: str, url_pago: str, *, ahora: datetime) -> None:
        cobro = self.cobro(cobro_id)
        cobro.referencia, cobro.url_pago, cobro.actualizado_en = referencia, url_pago, ahora

    def fallo_al_iniciar(self, cobro_id: str, *, ahora: datetime) -> None:
        """El gateway no pudo crear el cobro: el intento vuelve a `pendiente` para elegir otro medio."""
        cobro = self.cobro(cobro_id)
        if cobro.abierto:
            cobro.estado, cobro.actualizado_en = EstadoCobro.FALLIDO, ahora
        self._volver_a_pendiente()

    def _volver_a_pendiente(self) -> None:
        if self.estado is EstadoIntento.EN_GATEWAY and self.cobro_activo is None:
            self.estado = EstadoIntento.PENDIENTE

    def aplicar_estado_externo(
        self, cobro_id: str, externo: EstadoExterno, *, ahora: datetime
    ) -> tuple[Resultado, EventoDominio | None]:
        """Aplica el estado que informó la API del gateway para un cobro del intento."""
        cobro = self.cobro(cobro_id)
        if externo is EstadoExterno.APROBADO:
            return self._aprobar(cobro, ahora)
        if externo is EstadoExterno.INICIADO or cobro.estado is EstadoCobro.APROBADO:
            return Resultado.SIN_CAMBIOS, None
        if externo is EstadoExterno.PENDIENTE:
            if cobro.estado is EstadoCobro.PENDIENTE or not cobro.abierto:
                return Resultado.SIN_CAMBIOS, None
            cobro.estado, cobro.actualizado_en = EstadoCobro.PENDIENTE, ahora
            return Resultado.PENDIENTE, None
        nuevo = EstadoCobro.RECHAZADO if externo is EstadoExterno.RECHAZADO else EstadoCobro.ABANDONADO
        if not cobro.abierto:
            return Resultado.SIN_CAMBIOS, None
        cobro.estado, cobro.actualizado_en = nuevo, ahora
        self._volver_a_pendiente()
        return (Resultado.RECHAZADO if nuevo is EstadoCobro.RECHAZADO else Resultado.ABANDONADO), None

    def _aprobar(self, cobro: Cobro, ahora: datetime) -> tuple[Resultado, EventoDominio | None]:
        ya_aprobado = cobro.estado is EstadoCobro.APROBADO
        cobro.estado, cobro.actualizado_en = EstadoCobro.APROBADO, ahora
        if self.estado is EstadoIntento.APROBADO:
            return (Resultado.SIN_CAMBIOS if ya_aprobado else Resultado.DUPLICADO), None
        if self.estado is EstadoIntento.VENCIDO:
            # El dinero quedó en el gateway con la orden ya vencida: se registra para devolverlo
            # (Etapa III) y el intento sigue vencido, así nunca es aprobado y vencido a la vez.
            return (Resultado.SIN_CAMBIOS if ya_aprobado else Resultado.APROBADO_FUERA_DE_TERMINO), None
        self.estado = EstadoIntento.APROBADO
        self.aprobado_en = ahora
        self.gateway_aprobado = cobro.gateway
        evento = eventos.pago_aprobado(
            intento_id=self.id,
            orden_id=self.orden_id,
            monto=str(self.monto),
            moneda=self.monto.moneda,
            gateway=cobro.gateway,
            aprobado_en=ahora,
        )
        return Resultado.APROBADO, evento

    # --- vencimiento ---

    def vencer(self, *, ahora: datetime, gracia: timedelta) -> EventoDominio | None:
        """Vence el intento si corresponde. `pendiente` vence en `vence_en`; `en_gateway` (ya
        consultado al gateway sin aprobación) vence en `vence_en` si no hay cobro abierto, o en
        `vence_en + gracia` si el gateway lo sigue informando pendiente."""
        if self.final or ahora < self.vence_en:
            return None
        if self.estado is EstadoIntento.EN_GATEWAY and self.cobro_activo is not None:
            if ahora < self.vence_en + gracia:
                return None
            for cobro in self.cobros:
                if cobro.abierto:
                    cobro.estado, cobro.actualizado_en = EstadoCobro.ABANDONADO, ahora
        self.estado = EstadoIntento.VENCIDO
        return eventos.pago_vencido(intento_id=self.id, orden_id=self.orden_id, ahora=ahora)
