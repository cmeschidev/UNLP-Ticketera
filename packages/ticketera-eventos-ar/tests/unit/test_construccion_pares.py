"""Etapa de pares: extracción desde el sitemap con XML grabado, sin tocar la red."""

from datetime import date

import httpx
import pytest

from ticketera_eventos_ar.construccion.pares import (
    ParesFallidos,
    descargar,
    escribir_snapshot,
    extraer_pares,
    main,
    obtener,
)

NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'

URLSET_1 = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset {NS}>
  <url><loc>https://www.ticketek.com.ar/</loc></url>
  <url><loc>https://www.ticketek.com.ar/musica/jazz</loc></url>
  <url><loc>https://www.ticketek.com.ar/divididos/teatro-gran-rex</loc></url>
  <url><loc>https://www.ticketek.com.ar/divididos/quality-espacio</loc></url>
  <url><loc>https://www.ticketek.com.ar/la-renga</loc></url>
  <url><loc>https://www.ticketek.com.ar/newsite/barbaro-fines-y-su-mayimbe/groove</loc></url>
</urlset>
"""

URLSET_2 = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset {NS}>
  <url><loc>https://www.ticketek.com.ar/teatro-colon/centro-cultural-recoleta</loc></url>
  <url><loc>https://www.ticketek.com.ar/divididos/teatro-gran-rex</loc></url>
  <url><loc>https://www.ticketek.com.ar/artista con espacios/lugar-x</loc></url>
  <url><loc>https://www.ticketek.com.ar/La-Renga/Estadio-Tomas-Duco/</loc></url>
</urlset>
"""

INDICE = f"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex {NS}>
  <sitemap><loc>https://www.ticketek.com.ar/sitemap-1.xml</loc></sitemap>
  <sitemap><loc>https://www.ticketek.com.ar/sitemap-2.xml</loc></sitemap>
</sitemapindex>
"""

RUTAS = {
    "https://www.ticketek.com.ar/sitemap.xml": INDICE,
    "https://www.ticketek.com.ar/sitemap-1.xml": URLSET_1,
    "https://www.ticketek.com.ar/sitemap-2.xml": URLSET_2,
}


def transporte(fallar_en: str | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == fallar_en:
            return httpx.Response(503, text="caído")
        cuerpo = RUTAS.get(str(request.url))
        if cuerpo is None:
            return httpx.Response(404, text="no está")
        return httpx.Response(200, text=cuerpo)

    return httpx.MockTransport(handler)


ENTRADAS = [
    ("https://www.ticketek.com.ar/", "sitemap-1.xml"),
    ("https://www.ticketek.com.ar/musica/jazz", "sitemap-1.xml"),
    ("https://www.ticketek.com.ar/divididos/teatro-gran-rex", "sitemap-1.xml"),
    ("https://www.ticketek.com.ar/divididos/quality-espacio", "sitemap-1.xml"),
    ("https://www.ticketek.com.ar/la-renga", "sitemap-1.xml"),
    ("https://www.ticketek.com.ar/newsite/barbaro-fines-y-su-mayimbe/groove", "sitemap-1.xml"),
    ("https://www.ticketek.com.ar/teatro-colon/centro-cultural-recoleta", "sitemap-2.xml"),
    ("https://www.ticketek.com.ar/divididos/teatro-gran-rex", "sitemap-2.xml"),
    ("https://www.ticketek.com.ar/artista con espacios/lugar-x", "sitemap-2.xml"),
    ("https://www.ticketek.com.ar/La-Renga/Estadio-Tomas-Duco/", "sitemap-2.xml"),
]


def test_extrae_pares_y_cuadra_el_conteo():
    resultado = extraer_pares(ENTRADAS)

    assert [(p.artista, p.lugar) for p in resultado.pares] == [
        ("divididos", "quality-espacio"),
        ("divididos", "teatro-gran-rex"),
        ("la-renga", "estadio-tomas-duco"),
        ("teatro-colon", "centro-cultural-recoleta"),
    ]
    assert resultado.urls_totales == 10
    assert resultado.sitemaps == 2
    assert resultado.descartes == {
        "seccion": 1,
        "sin_par": 3,
        "slug_invalido": 1,
        "duplicado": 1,
    }
    assert len(resultado.pares) + sum(resultado.descartes.values()) == resultado.urls_totales


def test_el_par_conserva_su_trazabilidad():
    resultado = extraer_pares(ENTRADAS)
    gran_rex = next(p for p in resultado.pares if p.lugar == "teatro-gran-rex")

    assert gran_rex.url_origen == "https://www.ticketek.com.ar/divididos/teatro-gran-rex"
    assert gran_rex.sitemap == "sitemap-1.xml"  # la primera aparición gana


def test_la_extraccion_es_reproducible():
    assert extraer_pares(ENTRADAS) == extraer_pares(list(reversed(ENTRADAS)))


def test_descarga_sigue_el_indice_y_un_urlset_directo():
    entradas = descargar("https://www.ticketek.com.ar/sitemap.xml", transport=transporte())
    assert len(entradas) == 10
    assert {sitemap for _, sitemap in entradas} == {"sitemap-1.xml", "sitemap-2.xml"}

    directas = descargar("https://www.ticketek.com.ar/sitemap-1.xml", transport=transporte())
    assert len(directas) == 6
    assert {sitemap for _, sitemap in directas} == {"sitemap-1.xml"}


def test_obtener_combina_descarga_y_extraccion():
    resultado = obtener(transport=transporte())

    assert resultado.urls_totales == 10
    assert len(resultado.pares) == 4


def test_error_http_no_produce_entradas(tmp_path):
    salida = tmp_path / "pares.csv"
    escribir_snapshot(extraer_pares(ENTRADAS), salida, fecha_consulta=date(2026, 12, 11))
    antes = salida.read_bytes()

    with pytest.raises(ParesFallidos, match="sitemap-2"):
        descargar(
            "https://www.ticketek.com.ar/sitemap.xml",
            transport=transporte(fallar_en="https://www.ticketek.com.ar/sitemap-2.xml"),
        )
    assert salida.read_bytes() == antes


def test_xml_invalido_es_error_de_la_etapa():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<no-soy-un-sitemap/>")

    with pytest.raises(ParesFallidos, match="no es un sitemap"):
        descargar("https://www.ticketek.com.ar/sitemap.xml", transport=httpx.MockTransport(handler))


def test_snapshot_con_contenido_exacto_y_reemplazo(tmp_path):
    salida = tmp_path / "etapas" / "pares.csv"
    resultado = extraer_pares(ENTRADAS[:4])

    escribir_snapshot(resultado, salida, fecha_consulta=date(2026, 12, 11))

    assert salida.read_text(encoding="utf-8") == (
        "artista,lugar,url_origen,sitemap,fuente,fecha_consulta\n"
        "divididos,quality-espacio,https://www.ticketek.com.ar/divididos/quality-espacio,"
        "sitemap-1.xml,sitemap-ticketek,2026-12-11\n"
        "divididos,teatro-gran-rex,https://www.ticketek.com.ar/divididos/teatro-gran-rex,"
        "sitemap-1.xml,sitemap-ticketek,2026-12-11\n"
    )
    # No quedan archivos temporales al lado de la instantánea.
    assert [p.name for p in salida.parent.iterdir()] == ["pares.csv"]

    escribir_snapshot(extraer_pares(ENTRADAS[:1]), salida, fecha_consulta=date(2026, 12, 12))
    assert salida.read_text(encoding="utf-8").splitlines() == ["artista,lugar,url_origen,sitemap,fuente,fecha_consulta"]


def test_cli_escribe_la_instantanea_y_solo_esa(tmp_path, capsys):
    salida = tmp_path / "pares.csv"
    otra = tmp_path / "lugares.csv"
    otra.write_text("no tocar\n", encoding="utf-8")

    codigo = main(
        ["--url", "https://www.ticketek.com.ar/sitemap.xml", "--salida", str(salida), "--fecha", "2026-12-11"],
        transport=transporte(),
    )

    assert codigo == 0
    resumen = capsys.readouterr().out
    assert "4 pares únicos de 10 URLs" in resumen
    assert "seccion=1" in resumen and "duplicado=1" in resumen
    assert salida.read_text(encoding="utf-8").count("\n") == 5
    assert otra.read_text(encoding="utf-8") == "no tocar\n"


def test_cli_con_error_devuelve_1_sin_escribir(tmp_path, capsys):
    salida = tmp_path / "pares.csv"

    codigo = main(
        ["--salida", str(salida)],
        transport=transporte(fallar_en="https://www.ticketek.com.ar/sitemap.xml"),
    )

    assert codigo == 1
    assert "error:" in capsys.readouterr().err
    assert not salida.exists()
