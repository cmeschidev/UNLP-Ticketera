"""Etapas de resolución (lugares/artistas): reglas, reintentos, estado y CLI, todo sin red."""

import csv
import json

import httpx
import pytest

from ticketera_eventos_ar.construccion.artistas import main as main_artistas
from ticketera_eventos_ar.construccion.artistas import mapear_genero, resolver_artista
from ticketera_eventos_ar.construccion.lugares import IndiceSinca, resolver_lugar, variantes_nombre
from ticketera_eventos_ar.construccion.lugares import main as main_lugares
from ticketera_eventos_ar.construccion.resolucion import cargar_estado, elegir, procesar
from ticketera_eventos_ar.construccion.wikidata import ClienteWikidata, ResolucionFallida


def qid_claim(qid):
    return {"mainsnak": {"datavalue": {"type": "wikibase-entityid", "value": {"id": qid}}}}


def cantidad_claim(amount):
    return {"mainsnak": {"datavalue": {"type": "quantity", "value": {"amount": amount}}}}


def coords_claim(lat, lon):
    return {"mainsnak": {"datavalue": {"type": "globecoordinate", "value": {"latitude": lat, "longitude": lon}}}}


def entidad(qid, nombre_es, claims=None):
    return {
        "id": qid,
        "labels": {"es": {"value": nombre_es}, "en": {"value": nombre_es}},
        "claims": {prop: [c] for prop, c in (claims or {}).items()},
    }


GRAN_REX = entidad(
    "Q1",
    "Teatro Gran Rex",
    {
        "P17": qid_claim("Q414"),
        "P131": qid_claim("Q1486"),
        "P625": coords_claim(-34.6033, -58.3789),
        "P1083": cantidad_claim("+3262"),
        "P31": qid_claim("Q24354"),
    },
)
BUENOS_AIRES = entidad("Q1486", "Buenos Aires", {"P17": qid_claim("Q414"), "P131": qid_claim("Q414")})
ARGENTINA = entidad("Q414", "Argentina")
TEATRO = entidad("Q24354", "teatro")
MONUMENTAL_CHILE = entidad(
    "Q2",
    "Estadio Monumental",
    {"P17": qid_claim("Q298"), "P625": coords_claim(-33.5066, -70.6059), "P1083": cantidad_claim("+47000")},
)
LA_PLATA = entidad("Q44754", "Provincia de Buenos Aires", {"P131": qid_claim("Q414")})
CIUDAD_AZUL = entidad("Q3", "Ciudad Azul", {"P131": qid_claim("Q44754")})
CULTURAL = entidad(
    "Q4",
    "Espacio Cultural Azul",
    {"P17": qid_claim("Q414"), "P131": qid_claim("Q3"), "P625": coords_claim(-36.7, -59.8), "P31": qid_claim("Q999")},
)
CIUDAD_COPIA = entidad(
    "Q5",
    "Teatro Gran Rex",
    {"P17": qid_claim("Q414"), "P625": coords_claim(-34.6, -58.38)},
)
BANDA = entidad(
    "Q10",
    "Divididos",
    {"P31": qid_claim("Q5741069"), "P136": qid_claim("Q11366"), "P495": qid_claim("Q414")},
)
BANDA_COPIA = entidad("Q11", "Divididos", {"P136": qid_claim("Q11366")})
ALBUM_DIVIDIDOS = entidad("Q13", "Divididos", {"P31": qid_claim("Q14"), "P136": qid_claim("Q11366")})
ROCK_ALT = entidad("Q11366", "rock alternativo")
SIN_GENERO = entidad("Q12", "Artista Desconocido", {"P31": qid_claim("Q555")})

ENTIDADES = {
    e["id"]: e
    for e in [
        GRAN_REX,
        BUENOS_AIRES,
        ARGENTINA,
        TEATRO,
        MONUMENTAL_CHILE,
        LA_PLATA,
        CIUDAD_AZUL,
        CULTURAL,
        CIUDAD_COPIA,
        BANDA,
        BANDA_COPIA,
        ALBUM_DIVIDIDOS,
        ROCK_ALT,
        SIN_GENERO,
        entidad("Q999", "espacio cultural"),
        entidad("Q14", "álbum"),
        entidad("Q298", "Chile"),
        entidad("Q555", "humano"),
    ]
}

BUSQUEDAS = {
    "teatro gran rex": ["Q1"],
    "teatro opera": [],
    "teatro gran rex ambiguo": ["Q1", "Q5"],
    "estadio monumental": ["Q2"],
    "espacio cultural azul": ["Q4"],
    "divididos": ["Q10"],
    "divididos ambiguo": ["Q10", "Q11"],
    "divididos con album": ["Q10", "Q13"],
    "artista desconocido": ["Q12"],
    "lugar inexistente": [],
}


def transporte_respuestas(registro: list[dict] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if registro is not None:
            registro.append(dict(params))
        if params.get("action") == "wbsearchentities":
            hits = [
                {"id": qid, "label": ENTIDADES[qid]["labels"]["es"]["value"]}
                for qid in BUSQUEDAS.get(params.get("search", ""), [])
            ]
            return httpx.Response(200, json={"search": hits})
        ids = params.get("ids", "").split("|")
        return httpx.Response(200, json={"entities": {qid: ENTIDADES[qid] for qid in ids if qid in ENTIDADES}})

    return httpx.MockTransport(handler)


def cliente(registro=None, **kwargs) -> ClienteWikidata:
    return ClienteWikidata(transport=transporte_respuestas(registro), intervalo=0, **kwargs)


# ---------------------------------------------------------------------------
# Resolución de lugares
# ---------------------------------------------------------------------------


def test_lugar_resuelto_con_capacidad_real_y_tipo():
    resultado = resolver_lugar("teatro-gran-rex", cliente(), frecuencia=336)

    assert resultado["estado"] == "resuelto"
    assert resultado["nombre"] == "Teatro Gran Rex"
    assert resultado["ciudad"] == "Buenos Aires"
    assert resultado["provincia"] == "Ciudad Autónoma de Buenos Aires"
    assert (resultado["latitud"], resultado["longitud"]) == (-34.6033, -58.3789)
    assert resultado["capacidad"] == 3262
    assert resultado["capacidad_estimada"] == 0
    assert resultado["tipo_sala"] == "teatro"
    assert resultado["qid"] == "Q1"
    assert resultado["frecuencia"] == 336


def test_lugar_ambiguo_si_pasan_dos_candidatos():
    resultado = resolver_lugar("teatro-gran-rex-ambiguo", cliente(), frecuencia=2)

    assert resultado["estado"] == "ambiguo"
    assert "Q1" in resultado["motivo"] and "Q5" in resultado["motivo"]


def test_lugar_fuera_de_argentina_se_descarta():
    resultado = resolver_lugar("estadio-monumental", cliente(), frecuencia=3)

    assert resultado["estado"] == "descartado"
    assert "fuera de Argentina" in resultado["motivo"]


def test_lugar_no_encontrado():
    resultado = resolver_lugar("lugar-inexistente", cliente(), frecuencia=1)

    assert resultado["estado"] == "no_encontrado"


def test_lugar_con_capacidad_y_tipo_estimados():
    resultado = resolver_lugar("espacio-cultural-azul", cliente(), frecuencia=7)

    assert resultado["estado"] == "resuelto"
    assert resultado["ciudad"] == "Ciudad Azul"
    assert resultado["provincia"] == "Buenos Aires"
    assert resultado["capacidad_estimada"] == 1
    assert resultado["tipo_estimado"] == 1


# ---------------------------------------------------------------------------
# Resolución de artistas
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "etiqueta,esperado",
    [
        ("rock alternativo", "musica/rock"),
        ("hard rock", "musica/rock"),
        ("Música electrónica", "musica/electronica"),
        ("tango", "musica/tango"),
        ("hip hop", "musica/trap"),
        ("drama", None),
        ("drama televisivo", None),
        ("comedia cinematográfica", None),
        ("género desconocido", None),
    ],
)
def test_mapeo_de_generos(etiqueta, esperado):
    assert mapear_genero(etiqueta) == esperado


def test_artista_resuelto_con_genero_mapeable():
    resultado = resolver_artista("divididos", cliente(), frecuencia=26)

    assert resultado["estado"] == "resuelto"
    assert resultado["nombre"] == "Divididos"
    assert resultado["origen"] == "Argentina"
    assert resultado["generos"] == "musica/rock"
    assert resultado["generos_wikidata"] == "rock alternativo"
    assert resultado["qid"] == "Q10"


def test_artista_ambiguo_si_dos_tienen_genero():
    resultado = resolver_artista("divididos-ambiguo", cliente(), frecuencia=1)

    assert resultado["estado"] == "ambiguo"


def test_artista_album_con_genero_no_genera_ambiguedad():
    resultado = resolver_artista("divididos-con-album", cliente(), frecuencia=1)

    assert resultado["estado"] == "resuelto"
    assert resultado["qid"] == "Q10"


def test_artista_sin_genero_mapeable_se_descarta():
    resultado = resolver_artista("artista-desconocido", cliente(), frecuencia=1)

    assert resultado["estado"] == "sin_genero"


def test_artista_no_encontrado():
    assert resolver_artista("lugar-inexistente", cliente(), 1)["estado"] == "no_encontrado"


# ---------------------------------------------------------------------------
# Cliente: cortesía, reintentos y errores
# ---------------------------------------------------------------------------


def test_pide_a_la_ruta_api_php_sin_barra_final():
    rutas: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        rutas.append(request.url.path)
        return httpx.Response(200, json={"search": []})

    c = ClienteWikidata(transport=httpx.MockTransport(handler), intervalo=0, dormir=lambda s: None)
    c.buscar("x")
    assert rutas == ["/w/api.php"]


def test_reintenta_ante_429_hasta_responder():
    intentos = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        intentos["n"] += 1
        if intentos["n"] < 3:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"search": [{"id": "Q1", "label": "X"}]})

    c = ClienteWikidata(transport=httpx.MockTransport(handler), intervalo=0, dormir=lambda s: None)
    assert c.buscar("x") == [{"id": "Q1", "label": "X"}]
    assert intentos["n"] == 3


def test_falla_tras_agotar_los_reintentos():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    c = ClienteWikidata(transport=httpx.MockTransport(handler), intervalo=0, max_intentos=2, dormir=lambda s: None)
    with pytest.raises(ResolucionFallida, match="falló tras 2 intentos"):
        c.buscar("x")


def test_espacia_entre_consultas():
    ahora = {"t": 100.0}
    dormidas: list[float] = []

    def dormir(segundos: float) -> None:
        dormidas.append(segundos)
        ahora["t"] += segundos

    c = ClienteWikidata(transport=transporte_respuestas(), intervalo=1.0, reloj=lambda: ahora["t"], dormir=dormir)
    c.buscar("teatro gran rex")
    c.buscar("divididos")
    assert dormidas and all(s > 0 for s in dormidas)


# ---------------------------------------------------------------------------
# Estado reanudable y selección
# ---------------------------------------------------------------------------


def test_procesar_persiste_tras_cada_candidato_y_reanuda(tmp_path):
    ruta = tmp_path / "estado.json"
    procesados: list[str] = []

    def resolver(slug: str):
        procesados.append(slug)
        if slug == "b":
            raise ResolucionFallida("corte simulado")
        return {"slug": slug, "estado": "resuelto"}

    with pytest.raises(ResolucionFallida):
        procesar(["a", "b", "c"], resolver, ruta_estado=ruta, etapa="prueba")

    assert cargar_estado(ruta, "prueba") == {"a": {"slug": "a", "estado": "resuelto"}}

    procesar(["a", "b", "c"], lambda s: {"slug": s, "estado": "resuelto"}, ruta_estado=ruta, etapa="prueba")
    assert procesados == ["a", "b"]  # "a" no se volvió a resolver; "b" se reintentó en la corrida anterior


def test_elegir_mezcla_frecuentes_y_cola():
    from collections import Counter

    conteo = Counter({"a": 10, "b": 9, "c": 1, "d": 1, "e": 1, "f": 1})
    elegidos = elegir(conteo, limite=4, semilla=7)
    assert len(elegidos) == 4
    assert {"a", "b"} <= set(elegidos)  # la mitad frecuente
    assert elegir(conteo, limite=4, semilla=7) == elegidos  # reproducible
    assert set(elegir(conteo, limite=4, semilla=7, excluidos=["a", "b"])) == {"c", "d", "e", "f"}


def _pares_csv(tmp_path) -> tuple:
    from pathlib import Path

    entrada = tmp_path / "pares.csv"
    entrada.write_text(
        "artista,lugar,url_origen,sitemap,fuente,fecha_consulta\n"
        "divididos,teatro-gran-rex,https://www.ticketek.com.ar/divididos/teatro-gran-rex,"
        "sitemap-1.xml,sitemap-ticketek,2026-12-11\n",
        encoding="utf-8",
    )
    assert isinstance(entrada, Path)
    return entrada, tmp_path / "lugares.csv", tmp_path / "artistas.csv"


def test_cli_lugares_escribe_snapshot(tmp_path, capsys):
    entrada, salida, _ = _pares_csv(tmp_path)

    codigo = main_lugares(
        ["--entrada", str(entrada), "--salida", str(salida), "--intervalo", "0"],
        cliente=cliente(),
    )

    assert codigo == 0
    filas = list(csv.DictReader(salida.open(encoding="utf-8")))
    assert filas[0]["slug"] == "teatro-gran-rex"
    assert filas[0]["estado"] == "resuelto"
    assert "1 candidatos procesados" in capsys.readouterr().out


def test_cli_artistas_escribe_snapshot(tmp_path):
    entrada, _, salida = _pares_csv(tmp_path)

    codigo = main_artistas(
        ["--entrada", str(entrada), "--salida", str(salida), "--intervalo", "0"],
        cliente=cliente(),
    )

    assert codigo == 0
    filas = list(csv.DictReader(salida.open(encoding="utf-8")))
    assert filas[0]["slug"] == "divididos"
    assert filas[0]["generos"] == "musica/rock"
    estado = json.loads((tmp_path / "artistas-estado.json").read_text(encoding="utf-8"))
    assert estado["etapa"] == "artistas"
    assert "divididos" in estado["resultados"]


# ---------------------------------------------------------------------------
# SINCA primero, Wikidata como complemento (incremento B)
# ---------------------------------------------------------------------------


def fila_sinca(
    nombre, provincia_id="02", provincia="Ciudad Autónoma de Buenos Aires", lat=-34.6033, lon=-58.3789, capacidad="3262"
):
    return {
        "slug": variantes_nombre(nombre).__iter__().__next__(),
        "nombre": nombre,
        "direccion": "Av. Corrientes 857",
        "ciudad": "Buenos Aires",
        "provincia": provincia,
        "provincia_id": provincia_id,
        "departamento": "Buenos Aires",
        "latitud": str(lat),
        "longitud": str(lon),
        "capacidad": capacidad,
        "capacidad_estimada": "0",
        "tipo_sala": "teatro",
        "tipo_estimado": "0",
        "fuente": "sinca-salas-teatro",
        "referencia": "https://datos.cultura.gob.ar/dataset/espacios-culturales-argentina-sinca/archivo/x",
        "fecha_actualizacion": "2020",
        "recurso": "teatro",
    }


def test_variantes_sin_genericos_iniciales():
    assert variantes_nombre("Teatro Gran Rex") == {"teatro-gran-rex", "gran-rex"}
    assert variantes_nombre("gran-rex") == {"gran-rex"}


def test_sinca_resuelve_por_variante_sin_consultar_wikidata():
    registro: list[dict] = []
    indice = IndiceSinca([fila_sinca("Gran Rex")])

    resultado = resolver_lugar("teatro-gran-rex", cliente(registro), 336, indice)

    assert resultado["estado"] == "resuelto"
    assert resultado["fuente"] == "sinca-teatro"
    assert resultado["capacidad"] == "3262"
    assert resultado["capacidad_fuente"] == "sinca"
    assert registro == []  # el SINCA alcanzó: cero consultas externas


def test_sinca_no_reemplaza_capacidad_oficial():
    registro: list[dict] = []
    indice = IndiceSinca([fila_sinca("Gran Rex", capacidad="100")])

    resultado = resolver_lugar("teatro-gran-rex", cliente(registro), 1, indice)

    assert resultado["capacidad"] == "100"
    assert registro == []


def test_sinca_sin_capacidad_se_enriquece_con_wikidata():
    indice = IndiceSinca([fila_sinca("Gran Rex", capacidad="")])

    resultado = resolver_lugar("teatro-gran-rex", cliente(), 1, indice)

    assert resultado["estado"] == "resuelto"
    assert resultado["capacidad"] == 3262
    assert resultado["capacidad_fuente"] == "wikidata"
    assert resultado["qid"] == "Q1"
    assert resultado["fuente"] == "sinca-teatro"


def test_sinca_multiple_provincias_es_ambiguo_sin_desempate():
    indice = IndiceSinca(
        [
            fila_sinca("Teatro Ópera", provincia_id="02"),
            fila_sinca("Teatro Ópera", provincia_id="06", provincia="Buenos Aires", lat=-34.8, lon=-58.4),
        ]
    )

    resultado = resolver_lugar("teatro-opera", cliente(), 1, indice)

    assert resultado["estado"] == "ambiguo"
    assert "sinca:" in resultado["motivo"]


def test_sinca_multiple_desempata_wikidata_por_coordenadas():
    indice = IndiceSinca(
        [
            fila_sinca("Gran Rex", capacidad=""),
            fila_sinca("Gran Rex", provincia_id="82", provincia="Santa Fe", lat=-32.9, lon=-60.7, capacidad="50"),
        ]
    )

    resultado = resolver_lugar("teatro-gran-rex", cliente(), 1, indice)

    assert resultado["estado"] == "resuelto"
    assert resultado["provincia"] == "Ciudad Autónoma de Buenos Aires"
    assert resultado["qid"] == "Q1"


def test_sin_sinca_cae_a_wikidata_como_antes():
    resultado = resolver_lugar("teatro-gran-rex", cliente(), 1, IndiceSinca([]))

    assert resultado["estado"] == "resuelto"
    assert resultado["fuente"] == "wikidata"
