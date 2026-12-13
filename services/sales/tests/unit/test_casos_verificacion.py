"""Datos del comprador invitado, reenvío y verificación del código, con dobles en memoria
(etapa2-sales-checkout-invitado, tarea 5.1; escenarios de `sales/guest-buyer`)."""

from datetime import timedelta

import pytest
from test_casos_compras import U1, Mundo

from sales.application.comprador import ConsultarComprador, GuardarComprador, ReenviarCodigo, VerificarCodigo
from sales.domain.comprador import CodigosDeVerificacion, DatosDeComprador, EstadoVerificacion
from sales.domain.errores import (
    CodigoInvalido,
    CodigoVencido,
    DatosDeCompradorRequeridos,
    IntentosAgotados,
    InvitadoNoIdentificado,
    NotificacionesNoDisponibles,
    ReenvioDemasiadoPronto,
    ReservaNoEncontrada,
    ReservaNoPagable,
)

TOKEN = "token-de-ana"
ANA = DatosDeComprador.crear("Ana", "Pérez", "ana@example.com")
CODIGOS = CodigosDeVerificacion("secreto-de-test")


class Notificaciones:
    """Notifications falso: guarda los envíos aceptados, o falla las veces pedidas."""

    def __init__(self, fallas=0):
        self.envios = []
        self.fallas = fallas

    def enviar_codigo(self, envio):
        if self.fallas:
            self.fallas -= 1
            raise NotificacionesNoDisponibles("caído")
        self.envios.append(envio)

    @property
    def ultimo_codigo(self):
        return self.envios[-1].codigo


@pytest.fixture
def m():
    return Mundo()


@pytest.fixture
def reserva(m):
    return m.reserva_de_invitado(m.invitado(TOKEN))


def guardar(m, *, verificacion_email=True):
    return GuardarComprador(m.uow, CODIGOS, verificacion_email=verificacion_email, reloj=m.reloj)


def reenviar(m, *, verificacion_email=True):
    return ReenviarCodigo(m.uow, CODIGOS, verificacion_email=verificacion_email, reloj=m.reloj)


def verificar(m):
    return VerificarCodigo(m.uow, CODIGOS, reloj=m.reloj)


def pasan(m, segundos):
    m.reloj.valor += timedelta(seconds=segundos)


# --- guardar los datos ------------------------------------------------------------------------


def test_datos_guardados_y_codigo_enviado(m, reserva):
    n = Notificaciones()
    v = guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    assert v.datos == ANA and v.estado is EstadoVerificacion.PENDIENTE
    (envio,) = n.envios
    assert (envio.email, envio.nombre, envio.vigencia_minutos) == ("ana@example.com", "Ana", 10)
    assert len(envio.codigo) == 6 and envio.codigo.isdigit()
    guardada = m.e.verificaciones[reserva.id]
    assert guardada.hash_codigo == CODIGOS.hash(reserva.id, envio.codigo) and envio.codigo not in guardada.hash_codigo


def test_vigencia_acotada_por_la_reserva(m, reserva):
    pasan(m, 6 * 60)
    n = Notificaciones()
    v = guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    assert v.codigo_vence_en == reserva.vence_en and n.envios[0].vigencia_minutos == 4


def test_mismos_datos_no_reenvian(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    pasan(m, 20)
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    assert len(n.envios) == 1


def test_datos_nuevos_antes_de_60_segundos(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    pasan(m, 20)
    otra = DatosDeComprador.crear("Ana", "Pérez", "otra@example.com")
    with pytest.raises(ReenvioDemasiadoPronto) as exc:
        guardar(m).ejecutar(reserva.id, TOKEN, otra, n)
    assert exc.value.segundos == 40
    assert m.e.verificaciones[reserva.id].datos == ANA and len(n.envios) == 1


def test_cambio_de_datos_despues_de_verificar(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    verificar(m).ejecutar(reserva.id, TOKEN, n.ultimo_codigo)
    pasan(m, 61)
    otra = DatosDeComprador.crear("Ana", "Pérez", "otra@example.com")
    v = guardar(m).ejecutar(reserva.id, TOKEN, otra, n)
    assert v.estado is EstadoVerificacion.PENDIENTE
    assert [e.email for e in n.envios] == ["ana@example.com", "otra@example.com"]


def test_notifications_caido_deja_pedir_otro_enseguida(m, reserva):
    with pytest.raises(NotificacionesNoDisponibles):
        guardar(m).ejecutar(reserva.id, TOKEN, ANA, Notificaciones(fallas=2))
    guardada = m.e.verificaciones[reserva.id]
    assert guardada.datos == ANA and guardada.hash_codigo is None and guardada.enviado_en is None
    n = Notificaciones()
    assert reenviar(m).ejecutar(reserva.id, TOKEN, n).hash_codigo is not None
    assert len(n.envios) == 1
    # Repetir el formulario sin código vigente también manda uno.
    m.e.verificaciones[reserva.id] = guardada
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    assert len(n.envios) == 2


@pytest.mark.parametrize("token", [None, "token-desconocido"])
def test_sin_token_vigente(m, reserva, token):
    with pytest.raises(InvitadoNoIdentificado):
        guardar(m).ejecutar(reserva.id, token, ANA, Notificaciones())


def test_token_vencido(m, reserva):
    pasan(m, 25 * 3600)
    with pytest.raises(InvitadoNoIdentificado):
        guardar(m).ejecutar(reserva.id, TOKEN, ANA, Notificaciones())


def test_token_ajeno_o_reserva_de_usuario(m, reserva):
    m.invitado("token-de-otro")
    with pytest.raises(ReservaNoEncontrada):
        guardar(m).ejecutar(reserva.id, "token-de-otro", ANA, Notificaciones())
    de_usuario = m.reserva(usuario=U1)
    with pytest.raises(ReservaNoEncontrada):
        guardar(m).ejecutar(de_usuario.id, TOKEN, ANA, Notificaciones())


def test_reserva_vencida(m, reserva):
    pasan(m, 11 * 60)
    with pytest.raises(ReservaNoPagable):
        guardar(m).ejecutar(reserva.id, TOKEN, ANA, Notificaciones())


def test_reserva_en_pago(m, reserva):
    m.e.reservas[reserva.id] = reserva.iniciar_pago(m.reloj.ahora())
    with pytest.raises(ReservaNoPagable):
        guardar(m).ejecutar(reserva.id, TOKEN, ANA, Notificaciones())


# --- reenvío ----------------------------------------------------------------------------------


def test_reenvio_sin_datos(m, reserva):
    with pytest.raises(DatosDeCompradorRequeridos):
        reenviar(m).ejecutar(reserva.id, TOKEN, Notificaciones())


def test_reenvio_pronto_y_tardio(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    pasan(m, 20)
    with pytest.raises(ReenvioDemasiadoPronto):
        reenviar(m).ejecutar(reserva.id, TOKEN, n)
    pasan(m, 41)
    reenviar(m).ejecutar(reserva.id, TOKEN, n)
    assert len(n.envios) == 2 and n.envios[0].clave != n.envios[1].clave
    with pytest.raises(CodigoInvalido):
        verificar(m).ejecutar(reserva.id, TOKEN, n.envios[0].codigo)
    assert verificar(m).ejecutar(reserva.id, TOKEN, n.envios[1].codigo).verificada


def test_reenvio_de_una_verificacion_hecha_no_envia(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    verificar(m).ejecutar(reserva.id, TOKEN, n.ultimo_codigo)
    pasan(m, 61)
    assert reenviar(m).ejecutar(reserva.id, TOKEN, n).verificada
    assert len(n.envios) == 1


# --- verificación -----------------------------------------------------------------------------


def test_codigo_correcto_y_repetido(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    v = verificar(m).ejecutar(reserva.id, TOKEN, n.ultimo_codigo)
    assert v.estado is EstadoVerificacion.VERIFICADA
    assert verificar(m).ejecutar(reserva.id, TOKEN, n.ultimo_codigo).verificado_en == v.verificado_en


def test_codigo_erroneo_se_guarda_antes_de_responder(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    erroneo = "000000" if n.ultimo_codigo != "000000" else "111111"
    with pytest.raises(CodigoInvalido) as exc:
        verificar(m).ejecutar(reserva.id, TOKEN, erroneo)
    assert exc.value.intentos_restantes == 4
    assert m.e.verificaciones[reserva.id].intentos_fallidos == 1


def test_intentos_agotados(m, reserva):
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    erroneo = "000000" if n.ultimo_codigo != "000000" else "111111"
    for _ in range(5):
        with pytest.raises(CodigoInvalido):
            verificar(m).ejecutar(reserva.id, TOKEN, erroneo)
    with pytest.raises(IntentosAgotados):
        verificar(m).ejecutar(reserva.id, TOKEN, n.ultimo_codigo)
    assert not m.e.verificaciones[reserva.id].verificada


def test_codigo_vencido(m, reserva):
    pasan(m, -60)  # la reserva vence a los 11 minutos de este reloj
    n = Notificaciones()
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, n)
    pasan(m, 10 * 60 + 1)
    with pytest.raises(CodigoVencido):
        verificar(m).ejecutar(reserva.id, TOKEN, n.ultimo_codigo)


def test_verificar_sin_datos(m, reserva):
    with pytest.raises(DatosDeCompradorRequeridos):
        verificar(m).ejecutar(reserva.id, TOKEN, "123456")


# --- verificación apagada ---------------------------------------------------------------------


def test_verificacion_apagada(m, reserva):
    n = Notificaciones()
    v = guardar(m, verificacion_email=False).ejecutar(reserva.id, TOKEN, ANA, n)
    assert v.verificada and v.hash_codigo is None and n.envios == []


# --- consulta para la página ------------------------------------------------------------------


def test_consultar_el_comprador(m, reserva):
    consultar = ConsultarComprador(m.uow, CODIGOS, reloj=m.reloj)
    assert consultar.ejecutar(reserva.id, TOKEN) is None
    guardar(m).ejecutar(reserva.id, TOKEN, ANA, Notificaciones())
    assert consultar.ejecutar(reserva.id, TOKEN).datos == ANA
    assert consultar.ejecutar(reserva.id, "otro") is None
    assert consultar.ejecutar(reserva.id, None) is None
