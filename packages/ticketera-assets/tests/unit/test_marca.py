"""Assets de marca reales del repo: logo-boleto, trama de fondo y reglas de `.tk-pagina`."""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[4] / "assets"
SVG = "{http://www.w3.org/2000/svg}"


def raiz(nombre):
    return ET.parse(ASSETS / "brand" / nombre).getroot()


def reglas(selector_o_media):
    """Cuerpo de la primera regla o bloque @media que empieza con el texto dado."""
    css = (ASSETS / "styles" / "ticketera.css").read_text(encoding="utf-8")
    inicio = css.index(selector_o_media)
    abre = css.index("{", inicio)
    nivel, i = 0, abre
    while True:
        nivel += {"{": 1, "}": -1}.get(css[i], 0)
        if nivel == 0:
            return css[abre + 1 : i]
        i += 1


def test_logo_boleto_conserva_la_proporcion_y_no_tiene_recuadro():
    logo = raiz("logo.svg")

    assert logo.get("viewBox") == "0 0 1340 370"
    assert logo.find(f"{SVG}title").text == "tiketeAR"
    hijos = [h for h in logo if h.tag != f"{SVG}title" and h.tag != f"{SVG}defs"]
    # lo primero que se dibuja es el contorno del boleto, no un rectángulo que tape el fondo
    assert hijos[0].tag == f"{SVG}path"
    assert not any(h.tag == f"{SVG}rect" and h.get("width") in ("1340", "100%") for h in logo.iter())


def test_logo_boleto_reutiliza_los_trazos_del_original():
    logo = raiz("logo.svg")
    usos = [u for u in logo.iter(f"{SVG}use") if u.get("href") == "#logo-actual"]

    assert len(usos) == 2  # la ilustración como póster y la palabra como talón
    assert logo.find(f".//{SVG}g[@id='logo-actual']") is not None


def test_trama_transparente_de_boletos_de_contorno():
    trama = raiz("fondo-boletos.svg")

    assert trama.get("viewBox") == "0 0 420 340"
    assert not list(trama.iter(f"{SVG}rect"))  # sin fondo: solo contornos
    grupo = trama.find(f"{SVG}g")
    assert grupo.get("fill") == "none" and float(grupo.get("stroke-opacity")) <= 0.1
    assert len(list(trama.iter(f"{SVG}path"))) == 4


def test_ya_no_existe_el_fondo_ilustrado():
    assert not (ASSETS / "brand" / "fondo.svg").exists()


def test_tk_pagina_usa_base_brillo_y_trama_con_ruta_absoluta():
    cuerpo = reglas(".tk-pagina {")

    assert "background-color: var(--tk-color-fondo)" in cuerpo
    assert "radial-gradient(" in cuerpo
    assert 'url("/shared/brand/fondo-boletos.svg")' in cuerpo
    assert "fondo.svg" not in cuerpo.replace("fondo-boletos.svg", "")
    assert "background-attachment: fixed" in cuerpo


def test_landing_sin_trama_ni_brillo():
    assert re.search(r"background-image:\s*none", reglas(".tk-pagina--landing {"))


def test_sin_trama_con_transparencia_reducida_y_al_imprimir():
    for media in ("@media (prefers-reduced-transparency: reduce)", "@media print"):
        bloque = reglas(media)
        assert ".tk-pagina" in bloque and re.search(r"background-image:\s*none", bloque), media
