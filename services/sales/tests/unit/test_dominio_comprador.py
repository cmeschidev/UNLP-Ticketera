"""Datos del comprador invitado y verificación de su email (etapa2-sales-checkout-invitado, design D2 y D3)."""

from dataclasses import replace
from datetime import timedelta

import pytest
from fabricas import AHORA

from sales.domain.comprador import (
    MAX_INTENTOS,
    CodigosDeVerificacion,
    DatosDeComprador,
    EstadoVerificacion,
    VerificacionComprador,
)
from sales.domain.errores import CodigoInvalido, CodigoVencido, IntentosAgotados, ReenvioDemasiadoPronto

CODIGOS = CodigosDeVerificacion("secreto-de-test")
VENCE_RESERVA = AHORA + timedelta(minutes=10)


def datos(email="ana@example.com", telefono=None) -> DatosDeComprador:
    return DatosDeComprador.crear("Ana", "Pérez", email, telefono)


def con_codigo(codigo="123456", ahora=AHORA, vence_reserva=VENCE_RESERVA) -> VerificacionComprador:
    v = VerificacionComprador.nueva(42, datos(), ahora)
    return v.con_codigo(CODIGOS.hash(42, codigo), ahora, vence_reserva)


# --- datos ------------------------------------------------------------------------------------


def test_datos_validos_normalizados():
    d = DatosDeComprador.crear("  Ana  María ", "Pérez", " ana@example.com ", " +5492215550101 ")
    assert d == DatosDeComprador("Ana María", "Pérez", "ana@example.com", "+5492215550101")
    assert DatosDeComprador.crear("Ana", "Pérez", "ana@example.com", "  ").telefono is None


@pytest.mark.parametrize(
    ("nombre", "apellido", "email", "telefono"),
    [
        ("", "Pérez", "ana@example.com", None),
        ("Ana", "x" * 101, "ana@example.com", None),
        ("Ana", "Pérez", "ana@", None),
        ("Ana", "Pérez", "ana example.com", None),
        ("Ana", "Pérez", "a" * 315 + "@ex.com", None),
        ("Ana", "Pérez", "ana@example.com", "221-555"),
        ("Ana", "Pérez", "ana@example.com", "+0123456789"),
    ],
)
def test_datos_invalidos(nombre, apellido, email, telefono):
    with pytest.raises(ValueError):
        DatosDeComprador.crear(nombre, apellido, email, telefono)


# --- código -----------------------------------------------------------------------------------


def test_codigo_de_seis_digitos_y_hash_con_clave():
    codigos = {CodigosDeVerificacion.generar() for _ in range(200)}
    assert all(len(c) == 6 and c.isdigit() for c in codigos)
    assert len(codigos) > 150
    h = CODIGOS.hash(42, "123456")
    assert "123456" not in h and len(h) == 64
    assert h != CodigosDeVerificacion("otra-clave").hash(42, "123456")
    assert h != CODIGOS.hash(43, "123456")
    assert CODIGOS.coincide(42, "123456", h)
    assert not CODIGOS.coincide(42, "123457", h)
    assert not CODIGOS.coincide(42, "12345", h)


def test_vigencia_de_diez_minutos():
    v = con_codigo()
    assert v.codigo_vence_en == AHORA + timedelta(minutes=10)
    assert v.enviado_en == AHORA and v.reenvio_desde == AHORA + timedelta(seconds=60)
    assert v.estado is EstadoVerificacion.PENDIENTE


def test_vigencia_acotada_por_la_reserva():
    v = con_codigo(vence_reserva=AHORA + timedelta(minutes=4))
    assert v.codigo_vence_en == AHORA + timedelta(minutes=4)


def test_repr_sin_datos_ni_hash():
    v = con_codigo()
    assert "ana@example.com" not in repr(v) and v.hash_codigo not in repr(v)


# --- datos repetidos o cambiados -------------------------------------------------------------


def test_mismos_datos_no_cambian_nada():
    v = con_codigo()
    assert v.con_datos(datos(), AHORA + timedelta(seconds=20)) is v


def test_datos_nuevos_invalidan_codigo_y_verificacion():
    v, _ = con_codigo().verificar("123456", CODIGOS, AHORA + timedelta(seconds=5))
    assert v.verificada
    cambiado = v.con_datos(datos("otro@example.com"), AHORA + timedelta(seconds=30))
    assert cambiado.estado is EstadoVerificacion.PENDIENTE
    assert (cambiado.hash_codigo, cambiado.codigo_vence_en, cambiado.intentos_fallidos) == (None, None, 0)
    assert cambiado.enviado_en == AHORA  # el turno de reenvío se conserva


# --- reenvío ----------------------------------------------------------------------------------


def test_reenvio_antes_de_60_segundos():
    v = con_codigo()
    assert v.espera_reenvio(AHORA + timedelta(seconds=20)) == 40
    with pytest.raises(ReenvioDemasiadoPronto) as exc:
        v.con_codigo(CODIGOS.hash(42, "654321"), AHORA + timedelta(seconds=20), VENCE_RESERVA)
    assert exc.value.segundos == 40


def test_reenvio_despues_de_60_segundos_reemplaza_el_codigo():
    v, _ = con_codigo().verificar("000000", CODIGOS, AHORA + timedelta(seconds=10))
    assert v.intentos_fallidos == 1
    despues = AHORA + timedelta(seconds=61)
    nuevo = v.con_codigo(CODIGOS.hash(42, "654321"), despues, VENCE_RESERVA)
    assert nuevo.intentos_fallidos == 0 and nuevo.enviado_en == despues
    _, error = nuevo.verificar("123456", CODIGOS, despues)
    assert isinstance(error, CodigoInvalido)
    assert nuevo.verificar("654321", CODIGOS, despues)[0].verificada


def test_envio_fallido_libera_el_turno():
    v = con_codigo()
    fallido = v.envio_fallido(AHORA)
    assert (fallido.hash_codigo, fallido.enviado_en) == (None, None)
    assert fallido.espera_reenvio(AHORA) == 0
    assert isinstance(fallido.verificar("123456", CODIGOS, AHORA)[1], CodigoVencido)
    # Un fallo viejo no libera el turno de un envío posterior.
    assert v.envio_fallido(AHORA - timedelta(seconds=70)) is v


# --- verificación -----------------------------------------------------------------------------


def test_codigo_correcto():
    v, error = con_codigo().verificar("123456", CODIGOS, AHORA + timedelta(minutes=1))
    assert error is None and v.estado is EstadoVerificacion.VERIFICADA
    assert v.verificado_en == AHORA + timedelta(minutes=1)
    # Repetir sobre una verificación hecha no cambia nada.
    assert v.verificar("123456", CODIGOS, AHORA + timedelta(minutes=2)) == (v, None)


def test_codigo_erroneo_informa_los_intentos_restantes():
    v, error = con_codigo().verificar("000000", CODIGOS, AHORA)
    assert isinstance(error, CodigoInvalido) and error.intentos_restantes == 4
    assert v.intentos_fallidos == 1


def test_cinco_errores_agotan_los_intentos():
    v = con_codigo()
    for _ in range(MAX_INTENTOS):
        v, error = v.verificar("000000", CODIGOS, AHORA)
        assert isinstance(error, CodigoInvalido)
    assert error.intentos_restantes == 0
    v2, error = v.verificar("123456", CODIGOS, AHORA)
    assert isinstance(error, IntentosAgotados)
    assert v2 is v and not v2.verificada


def test_codigo_vencido():
    v = con_codigo()
    _, error = v.verificar("123456", CODIGOS, AHORA + timedelta(minutes=11))
    assert isinstance(error, CodigoVencido)


def test_sin_codigo_enviado():
    v = VerificacionComprador.nueva(42, datos(), AHORA)
    assert isinstance(v.verificar("123456", CODIGOS, AHORA)[1], CodigoVencido)


def test_verificada_sin_codigo_con_el_flag_apagado():
    v = VerificacionComprador.nueva(42, datos(), AHORA).verificada_sin_codigo(AHORA)
    assert v.verificada and v.hash_codigo is None and v.enviado_en is None
    assert replace(v).verificada_sin_codigo(AHORA + timedelta(minutes=1)).verificado_en == AHORA


# --- pedido a notifications y errores (2.3) ---------------------------------------------------


def test_envio_de_codigo():
    from sales.domain.comprador import EnvioDeCodigo

    v = con_codigo(vence_reserva=AHORA + timedelta(minutes=4, seconds=10))
    e = EnvioDeCodigo.para(v, "123456", AHORA)
    assert (e.email, e.nombre, e.vigencia_minutos, e.codigo) == ("ana@example.com", "Ana", 5, "123456")
    assert e.clave == EnvioDeCodigo.para(v, "123456", AHORA).clave  # reintento: misma clave
    otro = v.envio_fallido(AHORA).con_codigo(CODIGOS.hash(42, "1"), AHORA + timedelta(seconds=1), VENCE_RESERVA)
    assert EnvioDeCodigo.para(otro, "654321", AHORA).clave != e.clave
    assert "123456" not in repr(e)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        ("CompradorNoVerificado", "BUYER_NOT_VERIFIED"),
        ("DatosDeCompradorRequeridos", "BUYER_DATA_REQUIRED"),
        ("CodigoVencido", "VERIFICATION_CODE_EXPIRED"),
        ("IntentosAgotados", "VERIFICATION_ATTEMPTS_EXCEEDED"),
        ("NotificacionesNoDisponibles", "NOTIFICATIONS_UNAVAILABLE"),
    ],
)
def test_codigos_de_error(error, code):
    from sales.domain import errores

    assert getattr(errores, error).code == code
    assert errores.CodigoInvalido(2).code == "VERIFICATION_CODE_INVALID"
    assert errores.CodigoInvalido(2).intentos_restantes == 2
    assert errores.ReenvioDemasiadoPronto(0).segundos == 1
