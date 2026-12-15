"""Integración visual de recommendations en la landing: zona, modal, vistas y degradación."""

from types import SimpleNamespace

import httpx
import pytest
import test_pages_eventos as base_eventos
from fakes import RepositorioEventosEnMemoria

import catalog.container as container_module
from catalog.container import Container
from catalog.presentation.pages.eventos import EventosState, eventos_page, recomendacion_como_dict
from catalog.settings import CatalogSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import issue_token


@pytest.fixture
def usar_container(monkeypatch):
    """Mismo container falso que en `test_pages_eventos` (reloj fijo y repo en memoria)."""

    def _usar(repositorio=None):
        c = Container(
            CatalogSettings(cache_habilitada=False),
            load_config({}),
            key_provider=StaticKeyProvider(base_eventos.KEYPAIR.jwks),
        )
        if repositorio is not None:
            c.__dict__["repositorio_eventos"] = repositorio
        c.__dict__["reloj"] = lambda: base_eventos.HOY
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return c

    return _usar


def estado(cookie=""):
    s = base_eventos.state(cookie=cookie)
    s.rec_estado = "ocioso"
    s.rec_populares, s.rec_recomendados, s.rec_porque = [], [], []
    s.rec_avisos = []
    s.rec_provincia = s.rec_ciudad = s.rec_provincia_aplicada = s.rec_ciudad_aplicada = ""
    s.rec_opciones_provincia, s.rec_opciones_ciudad = [], []
    s.rec_ciudades_por_provincia = {}
    s.pref_modal = False
    s.pref_provincia = s.pref_ciudad = s.pref_mensaje = ""
    s.pref_tipos = []
    s.pref_guardando = False
    s.vista_movil = "catalogo"
    s.rec_zona_guardada = False
    s.rec_guardada_provincia = ""
    s.rec_guardada_ciudad = ""
    s.pref_guardada_provincia = ""
    s.pref_guardada_ciudad = ""
    s.pref_tipos_guardados = []
    s.pref_ciudad_libre = ""
    s.pref_confirmacion = ""
    s.pref_confirmar_limpieza = False
    return s


def item_reco(evento_id, nombre, motivo, **extra):
    evento = {
        "id": evento_id,
        "nombre": nombre,
        "fecha_inicio": "2026-12-15",
        "inicio": "2026-12-15T23:00:00Z",
        "lugar": "Teatro",
        "ciudad": "La Plata",
        "provincia": "Buenos Aires",
        "tipo": "jazz",
        "owner_id": "o-1",
        "precio_desde": "100.00",
        "imagen_tile": None,
        **extra,
    }
    return {"evento": evento, "puntaje": 0.9, "motivos": [motivo]}


class RecoFalso:
    """AsyncClient falso que rutea por path y registra pedidos."""

    def __init__(self, *, status=200, error=None, avisos=()):
        self.status, self.error, self.avisos = status, error, list(avisos)
        self.pedidos = []  # (metodo, url, params, json, headers)
        self.prefs = {"usuario_id": "u-1", "provincia": "Santa Fe", "ciudad": "Rosario", "tipos": ["folk"]}

    def __call__(self, **_):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def get(self, url, params=None, headers=None):
        self.pedidos.append(("GET", url, params, None, headers))
        if self.error:
            raise self.error
        if url.endswith("/api/v1/preferencias"):
            return SimpleNamespace(status_code=200, json=lambda: dict(self.prefs))
        if "recommendations" in url:
            return SimpleNamespace(
                status_code=self.status,
                json=lambda: {
                    "estrategias": [
                        {
                            "clave": "populares_en_tu_zona",
                            "titulo": "Populares en tu zona",
                            "recomendaciones": [item_reco("e-jazz", "Jazz LP", "120 entradas vendidas")],
                        },
                        {
                            "clave": "recomendados_para_vos",
                            "titulo": "Recomendados para vos",
                            "recomendaciones": [item_reco("e-folk", "Folk LP", "Tipo que preferiste: folk")],
                        },
                        {"clave": "porque_viste", "titulo": "Porque viste…", "recomendaciones": []},
                    ],
                    "avisos": self.avisos,
                },
            )
        return SimpleNamespace(status_code=404, json=lambda: {})

    async def post(self, url, json=None, headers=None):
        self.pedidos.append(("POST", url, None, json, headers))
        return SimpleNamespace(status_code=200, json=lambda: {})

    async def put(self, url, json=None, headers=None):
        self.pedidos.append(("PUT", url, None, json, headers))
        if json:
            self.prefs = {"usuario_id": "u-1", **json}
        return SimpleNamespace(status_code=200, json=lambda: json)


def con_localidad():
    from dataclasses import replace

    return replace(base_eventos.evento(), ciudad="La Plata", provincia="Buenos Aires")


async def test_on_load_anonimo_carga_bloques_sin_puntajes(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso()
    monkeypatch.setattr(httpx, "AsyncClient", falso)
    s = estado()

    await EventosState.on_load.fn(s)

    assert s.estado == "ok" and s.rec_estado == "ok"
    assert s.rec_populares[0]["nombre"] == "Jazz LP"
    assert s.rec_populares[0]["localidad"] == "La Plata, Buenos Aires"
    assert s.rec_populares[0]["motivo"] == "120 entradas vendidas"
    assert "puntaje" not in s.rec_populares[0]  # nunca se muestra el puntaje interno
    assert s.rec_porque == []
    assert "Buenos Aires" in s.rec_opciones_provincia and "La Plata" in s.rec_opciones_ciudad
    pedido = [p for p in falso.pedidos if "recommendations" in p[1]][0]
    assert not pedido[4]  # sin cookie, anónimo


async def test_on_load_con_sesion_reenvia_la_cookie(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso()
    monkeypatch.setattr(httpx, "AsyncClient", falso)
    token = issue_token(base_eventos.KEYPAIR, sub="u-1", roles=["customer"])
    s = estado(cookie=f"access_token={token}")

    await EventosState.on_load.fn(s)

    pedido = [p for p in falso.pedidos if "recommendations" in p[1]][0]
    assert token in (pedido[4] or {}).get("cookie", "")


async def test_recommendations_caido_no_bloquea_el_catalogo(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    monkeypatch.setattr(httpx, "AsyncClient", RecoFalso(error=RuntimeError("recommendations caído")))
    s = estado()

    await EventosState.on_load.fn(s)

    assert s.estado == "ok" and len(s.eventos) == 1 and s.rec_estado == "error"


async def test_cambiar_zona_recalcula_y_visibilidad_del_fallback(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso(avisos=["populares_fallback_global"])
    monkeypatch.setattr(httpx, "AsyncClient", falso)
    s = estado()
    await EventosState.on_load.fn(s)

    EventosState.set_rec_provincia.fn(s, "Buenos Aires")
    EventosState.set_rec_ciudad.fn(s, "La Plata")
    await EventosState.ver_recomendaciones_zona.fn(s)

    pedido = [p for p in falso.pedidos if "recommendations" in p[1]][-1]
    assert pedido[2]["provincia"] == "Buenos Aires" and pedido[2]["ciudad"] == "La Plata"
    assert s.rec_provincia_aplicada == "Buenos Aires"
    assert EventosState.computed_vars["rec_aviso_fallback"]._fget(s) is True


async def test_registrar_vista_solo_con_sesion_y_navega(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso()
    monkeypatch.setattr(httpx, "AsyncClient", falso)

    anon = estado()
    anon.con_sesion = False
    resultado = await EventosState.registrar_vista.fn(anon, "e-1", "http://localhost:3003/eventos/e-1")
    assert resultado is not None and not [p for p in falso.pedidos if p[0] == "POST"]

    sesion = estado()
    sesion.con_sesion = True
    await EventosState.registrar_vista.fn(sesion, "e-1", "http://localhost:3003/eventos/e-1")
    posts = [p for p in falso.pedidos if p[0] == "POST"]
    assert len(posts) == 1 and posts[0][3] == {"evento_id": "e-1"}


async def test_modal_preferencias_carga_guarda_y_recarga(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso()
    monkeypatch.setattr(httpx, "AsyncClient", falso)
    s = estado()
    s.con_sesion = True

    await EventosState.abrir_preferencias.fn(s)
    assert s.pref_modal is True and s.pref_provincia == "Santa Fe" and s.pref_tipos == ["folk"]

    EventosState.toggle_pref_tipo.fn(s, "jazz")
    assert s.pref_tipos == ["folk", "jazz"]
    await EventosState.guardar_preferencias.fn(s)

    puts = [p for p in falso.pedidos if p[0] == "PUT"]
    assert puts[0][3] == {"provincia": "Santa Fe", "ciudad": "Rosario", "tipos": ["folk", "jazz"]}
    assert s.pref_modal is False
    assert s.rec_estado == "ok"  # recargó las recomendaciones tras guardar


def test_render_de_la_columna_y_la_landing():
    rendered = str(eventos_page())
    for texto in (
        "Recomendaciones",
        "rec_titulo_populares",
        "Recomendados para vos",
        "Porque viste",
        "tk-reco",
        "clase_contenido_movil",
        "tk-tabs",
        "ximos eventos",
        "Para vos",
        "tk-hero__punto",
        "Tus intereses",
        "Filtros",
        "Volver a todos los eventos",
        "tk-reco__intereses",
    ):
        assert texto in rendered
    assert "puntaje" not in rendered.lower()
    assert "tk-landing__principal" in rendered


def test_titulo_populares_segun_zona(usar_container):
    usar_container()
    s = estado()
    titulo = EventosState.computed_vars["rec_titulo_populares"]._fget
    assert titulo(s) == "Eventos populares"
    s.rec_zona_guardada = True
    assert titulo(s) == "Populares en tu zona"
    s.rec_zona_guardada = False
    s.rec_provincia_aplicada = "Buenos Aires"
    assert titulo(s) == "Populares en tu zona"


def test_pestanas_moviles_preservan_la_zona(usar_container):
    usar_container()
    s = estado()
    EventosState.set_rec_provincia.fn(s, "Buenos Aires")
    EventosState.mostrar_para_vos.fn(s)
    assert s.vista_movil == "reco" and s.rec_provincia == "Buenos Aires"
    assert EventosState.computed_vars["clase_contenido_movil"]._fget(s).endswith("--reco")
    EventosState.mostrar_catalogo.fn(s)
    assert s.vista_movil == "catalogo" and s.rec_provincia == "Buenos Aires"  # no se perdió al alternar


async def test_opciones_desde_el_repositorio_no_solo_la_pagina(usar_container, monkeypatch):
    """Un evento fuera de la primera página igual ofrece su localidad en los selectores."""
    from dataclasses import replace

    lejano = replace(
        con_localidad(), id="e-lejano", nombre="Lejano", provincia="Mendoza", ciudad="Mendoza", publicado=True
    )
    repositorio = RepositorioEventosEnMemoria([con_localidad(), lejano])
    usar_container(repositorio)
    monkeypatch.setattr(httpx, "AsyncClient", RecoFalso())
    s = estado()
    await EventosState.on_load.fn(s)
    # La página cargada puede no traer a Mendoza: las opciones salen del repositorio completo.
    assert "Mendoza" in s.rec_opciones_provincia
    assert "Mendoza" in s.rec_opciones_ciudad


async def test_selectores_ofrecen_provincias_sin_datos_publicados(usar_container, monkeypatch):
    """Sin ningún evento con localidad, los selectores igual ofrecen las provincias AR."""
    usar_container(RepositorioEventosEnMemoria([base_eventos.evento()]))  # sin ciudad ni provincia
    monkeypatch.setattr(httpx, "AsyncClient", RecoFalso())
    s = estado()
    monkeypatch.setattr(httpx, "AsyncClient", RecoFalso())
    await EventosState.on_load.fn(s)
    assert "Buenos Aires" in s.rec_opciones_provincia and "Tierra del Fuego" in s.rec_opciones_provincia
    assert "La Plata" in s.rec_opciones_ciudad  # ciudades de referencia, no solo del catálogo

    EventosState.set_rec_provincia.fn(s, "Santa Fe")
    assert "Rosario" in s.rec_opciones_ciudad and "La Plata" not in s.rec_opciones_ciudad


async def test_limpiar_preferencias_con_confirmacion(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso()
    monkeypatch.setattr(httpx, "AsyncClient", falso)
    s = estado()
    s.con_sesion = True
    s.pref_guardada_provincia, s.pref_guardada_ciudad = "Santa Fe", "Rosario"
    s.pref_tipos_guardados = ["folk"]
    s.rec_zona_guardada = True

    EventosState.solicitar_limpieza.fn(s)
    assert s.pref_confirmar_limpieza is True
    EventosState.cancelar_limpieza.fn(s)
    assert s.pref_confirmar_limpieza is False and s.pref_guardada_provincia == "Santa Fe"

    EventosState.solicitar_limpieza.fn(s)
    await EventosState.confirmar_limpieza.fn(s)
    puts = [p for p in falso.pedidos if p[0] == "PUT"]
    assert puts[-1][3] == {"provincia": None, "ciudad": None, "tipos": []}
    assert s.pref_guardada_provincia == "" and s.pref_tipos_guardados == []
    assert s.rec_zona_guardada is False
    assert s.pref_confirmacion == "Preferencias limpiadas"


async def test_volver_a_mi_zona_y_ver_todas(usar_container, monkeypatch):
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso()
    monkeypatch.setattr(httpx, "AsyncClient", falso)
    s = estado()
    s.con_sesion = True
    s.rec_guardada_provincia, s.rec_guardada_ciudad = "Santa Fe", "Rosario"
    s.rec_zona_guardada = True
    s.rec_provincia_aplicada, s.rec_ciudad_aplicada = "Buenos Aires", "La Plata"

    await EventosState.volver_a_mi_zona.fn(s)  # exploración temporal: no toca preferencias guardadas
    assert (s.rec_provincia_aplicada, s.rec_ciudad_aplicada) == ("Santa Fe", "Rosario")
    assert (s.rec_guardada_provincia, s.rec_guardada_ciudad) == ("Santa Fe", "Rosario")
    pedido = [p for p in falso.pedidos if "/api/v1/recommendations" in p[1]][-1]
    assert pedido[2]["provincia"] == "Santa Fe"

    s.rec_zona_guardada = False
    await EventosState.ver_todas_localidades.fn(s)
    assert s.rec_provincia_aplicada == "" and s.rec_ciudad_aplicada == ""


async def test_resumen_tus_intereses_se_recupera_al_cargar_con_sesion(usar_container, monkeypatch):
    """Al entrar con sesión, el resumen «Tus intereses» sale del servidor (GET preferencias)."""
    from test_pages_eventos import KEYPAIR

    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    monkeypatch.setattr(httpx, "AsyncClient", RecoFalso())
    token = issue_token(KEYPAIR, sub="u-1", roles=["customer"])
    s = estado(cookie=f"access_token={token}")

    await EventosState.on_load.fn(s)

    assert s.con_sesion is True
    assert s.pref_guardada_provincia == "Santa Fe"
    assert s.pref_guardada_ciudad == "Rosario"
    assert s.pref_tipos_guardados == ["folk"]
    assert EventosState.computed_vars["rec_titulo_populares"]._fget(s) == "Populares en tu zona"


async def test_modal_conserva_ciudad_libre_fuera_de_la_lista(usar_container, monkeypatch):
    """Una ciudad guardada que no está entre las opciones se recupera como texto libre."""
    usar_container(RepositorioEventosEnMemoria([con_localidad()]))
    falso = RecoFalso()
    falso.prefs = {"usuario_id": "u-1", "provincia": "Santa Fe", "ciudad": "Villa Inventada", "tipos": []}
    monkeypatch.setattr(httpx, "AsyncClient", falso)
    s = estado()
    s.con_sesion = True

    await EventosState.abrir_preferencias.fn(s)
    assert s.pref_ciudad == "__otra__" and s.pref_ciudad_libre == "Villa Inventada"

    await EventosState.guardar_preferencias.fn(s)
    puts = [p for p in falso.pedidos if p[0] == "PUT"]
    assert puts[-1][3]["ciudad"] == "Villa Inventada"
    assert s.pref_confirmacion == "Preferencias guardadas"


def test_localidad_sin_duplicar_cuando_ciudad_igual_provincia(usar_container):
    usar_container()
    d = recomendacion_como_dict(
        item_reco(
            "e-caba",
            "Show en CABA",
            "motivo",
            ciudad="Ciudad Autónoma de Buenos Aires",
            provincia="Ciudad Autónoma de Buenos Aires",
        )
    )
    assert d["localidad"] == "Ciudad Autónoma de Buenos Aires"


def test_recomendacion_como_dict_sin_puntaje(usar_container):
    usar_container()
    d = recomendacion_como_dict(item_reco("e-9", "Show", "mismo lugar"))
    assert d == {
        "id": "e-9",
        "nombre": "Show",
        "localidad": "La Plata, Buenos Aires",
        "fecha": "15 dic 2026",
        "motivo": "mismo lugar",
        "poster": "/shared/eventos/poster-respaldo.svg",
        "url": "http://localhost:3003/eventos/e-9",
    }
