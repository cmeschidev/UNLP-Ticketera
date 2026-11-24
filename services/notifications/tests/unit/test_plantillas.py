import pytest

from notifications.domain.errores import PlantillaInvalida
from notifications.domain.plantillas import (
    COMPLETAR_REGISTRO,
    CORTESIA_EMITIDA,
    REDACTADO,
    plantilla,
    plantilla_directa,
)

CORTESIA = {
    "evento_nombre": "Recital X",
    "inicio_evento": "1/12/2026 21:00",
    "link_registro": "http://localhost:3001/completar-registro",
}


def test_cortesia_renderiza_texto_y_html():
    mail = CORTESIA_EMITIDA.renderizar(CORTESIA)
    assert mail.asunto == "Tenés una entrada de cortesía para Recital X"
    assert "Recital X (1/12/2026 21:00)" in mail.texto and CORTESIA["link_registro"] in mail.texto
    assert 'href="http://localhost:3001/completar-registro"' in mail.html
    assert "tikete" in mail.html and "AR</span>" in mail.html


def test_html_escapa_los_parametros():
    mail = CORTESIA_EMITIDA.renderizar({**CORTESIA, "evento_nombre": "<script>alert(1)</script>"})
    assert "<script>" not in mail.html and "&lt;script&gt;" in mail.html
    assert "<script>" in mail.texto  # el texto plano no es HTML


def test_parametros_faltantes_o_desconocidos():
    with pytest.raises(PlantillaInvalida, match="link_registro"):
        CORTESIA_EMITIDA.renderizar({"evento_nombre": "X", "inicio_evento": "Y"})
    with pytest.raises(PlantillaInvalida, match="Faltan"):
        COMPLETAR_REGISTRO.renderizar({"link": "  "})
    with pytest.raises(PlantillaInvalida, match="desconocidos"):
        COMPLETAR_REGISTRO.renderizar({"link": "http://x", "token": "abc"})


def test_completar_registro_con_nombre_opcional():
    assert "¡Hola Ana!" in COMPLETAR_REGISTRO.renderizar({"link": "http://x/t/abc", "nombre": "Ana"}).texto
    assert "http://x/t/abc" in COMPLETAR_REGISTRO.renderizar({"link": "http://x/t/abc"}).texto


def test_link_secreto_se_redacta():
    guardados = COMPLETAR_REGISTRO.redactar({"link": "http://x/t/secreto", "nombre": "Ana"})
    assert guardados == {"link": REDACTADO, "nombre": "Ana"}
    assert CORTESIA_EMITIDA.redactar(CORTESIA) == CORTESIA


def test_busqueda_de_plantillas():
    assert plantilla("cortesia-emitida") is CORTESIA_EMITIDA
    assert plantilla_directa("completar-registro") is COMPLETAR_REGISTRO
    with pytest.raises(PlantillaInvalida, match="no existe"):
        plantilla("otra")
    with pytest.raises(PlantillaInvalida, match="no admite envío directo"):
        plantilla_directa("cortesia-emitida")


def test_ninguna_plantilla_pide_datos_sensibles():
    for p in (CORTESIA_EMITIDA, COMPLETAR_REGISTRO):
        nombres = " ".join(p.requeridos | p.opcionales)
        for prohibido in ("password", "contrasena", "token", "tarjeta"):
            assert prohibido not in nombres
