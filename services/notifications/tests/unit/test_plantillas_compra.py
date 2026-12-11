"""Plantillas de compra (`verificacion-email` y `compra-confirmada`): invariantes, variables y renderizado."""

import pytest

from notifications.domain.canales import Canal
from notifications.domain.errores import PlantillaInvalida
from notifications.domain.plantillas import COMPRA_CONFIRMADA, MAX_SMS, VERIFICACION_EMAIL
from notifications.domain.renderizado import renderizar

COMPRA = {
    "evento_nombre": "Recital X",
    "inicio_evento": "sáb 21/12 21:00",
    "cantidad_entradas": 2,
    "link": "http://localhost:3003/mi-compra?orden=o-1&codigo=K7QFM2XP9R",
    "entradas": [{"sector": "Platea", "asiento": "F12"}, {"sector": "Campo"}],
    "codigo_compra": "K7QF-M2XP-9R",
}


def _variables(p):
    return {v.nombre: (v.requerida, v.secreta) for v in p.variables}


@pytest.mark.parametrize("p", [VERIFICACION_EMAIL, COMPRA_CONFIRMADA])
def test_cumplen_las_invariantes_de_una_plantilla(p):
    p.validar()
    assert p.sistema and p.activa


def test_variables_de_verificacion_email():
    assert _variables(VERIFICACION_EMAIL) == {
        "codigo": (True, True),
        "vigencia_minutos": (True, False),
        "nombre": (False, False),
    }
    assert VERIFICACION_EMAIL.email is not None and VERIFICACION_EMAIL.sms is None


def test_variables_de_compra_confirmada():
    assert _variables(COMPRA_CONFIRMADA) == {
        "evento_nombre": (True, False),
        "inicio_evento": (True, False),
        "cantidad_entradas": (True, False),
        "link": (True, True),
        "nombre": (False, False),
        "entradas": (False, False),
        "codigo_compra": (False, True),
    }
    assert COMPRA_CONFIRMADA.email is not None and COMPRA_CONFIRMADA.sms is not None


def test_verificacion_con_nombre():
    m = renderizar(VERIFICACION_EMAIL, Canal.EMAIL, {"codigo": "482913", "vigencia_minutos": 10, "nombre": "Ana"})
    assert "482913" not in m.asunto
    for cuerpo in (m.html, m.texto):
        assert "Ana" in cuerpo and "482913" in cuerpo and "10 minutos" in cuerpo


def test_verificacion_sin_nombre():
    m = renderizar(VERIFICACION_EMAIL, Canal.EMAIL, {"codigo": "482913", "vigencia_minutos": 10})
    assert m.texto.startswith("¡Hola!") and "482913" in m.html


def test_verificacion_no_tiene_sms():
    with pytest.raises(PlantillaInvalida, match="canal sms"):
        renderizar(VERIFICACION_EMAIL, Canal.SMS, {"codigo": "482913", "vigencia_minutos": 10})


def test_compra_de_un_invitado():
    m = renderizar(COMPRA_CONFIRMADA, Canal.EMAIL, COMPRA | {"nombre": "Ana"})
    assert m.asunto == "Tu compra para Recital X está confirmada"
    for cuerpo in (m.html, m.texto):
        assert "Recital X" in cuerpo and "sáb 21/12 21:00" in cuerpo and "2 entradas" in cuerpo
        assert "Platea, asiento F12" in cuerpo and "K7QF-M2XP-9R" in cuerpo and COMPRA["link"].split("?")[0] in cuerpo
    assert "Campo, asiento" not in m.texto and "Campo</li>" in m.html


def test_compra_de_un_cliente_con_cuenta_no_muestra_codigo():
    sin_codigo = {k: v for k, v in COMPRA.items() if k != "codigo_compra"}
    m = renderizar(COMPRA_CONFIRMADA, Canal.EMAIL, sin_codigo)
    assert "código de compra" not in m.html.lower() and "código de compra" not in m.texto.lower()
    assert "Ver mis entradas" in m.html


def test_compra_de_una_sola_entrada_en_singular():
    m = renderizar(COMPRA_CONFIRMADA, Canal.EMAIL, COMPRA | {"cantidad_entradas": 1, "entradas": []})
    assert "1 entrada." in m.texto and "<ul>" not in m.html


def test_sms_de_la_compra():
    m = renderizar(COMPRA_CONFIRMADA, Canal.SMS, COMPRA)
    assert m.texto.startswith("tiketeAR: Tu compra para Recital X está confirmada.")
    assert "K7QF-M2XP-9R" in m.texto and COMPRA["link"] in m.texto and len(m.texto) <= MAX_SMS


def test_sms_sin_codigo():
    sin_codigo = {k: v for k, v in COMPRA.items() if k != "codigo_compra"}
    assert "Código" not in renderizar(COMPRA_CONFIRMADA, Canal.SMS, sin_codigo).texto


def test_sms_con_un_nombre_de_evento_largo_entra_en_el_limite():
    m = renderizar(COMPRA_CONFIRMADA, Canal.SMS, COMPRA | {"evento_nombre": "E" * 150})
    assert len(m.texto) <= MAX_SMS
