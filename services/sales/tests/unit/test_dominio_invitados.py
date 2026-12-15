"""Token del comprador invitado (design D2 de etapa2-sales-reserva-invitado)."""

from datetime import timedelta

from fabricas import AHORA

from sales.domain.invitados import emitir_token, hash_token

VIGENCIA = timedelta(hours=24)


def test_dos_tokens_distintos_y_largos():
    a, b = emitir_token(AHORA, VIGENCIA), emitir_token(AHORA, VIGENCIA)
    assert a.token != b.token and a.fila.id != b.fila.id
    assert len(a.token) >= 43  # 32 bytes en base64 url-safe: 256 bits


def test_se_guarda_el_hash_y_no_el_token():
    e = emitir_token(AHORA, VIGENCIA)
    assert e.fila.hash == hash_token(e.token)
    assert e.fila.hash != e.token and len(e.fila.hash) == 64
    assert e.token not in repr(e) and e.token not in repr(e.fila)


def test_vence_a_las_24_horas():
    fila = emitir_token(AHORA, VIGENCIA).fila
    assert fila.vence_en == AHORA + VIGENCIA
    assert fila.vigente(AHORA + timedelta(hours=23, minutes=59))
    assert not fila.vigente(AHORA + VIGENCIA)


def test_recien_emitido_para_la_entrega_a_la_pagina():
    fila = emitir_token(AHORA, VIGENCIA).fila
    margen = timedelta(minutes=2)
    assert fila.recien_emitido(AHORA + timedelta(seconds=10), margen)
    assert not fila.recien_emitido(AHORA + timedelta(minutes=5), margen)
    assert not fila.recien_emitido(AHORA - timedelta(seconds=1), margen)
