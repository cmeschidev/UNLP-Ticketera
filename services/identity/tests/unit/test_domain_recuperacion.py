from datetime import UTC, datetime, timedelta

from identity.domain.recuperacion import VIGENCIA, TokenRecuperacion, hash_token

AHORA = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def test_emitir_guarda_solo_el_hash():
    token, valor = TokenRecuperacion.emitir("u-1", ahora=AHORA)

    assert token.token_hash == hash_token(valor) and token.token_hash != valor
    assert len(valor) >= 40
    assert valor not in repr(token) and token.token_hash not in repr(token)


def test_vence_a_los_30_minutos():
    token, _ = TokenRecuperacion.emitir("u-1", ahora=AHORA)

    assert timedelta(minutes=30) == VIGENCIA
    assert token.vigente(AHORA + timedelta(minutes=29, seconds=59))
    assert not token.vigente(AHORA + timedelta(minutes=30))


def test_un_token_usado_no_esta_vigente():
    token, _ = TokenRecuperacion.emitir("u-1", ahora=AHORA)
    usado = TokenRecuperacion(token.usuario_id, token.token_hash, token.creado_en, token.vence_en, AHORA)

    assert not usado.vigente(AHORA)


def test_dos_tokens_son_distintos():
    a, va = TokenRecuperacion.emitir("u-1", ahora=AHORA)
    b, vb = TokenRecuperacion.emitir("u-1", ahora=AHORA)

    assert va != vb and a.token_hash != b.token_hash
