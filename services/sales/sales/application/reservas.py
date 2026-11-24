"""Casos de uso de reservas: reservar, consultar y vencer (design D1, D4 y D5).

Son sincrónicos: la API y las páginas los ejecutan en un hilo (`asyncio.to_thread`).
"""

import hashlib
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from sales.application.inventario import RelojSistema
from sales.domain.errores import (
    AsientosNoDisponibles,
    ClaveIdempotenciaReutilizada,
    CupoInsuficiente,
    ErrorDeSales,
    EventoNoEncontrado,
    ReservaNoEncontrada,
    ReservaOcupada,
)
from sales.domain.puertos import (
    IntentoDeReserva,
    LocksRapidos,
    RegistroDeIntentos,
    Reloj,
    UnidadDeTrabajo,
    UnidadDeTrabajoCompras,
    UnidadDeTrabajoReservas,
)
from sales.domain.reservas import (
    ClaveIdempotencia,
    ItemSolicitado,
    Reserva,
    SolicitudDeReserva,
    ValidadorDeSolicitud,
    reserva_creada,
    reserva_vencida,
)
from sales.domain.valores import EstadoReserva, ResultadoIntento
from ticketera_logging import get_logger

log = get_logger("sales.reservas")

LOTE_VENCIMIENTO = 100

# Estados que integran el carrito: pagos en curso y reservas todavía no pagadas. Una reserva cuyo
# `vence_en` pasó sigue en BD como PENDIENTE hasta que corre VencerReservas; se informa VENCIDA.
ESTADOS_CARRITO = (EstadoReserva.PENDIENTE, EstadoReserva.PROCESANDO_PAGO)
LIMITE_CARRITO = 100


@dataclass(frozen=True)
class ResultadoReserva:
    reserva: Reserva
    nueva: bool  # True → 201; False → 200 (reintento con la misma clave)


def token_de_locks(usuario_id: uuid.UUID, clave: ClaveIdempotencia) -> str:
    """El token de los locks de Redis se deriva de (usuario, K1): un reintento simultáneo con la misma
    clave reconoce el lock como propio (design D3)."""
    return hashlib.sha256(f"{usuario_id}:{clave}".encode()).hexdigest()


def _detalle(exc: ErrorDeSales) -> dict | None:
    if isinstance(exc, AsientosNoDisponibles):
        return {"asientos_evento_id": exc.asientos}
    if isinstance(exc, CupoInsuficiente):
        return {"sectores_evento_id": exc.sectores}
    return None


class ReservarEntradas:
    """Reserva atómica e idempotente (design D1).

    1. Normaliza y pre-chequea sin lock (404 / 409 / 422 sin tocar nada).
    2. Locks rápidos de Redis, antes de abrir la transacción.
    3. Transacción: advisory lock por (usuario, K1) → reintento idempotente → evento `FOR SHARE` →
       revalidación → asientos `FOR UPDATE` y cupo con `UPDATE` condicional → reserva, ítems y outbox.
    4. Suelta los locks de Redis y registra el intento en su propia transacción.
    """

    def __init__(
        self,
        uow: UnidadDeTrabajoReservas,
        lectura: UnidadDeTrabajo,
        locks: LocksRapidos,
        registro: RegistroDeIntentos,
        *,
        ttl_minutos: int,
        max_entradas: int,
        espera_lock_sector_ms: int,
        reloj: Reloj | None = None,
    ) -> None:
        self.uow = uow
        self.lectura = lectura
        self.locks = locks
        self.registro = registro
        self.ttl = timedelta(minutes=ttl_minutos)
        self.validador = ValidadorDeSolicitud(max_entradas)
        self.espera_lock_sector_ms = espera_lock_sector_ms
        self.reloj = reloj or RelojSistema()

    def ejecutar(
        self, usuario_id: uuid.UUID, clave: ClaveIdempotencia, evento_id: str, items: Sequence[ItemSolicitado]
    ) -> ResultadoReserva:
        inicio = time.monotonic()
        resultado: ResultadoReserva | None = None
        error: Exception | None = None
        try:
            resultado = self._reservar(usuario_id, clave, evento_id, items)
            return resultado
        except Exception as exc:
            error = exc
            raise
        finally:
            self._registrar(usuario_id, clave, evento_id, inicio, resultado, error)

    def _reservar(
        self, usuario_id: uuid.UUID, clave: ClaveIdempotencia, evento_id: str, items: Sequence[ItemSolicitado]
    ) -> ResultadoReserva:
        solicitud = SolicitudDeReserva.desde_items(evento_id, items)
        ahora = self.reloj.ahora()

        # 1. Pre-chequeo sin lock. Un reintento de una reserva ya creada no debe fallar aquí (sus
        # propios asientos ya están RESERVADO, o la venta pudo cerrar): si la clave ya existe, decide
        # la transacción (200 con la original o 409 IDEMPOTENCY_KEY_REUSED).
        try:
            with self.lectura() as repo:
                inventario = repo.obtener(evento_id)
            if inventario is None:
                raise EventoNoEncontrado(f"sales no tiene el evento {evento_id}")
            self.validador.prechequear(self.validador.planificar(inventario, solicitud, ahora))
        except ErrorDeSales:
            if self._existente(usuario_id, clave) is None:
                raise

        # 2. Locks rápidos (nunca son la garantía).
        tomados = self.locks.adquirir(
            solicitud.ids_asientos,
            solicitud.ids_sectores_generales,
            token_de_locks(usuario_id, clave),
            self.espera_lock_sector_ms,
        )
        try:
            # 3. Transacción.
            with self.uow() as repo:
                repo.bloquear_clave(usuario_id, clave.valor)
                existente = repo.buscar_por_clave(usuario_id, clave.valor)
                if existente is not None:
                    if existente.hash_solicitud != solicitud.hash:
                        raise ClaveIdempotenciaReutilizada("la clave ya se usó con otra solicitud")
                    return ResultadoReserva(existente, nueva=False)
                inventario = repo.inventario_para_reservar(evento_id)
                if inventario is None:
                    raise EventoNoEncontrado(f"sales no tiene el evento {evento_id}")
                ahora = self.reloj.ahora()
                plan = self.validador.planificar(inventario, solicitud, ahora)
                repo.apartar(plan)
                reserva = repo.guardar_nueva(Reserva.nueva(plan, usuario_id, clave, solicitud.hash, ahora, self.ttl))
                repo.registrar_evento(reserva_creada(reserva, ahora))
            log.info("reserva_creada", reserva_id=reserva.id, evento_id=evento_id, entradas=solicitud.total_entradas)
            return ResultadoReserva(reserva, nueva=True)
        finally:
            self.locks.liberar(tomados)

    def _existente(self, usuario_id: uuid.UUID, clave: ClaveIdempotencia) -> Reserva | None:
        with self.uow() as repo:
            return repo.buscar_por_clave(usuario_id, clave.valor)

    def _registrar(self, usuario_id, clave, evento_id, inicio, resultado: ResultadoReserva | None, error) -> None:
        duracion = max(0, int((time.monotonic() - inicio) * 1000))
        if resultado is not None:
            intento = IntentoDeReserva(
                clave=clave.valor,
                evento_id=evento_id,
                usuario_id=usuario_id,
                resultado=ResultadoIntento.EXITO if resultado.nueva else ResultadoIntento.REPETIDA,
                duracion_ms=duracion,
                reserva_id=resultado.reserva.id,
            )
        elif isinstance(error, ErrorDeSales) and not isinstance(error, ReservaOcupada):
            intento = IntentoDeReserva(
                clave=clave.valor,
                evento_id=evento_id,
                usuario_id=usuario_id,
                resultado=ResultadoIntento.RECHAZADO,
                duracion_ms=duracion,
                codigo_error=error.code,
                detalle_error=_detalle(error),
            )
        else:
            intento = IntentoDeReserva(
                clave=clave.valor,
                evento_id=evento_id,
                usuario_id=usuario_id,
                resultado=ResultadoIntento.ERROR,
                duracion_ms=duracion,
                codigo_error=error.code if isinstance(error, ErrorDeSales) else type(error).__name__[:50],
            )
        self.registro.registrar(intento)


@dataclass(frozen=True)
class VistaReserva:
    reserva: Reserva
    estado_efectivo: str
    orden_id: int | None = None
    checkout_url: str | None = None


class ConsultarReserva:
    """La reserva con su estado efectivo y su orden (si la tiene), solo para su dueño o un `admin`
    (design D5 y D9; la orden, change etapa1-sales-checkout)."""

    def __init__(self, uow: UnidadDeTrabajoCompras, reloj: Reloj | None = None) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()

    def ejecutar(self, reserva_id: int, usuario_id: uuid.UUID | None, es_admin: bool) -> VistaReserva:
        with self.uow() as repo:
            reserva = repo.obtener(reserva_id)
            if reserva is None or not (es_admin or reserva.usuario_id == usuario_id):
                raise ReservaNoEncontrada(f"no existe la reserva {reserva_id}")
            orden = repo.orden_de_reserva(reserva_id)
        return VistaReserva(
            reserva,
            reserva.estado_efectivo(self.reloj.ahora()).value,
            orden.id if orden else None,
            orden.checkout_url if orden else None,
        )


class ListarReservasDelUsuario:
    """Enuma el carrito del usuario autenticado desde la base, sin escribir ni renovar `vence_en`.

    El `usuario_id` siempre viene de la sesión (nunca del query). A cada fila se le resuelve la orden
    para saber si el pago ya se inició; el estado se calcula con `estado_efectivo` para informar
    `VENCIDA` aunque el job de vencimiento todavía no haya corrido.
    """

    def __init__(self, uow: UnidadDeTrabajoCompras, reloj: Reloj | None = None) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()

    def ejecutar(
        self,
        usuario_id: uuid.UUID,
        estados: Sequence[EstadoReserva] = ESTADOS_CARRITO,
        limite: int = LIMITE_CARRITO,
        offset: int = 0,
    ) -> list[VistaReserva]:
        ahora = self.reloj.ahora()
        with self.uow() as repo:
            reservas = repo.reservas_de_usuario(usuario_id, estados, limite, offset)
            vistas = []
            for reserva in reservas:
                orden = repo.orden_de_reserva(reserva.id)
                vistas.append(
                    VistaReserva(
                        reserva,
                        reserva.estado_efectivo(ahora).value,
                        orden.id if orden else None,
                        orden.checkout_url if orden else None,
                    )
                )
        return vistas


class VencerReservas:
    """Vence en lotes las reservas `PENDIENTE` vencidas y libera su inventario. Es el único camino
    que libera inventario vencido (design D4). Seguro con varias réplicas: cada reserva se bloquea y
    se vuelve a verificar antes de vencerla."""

    def __init__(
        self, uow: UnidadDeTrabajoReservas, reloj: Reloj | None = None, *, lote: int = LOTE_VENCIMIENTO
    ) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.lote = lote

    def ejecutar(self) -> int:
        vencidas = 0
        while True:
            with self.uow() as repo:
                ids = repo.ids_vencidas(self.reloj.ahora(), self.lote)
            for reserva_id in ids:
                vencidas += self.vencer(reserva_id)
            if len(ids) < self.lote:
                return vencidas

    def vencer(self, reserva_id: int) -> int:
        """Vence una reserva si sigue `PENDIENTE` y vencida. Devuelve 1 si la venció, 0 si no."""
        with self.uow() as repo:
            reserva = repo.bloquear_reserva(reserva_id)
            ahora = self.reloj.ahora()
            if reserva is None or not reserva.vencida(ahora):
                return 0
            repo.liberar_inventario(reserva, ahora)
            vencida = reserva.vencer(ahora)
            repo.guardar_estado(vencida, ahora)
            repo.registrar_evento(reserva_vencida(vencida, ahora))
        log.info("reserva_vencida", reserva_id=reserva_id, evento_id=reserva.evento_id)
        return 1
