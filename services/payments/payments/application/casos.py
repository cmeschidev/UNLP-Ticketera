"""Casos de uso de payments. Orquestan el dominio a través de los puertos.

Reglas comunes:
- Toda transición de un intento carga el intento bloqueado (`bloquear=True`) dentro de la unidad
  de trabajo y vuelve a mirar su estado antes de cambiarlo.
- Las llamadas a un gateway se hacen **fuera** de la transacción, para no mantener un bloqueo
  durante una llamada de red.
- El estado del intento, la transacción del ledger, la retención y el outbox se confirman juntos.
"""

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode, urlsplit

from payments.application.errores import (
    Conflicto,
    DatosInvalidos,
    MedioNoDisponible,
    NoEncontrado,
    NotificacionRechazada,
    SinPermiso,
)
from payments.domain.comision import PoliticaDeComision
from payments.domain.dinero import Dinero
from payments.domain.errores import DatoInvalido, TransicionInvalida
from payments.domain.ledger import (
    cuenta_disponible,
    cuenta_retenido,
    transaccion_liberacion,
    transaccion_liquidacion,
    transaccion_pago,
)
from payments.domain.liquidacion import LineaLiquidacion, Liquidacion
from payments.domain.pago import PREFIJO_INVITADO, EstadoExterno, EstadoIntento, IntentoDePago, Resultado
from payments.domain.puertos import (
    ClaveDuplicada,
    FirmaDeCheckout,
    FirmaInvalida,
    GatewayDePago,
    GatewayError,
    OrdenDuplicada,
    PedidoDeCobro,
    RegistroIdempotencia,
    Reloj,
    UnitOfWork,
)
from payments.domain.retencion import EstadoRetencion, RetencionDeEvento
from ticketera_logging import get_logger

log = get_logger("payments.application")

OP_CREAR_INTENTO = "crear_intento"
OP_LIQUIDAR = "generar_liquidaciones"
CONCILIAR_DESPUES_DE = timedelta(minutes=2)
GRACIA_PENDIENTE = timedelta(minutes=30)
LOTE = 100


class Gateways:
    """Lo que los casos de uso necesitan del registro de gateways."""

    def obtener(self, nombre: str) -> GatewayDePago | None: ...

    def todos(self) -> list[GatewayDePago]: ...


@dataclass
class Dependencias:
    uow: Callable[[], UnitOfWork]
    gateways: Gateways
    reloj: Reloj
    politica: PoliticaDeComision
    vencimiento: timedelta = timedelta(minutes=15)
    dias_retencion: int = 7
    public_ui_url: str = "http://localhost:3004"
    return_url_origins: frozenset[str] = frozenset()
    # Token de checkout de los compradores invitados; sin firma no se pueden crear ni pagar sus intentos.
    firma: FirmaDeCheckout | None = None

    def firma_de_checkout(self) -> FirmaDeCheckout:
        if self.firma is None:
            raise RuntimeError("payments no tiene configurada la firma del token de checkout")
        return self.firma


class _Caso:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def _ahora(self) -> datetime:
        return self.deps.reloj.ahora()


# --- Vistas ---------------------------------------------------------------------------------------


def checkout_url(public_ui_url: str, intento_id: str, token: str | None = None, *, resultado: bool = False) -> str:
    """URL del checkout (o de su resultado); con `token` para un comprador invitado."""
    url = f"{public_ui_url}/checkout/{intento_id}" + ("/resultado" if resultado else "")
    return f"{url}?{urlencode({'token': token})}" if token else url


def vista_intento(i: IntentoDePago, public_ui_url: str, firma: FirmaDeCheckout | None = None) -> dict[str, Any]:
    """La vista del intento para sales. Con `firma`, la `checkout_url` de un invitado lleva su token; sin
    ella queda sin token (así se guarda para la idempotencia: el token nunca llega a la base)."""
    token = firma.firmar(i.id) if firma is not None and i.es_de_invitado else None
    return {
        "intento_id": i.id,
        "orden_id": i.orden_id,
        "estado": i.estado.value,
        "monto": str(i.monto),
        "moneda": i.monto.moneda,
        "gateway": i.gateway_aprobado,
        "checkout_url": checkout_url(public_ui_url, i.id, token),
        "vence_en": i.vence_en.isoformat(),
        "aprobado_en": i.aprobado_en.isoformat() if i.aprobado_en else None,
    }


def vista_retencion(r: RetencionDeEvento, retenido: Decimal) -> dict[str, Any]:
    return {
        "evento_id": r.evento_id,
        "owner_id": r.owner_id,
        "evento_nombre": r.evento_nombre,
        "fin_evento": r.fin_evento.isoformat(),
        "libera_en": r.libera_en.isoformat(),
        "estado": r.estado.value,
        "monto_retenido": f"{retenido:.2f}",
    }


def vista_liquidacion(liq: Liquidacion) -> dict[str, Any]:
    return {
        "liquidacion_id": liq.id,
        "owner_id": liq.owner_id,
        "monto": f"{liq.monto:.2f}",
        "estado": liq.estado,
        "creada_en": liq.creada_en.isoformat(),
        "lineas": [{"evento_id": li.evento_id, "monto": f"{li.monto:.2f}"} for li in liq.lineas],
    }


def _hash(cuerpo: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cuerpo, sort_keys=True, default=str).encode()).hexdigest()


# --- Intentos (contrato con sales) ------------------------------------------------------------------


@dataclass(frozen=True)
class DatosIntento:
    orden_id: str
    cliente_id: str
    monto: str
    moneda: str
    evento_id: str
    owner_id: str
    evento_nombre: str
    fin_evento: datetime
    descripcion: str
    return_url: str
    vence_en: datetime | None = None

    def canonico(self) -> dict[str, Any]:
        return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in self.__dict__.items()}


class CrearIntentoDePago(_Caso):
    """Idempotente por `Idempotency-Key` (misma clave y cuerpo → respuesta original; otro cuerpo →
    409) y por `orden_id` (una orden, un intento)."""

    def __call__(self, datos: DatosIntento, clave: str) -> tuple[int, dict]:
        origen = urlsplit(datos.return_url)
        if f"{origen.scheme}://{origen.netloc}" not in self.deps.return_url_origins:
            raise DatosInvalidos({"return_url": "El origen de return_url no está permitido"})
        huella = _hash(datos.canonico())
        try:
            intento = IntentoDePago.crear(
                orden_id=datos.orden_id,
                cliente_id=datos.cliente_id,
                owner_id=datos.owner_id,
                evento_id=datos.evento_id,
                evento_nombre=datos.evento_nombre,
                fin_evento=datos.fin_evento,
                descripcion=datos.descripcion,
                monto=Dinero.de(datos.monto, datos.moneda),
                return_url=datos.return_url,
                politica=self.deps.politica,
                ahora=self._ahora(),
                vence_en=datos.vence_en,
                vencimiento=self.deps.vencimiento,
            )
        except DatoInvalido as exc:
            raise DatosInvalidos({exc.campo: exc.mensaje}) from None

        if intento.es_de_invitado:
            self.deps.firma_de_checkout()  # sin firma no se crea un intento que nadie podría pagar
        respuesta = vista_intento(intento, self.deps.public_ui_url)  # sin token: así se guarda
        try:
            with self.deps.uow() as uow:
                previo = uow.idempotencia.obtener(clave, OP_CREAR_INTENTO)
                if previo is not None:
                    return self._con_token(*self._repetido(previo, huella), datos.cliente_id)
                # La clave primero: un pedido simultáneo con la misma clave espera este commit.
                uow.idempotencia.guardar(clave, OP_CREAR_INTENTO, RegistroIdempotencia(huella, 201, respuesta))
                uow.intentos.agregar(intento)
                uow.bitacora.registrar(
                    intento.id,
                    "intento_creado",
                    {"orden_id": intento.orden_id, "monto": str(intento.monto)},
                    ts=intento.creado_en,
                )
                uow.commit()
        except (ClaveDuplicada, OrdenDuplicada):
            with self.deps.uow() as uow:
                previo = uow.idempotencia.obtener(clave, OP_CREAR_INTENTO)
            if previo is not None:
                return self._con_token(*self._repetido(previo, huella), datos.cliente_id)
            raise Conflicto("La orden ya tiene un intento de pago") from None
        log.info("intento_creado", intento_id=intento.id, orden_id=intento.orden_id)
        return self._con_token(201, respuesta, datos.cliente_id)

    def _con_token(self, codigo: int, respuesta: dict, cliente_id: str) -> tuple[int, dict]:
        """Agrega el token de checkout a la respuesta de un invitado (la guardada no lo tiene)."""
        if not cliente_id.startswith(PREFIJO_INVITADO):
            return codigo, respuesta
        intento_id = respuesta["intento_id"]
        token = self.deps.firma_de_checkout().firmar(intento_id)
        return codigo, respuesta | {"checkout_url": checkout_url(self.deps.public_ui_url, intento_id, token)}

    @staticmethod
    def _repetido(previo: RegistroIdempotencia, huella: str) -> tuple[int, dict]:
        if previo.hash_cuerpo != huella:
            raise Conflicto("La Idempotency-Key ya se usó con otro cuerpo")
        return previo.codigo, previo.respuesta


class ConsultarIntento(_Caso):
    def __call__(self, intento_id: str) -> dict:
        with self.deps.uow() as uow:
            intento = uow.intentos.por_id(intento_id)
        if intento is None:
            raise NoEncontrado("No existe el intento de pago")
        return vista_intento(intento, self.deps.public_ui_url, self.deps.firma)


# --- Transición de pago (compartida) ----------------------------------------------------------------


def aplicar_estado(
    deps: Dependencias, uow: UnitOfWork, intento: IntentoDePago, cobro_id: str, externo: EstadoExterno, *, origen: str
) -> Resultado:
    """Aplica el estado del gateway en la unidad de trabajo abierta: intento, ledger, retención,
    outbox y bitácora. El llamador hace el commit."""
    ahora = deps.reloj.ahora()
    resultado, evento = intento.aplicar_estado_externo(cobro_id, externo, ahora=ahora)
    if resultado is Resultado.SIN_CAMBIOS:
        return resultado
    cobro = intento.cobro(cobro_id)
    if evento is not None:
        _asentar_pago(deps, uow, intento, ahora)
        uow.outbox.registrar(evento)
    uow.intentos.guardar(intento)
    uow.bitacora.registrar(
        intento.id,
        f"estado_{resultado.value}",
        {"origen": origen, "gateway": cobro.gateway, "referencia": cobro.referencia},
        ts=ahora,
    )
    nivel = log.warning if resultado in (Resultado.DUPLICADO, Resultado.APROBADO_FUERA_DE_TERMINO) else log.info
    nivel("intento_actualizado", intento_id=intento.id, resultado=resultado.value, origen=origen, gateway=cobro.gateway)
    return resultado


def _asentar_pago(deps: Dependencias, uow: UnitOfWork, intento: IntentoDePago, ahora: datetime) -> None:
    nueva = RetencionDeEvento.crear(
        evento_id=intento.evento_id,
        owner_id=intento.owner_id,
        evento_nombre=intento.evento_nombre,
        fin_evento=intento.fin_evento,
        dias=deps.dias_retencion,
        ahora=ahora,
    )
    retencion, creada = uow.retenciones.asegurar(nueva)
    if not creada and retencion.fin_evento != intento.fin_evento:
        log.warning(
            "fin_evento_distinto",
            evento_id=intento.evento_id,
            retencion=retencion.fin_evento.isoformat(),
            intento=intento.fin_evento.isoformat(),
        )
        uow.bitacora.registrar(
            intento.id,
            "fin_evento_distinto",
            {"conservado": retencion.fin_evento.isoformat(), "recibido": intento.fin_evento.isoformat()},
            ts=ahora,
        )
    c = intento.comision
    uow.ledger.registrar(
        transaccion_pago(
            intento_id=intento.id,
            gateway=intento.gateway_aprobado,
            owner_id=intento.owner_id,
            evento_id=intento.evento_id,
            monto=intento.monto.monto,
            comision=c.comision.monto,
            neto=c.neto.monto,
            en_disponible=retencion.estado is EstadoRetencion.LIBERADA,
            ahora=ahora,
        )
    )


# --- Checkout --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MedioDePago:
    nombre: str
    etiqueta: str
    disponible: bool


def autorizar_checkout(deps: Dependencias, intento: IntentoDePago, usuario_id: str | None, token: str | None) -> None:
    """Un intento de usuario lo ve y lo paga su cliente (sesión); uno de invitado, quien tenga su token de
    checkout. Sin token válido un intento de invitado es "no encontrado", para no revelar que existe."""
    if intento.es_de_invitado:
        if not deps.firma_de_checkout().verificar(intento.id, token):
            raise NoEncontrado("No existe el intento de pago")
    elif usuario_id is None or intento.cliente_id != usuario_id:
        raise SinPermiso("El pago es de otro cliente")


def es_de_invitado(deps: Dependencias, intento_id: str) -> bool | None:
    """Si el intento es de un comprador invitado (`None` si no existe). Las páginas lo usan para saber si
    piden sesión."""
    with deps.uow() as uow:
        intento = uow.intentos.por_id(intento_id)
    return None if intento is None else intento.es_de_invitado


class VerCheckout(_Caso):
    """Datos del checkout para el cliente de la orden (o el invitado con su token), con el estado ya
    conciliado si hay un cobro abierto."""

    def __call__(
        self, intento_id: str, usuario_id: str | None, *, token: str | None = None, consultar: bool = True
    ) -> tuple[IntentoDePago, list[MedioDePago]]:
        with self.deps.uow() as uow:
            intento = uow.intentos.por_id(intento_id)
        if intento is None:
            raise NoEncontrado("No existe el intento de pago")
        autorizar_checkout(self.deps, intento, usuario_id, token)
        activo = intento.cobro_activo
        if consultar and activo is not None and activo.referencia:
            intento = RefrescarCobro(self.deps)(intento.id, activo.id, origen="checkout") or intento
        medios = [MedioDePago(g.nombre, g.etiqueta, g.disponible()) for g in self.deps.gateways.todos()]
        return intento, medios


class RefrescarCobro(_Caso):
    """Consulta un cobro al gateway y aplica su estado. Devuelve el intento actualizado, o `None`
    si el gateway no respondió."""

    def __call__(self, intento_id: str, cobro_id: str, *, origen: str) -> IntentoDePago | None:
        with self.deps.uow() as uow:
            intento = uow.intentos.por_id(intento_id)
        if intento is None:
            raise NoEncontrado("No existe el intento de pago")
        cobro = intento.cobro(cobro_id)
        gw = self.deps.gateways.obtener(cobro.gateway)
        if gw is None or not cobro.referencia:
            return None
        try:
            externo = gw.consultar(cobro.referencia)
        except GatewayError as exc:
            log.warning(
                "consulta_gateway_fallida",
                intento_id=intento_id,
                gateway=cobro.gateway,
                error_type=type(exc).__name__,
                origen=origen,
            )
            return None
        with self.deps.uow() as uow:
            intento = uow.intentos.por_id(intento_id, bloquear=True)
            if origen == "conciliacion":
                uow.bitacora.registrar(
                    intento.id,
                    "consulta_conciliacion",
                    {"gateway": cobro.gateway, "estado_gateway": externo.value},
                    ts=self._ahora(),
                )
            aplicar_estado(self.deps, uow, intento, cobro_id, externo, origen=origen)
            uow.commit()
        return intento


class IniciarCobro(_Caso):
    """Abre el cobro en el gateway elegido y devuelve la URL de su página de pago."""

    def __call__(self, intento_id: str, gateway: str, usuario_id: str | None, *, token: str | None = None) -> str:
        gw = self.deps.gateways.obtener(gateway)
        if gw is None:
            raise DatosInvalidos({"gateway": f"Medio de pago desconocido: {gateway}"})
        if not gw.disponible():
            raise MedioNoDisponible(f"{gw.etiqueta} no está disponible por el momento")
        ahora = self._ahora()
        with self.deps.uow() as uow:
            intento = uow.intentos.por_id(intento_id, bloquear=True)
            if intento is None:
                raise NoEncontrado("No existe el intento de pago")
            autorizar_checkout(self.deps, intento, usuario_id, token)
            try:
                cobro, nuevo = intento.iniciar_cobro(gateway, ahora=ahora)
            except TransicionInvalida as exc:
                raise Conflicto(str(exc)) from None
            if not nuevo and cobro.url_pago:  # doble clic: mismo cobro, misma página
                return cobro.url_pago
            uow.intentos.guardar(intento)
            if nuevo:
                uow.bitacora.registrar(
                    intento.id, "cobro_iniciado", {"gateway": gateway, "cobro_id": cobro.id}, ts=ahora
                )
            uow.commit()

        pedido = PedidoDeCobro(
            clave_idempotencia=cobro.id,
            monto=intento.monto.monto,
            moneda=intento.monto.moneda,
            descripcion=f"{intento.evento_nombre} - {intento.descripcion}"[:500],
            return_url=checkout_url(
                self.deps.public_ui_url,
                intento.id,
                self.deps.firma_de_checkout().firmar(intento.id) if intento.es_de_invitado else None,
                resultado=True,
            ),
        )
        try:
            iniciado = gw.crear_cobro(pedido)
        except GatewayError as exc:
            with self.deps.uow() as uow:
                intento = uow.intentos.por_id(intento_id, bloquear=True)
                if intento.cobro(cobro.id).referencia is None:
                    intento.fallo_al_iniciar(cobro.id, ahora=self._ahora())
                    uow.intentos.guardar(intento)
                    uow.bitacora.registrar(
                        intento.id, "cobro_fallido", {"gateway": gateway, "error": type(exc).__name__}, ts=self._ahora()
                    )
                uow.commit()
            log.warning("cobro_no_iniciado", intento_id=intento_id, gateway=gateway, error_type=type(exc).__name__)
            raise MedioNoDisponible("No pudimos conectar con el medio de pago, probá otro") from exc

        with self.deps.uow() as uow:
            intento = uow.intentos.por_id(intento_id, bloquear=True)
            intento.registrar_referencia(cobro.id, iniciado.referencia, iniciado.url_pago, ahora=self._ahora())
            uow.intentos.guardar(intento)
            uow.commit()
        log.info("cobro_iniciado", intento_id=intento_id, gateway=gateway)
        return iniciado.url_pago


# --- Webhooks, conciliación y vencimiento -------------------------------------------------------------


class ProcesarNotificacionGateway(_Caso):
    """El webhook es solo un aviso: se verifica la firma y se consulta el estado real al gateway."""

    def __call__(self, gateway: str, headers: Mapping[str, str], cuerpo: bytes) -> str:
        gw = self.deps.gateways.obtener(gateway)
        if gw is None:
            raise NoEncontrado("Gateway desconocido")
        ahora = self._ahora()
        try:
            notificacion = gw.verificar_notificacion(headers, cuerpo)
        except FirmaInvalida as exc:
            with self.deps.uow() as uow:
                uow.bitacora.notificacion(
                    gateway=gateway, referencia=None, firma_valida=False, intento_id=None, ts=ahora
                )
                uow.commit()
            log.warning("webhook_firma_invalida", gateway=gateway, motivo=str(exc))
            raise NotificacionRechazada("Firma inválida") from None
        ref = notificacion.referencia
        with self.deps.uow() as uow:
            intento = uow.intentos.por_cobro(gateway, ref)
            uow.bitacora.notificacion(
                gateway=gateway, referencia=ref, firma_valida=True, intento_id=intento.id if intento else None, ts=ahora
            )
            uow.commit()
        if intento is None:
            log.warning("webhook_cobro_desconocido", gateway=gateway, referencia=ref)
            return "desconocido"
        cobro = intento.cobro_por_referencia(gateway, ref)
        try:
            externo = gw.consultar(ref)
        except GatewayError as exc:
            log.warning("webhook_sin_consulta", gateway=gateway, referencia=ref, error_type=type(exc).__name__)
            raise MedioNoDisponible("El gateway no respondió la consulta") from exc
        with self.deps.uow() as uow:
            intento = uow.intentos.por_cobro(gateway, ref, bloquear=True)
            resultado = aplicar_estado(self.deps, uow, intento, cobro.id, externo, origen="webhook")
            uow.commit()
        return resultado.value


class ConciliarCobros(_Caso):
    """Consulta los cobros `en_gateway` sin novedades hace más de 2 minutos (webhooks perdidos)."""

    def __call__(self) -> int:
        with self.deps.uow() as uow:
            pendientes = uow.intentos.cobros_sin_novedades(self._ahora() - CONCILIAR_DESPUES_DE, LOTE)
        refrescar = RefrescarCobro(self.deps)
        return sum(refrescar(p.intento_id, p.cobro_id, origen="conciliacion") is not None for p in pendientes)


class VencerIntentos(_Caso):
    """Vence los intentos cuyo `vence_en` pasó; los que están en el gateway se consultan antes."""

    def __call__(self) -> int:
        with self.deps.uow() as uow:
            ids = uow.intentos.ids_para_vencer(self._ahora(), LOTE)
        vencidos = 0
        for intento_id in ids:
            with self.deps.uow() as uow:
                intento = uow.intentos.por_id(intento_id)
            activo = intento.cobro_activo if intento else None
            if activo is not None and activo.referencia:
                intento = RefrescarCobro(self.deps)(intento_id, activo.id, origen="vencimiento") or intento
            with self.deps.uow() as uow:
                intento = uow.intentos.por_id(intento_id, bloquear=True)
                evento = intento.vencer(ahora=self._ahora(), gracia=GRACIA_PENDIENTE)
                if evento is not None:
                    uow.intentos.guardar(intento)
                    uow.outbox.registrar(evento)
                    uow.bitacora.registrar(intento.id, "estado_vencido", {"origen": "vencimiento"}, ts=self._ahora())
                    vencidos += 1
                    log.info("intento_vencido", intento_id=intento.id, orden_id=intento.orden_id)
                uow.commit()
        return vencidos


# --- Retenciones, liquidaciones y saldos ------------------------------------------------------------------


class LiberarFondos(_Caso):
    def __call__(self) -> int:
        with self.deps.uow() as uow:
            ids = uow.retenciones.ids_liberables(self._ahora(), LOTE)
        liberadas = 0
        for evento_id in ids:
            with self.deps.uow() as uow:
                r = uow.retenciones.por_evento(evento_id, bloquear=True)
                ahora = self._ahora()
                if r is None or not r.liberable(ahora):  # otro proceso la liberó o la bloquearon
                    continue
                monto = uow.ledger.saldo(cuenta_retenido(r.owner_id), evento_id=evento_id)
                r.liberar(ahora=ahora)
                if monto > 0:
                    uow.ledger.registrar(
                        transaccion_liberacion(evento_id=evento_id, owner_id=r.owner_id, monto=monto, ahora=ahora)
                    )
                uow.retenciones.guardar(r)
                uow.commit()
            liberadas += 1
            log.info("fondos_liberados", evento_id=evento_id, owner_id=r.owner_id, monto=f"{monto:.2f}")
        return liberadas


class AdministrarRetencion(_Caso):
    def _operar(self, evento_id: str, operacion: Callable[[RetencionDeEvento, datetime], object], accion: str) -> dict:
        with self.deps.uow() as uow:
            r = uow.retenciones.por_evento(evento_id, bloquear=True)
            if r is None:
                raise NoEncontrado("El evento no tiene retención")
            try:
                operacion(r, self._ahora())
            except TransicionInvalida as exc:
                raise Conflicto(str(exc)) from None
            uow.retenciones.guardar(r)
            retenido = uow.ledger.saldo(cuenta_retenido(r.owner_id), evento_id=evento_id)
            uow.commit()
        log.info("retencion_modificada", evento_id=evento_id, accion=accion, estado=r.estado.value)
        return vista_retencion(r, retenido)

    def bloquear(self, evento_id: str) -> dict:
        return self._operar(evento_id, lambda r, ahora: r.bloquear(ahora=ahora), "bloquear")

    def desbloquear(self, evento_id: str) -> dict:
        return self._operar(evento_id, lambda r, ahora: r.desbloquear(ahora=ahora), "desbloquear")

    def cambiar_fin(self, evento_id: str, fin_evento: datetime) -> dict:
        dias = self.deps.dias_retencion
        return self._operar(
            evento_id, lambda r, ahora: r.cambiar_fin(fin_evento, dias=dias, ahora=ahora), "cambiar_fin"
        )

    def forzar_liberacion(self, evento_id: str) -> dict:
        return self._operar(evento_id, lambda r, ahora: r.forzar_liberacion(ahora=ahora), "forzar_liberacion")

    def listar(self, estado: EstadoRetencion | None = None) -> list[dict]:
        with self.deps.uow() as uow:
            return [
                vista_retencion(r, uow.ledger.saldo(cuenta_retenido(r.owner_id), evento_id=r.evento_id))
                for r in uow.retenciones.listar(estado)
            ]


class GenerarLiquidaciones(_Caso):
    """Una liquidación por owner con saldo disponible. Idempotente por clave; el advisory lock por
    owner evita liquidar dos veces el mismo saldo con claves distintas."""

    def __call__(self, clave: str) -> tuple[int, list[dict]]:
        huella = _hash({})
        with self.deps.uow() as uow:
            previo = uow.idempotencia.obtener(clave, OP_LIQUIDAR)
        if previo is not None:
            return previo.codigo, previo.respuesta
        ahora = self._ahora()
        try:
            with self.deps.uow() as uow:
                creadas: list[Liquidacion] = []
                for owner_id in uow.ledger.owners_con_disponible():
                    uow.liquidaciones.bloquear_owner(owner_id)
                    saldos = uow.ledger.saldos_por_evento(cuenta_disponible(owner_id))  # releído con el lock tomado
                    lineas = tuple(LineaLiquidacion(e, m) for e, m in saldos.items() if m > 0)
                    if not lineas:
                        continue
                    liq = Liquidacion(owner_id, lineas, ahora)
                    uow.ledger.registrar(
                        transaccion_liquidacion(
                            liquidacion_id=liq.id,
                            owner_id=owner_id,
                            lineas=[(li.evento_id, li.monto) for li in lineas],
                            ahora=ahora,
                        )
                    )
                    uow.liquidaciones.agregar(liq)
                    creadas.append(liq)
                respuesta = [vista_liquidacion(liq) for liq in creadas]
                uow.idempotencia.guardar(clave, OP_LIQUIDAR, RegistroIdempotencia(huella, 200, respuesta))
                uow.commit()
        except ClaveDuplicada:
            with self.deps.uow() as uow:
                previo = uow.idempotencia.obtener(clave, OP_LIQUIDAR)
            return previo.codigo, previo.respuesta
        for liq in creadas:
            log.info("liquidacion_generada", liquidacion_id=liq.id, owner_id=liq.owner_id, monto=f"{liq.monto:.2f}")
        return 200, respuesta


class ListarLiquidaciones(_Caso):
    def __call__(self, owner_id: str | None = None) -> list[dict]:
        with self.deps.uow() as uow:
            return [vista_liquidacion(liq) for liq in uow.liquidaciones.listar(owner_id)]


class ConsultarSaldoOwner(_Caso):
    def __call__(self, owner_id: str) -> dict:
        with self.deps.uow() as uow:
            retenido = uow.ledger.saldo(cuenta_retenido(owner_id))
            disponible = uow.ledger.saldo(cuenta_disponible(owner_id))
            liquidado = uow.liquidaciones.total_liquidado(owner_id)
            eventos = [
                {
                    **vista_retencion(r, uow.ledger.saldo(cuenta_retenido(owner_id), evento_id=r.evento_id)),
                    "monto_disponible": f"{uow.ledger.saldo(cuenta_disponible(owner_id), evento_id=r.evento_id):.2f}",
                }
                for r in uow.retenciones.listar()
                if r.owner_id == owner_id
            ]
            liquidaciones = [vista_liquidacion(liq) for liq in uow.liquidaciones.listar(owner_id)]
        return {
            "retenido": f"{retenido:.2f}",
            "disponible": f"{disponible:.2f}",
            "liquidado": f"{liquidado:.2f}",
            "eventos": eventos,
            "liquidaciones": liquidaciones,
        }


def estado_es_final(estado: str) -> bool:
    return estado in (EstadoIntento.APROBADO.value, EstadoIntento.VENCIDO.value)
