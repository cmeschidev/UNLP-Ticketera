"""Casos de uso de reservas: reservar, consultar y vencer (design D1, D4 y D5).

Son sincrónicos: la API y las páginas los ejecutan en un hilo (`asyncio.to_thread`).
"""

import hashlib
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from sales.application.inventario import RefrescarDisponibilidad, RelojSistema
from sales.domain.errores import (
    AsientosNoDisponibles,
    ClaveIdempotenciaReutilizada,
    CupoInsuficiente,
    DemasiadasReservasActivas,
    ErrorDeSales,
    EventoNoEncontrado,
    ReservaNoEncontrada,
    ReservaOcupada,
)
from sales.domain.invitados import Dueño, TokenEmitido, TokenInvitado, emitir_token, hash_token
from sales.domain.puertos import (
    CacheDeInventario,
    IntentoDeReserva,
    LimitadorDeInvitados,
    LocksRapidos,
    RegistroDeIntentos,
    Reloj,
    RepositorioDeInvitados,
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
    # El token de invitado en claro, solo cuando este pedido lo emitió (para devolverlo al navegador).
    token_emitido: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class PedidoDeInvitado:
    """Lo que trae un pedido sin sesión: el token (del header `X-Guest-Token` o de la cookie), si lo
    hay, y la IP para los límites. Ninguno de los dos se registra."""

    token: str | None = field(default=None, repr=False)
    ip: str | None = None


# La entrega a la página solo escribe la cookie de un token emitido hace menos de esto (design D4).
MARGEN_ENTREGA = timedelta(minutes=2)
LARGO_MAXIMO_TOKEN = 128  # `token_urlsafe(32)` tiene 43; algo mucho más largo no es un token de sales


def token_de_locks(dueño: Dueño | uuid.UUID, clave: ClaveIdempotencia) -> str:
    """El token de los locks de Redis se deriva de (dueño, K1): un reintento simultáneo con la misma
    clave reconoce el lock como propio (design D3)."""
    if not isinstance(dueño, Dueño):
        dueño = Dueño.de_usuario(dueño)
    return hashlib.sha256(f"{dueño.clave}:{clave}".encode()).hexdigest()


def _detalle(exc: ErrorDeSales) -> dict | None:
    if isinstance(exc, AsientosNoDisponibles):
        return {"asientos_evento_id": exc.asientos}
    if isinstance(exc, CupoInsuficiente):
        return {"sectores_evento_id": exc.sectores}
    return None


def invitado_vigente(repo: RepositorioDeInvitados, token: str | None, ahora: datetime) -> TokenInvitado | None:
    """La fila del token si existe y está vigente. Un token desconocido, vencido o mal formado se
    trata como ausente (design D2)."""
    if not token or len(token) > LARGO_MAXIMO_TOKEN:
        return None
    fila = repo.token_por_hash(hash_token(token))
    return fila if fila is not None and fila.vigente(ahora) else None


class ReservarEntradas:
    """Reserva atómica e idempotente (design D1), de un usuario (`ejecutar`) o de un comprador
    invitado (`ejecutar_invitado`, change etapa2-sales-reserva-invitado).

    1. Normaliza y pre-chequea sin lock (404 / 409 / 422 sin tocar nada).
    2. Solo invitados: límites por IP y, sin token vigente, emisión de uno (design D5).
    3. Locks rápidos de Redis, antes de abrir la transacción.
    4. Transacción: advisory lock del invitado (si lo es) → advisory lock por (dueño, K1) →
       reintento idempotente → reservas activas del invitado → evento `FOR SHARE` → revalidación →
       asientos `FOR UPDATE` y cupo con `UPDATE` condicional → reserva, ítems y outbox.
    5. Suelta los locks de Redis y registra el intento en su propia transacción.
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
        limitador: LimitadorDeInvitados | None = None,
        max_reservas_activas_invitado: int = 2,
        vigencia_token_horas: int = 24,
        cache: CacheDeInventario | None = None,
    ) -> None:
        self.uow = uow
        self.lectura = lectura
        self.locks = locks
        self.registro = registro
        self.ttl = timedelta(minutes=ttl_minutos)
        self.validador = ValidadorDeSolicitud(max_entradas)
        self.espera_lock_sector_ms = espera_lock_sector_ms
        self.reloj = reloj or RelojSistema()
        self.limitador = limitador
        self.max_activas_invitado = max_reservas_activas_invitado
        self.vigencia_token = timedelta(hours=vigencia_token_horas)
        self.refrescar = RefrescarDisponibilidad(lectura, cache)

    def ejecutar(
        self, usuario_id: uuid.UUID, clave: ClaveIdempotencia, evento_id: str, items: Sequence[ItemSolicitado]
    ) -> ResultadoReserva:
        """Reserva de un usuario con sesión: sin límites de invitado."""
        dueño = Dueño.de_usuario(usuario_id)
        inicio = time.monotonic()
        resultado: ResultadoReserva | None = None
        error: Exception | None = None
        try:
            solicitud = SolicitudDeReserva.desde_items(evento_id, items)
            self._prechequear(dueño, clave, solicitud)
            resultado = self._transaccion(dueño, clave, solicitud)
            self._refrescar_si_nueva(resultado)
            return resultado
        except Exception as exc:
            error = exc
            raise
        finally:
            self._registrar(dueño, clave, evento_id, inicio, resultado, error)

    def ejecutar_invitado(
        self,
        pedido: PedidoDeInvitado,
        clave: ClaveIdempotencia,
        evento_id: str,
        items: Sequence[ItemSolicitado],
        al_emitir: Callable[[str], None] | None = None,
    ) -> ResultadoReserva:
        """Reserva de un comprador invitado (design D5). Usa su token si está vigente o emite uno
        nuevo; `al_emitir` recibe el token apenas se guarda, aunque la reserva falle después, para
        que quien llama lo entregue al navegador y no gaste otro en el reintento."""
        inicio = time.monotonic()
        dueño: Dueño | None = None
        resultado: ResultadoReserva | None = None
        error: Exception | None = None
        try:
            solicitud = SolicitudDeReserva.desde_items(evento_id, items)
            ahora = self.reloj.ahora()
            with self.uow() as repo:
                fila = invitado_vigente(repo, pedido.token, ahora)
            if fila is not None:
                dueño = Dueño.de_invitado(fila.id)
            emitido: TokenEmitido | None = None
            # Un reintento de una reserva ya creada no consume límites ni se pre-chequea: decide la
            # transacción (200 con la original o 409 IDEMPOTENCY_KEY_REUSED).
            if dueño is None or self._existente(dueño, clave) is None:
                self._prechequear(None, clave, solicitud)
                self._consumir("reservas", pedido.ip)
                if dueño is None:
                    self._consumir("tokens", pedido.ip)
                    emitido = emitir_token(ahora, self.vigencia_token)
                    with self.uow() as repo:
                        repo.guardar_token(emitido.fila)
                    dueño = Dueño.de_invitado(emitido.fila.id)
                    log.info("token_invitado_emitido")
                    if al_emitir is not None:
                        al_emitir(emitido.token)
            r = self._transaccion(dueño, clave, solicitud)
            self._refrescar_si_nueva(r)
            resultado = replace(r, token_emitido=emitido.token if emitido else None)
            return resultado
        except Exception as exc:
            error = exc
            raise
        finally:
            self._registrar(dueño, clave, evento_id, inicio, resultado, error)

    def _refrescar_si_nueva(self, r: ResultadoReserva) -> None:
        """Write-through después del commit y de soltar los locks; no en un reintento idempotente."""
        if r.nueva:
            self.refrescar.ejecutar(r.reserva.evento_id)

    def _consumir(self, recurso: str, ip: str | None) -> None:
        if self.limitador is not None and ip:
            self.limitador.consumir(recurso, ip)

    def _prechequear(self, dueño: Dueño | None, clave: ClaveIdempotencia, solicitud: SolicitudDeReserva) -> None:
        """Pre-chequeo sin lock. Un reintento de una reserva ya creada no debe fallar aquí (sus
        propios asientos ya están RESERVADO, o la venta pudo cerrar): si la clave ya existe, decide
        la transacción."""
        try:
            with self.lectura() as repo:
                inventario = repo.obtener(solicitud.evento_id)
            if inventario is None:
                raise EventoNoEncontrado(f"sales no tiene el evento {solicitud.evento_id}")
            self.validador.prechequear(self.validador.planificar(inventario, solicitud, self.reloj.ahora()))
        except ErrorDeSales:
            if dueño is None or self._existente(dueño, clave) is None:
                raise

    def _transaccion(self, dueño: Dueño, clave: ClaveIdempotencia, solicitud: SolicitudDeReserva) -> ResultadoReserva:
        evento_id = solicitud.evento_id
        tomados = self.locks.adquirir(
            solicitud.ids_asientos,
            solicitud.ids_sectores_generales,
            token_de_locks(dueño, clave),
            self.espera_lock_sector_ms,
        )
        try:
            with self.uow() as repo:
                if dueño.es_invitado:
                    repo.bloquear_invitado(dueño.invitado_id)  # siempre antes que el de la clave
                repo.bloquear_clave(dueño, clave.valor)
                existente = repo.buscar_por_clave(dueño, clave.valor)
                if existente is not None:
                    if existente.hash_solicitud != solicitud.hash:
                        raise ClaveIdempotenciaReutilizada("la clave ya se usó con otra solicitud")
                    return ResultadoReserva(existente, nueva=False)
                ahora = self.reloj.ahora()
                if (
                    dueño.es_invitado
                    and repo.reservas_activas_de_invitado(dueño.invitado_id, ahora) >= self.max_activas_invitado
                ):
                    raise DemasiadasReservasActivas(
                        f"ya tenés {self.max_activas_invitado} reservas sin pagar; pagalas o esperá a que venzan"
                    )
                inventario = repo.inventario_para_reservar(evento_id)
                if inventario is None:
                    raise EventoNoEncontrado(f"sales no tiene el evento {evento_id}")
                plan = self.validador.planificar(inventario, solicitud, ahora)
                repo.apartar(plan)
                reserva = repo.guardar_nueva(Reserva.nueva(plan, dueño, clave, solicitud.hash, ahora, self.ttl))
                repo.registrar_evento(reserva_creada(reserva, ahora))
            log.info(
                "reserva_creada",
                reserva_id=reserva.id,
                evento_id=evento_id,
                entradas=solicitud.total_entradas,
                invitado=dueño.es_invitado,
            )
            return ResultadoReserva(reserva, nueva=True)
        finally:
            self.locks.liberar(tomados)

    def _existente(self, dueño: Dueño, clave: ClaveIdempotencia) -> Reserva | None:
        with self.uow() as repo:
            return repo.buscar_por_clave(dueño, clave.valor)

    def _registrar(
        self, dueño: Dueño | None, clave, evento_id, inicio, resultado: ResultadoReserva | None, error
    ) -> None:
        duracion = max(0, int((time.monotonic() - inicio) * 1000))
        base = {
            "clave": clave.valor,
            "evento_id": evento_id,
            "usuario_id": dueño.usuario_id if dueño else None,
            "invitado_id": dueño.invitado_id if dueño else None,
            "duracion_ms": duracion,
        }
        if resultado is not None:
            intento = IntentoDeReserva(
                **base,
                resultado=ResultadoIntento.EXITO if resultado.nueva else ResultadoIntento.REPETIDA,
                reserva_id=resultado.reserva.id,
            )
        elif isinstance(error, ErrorDeSales) and not isinstance(error, ReservaOcupada):
            intento = IntentoDeReserva(
                **base,
                resultado=ResultadoIntento.RECHAZADO,
                codigo_error=error.code,
                detalle_error=_detalle(error),
            )
        else:
            intento = IntentoDeReserva(
                **base,
                resultado=ResultadoIntento.ERROR,
                codigo_error=error.code if isinstance(error, ErrorDeSales) else type(error).__name__[:50],
            )
        self.registro.registrar(intento)


class TokenParaEntregar:
    """Decide si la entrega a la página puede escribir la cookie con este token: existe, está
    vigente y se emitió hace menos de `margen` (design D4 de etapa2-sales-reserva-invitado)."""

    def __init__(
        self, uow: UnidadDeTrabajoReservas, *, margen: timedelta = MARGEN_ENTREGA, reloj: Reloj | None = None
    ) -> None:
        self.uow = uow
        self.margen = margen
        self.reloj = reloj or RelojSistema()

    def ejecutar(self, token: str | None) -> bool:
        ahora = self.reloj.ahora()
        with self.uow() as repo:
            fila = invitado_vigente(repo, token, ahora)
        return fila is not None and fila.recien_emitido(ahora, self.margen)


@dataclass(frozen=True)
class VistaReserva:
    reserva: Reserva
    estado_efectivo: str
    orden_id: int | None = None
    checkout_url: str | None = None


class ConsultarReserva:
    """La reserva con su estado efectivo y su orden (si la tiene), solo para su dueño o un `admin`
    (design D5 y D9; la orden, change etapa1-sales-checkout). El dueño se reconoce por la sesión o
    por el token de invitado; con los dos, alcanza con que coincida uno (design D3 de
    etapa2-sales-reserva-invitado)."""

    def __init__(self, uow: UnidadDeTrabajoCompras, reloj: Reloj | None = None) -> None:
        self.uow = uow
        self.reloj = reloj or RelojSistema()

    def ejecutar(
        self,
        reserva_id: int,
        usuario_id: uuid.UUID | None,
        es_admin: bool,
        token_invitado: str | None = None,
    ) -> VistaReserva:
        with self.uow() as repo:
            reserva = repo.obtener(reserva_id)
            if reserva is None or not (es_admin or self._es_dueño(repo, reserva, usuario_id, token_invitado)):
                raise ReservaNoEncontrada(f"no existe la reserva {reserva_id}")
            orden = repo.orden_de_reserva(reserva_id)
        return VistaReserva(
            reserva,
            reserva.estado_efectivo(self.reloj.ahora()).value,
            orden.id if orden else None,
            orden.checkout_url if orden else None,
        )

    def _es_dueño(self, repo, reserva: Reserva, usuario_id: uuid.UUID | None, token: str | None) -> bool:
        if usuario_id is not None and reserva.usuario_id == usuario_id:
            return True
        if reserva.invitado_id is None or not token:
            return False
        fila = invitado_vigente(repo, token, self.reloj.ahora())
        return fila is not None and fila.id == reserva.invitado_id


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
        self,
        uow: UnidadDeTrabajoReservas,
        reloj: Reloj | None = None,
        *,
        lote: int = LOTE_VENCIMIENTO,
        lectura_inventario: UnidadDeTrabajo | None = None,
        cache: CacheDeInventario | None = None,
    ) -> None:
        """`lectura_inventario` refresca la copia de la disponibilidad; hace falta solo con caché."""
        self.uow = uow
        self.reloj = reloj or RelojSistema()
        self.lote = lote
        self.refrescar = RefrescarDisponibilidad(lectura_inventario, cache)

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
        self.refrescar.ejecutar(reserva.evento_id)
        log.info("reserva_vencida", reserva_id=reserva_id, evento_id=reserva.evento_id)
        return 1
