from datetime import UTC, datetime, timedelta

import pytest

from identity.domain.sesion import SesionRefresh, TipoRenovacion, hash_refresh

T0 = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
TTL = timedelta(days=7)
GRACIA = timedelta(seconds=30)


@pytest.fixture
def sesion_y_token():
    sesion, token, valor = SesionRefresh.iniciar("u-1", ahora=T0, ttl=TTL)
    return sesion, token, valor


def test_iniciar_emite_token_opaco_guardado_como_hash(sesion_y_token):
    sesion, token, valor = sesion_y_token

    assert len(valor) >= 43  # 32 bytes en base64url
    assert token.token_hash == hash_refresh(valor) and valor not in token.token_hash
    assert token.vence_en == T0 + TTL and token.sesion_id == sesion.id
    assert valor not in repr(token) and token.token_hash not in repr(token)


def test_rotacion(sesion_y_token):
    sesion, token, valor = sesion_y_token

    r = sesion.renovar(token, ahora=T0 + timedelta(minutes=20), ttl=TTL, gracia=GRACIA)

    assert r.tipo is TipoRenovacion.ROTADA and r.emite_access
    assert r.valor != valor and r.nuevo_token.token_hash == hash_refresh(r.valor)
    assert token.rotado_en == T0 + timedelta(minutes=20) and token.reemplazado_por == r.nuevo_token.id
    assert r.nuevo_token.vence_en == T0 + timedelta(minutes=20) + TTL
    assert not sesion.revocada


def test_uso_dentro_de_la_gracia_solo_access(sesion_y_token):
    sesion, token, _ = sesion_y_token
    sesion.renovar(token, ahora=T0, ttl=TTL, gracia=GRACIA)

    r = sesion.renovar(token, ahora=T0 + timedelta(seconds=30), ttl=TTL, gracia=GRACIA)

    assert r.tipo is TipoRenovacion.GRACIA and r.emite_access
    assert r.nuevo_token is None and r.valor is None
    assert not sesion.revocada


def test_reuso_fuera_de_la_gracia_revoca_la_familia(sesion_y_token):
    sesion, token, _ = sesion_y_token
    sesion.renovar(token, ahora=T0, ttl=TTL, gracia=GRACIA)

    r = sesion.renovar(token, ahora=T0 + timedelta(minutes=5), ttl=TTL, gracia=GRACIA)

    assert r.tipo is TipoRenovacion.REUSO and not r.emite_access
    assert sesion.revocada_en == T0 + timedelta(minutes=5)


def test_token_vencido(sesion_y_token):
    sesion, token, _ = sesion_y_token

    r = sesion.renovar(token, ahora=T0 + TTL, ttl=TTL, gracia=GRACIA)

    assert r.tipo is TipoRenovacion.RECHAZADA and r.motivo == "vencido"
    assert token.rotado_en is None


def test_sesion_revocada(sesion_y_token):
    sesion, token, _ = sesion_y_token
    assert sesion.revocar(T0) is True
    assert sesion.revocar(T0) is False

    r = sesion.renovar(token, ahora=T0 + timedelta(minutes=1), ttl=TTL, gracia=GRACIA)

    assert r.tipo is TipoRenovacion.RECHAZADA and r.motivo == "revocada"


def test_el_token_rotado_despues_de_reuso_tambien_queda_rechazado(sesion_y_token):
    sesion, token, _ = sesion_y_token
    nuevo = sesion.renovar(token, ahora=T0, ttl=TTL, gracia=GRACIA).nuevo_token
    sesion.renovar(token, ahora=T0 + timedelta(minutes=5), ttl=TTL, gracia=GRACIA)  # reuso

    r = sesion.renovar(nuevo, ahora=T0 + timedelta(minutes=6), ttl=TTL, gracia=GRACIA)

    assert r.tipo is TipoRenovacion.RECHAZADA


def test_token_de_otra_sesion(sesion_y_token):
    sesion, _, _ = sesion_y_token
    _, otro, _ = SesionRefresh.iniciar("u-2", ahora=T0, ttl=TTL)

    with pytest.raises(ValueError):
        sesion.renovar(otro, ahora=T0, ttl=TTL, gracia=GRACIA)
