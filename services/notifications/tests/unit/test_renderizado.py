"""Renderizado seguro: escapado, listas, faltantes, sandbox, layout con logo y largo de los SMS."""

import pytest

from notifications.domain.canales import Canal
from notifications.domain.errores import PlantillaInvalida
from notifications.domain.plantillas import (
    COMPLETAR_REGISTRO,
    CORTESIA_EMITIDA,
    Plantilla,
    Variable,
    VarianteEmail,
    VarianteSms,
)
from notifications.domain.renderizado import LOGO_CID, html_para_vista_previa, renderizar

CORTESIA = {
    "evento_nombre": "Recital X",
    "inicio_evento": "1/12/2026 21:00",
    "link_registro": "http://localhost:3001/completar-registro",
}


def test_cortesia_por_email_con_texto_html_y_layout():
    m = renderizar(CORTESIA_EMITIDA, Canal.EMAIL, CORTESIA)
    assert m.canal is Canal.EMAIL
    assert m.asunto == "Tenés una entrada de cortesía para Recital X"
    assert "Recital X (1/12/2026 21:00)" in m.texto and CORTESIA["link_registro"] in m.texto
    assert 'href="http://localhost:3001/completar-registro"' in m.html


def test_el_layout_lleva_el_logo_en_linea_con_texto_alternativo():
    html = renderizar(CORTESIA_EMITIDA, Canal.EMAIL, CORTESIA).html
    assert f'src="cid:{LOGO_CID}"' in html and 'alt="tiketeAR"' in html
    assert html.index(f"cid:{LOGO_CID}") < html.index("<strong>Recital X")  # el logo va en el encabezado


def test_vista_previa_reemplaza_el_cid_por_un_data_uri():
    html = renderizar(CORTESIA_EMITIDA, Canal.EMAIL, CORTESIA).html
    previa = html_para_vista_previa(html, "data:image/png;base64,AAAA")
    assert "cid:" not in previa and 'src="data:image/png;base64,AAAA"' in previa


def test_el_html_escapa_los_valores_y_el_texto_no():
    m = renderizar(COMPLETAR_REGISTRO, Canal.EMAIL, {"link": "http://x", "nombre": "<b>Ana</b>"})
    assert "<b>Ana</b>" not in m.html and "&lt;b&gt;Ana&lt;/b&gt;" in m.html
    assert "¡Hola <b>Ana</b>!" in m.texto


def test_variable_opcional_ausente():
    m = renderizar(COMPLETAR_REGISTRO, Canal.EMAIL, {"link": "http://x/t/abc"})
    assert m.texto.startswith("¡Hola!") and "http://x/t/abc" in m.texto


def test_lista_en_los_parametros():
    p = Plantilla(
        nombre="resumen-compra",
        variables=(Variable("entradas"),),
        email=VarianteEmail(
            asunto="Tus entradas",
            html="<ul>{% for e in entradas %}<li>{{ e.sector }}</li>{% endfor %}</ul>",
            texto="{% for e in entradas %}- {{ e.sector }}\n{% endfor %}",
        ),
    )
    m = renderizar(p, Canal.EMAIL, {"entradas": [{"sector": "Pista"}, {"sector": "Platea"}, {"sector": "VIP"}]})
    assert m.html.count("<li>") == 3 and "- Platea" in m.texto


def test_parametro_requerido_ausente():
    with pytest.raises(PlantillaInvalida, match="link_registro"):
        renderizar(CORTESIA_EMITIDA, Canal.EMAIL, {"evento_nombre": "X", "inicio_evento": "Y"})


def test_canal_sin_variante_o_plantilla_inactiva():
    with pytest.raises(PlantillaInvalida, match="no tiene variante para el canal sms"):
        renderizar(CORTESIA_EMITIDA, Canal.SMS, CORTESIA)
    inactiva = Plantilla(nombre="vieja", sms=VarianteSms("hola"), activa=False)
    with pytest.raises(PlantillaInvalida, match="inactiva"):
        renderizar(inactiva, Canal.SMS, {})


def test_sms_con_prefijo_de_la_marca():
    m = renderizar(COMPLETAR_REGISTRO, Canal.SMS, {"link": "http://x/t/abc"})
    assert m.canal is Canal.SMS and m.texto.startswith("tiketeAR: ") and m.texto.endswith("http://x/t/abc")
    assert m.asunto is None and m.html is None


def test_sms_demasiado_largo():
    p = Plantilla(nombre="largo", variables=(Variable("texto"),), sms=VarianteSms("{{ texto }}"))
    renderizar(p, Canal.SMS, {"texto": "x" * (480 - len("tiketeAR: "))})
    with pytest.raises(PlantillaInvalida, match="481 caracteres"):
        renderizar(p, Canal.SMS, {"texto": "x" * (481 - len("tiketeAR: "))})


@pytest.mark.parametrize(
    "fuente",
    [
        "{{ nombre.__class__ }}",
        "{{ nombre['__class__'] }}",
        "{{ nombre.__class__.__mro__ }}",
        "{{ _privada }}",
    ],
)
def test_acceso_a_atributos_internos_se_rechaza_al_guardar(fuente):
    p = Plantilla(nombre="mala", variables=(Variable("nombre"), Variable("_privada")), sms=VarianteSms(fuente))
    with pytest.raises(PlantillaInvalida) as exc:
        p.validar()
    assert any("no permitida" in e.mensaje for e in exc.value.errores)


def test_el_sandbox_bloquea_lo_que_pasa_la_validacion():
    p = Plantilla(
        nombre="filtro-attr", variables=(Variable("nombre"),), sms=VarianteSms('{{ nombre | attr("__class__") }}')
    )
    p.validar()  # el filtro attr no es un acceso sintáctico a `_`
    with pytest.raises(PlantillaInvalida, match="unsafe"):
        renderizar(p, Canal.SMS, {"nombre": "Ana"})


def test_el_sandbox_no_permite_modificar_los_parametros():
    p = Plantilla(nombre="mutar", variables=(Variable("lista"),), sms=VarianteSms("{{ lista.append(1) }}"))
    p.validar()
    with pytest.raises(PlantillaInvalida, match="No se pudo renderizar"):
        renderizar(p, Canal.SMS, {"lista": []})
