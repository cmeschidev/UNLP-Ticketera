"""Página `/mis-entradas`: el link de compra solo para quien tiene `customer` (etapa1-sales-historial-admin);
próximo destacado, próximos y pasados con imagen, lugar y cuenta regresiva (etapa2-sales-mis-entradas-visual).

El `on_load` real (`Handler.fn`) corre sobre un objeto que imita al State, con los tickets simulados.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.container import Container
from sales.presentation.pages import mis_entradas
from sales.presentation.pages.mis_entradas import (
    MisEntradasState,
    armar_mis_entradas,
    cuenta_regresiva,
    formatear_fecha,
    mis_entradas_page,
)
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

KEYPAIR = generate_keypair("k-mis-entradas")
UI = "http://localhost:3003"


CATALOG_UI = "http://localhost:3002"
# Domingo 13/12/2026 a las 12:00 en Argentina.
AHORA = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)


def ticket(
    evento_id="e-1",
    nombre="Recital X",
    numero=1,
    *,
    dias=30,
    lugar="Teatro Argentino",
    hero=None,
    tile=None,
    sector="Platea",
    duracion=timedelta(hours=3),
):
    inicia = datetime.now(UTC) + timedelta(days=dias) if dias is not None else None
    return SimpleNamespace(
        codigo=uuid.uuid4(),
        estado="VALIDO",
        evento_id=evento_id,
        evento_nombre=nombre,
        evento_inicia_en=inicia,
        evento_finaliza_en=inicia + duracion,
        evento_lugar=lugar,
        evento_imagen_hero=hero,
        evento_imagen_tile=tile,
        sector_nombre=sector,
        asiento_evento_id=numero,
        fila="A",
        numero=numero,
        precio_pagado=Decimal("15000"),
    )


def en(inicia: datetime, evento_id="e-1", nombre="Recital X", numero=1, **kw):
    """Ticket de un evento que empieza en `inicia` (para fijar fechas respecto de `AHORA`)."""
    t = ticket(evento_id, nombre, numero, **kw)
    t.evento_finaliza_en = inicia + (t.evento_finaliza_en - t.evento_inicia_en)
    t.evento_inicia_en = inicia
    return t


@pytest.fixture
def usar(monkeypatch):
    """Container con tickets simulados y sin el header (que consulta la base)."""

    def _usar(tickets=()):
        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.consultar_tickets = lambda: SimpleNamespace(de_usuario=lambda usuario: list(tickets))
        monkeypatch.setattr(container_module, "get_container", lambda: c)

        async def sin_header(s):
            return None

        monkeypatch.setattr(mis_entradas, "_cargar_sesion_header", sin_header)

    return _usar


def state(roles):
    token = issue_token(KEYPAIR, sub=str(uuid.uuid4()), roles=list(roles))
    s = SimpleNamespace(
        estado="cargando",
        destacado=[],
        proximos=[],
        pasados=[],
        resumen="",
        abiertos=[],
        ver_pasados=False,
        puede_comprar=False,
    )
    s.router = SimpleNamespace(
        headers=SimpleNamespace(cookie=f"access_token={token}"), url=ReflexURL(f"{UI}/mis-entradas")
    )
    return s


async def test_customer_sin_tickets_puede_comprar(usar):
    usar()
    s = state(["customer"])
    await MisEntradasState.on_load.fn(s)
    assert (s.estado, s.destacado, s.proximos, s.pasados, s.puede_comprar) == ("ok", [], [], [], True)


async def test_admin_sin_customer_ve_sus_tickets_y_no_puede_comprar(usar):
    usar([ticket(numero=1), ticket(numero=2), ticket(evento_id="e-2", nombre="Teatro Y", numero=3)])
    s = state(["admin"])
    await MisEntradasState.on_load.fn(s)
    assert s.estado == "ok" and s.puede_comprar is False
    eventos = s.destacado + s.proximos
    assert [(e.nombre, len(e.tickets)) for e in eventos] == [("Recital X", 2), ("Teatro Y", 1)]
    assert s.resumen == "3 entradas en 2 eventos"


async def test_admin_con_customer_tampoco_puede_comprar(usar):
    usar([ticket()])
    s = state(["admin", "customer"])
    await MisEntradasState.on_load.fn(s)
    assert s.estado == "ok" and s.puede_comprar is False and len(s.destacado) == 1


async def test_admin_sin_tickets_no_puede_comprar(usar):
    usar()
    s = state(["admin", "event_owner"])
    await MisEntradasState.on_load.fn(s)
    assert (s.estado, s.destacado, s.proximos, s.pasados, s.puede_comprar) == ("ok", [], [], [], False)


async def test_event_owner_con_customer_no_ve_el_link_al_catalogo(usar):
    usar()
    s = state(["event_owner", "customer"])
    await MisEntradasState.on_load.fn(s)
    assert (s.estado, s.destacado, s.proximos, s.pasados, s.puede_comprar) == ("ok", [], [], [], False)


def test_el_link_al_catalogo_depende_de_puede_comprar():
    render = json.dumps(mis_entradas_page().render(), default=str, ensure_ascii=False)
    assert "puede_comprar" in render and "Ver el cat" in render


# --- vista de mis entradas (etapa2-sales-mis-entradas-visual) -------------------------------


def test_proximo_destacado_proximos_por_fecha_y_pasados_del_mas_reciente():
    tickets = [
        en(AHORA + timedelta(days=28), "festival", "Festival de verano", tile="eventos/festival-tile.webp"),
        en(AHORA - timedelta(days=30), "jazz-viejo", "Jazz viejo"),
        en(AHORA + timedelta(days=8), "concierto", "Concierto", hero="eventos/concierto-hero.jpg"),
        en(AHORA - timedelta(days=2), "jazz", "Noche de jazz"),
        en(AHORA + timedelta(days=51), "obra", "Obra de teatro", tile=None),
    ]
    v = armar_mis_entradas(tickets, AHORA, CATALOG_UI)
    assert [e.evento_id for e in v.destacado] == ["concierto"]
    assert [e.evento_id for e in v.proximos] == ["festival", "obra"]
    assert [e.evento_id for e in v.pasados] == ["jazz", "jazz-viejo"]
    assert (v.destacado[0].cuenta, v.proximos[0].cuenta, v.pasados[0].cuenta) == (
        "Faltan 8 días",
        "Faltan 28 días",
        "Finalizado",
    )
    assert v.resumen == "5 entradas en 5 eventos"


def test_imagen_de_catalog_hero_en_el_destacado_y_tile_en_la_lista():
    tickets = [
        en(AHORA + timedelta(days=1), "a", hero="eventos/a-hero.jpg", tile="eventos/a-tile.jpg"),
        en(AHORA + timedelta(days=2), "b", hero="eventos/b-hero.jpg", tile="eventos/b-tile.jpg"),
    ]
    v = armar_mis_entradas(tickets, AHORA, CATALOG_UI + "/")
    assert v.destacado[0].imagen == "http://localhost:3002/eventos/a-hero.jpg"
    assert v.proximos[0].imagen == "http://localhost:3002/eventos/b-tile.jpg"


def test_evento_sin_imagen_muestra_la_inicial_y_sin_lugar_no_muestra_lugar():
    v = armar_mis_entradas([en(AHORA + timedelta(days=3), nombre=" obra de teatro", lugar=None)], AHORA, CATALOG_UI)
    e = v.destacado[0]
    assert (e.imagen, e.inicial, e.lugar) == ("", "O", "")


def test_lugar_fecha_y_ubicacion():
    inicio = datetime(2026, 12, 21, 23, 0, tzinfo=UTC)  # lunes 21/12 a las 20:00 en Argentina
    v = armar_mis_entradas([en(inicio, numero=3), en(inicio, numero=4)], AHORA, CATALOG_UI)
    e = v.destacado[0]
    assert (e.fecha, e.lugar) == ("Lun 21/12/2026 · 20:00 h", "Teatro Argentino")
    assert [t.ubicacion for t in e.tickets] == ["Fila A · Asiento 3", "Fila A · Asiento 4"]
    assert e.resumen == "2 entradas · Platea"


def test_resumen_de_una_entrada_general_y_de_una_numerada():
    general = en(AHORA + timedelta(days=2), "g", numero=None, sector="Campo")
    numerada = en(AHORA + timedelta(days=3), "n", numero=12, sector="Platea")
    v = armar_mis_entradas([general, numerada], AHORA, CATALOG_UI)
    assert v.destacado[0].resumen == "1 entrada · Campo"
    assert v.destacado[0].tickets[0].ubicacion == "General"
    assert v.proximos[0].resumen == "1 entrada · Platea · Fila A · Asiento 12"
    assert v.resumen == "2 entradas en 2 eventos"


@pytest.mark.parametrize(
    "inicia,esperado",
    [
        pytest.param(datetime(2026, 12, 14, 0, 30, tzinfo=UTC), "Hoy", id="hoy-21-30-art-aunque-en-utc-sea-mañana"),
        pytest.param(datetime(2026, 12, 14, 3, 30, tzinfo=UTC), "Mañana", id="mañana-00-30-art"),
        pytest.param(datetime(2026, 12, 15, 2, 59, tzinfo=UTC), "Mañana", id="mañana-23-59-art"),
        pytest.param(datetime(2026, 12, 21, 23, 0, tzinfo=UTC), "Faltan 8 días", id="ocho-dias"),
        pytest.param(datetime(2026, 12, 12, 20, 0, tzinfo=UTC), "En curso", id="empezo-ayer"),
    ],
)
def test_cuenta_regresiva_en_dias_de_argentina(inicia, esperado):
    assert cuenta_regresiva(inicia, AHORA) == esperado


def test_evento_en_curso_sigue_destacado_hasta_que_termina():
    empezado = en(AHORA - timedelta(hours=1), "hoy", duracion=timedelta(hours=3))
    v = armar_mis_entradas([empezado], AHORA, CATALOG_UI)
    assert ([e.cuenta for e in v.destacado], v.pasados) == (["Hoy"], [])
    v = armar_mis_entradas([empezado], AHORA + timedelta(hours=2), CATALOG_UI)
    assert (v.destacado, [e.cuenta for e in v.pasados]) == ([], ["Finalizado"])


def test_formatear_fecha_en_hora_de_argentina():
    assert formatear_fecha(datetime(2027, 1, 11, 1, 0, tzinfo=UTC)) == "Dom 10/01/2027 · 22:00 h"


def test_alternar_despliega_y_pliega_un_evento():
    s = SimpleNamespace(abiertos=[])
    MisEntradasState.alternar.fn(s, "e-1")
    MisEntradasState.alternar.fn(s, "e-2")
    MisEntradasState.alternar.fn(s, "e-1")
    assert s.abiertos == ["e-2"]


def test_la_pagina_tiene_destacado_proximos_y_pasados():
    render = json.dumps(mis_entradas_page().render(), default=str, ensure_ascii=False)
    for texto in (
        "tk-me-chip",
        "ordenados por fecha",
        "Pasados",
        "Ver entradas",
        "Ver la entrada",
        "tk-me-imagen__inicial",
    ):
        assert texto in render


@pytest.mark.parametrize(
    "estado,texto,color",
    [("VALIDO", "Válida", "green"), ("CANCELADO", "Cancelada", "gray"), ("DEVUELTO", "Devuelta", "orange")],
)
def test_estado_de_la_entrada_con_el_texto_de_entradas(estado, texto, color):
    t = en(AHORA + timedelta(days=3))
    t.estado = estado
    entrada = armar_mis_entradas([t], AHORA, CATALOG_UI).destacado[0].tickets[0]
    assert (entrada.estado, entrada.estado_color) == (texto, color)
