"""Tests unitarios del change etapa1-catalog-landing: tipo e imágenes en el dominio, búsqueda en el
caso de uso y en `GET /api/v1/events`, y tipo en la API de gestión."""

import asyncio
from datetime import UTC, date, datetime, time

import pytest
from fakes import RepositorioEventosEnMemoria
from test_events_api import client
from test_events_api import contenedor as contenedor_publico
from test_events_api import evento as evento_publico
from test_owner_events_api import AHORA, CUERPO, ID_BORRADOR, OWNER, bearer, cliente, token_owner
from test_owner_events_api import contenedor as contenedor_gestion
from test_owner_events_api import evento as borrador

from catalog.application.errors import FiltroInvalido
from catalog.application.use_cases import ListarEventos, filtro_de_busqueda
from catalog.domain.errors import DatoInvalido, PublicacionInvalida
from catalog.domain.evento import MENSAJE_TIPO_OBLIGATORIO, DatosEdicionEvento, Evento, TipoEvento
from catalog.domain.repositories import FiltroEventos

# ---------------------------------------------------------------------------
# Dominio
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", ["eventos/jazz-tile.jpg", "eventos/a_b-1.png", "x.webp", "marca/hero.svg"])
def test_ruta_de_imagen_valida(ruta):
    assert evento_publico(imagen_tile=ruta, imagen_hero=ruta).imagen_tile == ruta


@pytest.mark.parametrize(
    "ruta",
    [
        "https://ejemplo.com/a.jpg",
        "//ejemplo.com/a.jpg",
        "data:image/png;base64,AAAA",
        "/etc/passwd",
        "/eventos/a.jpg",
        "eventos/../secreto.jpg",
        "..\\secreto.jpg",
        "eventos\\a.jpg",
        "eventos/a.exe",
        "eventos/A.JPG",
        "",
        "eventos/" + "a" * 200 + ".jpg",
    ],
)
@pytest.mark.parametrize("campo", ["imagen_hero", "imagen_tile"])
def test_ruta_de_imagen_invalida(ruta, campo):
    with pytest.raises(DatoInvalido) as exc:
        evento_publico(**{campo: ruta})
    assert exc.value.campo == campo


def test_tipo_se_convierte_a_la_enumeracion():
    assert evento_publico(tipo="jazz").tipo is TipoEvento.JAZZ
    assert evento_publico(tipo=None).tipo is None


@pytest.mark.parametrize("tipo", ["cumbia", "JAZZ", "", "electrónica"])
def test_tipo_fuera_de_la_lista(tipo):
    with pytest.raises(DatoInvalido) as exc:
        evento_publico(tipo=tipo)
    assert exc.value.campo == "tipo"


def test_lista_fija_de_tipos():
    assert [tipo.value for tipo in TipoEvento] == ["concierto", "jazz", "teatro", "electronica", "folk", "danza"]


def test_publicar_sin_tipo_falla_con_campo_tipo():
    sin_tipo = borrador(tipo=None)

    with pytest.raises(PublicacionInvalida) as exc:
        sin_tipo.publicar(ahora=AHORA)
    assert exc.value.campo == "tipo"
    assert exc.value.mensaje == MENSAJE_TIPO_OBLIGATORIO
    assert sin_tipo.publicado is False


def test_editar_cambia_el_tipo_y_rechaza_uno_invalido():
    evento = borrador(tipo=None)
    datos = DatosEdicionEvento(
        nombre="Peña",
        descripcion="Folklore",
        lugar="Club",
        direccion="Calle 1",
        fecha_inicio=date(2026, 12, 27),
        hora_inicio=time(18, 0),
        inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
        tipo="folk",
    )
    evento.editar_basico(datos)
    assert evento.tipo is TipoEvento.FOLK

    with pytest.raises(DatoInvalido):
        evento.editar_basico(DatosEdicionEvento(**{**datos.__dict__, "tipo": "cumbia"}))
    assert evento.tipo is TipoEvento.FOLK


def test_crear_borrador_con_tipo():
    creado = Evento.crear_borrador(
        nombre="Danza",
        descripcion="Gira",
        lugar="Teatro",
        direccion="Calle 2",
        fecha_inicio=date(2026, 12, 30),
        hora_inicio=time(20, 30),
        inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
        owner_id="o-1",
        tipo="danza",
    )
    assert creado.tipo is TipoEvento.DANZA
    assert creado.imagen_hero is None and creado.imagen_tile is None


# ---------------------------------------------------------------------------
# Caso de uso
# ---------------------------------------------------------------------------


def test_filtro_vacio_no_filtra():
    assert filtro_de_busqueda(None, None, None) is None
    assert filtro_de_busqueda("   ", None, None) is None


def test_filtro_normaliza_el_texto():
    assert filtro_de_busqueda("  jazz ", date(2026, 12, 1), None) == FiltroEventos("jazz", date(2026, 12, 1), None)


def test_filtro_rechaza_rango_invertido_y_texto_largo():
    with pytest.raises(FiltroInvalido) as exc:
        filtro_de_busqueda(None, date(2026, 12, 10), date(2026, 12, 5))
    assert exc.value.campo == "desde"
    with pytest.raises(FiltroInvalido) as exc:
        filtro_de_busqueda("a" * 101, None, None)
    assert exc.value.campo == "q"


def _catalogo():
    return RepositorioEventosEnMemoria(
        [
            evento_publico(id="e-1", nombre="Jazz bajo las estrellas", fecha_inicio=date(2026, 12, 5)),
            evento_publico(
                id="e-2", nombre="Una noche de comedia", lugar="Teatro Coliseo", fecha_inicio=date(2026, 12, 6)
            ),
            evento_publico(id="e-3", nombre="Festival de jazz", fecha_inicio=date(2026, 12, 10)),
            evento_publico(id="e-4", nombre="Jazz en borrador", fecha_inicio=date(2026, 12, 5), publicado=False),
        ]
    )


def test_listar_con_filtro_pasa_el_filtro_al_repositorio():
    repositorio = _catalogo()

    resultado = ListarEventos(repositorio)(texto="JAZZ", desde=date(2026, 12, 1), hasta=date(2026, 12, 31))

    assert [e.id for e in resultado.eventos] == ["e-1", "e-3"]
    assert resultado.total == 2
    assert repositorio.filtros == [FiltroEventos("JAZZ", date(2026, 12, 1), date(2026, 12, 31))]


def test_listar_sin_filtro_no_cambia_la_llamada():
    repositorio = _catalogo()

    ListarEventos(repositorio)(page=1, size=20)

    assert repositorio.filtros == [None]


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


async def test_busqueda_por_texto_en_nombre_o_lugar():
    async with client(contenedor_publico(_catalogo())) as c:
        por_nombre = await c.get("/api/v1/events", params={"q": "JAZZ"})
        por_lugar = await c.get("/api/v1/events", params={"q": "coliseo"})

    assert [e["id"] for e in por_nombre.json()["items"]] == ["e-1", "e-3"]
    assert por_nombre.json()["total"] == 2
    assert [e["id"] for e in por_lugar.json()["items"]] == ["e-2"]


async def test_busqueda_por_rango_inclusivo_y_paginacion():
    async with client(contenedor_publico(_catalogo())) as c:
        rango = await c.get("/api/v1/events", params={"desde": "2026-12-05", "hasta": "2026-12-06"})
        pagina = await c.get("/api/v1/events", params={"q": "jazz", "desde": "2026-12-01", "page": 2, "size": 1})

    assert [e["id"] for e in rango.json()["items"]] == ["e-1", "e-2"]
    assert [e["id"] for e in pagina.json()["items"]] == ["e-3"]
    assert pagina.json()["total"] == 2


async def test_busqueda_sin_resultados():
    async with client(contenedor_publico(_catalogo())) as c:
        respuesta = await c.get("/api/v1/events", params={"q": "cumbia"})

    assert respuesta.status_code == 200
    assert respuesta.json()["items"] == [] and respuesta.json()["total"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {"q": ""},
        {"q": "a" * 101},
        {"desde": "2026-13-01"},
        {"hasta": "mañana"},
        {"desde": "2026-12-10", "hasta": "2026-12-05"},
    ],
)
async def test_busqueda_invalida_da_422(params):
    repositorio = _catalogo()
    async with client(contenedor_publico(repositorio)) as c:
        respuesta = await c.get("/api/v1/events", params=params)

    assert respuesta.status_code == 422
    assert repositorio.llamadas == []


async def test_busqueda_repetida_y_simultanea_responde_lo_mismo():
    async with client(contenedor_publico(_catalogo())) as c:
        params = {"q": "jazz", "desde": "2026-12-01", "hasta": "2026-12-31"}
        respuestas = await asyncio.gather(*[c.get("/api/v1/events", params=params) for _ in range(5)])

    assert {r.status_code for r in respuestas} == {200}
    assert len({r.text for r in respuestas}) == 1


async def test_campos_nuevos_en_la_respuesta():
    con_datos = evento_publico(tipo="jazz", imagen_tile="eventos/jazz-tile.jpg")
    async with client(contenedor_publico(RepositorioEventosEnMemoria([con_datos]))) as c:
        item = (await c.get("/api/v1/events")).json()["items"][0]

    assert item["tipo"] == "jazz"
    assert item["imagen_hero"] is None
    assert item["imagen_tile"] == "eventos/jazz-tile.jpg"


def test_openapi_documenta_los_filtros():
    from fastapi.testclient import TestClient

    from catalog.presentation.api.app import create_app

    spec = TestClient(create_app(contenedor_publico(), run_lifespan=False)).get("/openapi.json").json()
    parametros = {p["name"]: p for p in spec["paths"]["/api/v1/events"]["get"]["parameters"]}
    assert {"q", "desde", "hasta"} <= set(parametros)
    esquema = spec["components"]["schemas"]["EventoOut"]["properties"]
    assert {"tipo", "imagen_hero", "imagen_tile"} <= set(esquema)


# ---------------------------------------------------------------------------
# API de gestión
# ---------------------------------------------------------------------------


async def test_alta_y_edicion_con_tipo():
    repositorio = RepositorioEventosEnMemoria()
    async with cliente(contenedor_gestion(repositorio)[1]) as c:
        alta = await c.post("/api/v1/owner/events", json={**CUERPO, "tipo": "teatro"}, headers=bearer(token_owner()))
        evento_id = alta.json()["id"]
        detalle = await c.get(f"/api/v1/owner/events/{evento_id}", headers=bearer(token_owner()))
        edicion = await c.put(
            f"/api/v1/owner/events/{evento_id}", json={**CUERPO, "tipo": "folk"}, headers=bearer(token_owner())
        )

    assert alta.status_code == 201 and alta.json()["tipo"] == "teatro"
    assert detalle.json()["tipo"] == "teatro"
    assert edicion.status_code == 200 and edicion.json()["tipo"] == "folk"
    assert "imagen_hero" not in detalle.json() and "imagen_tile" not in detalle.json()


async def test_alta_sin_tipo_queda_en_null():
    async with cliente(contenedor_gestion(RepositorioEventosEnMemoria())[1]) as c:
        alta = await c.post("/api/v1/owner/events", json=CUERPO, headers=bearer(token_owner()))

    assert alta.status_code == 201 and alta.json()["tipo"] is None


@pytest.mark.parametrize("extra", [{"tipo": "cumbia"}, {"imagen_hero": "eventos/a.jpg"}, {"imagen_tile": "x.jpg"}])
async def test_tipo_invalido_o_imagenes_dan_422(extra):
    repositorio = RepositorioEventosEnMemoria([borrador()])
    async with cliente(contenedor_gestion(repositorio)[1]) as c:
        alta = await c.post("/api/v1/owner/events", json={**CUERPO, **extra}, headers=bearer(token_owner()))
        edicion = await c.put(
            f"/api/v1/owner/events/{ID_BORRADOR}", json={**CUERPO, **extra}, headers=bearer(token_owner())
        )

    assert alta.status_code == 422 and edicion.status_code == 422
    assert repositorio.agregados == [] and repositorio.escrituras == []


async def test_edicion_repetida_con_el_mismo_tipo():
    repositorio = RepositorioEventosEnMemoria([borrador(tipo=None)])
    async with cliente(contenedor_gestion(repositorio)[1]) as c:
        respuestas = [
            await c.put(
                f"/api/v1/owner/events/{ID_BORRADOR}", json={**CUERPO, "tipo": "danza"}, headers=bearer(token_owner())
            )
            for _ in range(2)
        ]

    assert [r.status_code for r in respuestas] == [200, 200]
    assert respuestas[1].json()["tipo"] == "danza"


async def test_publicar_sin_tipo_da_409_con_campo_tipo():
    repositorio = RepositorioEventosEnMemoria([borrador(tipo=None)])
    async with cliente(contenedor_gestion(repositorio, reloj=lambda: AHORA)[1]) as c:
        respuesta = await c.post(f"/api/v1/owner/events/{ID_BORRADOR}/publish", headers=bearer(token_owner()))
        detalle = await c.get(f"/api/v1/owner/events/{ID_BORRADOR}", headers=bearer(token_owner()))

    assert respuesta.status_code == 409
    assert respuesta.json()["campo"] == "tipo"
    assert respuesta.json()["detail"] == MENSAJE_TIPO_OBLIGATORIO
    assert detalle.json()["estado"] == "borrador"
    assert detalle.json()["owner_id"] == OWNER
