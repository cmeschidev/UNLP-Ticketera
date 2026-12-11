"""Comprador invitado: sus datos y la verificación de su email (design D2 y D3 de
etapa2-sales-checkout-invitado).

- `DatosDeComprador`: nombre, apellido, email y teléfono opcional (E.164), validados.
- `VerificacionComprador`: los datos de una reserva de invitado y el código de verificación vigente,
  del que solo se guarda el hash (HMAC-SHA256 con clave). Vale 10 minutos sin pasar el vencimiento
  de la reserva, admite 5 intentos fallidos y un envío cada 60 segundos.
- `CodigosDeVerificacion`: genera el código (6 dígitos, `secrets`) y calcula su hash.

El código en claro nunca se guarda ni se registra: solo viaja a notifications.
"""

import hashlib
import hmac
import math
import re
import secrets
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum

from sales.domain.errores import CodigoInvalido, CodigoVencido, IntentosAgotados, ReenvioDemasiadoPronto

VIGENCIA_CODIGO = timedelta(minutes=10)
MAX_INTENTOS = 5
ESPERA_REENVIO = timedelta(seconds=60)
LARGO_CODIGO = 6

MAX_NOMBRE = 100
MAX_EMAIL = 320
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_TELEFONO = re.compile(r"^\+[1-9]\d{6,14}$")
_CODIGO = re.compile(r"^\d{6}$")
# Espacio de nombres de las `Idempotency-Key` de los envíos de código (design D4).
NS_ENVIOS = uuid.UUID("5b0e3d0c-8f1a-4c39-9f4e-2a7d9c6b1e01")


class EstadoVerificacion(StrEnum):
    PENDIENTE = "PENDIENTE"
    VERIFICADA = "VERIFICADA"


def _texto(valor: str, campo: str) -> str:
    limpio = " ".join((valor or "").split())
    if not 1 <= len(limpio) <= MAX_NOMBRE:
        raise ValueError(f"{campo} debe tener de 1 a {MAX_NOMBRE} caracteres")
    return limpio


@dataclass(frozen=True)
class DatosDeComprador:
    nombre: str
    apellido: str
    email: str
    telefono: str | None = None

    @classmethod
    def crear(cls, nombre: str, apellido: str, email: str, telefono: str | None = None) -> "DatosDeComprador":
        email = (email or "").strip()
        if len(email) > MAX_EMAIL or not _EMAIL.match(email):
            raise ValueError("email inválido")
        telefono = (telefono or "").strip() or None
        if telefono is not None and not _TELEFONO.match(telefono):
            raise ValueError("el teléfono debe estar en formato E.164, por ejemplo +5492215550101")
        return cls(_texto(nombre, "nombre"), _texto(apellido, "apellido"), email, telefono)


@dataclass(frozen=True)
class DatosDeCuenta:
    """Nombre y email de un cliente con cuenta, leídos de identity en el checkout (design D5 de
    etapa2-sales-compra-confirmada). Identity tiene un solo campo de nombre."""

    nombre: str
    email: str

    @classmethod
    def crear(cls, nombre: str, email: str) -> "DatosDeCuenta":
        email = (email or "").strip()
        if len(email) > MAX_EMAIL or not _EMAIL.match(email):
            raise ValueError("email inválido")
        return cls(_texto(nombre, "nombre"), email)


class CodigosDeVerificacion:
    """Genera códigos de 6 dígitos y su hash con la clave `SALES_VERIFICACION_SECRET`."""

    def __init__(self, secreto: str) -> None:
        self._clave = secreto.encode()

    @staticmethod
    def generar() -> str:
        return f"{secrets.randbelow(10**LARGO_CODIGO):0{LARGO_CODIGO}d}"

    def hash(self, reserva_id: int, codigo: str) -> str:
        return hmac.new(self._clave, f"{reserva_id}:{codigo}".encode(), hashlib.sha256).hexdigest()

    def coincide(self, reserva_id: int, codigo: str, hash_guardado: str) -> bool:
        if not _CODIGO.match(codigo or ""):
            return False
        return hmac.compare_digest(self.hash(reserva_id, codigo), hash_guardado)


@dataclass(frozen=True)
class VerificacionComprador:
    reserva_id: int
    datos: DatosDeComprador
    actualizado_en: datetime
    hash_codigo: str | None = None
    codigo_vence_en: datetime | None = None
    intentos_fallidos: int = 0
    enviado_en: datetime | None = None
    verificado_en: datetime | None = None

    def __repr__(self) -> str:  # ni el hash ni los datos personales van a un log
        return f"VerificacionComprador(reserva_id={self.reserva_id}, estado={self.estado.value})"

    @classmethod
    def nueva(cls, reserva_id: int, datos: DatosDeComprador, ahora: datetime) -> "VerificacionComprador":
        return cls(reserva_id=reserva_id, datos=datos, actualizado_en=ahora)

    @property
    def estado(self) -> EstadoVerificacion:
        return EstadoVerificacion.VERIFICADA if self.verificado_en else EstadoVerificacion.PENDIENTE

    @property
    def verificada(self) -> bool:
        return self.verificado_en is not None

    @property
    def reenvio_desde(self) -> datetime | None:
        return self.enviado_en + ESPERA_REENVIO if self.enviado_en else None

    def espera_reenvio(self, ahora: datetime) -> int:
        """Segundos que faltan para poder enviar otro código (0 si ya se puede)."""
        desde = self.reenvio_desde
        if desde is None or ahora >= desde:
            return 0
        return max(1, int((desde - ahora).total_seconds() + 0.999))

    def con_datos(self, datos: DatosDeComprador, ahora: datetime) -> "VerificacionComprador":
        """Datos nuevos invalidan el código y la verificación; los mismos datos no cambian nada."""
        if datos == self.datos:
            return self
        return replace(
            self,
            datos=datos,
            actualizado_en=ahora,
            hash_codigo=None,
            codigo_vence_en=None,
            intentos_fallidos=0,
            verificado_en=None,
        )

    def con_codigo(self, hash_codigo: str, ahora: datetime, reserva_vence_en: datetime) -> "VerificacionComprador":
        """Un código nuevo (reemplaza al anterior) con los intentos en cero. Toma el turno de envío:
        lanza `ReenvioDemasiadoPronto` si no pasaron 60 segundos desde el anterior."""
        espera = self.espera_reenvio(ahora)
        if espera:
            raise ReenvioDemasiadoPronto(espera)
        return replace(
            self,
            hash_codigo=hash_codigo,
            codigo_vence_en=min(ahora + VIGENCIA_CODIGO, reserva_vence_en),
            intentos_fallidos=0,
            enviado_en=ahora,
            actualizado_en=ahora,
        )

    def envio_fallido(self, enviado_en: datetime) -> "VerificacionComprador":
        """Notifications no aceptó el envío: el código no sirve y se puede pedir otro enseguida. Solo
        si el turno sigue siendo el de ese envío."""
        if self.enviado_en != enviado_en:
            return self
        return replace(self, hash_codigo=None, codigo_vence_en=None, enviado_en=None)

    def verificada_sin_codigo(self, ahora: datetime) -> "VerificacionComprador":
        """Con `SALES_VERIFICACION_EMAIL=false`: verificada al guardar los datos, sin código."""
        if self.verificada:
            return self
        return replace(self, verificado_en=ahora, actualizado_en=ahora)

    def verificar(
        self, codigo: str, codigos: CodigosDeVerificacion, ahora: datetime
    ) -> tuple["VerificacionComprador", Exception | None]:
        """Devuelve la verificación actualizada y el error a informar (si lo hay). El error no se
        lanza acá para que el caso de uso guarde el intento fallido antes de responder."""
        if self.verificada:
            return self, None
        if self.hash_codigo is None or self.codigo_vence_en is None:
            return self, CodigoVencido("no hay un código vigente; pedí otro")
        if self.intentos_fallidos >= MAX_INTENTOS:
            return self, IntentosAgotados("se agotaron los intentos; pedí otro código")
        if ahora >= self.codigo_vence_en:
            return self, CodigoVencido("el código venció; pedí otro")
        if codigos.coincide(self.reserva_id, codigo, self.hash_codigo):
            return replace(self, verificado_en=ahora, actualizado_en=ahora), None
        fallidos = self.intentos_fallidos + 1
        return replace(self, intentos_fallidos=fallidos, actualizado_en=ahora), CodigoInvalido(MAX_INTENTOS - fallidos)


@dataclass(frozen=True)
class EnvioDeCodigo:
    """Lo que se le pide a notifications: la plantilla `verificacion-email` con el código como parámetro
    secreto. `clave` es la `Idempotency-Key`, la misma para los reintentos del mismo envío."""

    email: str
    nombre: str
    vigencia_minutos: int
    clave: uuid.UUID
    codigo: str = field(repr=False)

    @classmethod
    def para(cls, verificacion: VerificacionComprador, codigo: str, ahora: datetime) -> "EnvioDeCodigo":
        if verificacion.enviado_en is None or verificacion.codigo_vence_en is None:
            raise ValueError("la verificación no tiene un código enviado")
        restante = (verificacion.codigo_vence_en - ahora).total_seconds() / 60
        return cls(
            email=verificacion.datos.email,
            nombre=verificacion.datos.nombre,
            vigencia_minutos=max(1, math.ceil(restante)),
            clave=uuid.uuid5(
                NS_ENVIOS, f"verificacion:{verificacion.reserva_id}:{verificacion.enviado_en.isoformat()}"
            ),
            codigo=codigo,
        )
