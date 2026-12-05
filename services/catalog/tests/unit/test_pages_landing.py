# ruff: noqa: F811 (el fixture `usar_container` se importa de test_pages_eventos)
"""Landing `/events` (change etapa1-catalog-landing): hero, filas por fecha, grilla con "Ver más",
búsqueda desde la URL, boletos con el color de su tipo y contraste de los talones."""

import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import RepositorioEventosEnMemoria
from test_pages_eventos import NOMBRE_HOSTIL, state, usar_container  # noqa: F401 (fixture)

import catalog.container as container_module
from catalog.domain.evento import ZONA_REFERENCIA, Evento, TipoEvento
from catalog.domain.sector import Sector
from catalog.presentation.pages.colores_tipo import COLOR_MARCA, COLORES_TIPO, TEXTO_PRINCIPAL, color_de, etiqueta_de
from catalog.presentation.pages.eventos import (
    HERO_MAXIMO,
    MENSAJE_RANGO_INVALIDO,
    MENSAJE_SIN_RESULTADOS,
    EventosState,
    _precio,
    buscador,
    esta_semana,
    eventos_page,
    fin_de_semana,
    mensaje_sin_resultados,
    url_de_busqueda,
)

CSS = Path(__file__).resolve().parents[4] / "assets" / "styles" / "ticketera.css"
JUEVES = date(2026, 12, 3)


def ev(evento_id, dia, *, nombre=None, tipo="jazz", hero=True, publicado=True, precio="45.00", lugar="Teatro"):
    return Evento(
        id=evento_id,
        nombre=nombre or f"Evento {evento_id}",
        descripcion=None,
        fecha_inicio=dia,
        hora_inicio=time(21, 0),
        lugar=lugar,
        direccion=None,
        inicio_venta=datetime(2026, 11, 1, tzinfo=ZONA_REFERENCIA),
        owner_id="o-1",
        publicado=publicado,
        sectores=[] if precio is None else [Sector("s-" + evento_id, "General", False, 100, Decimal(precio))],
        tipo=tipo,
        imagen_hero=f"eventos/{tipo or 'jazz'}-hero.jpg" if hero else None,
        imagen_tile=f"eventos/{tipo or 'jazz'}-tile.jpg",
    )


def fijar_hoy(dia):
    c = container_module.get_container()
    c.__dict__["reloj"] = lambda: datetime.combine(dia, time(12, 0), tzinfo=ZONA_REFERENCIA)


async def abrir(url="http://localhost:3002/events"):
    s = state(url=url)
    await EventosState.on_load.fn(s)
    return s


def ids(lista):
    return [e["id"] for e in lista]


# ---------------------------------------------------------------------------
# Fechas
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hoy", "finde", "semana"),
    [
        (date(2026, 12, 3), (date(2026, 12, 5), date(2026, 12, 6)), (date(2026, 12, 3), date(2026, 12, 6))),
        (date(2026, 12, 5), (date(2026, 12, 5), date(2026, 12, 6)), (date(2026, 12, 5), date(2026, 12, 6))),
        (date(2026, 12, 6), (date(2026, 12, 6), date(2026, 12, 6)), (date(2026, 12, 6), date(2026, 12, 6))),
        (date(2026, 12, 7), (date(2026, 12, 12), date(2026, 12, 13)), (date(2026, 12, 7), date(2026, 12, 13))),
    ],
    ids=["jueves", "sabado", "domingo", "lunes"],
)
def test_rangos_de_fin_de_semana_y_semana(hoy, finde, semana):
    assert fin_de_semana(hoy) == finde
    assert esta_semana(hoy) == semana


@pytest.mark.parametrize(
    ("importe", "texto"),
    [
        (Decimal("45.00"), "Desde $ 45"),
        (Decimal("1500"), "Desde $ 1.500"),
        (Decimal("12.5"), "Desde $ 12,50"),
        (None, "Sin precio"),
    ],
)
def test_formato_del_precio(importe, texto):
    assert _precio(importe) == texto


# ---------------------------------------------------------------------------
# Secciones sin búsqueda
# ---------------------------------------------------------------------------


async def test_hero_con_hasta_cinco_proximos_con_imagen(usar_container):
    eventos = [ev(f"e-{n}", JUEVES + timedelta(days=n), hero=n != 2) for n in range(1, 8)]
    usar_container(RepositorioEventosEnMemoria(eventos))

    s = await abrir()

    assert len(s.hero) == HERO_MAXIMO
    assert ids(s.hero) == ["e-1", "e-3", "e-4", "e-5", "e-6"]
    assert s.hero[0]["hero"] == "/eventos/jazz-hero.jpg"
    assert s.hero[0]["url"].endswith("/eventos/e-1")
    assert s.hero[0]["fecha_larga"] == "vie 4 dic · 21:00"


async def test_hero_sin_imagenes_queda_vacio_para_la_imagen_de_marca(usar_container):
    usar_container(RepositorioEventosEnMemoria([ev("e-1", JUEVES + timedelta(days=1), hero=False)]))

    s = await abrir()

    assert s.hero == [] and s.estado == "ok"
    assert "/shared/eventos/hero-respaldo.svg" in str(eventos_page())


async def test_filas_por_fecha_con_reloj_fijo(usar_container):
    usar_container(RepositorioEventosEnMemoria([ev("e-sab", date(2026, 12, 5)), ev("e-jue", date(2026, 12, 10))]))

    s = await abrir()

    assert ids(s.fin_de_semana) == ["e-sab"]
    assert ids(s.semana) == ["e-sab"]
    assert ids(s.eventos) == ["e-sab", "e-jue"]


async def test_domingo_fin_de_semana_y_semana_son_solo_hoy(usar_container):
    domingo = date(2026, 12, 6)
    usar_container(
        RepositorioEventosEnMemoria(
            [ev("e-sab", date(2026, 12, 5)), ev("e-dom", domingo), ev("e-lun", date(2026, 12, 7))]
        )
    )
    fijar_hoy(domingo)

    s = await abrir()

    assert ids(s.fin_de_semana) == ["e-dom"] and ids(s.semana) == ["e-dom"]
    assert ids(s.eventos) == ["e-dom", "e-lun"]


async def test_filas_vacias_y_eventos_pasados(usar_container):
    usar_container(
        RepositorioEventosEnMemoria([ev("e-pasado", date(2026, 11, 20)), ev("e-futuro", date(2026, 12, 21))])
    )

    s = await abrir()

    assert s.fin_de_semana == [] and s.semana == []
    assert ids(s.eventos) == ["e-futuro"] and ids(s.hero) == ["e-futuro"]
    assert s.total == 1


async def test_sin_proximos_es_estado_vacio(usar_container):
    usar_container(RepositorioEventosEnMemoria([ev("e-pasado", date(2026, 11, 20))]))

    s = await abrir()

    assert s.estado == "vacio" and s.eventos == [] and s.hero == []


async def test_ver_mas_agrega_la_pagina_siguiente_y_termina(usar_container):
    eventos = [ev(f"e-{n:02d}", JUEVES + timedelta(days=10 + n)) for n in range(25)]
    repositorio = RepositorioEventosEnMemoria(eventos)
    usar_container(repositorio)
    s = await abrir()
    assert len(s.eventos) == 20 and s.total == 25

    await EventosState.ver_mas.fn(s)

    assert ids(s.eventos) == [f"e-{n:02d}" for n in range(25)]
    assert s.pagina == 2 and s.cargando_mas is False
    llamadas = len(repositorio.llamadas)
    await EventosState.ver_mas.fn(s)  # ya no quedan: no consulta
    assert len(repositorio.llamadas) == llamadas


# ---------------------------------------------------------------------------
# Búsqueda
# ---------------------------------------------------------------------------


async def test_busqueda_activa_muestra_solo_resultados(usar_container):
    repositorio = RepositorioEventosEnMemoria(
        [ev("e-1", date(2026, 12, 21), nombre="Jazz bajo las estrellas"), ev("e-2", date(2026, 12, 22), nombre="Obra")]
    )
    usar_container(repositorio)

    s = await abrir("http://localhost:3002/events?q=jazz&desde=2026-12-01&hasta=2026-12-31")

    assert s.con_busqueda and s.q == "jazz" and s.desde == "2026-12-01" and s.hasta == "2026-12-31"
    assert ids(s.eventos) == ["e-1"]
    assert s.hero == [] and s.fin_de_semana == [] and s.semana == []
    assert len(repositorio.llamadas) == 1


async def test_busqueda_sin_resultados(usar_container):
    usar_container(RepositorioEventosEnMemoria([ev("e-1", date(2026, 12, 21))]))

    s = await abrir("http://localhost:3002/events?q=cumbia")

    assert s.estado == "sin_resultados" and s.eventos == []


@pytest.mark.parametrize(
    "consulta",
    ["desde=2026-12-10&hasta=2026-12-05", "desde=2026-13-01", "q=" + "a" * 101],
)
async def test_busqueda_invalida_no_consulta(usar_container, consulta):
    repositorio = RepositorioEventosEnMemoria([ev("e-1", date(2026, 12, 21))])
    usar_container(repositorio)

    s = await abrir(f"http://localhost:3002/events?{consulta}")

    assert s.estado == "busqueda_invalida" and s.mensaje_busqueda
    assert repositorio.llamadas == []


async def test_rango_invertido_usa_su_mensaje(usar_container):
    usar_container(RepositorioEventosEnMemoria())

    s = await abrir("http://localhost:3002/events?desde=2026-12-10&hasta=2026-12-05")

    assert s.mensaje_busqueda == MENSAJE_RANGO_INVALIDO


async def test_texto_hostil_en_la_busqueda_queda_como_valor(usar_container):
    usar_container(RepositorioEventosEnMemoria())

    s = await abrir("http://localhost:3002/events?q=%3Cscript%3Ealert(1)%3C/script%3E")

    assert s.q == NOMBRE_HOSTIL and s.estado == "sin_resultados"
    assert mensaje_sin_resultados(s.q) == f"No encontramos eventos para “{NOMBRE_HOSTIL}”."
    render = str(eventos_page())
    assert "dangerouslySetInnerHTML" not in render


def test_buscador_es_un_formulario_get_a_events():
    render = str(buscador())

    assert 'method:"get"' in render and 'action:"/events"' in render
    for nombre in ('name:"q"', 'name:"desde"', 'name:"hasta"'):
        assert nombre in render
    assert 'role:"search"' in render
    # Reflex cancela el envío nativo del formulario: el submit tiene que navegar por su cuenta
    assert "onSubmit" in render


@pytest.mark.parametrize(
    ("datos", "url"),
    [
        ({"q": "jazz", "desde": "", "hasta": ""}, "/events?q=jazz"),
        (
            {"q": "  rock en Quilmes ", "desde": "2026-12-26", "hasta": "2026-12-27"},
            "/events?q=rock+en+Quilmes&desde=2026-12-26&hasta=2026-12-27",
        ),
        ({"q": "", "desde": "", "hasta": ""}, "/events"),
        ({"q": "<script>&x=1", "otro": "no"}, "/events?q=%3Cscript%3E%26x%3D1"),
        ({}, "/events"),
    ],
    ids=["texto", "texto-y-fechas", "vacio", "texto-hostil-codificado", "sin-campos"],
)
def test_url_de_busqueda(datos, url):
    assert url_de_busqueda(datos) == url


# ---------------------------------------------------------------------------
# Boleto y colores
# ---------------------------------------------------------------------------


async def test_boleto_usa_el_color_y_la_etiqueta_del_tipo(usar_container):
    usar_container(
        RepositorioEventosEnMemoria(
            [
                ev("e-1", date(2026, 12, 21), tipo="jazz"),
                ev("e-2", date(2026, 12, 22), tipo=None, precio=None, hero=False),
            ]
        )
    )

    s = await abrir()

    jazz, sin_tipo = s.eventos
    assert jazz["clase_tipo"] == "tk-boleto--jazz" and jazz["etiqueta_tipo"] == "Jazz"
    assert jazz["poster"] == "/eventos/jazz-tile.jpg"
    assert sin_tipo["clase_tipo"] == "tk-boleto--marca" and sin_tipo["etiqueta_tipo"] == ""
    assert sin_tipo["precio"] == "Sin precio"


def test_etiquetas_en_espanol():
    assert [etiqueta_de(t) for t in TipoEvento] == ["Concierto", "Jazz", "Teatro", "Electrónica", "Folk", "Danza"]
    assert etiqueta_de(None) == "" and color_de(None) is COLOR_MARCA


def _luminancia(hex_color):
    canales = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lineales = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lineales[0] + 0.7152 * lineales[1] + 0.0722 * lineales[2]


def contraste(a, b):
    claro, oscuro = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


@pytest.mark.parametrize("color", [*COLORES_TIPO.values(), COLOR_MARCA], ids=lambda c: c.clase)
def test_contraste_del_talon(color):
    assert contraste(TEXTO_PRINCIPAL, color.fondo) >= 10
    assert contraste(color.texto_secundario, color.fondo) >= 7


@pytest.mark.parametrize("color", [*COLORES_TIPO.values(), COLOR_MARCA], ids=lambda c: c.clase)
def test_css_declara_los_mismos_colores(color):
    regla = re.search(rf"\.{color.clase} \{{([^}}]*)\}}", CSS.read_text(encoding="utf-8"))
    assert regla, color.clase
    cuerpo = regla.group(1)
    assert f"--tk-talon: {color.fondo};" in cuerpo
    assert f"--tk-talon-texto2: {color.texto_secundario};" in cuerpo
    assert f"--tk-talon-perforacion: {color.perforacion};" in cuerpo


async def test_sin_resultados_solo_por_fechas_usa_el_mensaje_general(usar_container):
    usar_container(RepositorioEventosEnMemoria())

    s = await abrir("http://localhost:3002/events?desde=2027-03-01&hasta=2027-03-02")

    assert s.estado == "sin_resultados"
    assert mensaje_sin_resultados(s.q) == MENSAJE_SIN_RESULTADOS
