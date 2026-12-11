"""Confirmación de la compra por mail y SMS (design D2, D3 y D4 de etapa2-sales-compra-confirmada).

- `EnvioDeConfirmacion`: un envío por orden y canal, encolado en la transacción del pago aprobado y
  entregado por una tarea con reintentos (espera de 5 s · 2^n, hasta 10 minutos; `FALLIDO` al
  vigésimo fallo).
- `envios_para`: los envíos que corresponden a una orden (email si hay email, SMS si hay teléfono).
- `pedido_de_confirmacion`: destinatario y parámetros de la plantilla `compra-confirmada`, con las
  variables del design D3 de etapa2-notifications-plantillas-compra.

La fila del envío no guarda datos personales ni el código: se leen de la orden y el código se
recalcula (design D1).
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sales.domain.codigo_compra import formatear
from sales.domain.compras import Orden
from sales.domain.errores import TransicionInvalida

if TYPE_CHECKING:  # puertos importa este módulo
    from sales.domain.puertos import TicketVista

PLANTILLA = "compra-confirmada"
MAX_INTENTOS = 20
ESPERA_BASE = timedelta(seconds=5)
ESPERA_MAXIMA = timedelta(minutes=10)
LEASE = timedelta(seconds=60)
ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


class Canal(StrEnum):
    EMAIL = "email"
    SMS = "sms"


class EstadoEnvio(StrEnum):
    PENDIENTE = "PENDIENTE"
    ENVIADO = "ENVIADO"
    FALLIDO = "FALLIDO"


def espera(intentos: int) -> timedelta:
    """Espera antes del próximo intento después de `intentos` fallos."""
    return min(ESPERA_BASE * (2 ** max(intentos, 0)), ESPERA_MAXIMA)


@dataclass(frozen=True)
class EnvioDeConfirmacion:
    orden_id: int
    canal: Canal
    estado: EstadoEnvio
    intentos: int
    proximo_intento_en: datetime
    creado_en: datetime
    enviado_en: datetime | None = None
    ultimo_error: str | None = None

    @classmethod
    def nuevo(cls, orden_id: int, canal: Canal, ahora: datetime) -> "EnvioDeConfirmacion":
        return cls(orden_id, canal, EstadoEnvio.PENDIENTE, 0, ahora, ahora)

    @property
    def clave(self) -> str:
        """`Idempotency-Key` del envío directo: un reintento nunca manda dos mensajes."""
        return f"{self.orden_id}-{self.canal.value}"

    def _pendiente(self) -> None:
        if self.estado is not EstadoEnvio.PENDIENTE:
            raise TransicionInvalida(f"el envío {self.clave} ya está {self.estado.value}")

    def enviado(self, ahora: datetime) -> "EnvioDeConfirmacion":
        self._pendiente()
        return replace(self, estado=EstadoEnvio.ENVIADO, enviado_en=ahora, ultimo_error=None)

    def fallo(self, motivo: str, ahora: datetime) -> "EnvioDeConfirmacion":
        """Un intento más; al vigésimo queda `FALLIDO`. `motivo` es un tipo de error, sin datos
        personales."""
        self._pendiente()
        intentos = self.intentos + 1
        if intentos >= MAX_INTENTOS:
            return replace(self, estado=EstadoEnvio.FALLIDO, intentos=intentos, ultimo_error=motivo[:80])
        return replace(self, intentos=intentos, proximo_intento_en=ahora + espera(intentos), ultimo_error=motivo[:80])


def envios_para(orden: Orden, ahora: datetime) -> tuple[EnvioDeConfirmacion, ...]:
    """Email si la orden tiene email del comprador; SMS además si tiene teléfono."""
    if orden.id is None or orden.email_comprador is None:
        return ()
    envios = [EnvioDeConfirmacion.nuevo(orden.id, Canal.EMAIL, ahora)]
    if orden.telefono_comprador:
        envios.append(EnvioDeConfirmacion.nuevo(orden.id, Canal.SMS, ahora))
    return tuple(envios)


def formatear_inicio(inicio: datetime) -> str:
    """ "sábado 21 de diciembre, 20:00", en hora de Buenos Aires."""
    local = inicio.astimezone(ZONA)
    return f"{_DIAS[local.weekday()]} {local.day} de {_MESES[local.month - 1]}, {local:%H:%M}"


def _asiento(t: "TicketVista") -> str | None:
    if t.asiento_evento_id is None:
        return None
    # La plantilla lo muestra como ", asiento A1".
    return f"{t.fila or ''}{t.numero if t.numero is not None else ''}" or None


@dataclass(frozen=True)
class PedidoDeConfirmacion:
    """Lo que sales le manda a notifications para un envío. `parametros` lleva secretos: nunca va a
    un log."""

    canal: Canal
    clave: str
    destinatario: dict
    parametros: dict

    def __repr__(self) -> str:  # sin destinatario, link ni código
        return f"PedidoDeConfirmacion(canal={self.canal.value!r}, clave={self.clave!r})"


def pedido_de_confirmacion(
    envio: EnvioDeConfirmacion,
    orden: Orden,
    tickets: Sequence["TicketVista"],
    codigo: str | None,
    sales_ui_url: str,
) -> PedidoDeConfirmacion:
    """`codigo` es el código de compra en claro de un invitado (None para un usuario)."""
    if not tickets:
        raise TransicionInvalida(f"la orden {orden.id} no tiene tickets")
    primero = tickets[0]
    base = sales_ui_url.rstrip("/")
    entradas = []
    for t in tickets:
        entrada = {"sector": t.sector_nombre}
        asiento = _asiento(t)
        if asiento:
            entrada["asiento"] = asiento
        entradas.append(entrada)
    parametros: dict = {
        "evento_nombre": primero.evento_nombre,
        "inicio_evento": formatear_inicio(primero.evento_inicia_en),
        "cantidad_entradas": len(tickets),
        "entradas": entradas,
    }
    if orden.nombre_comprador:
        parametros["nombre"] = orden.nombre_comprador
    if orden.es_de_invitado:
        if codigo is None:
            raise TransicionInvalida(f"la orden de invitado {orden.id} necesita su código de compra")
        parametros["codigo_compra"] = formatear(codigo)
        parametros["link"] = f"{base}/mi-compra?orden={orden.id}&codigo={formatear(codigo)}"
    else:
        parametros["link"] = f"{base}/compra/{orden.id}"
    if envio.canal is Canal.EMAIL:
        destinatario = {"email": orden.email_comprador}
    else:
        destinatario = {"telefono": orden.telefono_comprador}
    return PedidoDeConfirmacion(envio.canal, envio.clave, destinatario, parametros)
