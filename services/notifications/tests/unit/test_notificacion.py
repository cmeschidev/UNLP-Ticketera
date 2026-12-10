from datetime import UTC, datetime, timedelta

import pytest

from notifications.domain.canales import Canal
from notifications.domain.errores import TransicionInvalida
from notifications.domain.notificacion import EstadoNotificacion, Notificacion, Origen, backoff

AHORA = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def nueva() -> Notificacion:
    return Notificacion.por_evento(
        user_id="u-1",
        plantilla="cortesia-emitida",
        parametros={"evento_nombre": "Recital"},
        stream="sales.cortesia",
        event_id="e-1",
        event_type="sales.cortesia.emitida",
        ahora=AHORA,
    )


def test_por_evento_queda_pendiente_para_ya():
    n = nueva()
    assert n.estado is EstadoNotificacion.PENDIENTE and n.origen is Origen.EVENTO
    assert n.proximo_intento_en == AHORA and n.intentos == 0 and n.event_id == "e-1"


def test_directa():
    n = Notificacion.directa(
        user_id="u",
        plantilla="completar-registro",
        parametros={},
        cliente="identity",
        canal=Canal.SMS,
        destino="+5492215550101",
        ahora=AHORA,
    )
    assert n.origen is Origen.DIRECTO and n.cliente == "identity" and n.event_id is None
    assert (n.canal, n.destino, n.estado) == (Canal.SMS, "+5492215550101", EstadoNotificacion.PENDIENTE)
    assert n.proximo_intento_en == AHORA


def test_directa_sin_usuario():
    n = Notificacion.directa(
        plantilla="x", parametros={}, cliente="c", canal=Canal.EMAIL, destino="a@b.com", ahora=AHORA
    )
    assert n.user_id is None


def _con_secreto() -> Notificacion:
    return Notificacion.directa(
        plantilla="completar-registro",
        parametros={"link": "[redactado]"},
        cliente="identity",
        canal=Canal.EMAIL,
        destino="a@b.com",
        ahora=AHORA,
        secretos_cifrados=b"cifrado",
    )


def test_los_secretos_se_borran_al_enviar():
    n = _con_secreto()
    n.marcar_enviada(AHORA, plantilla_version=3)
    assert n.secretos_cifrados is None and n.plantilla_version == 3


def test_los_secretos_se_borran_al_fallar():
    n = _con_secreto()
    n.registrar_falla_definitiva("secreto_ilegible")
    assert n.secretos_cifrados is None
    n = _con_secreto()
    n.registrar_falla_transitoria("smtp caído", AHORA, base_segundos=30, max_intentos=2)
    assert n.secretos_cifrados == b"cifrado"  # sigue pendiente: los necesita para reintentar
    n.registrar_falla_transitoria("smtp caído", AHORA, base_segundos=30, max_intentos=2)
    assert n.estado is EstadoNotificacion.FALLIDA and n.secretos_cifrados is None


def test_enviada_es_final():
    n = nueva()
    n.marcar_enviada(AHORA)
    assert n.estado is EstadoNotificacion.ENVIADA and n.enviada_en == AHORA and n.intentos == 1
    assert n.proximo_intento_en is None
    with pytest.raises(TransicionInvalida):
        n.marcar_enviada(AHORA)
    with pytest.raises(TransicionInvalida):
        n.registrar_falla_transitoria("x", AHORA, base_segundos=30, max_intentos=6)


@pytest.mark.parametrize(("intentos", "segundos"), [(1, 30), (2, 60), (3, 120), (5, 480)])
def test_backoff_exponencial(intentos, segundos):
    assert backoff(30, intentos) == timedelta(seconds=segundos)


def test_falla_transitoria_programa_reintento_hasta_agotar():
    n = nueva()
    n.registrar_falla_transitoria("smtp caído", AHORA, base_segundos=30, max_intentos=3)
    assert n.estado is EstadoNotificacion.PENDIENTE and n.intentos == 1
    assert n.proximo_intento_en == AHORA + timedelta(seconds=30) and n.ultimo_error == "smtp caído"
    n.registrar_falla_transitoria("smtp caído", AHORA, base_segundos=30, max_intentos=3)
    assert n.proximo_intento_en == AHORA + timedelta(seconds=60)
    n.registrar_falla_transitoria("smtp caído otra vez", AHORA, base_segundos=30, max_intentos=3)
    assert n.estado is EstadoNotificacion.FALLIDA and n.intentos == 3 and n.proximo_intento_en is None
    assert n.ultimo_error == "smtp caído otra vez"


def test_falla_definitiva():
    n = nueva()
    n.registrar_falla_definitiva("destinatario_inexistente")
    assert n.estado is EstadoNotificacion.FALLIDA and n.intentos == 1
    with pytest.raises(TransicionInvalida):
        n.registrar_falla_definitiva("otra")


def test_enviada_despues_de_reintentos_limpia_el_error():
    n = nueva()
    n.registrar_falla_transitoria("timeout", AHORA, base_segundos=1, max_intentos=6)
    n.marcar_enviada(AHORA)
    assert n.intentos == 2 and n.ultimo_error is None and n.estado is EstadoNotificacion.ENVIADA
