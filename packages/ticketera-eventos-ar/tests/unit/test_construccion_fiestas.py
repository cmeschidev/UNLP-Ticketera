"""Semillas de fiestas: mapeo de temáticas, flags histórico/sintético y CLI, sin red."""

import csv

import pytest

from ticketera_eventos_ar.construccion.fiestas import (
    artistas_requeridos,
    asignar_mes,
    capacidad_sintetica,
    main,
    mapear_tematica,
    mes_numero,
    procesar,
)


def fila_sinca(**cambios):
    fila = {
        "slug": "fiesta-del-mate",
        "nombre": "Fiesta del Mate",
        "categoria": "Fiesta y/o festival",
        "tematica_principal": "Folclórico",
        "tematica_secundaria": "s/d",
        "provincia": "Santa Fe",
        "provincia_id": "82",
        "departamento": "Rosario",
        "localidad": "Rosario",
        "latitud": "-32.95",
        "longitud": "-60.67",
        "mes_realizacion": "Febrero",
        "duracion_dias": "3",
        "periodicidad": "Anual",
        "asistentes_aprox": "2500",
        "anio_primera_edicion": "1990",
        "ultimo_anio_realizacion": "2023",
        "fuente": "sinca-fiestas-festivales",
        "referencia": "https://datos.cultura.gob.ar/dataset/agentes-culturales-argentina/archivo/d948730c",
        "fecha_actualizacion": "2023-06-23",
    }
    fila.update(cambios)
    return fila


@pytest.mark.parametrize(
    "categoria,principal,secundaria,esperado",
    [
        ("Fiesta y/o festival", "Folclórico", "s/d", ("musica/folklore", "tematica-folclorica")),
        ("Fiesta y/o festival", "Religiosa / de Culto", "Folclórico", ("musica/folklore", "tematica-folclorica")),
        ("Carnaval", "Otra", "s/d", ("fiesta/carnaval", "categoria-carnaval")),
        ("Fiesta y/o festival", "Expresiones del carnaval", "s/d", ("fiesta/carnaval", "categoria-carnaval")),
        ("Fiesta y/o festival", "Tradicionales", "s/d", ("fiesta/tradicional", "tematica-tradicional")),
        (
            "Fiesta y/o festival",
            "Pueblos Indígenas/Originarios",
            "s/d",
            ("fiesta/originarios", "tematica-pueblos-originarios"),
        ),
        ("Fiesta y/o festival", "Religiosa / de Culto", "s/d", ("fiesta/patronal", "tematica-religiosa")),
        ("Aniversario", "Cívico / Histórica", "s/d", ("cultura/aniversario", "tematica-civica")),
        ("Fiesta y/o festival", "Gastronómica", "s/d", ("cultura/gastronomica", "tematica-gastronomica")),
        ("Fiesta y/o festival", "Productiva", "s/d", ("cultura/productiva", "tematica-productiva")),
        ("Fiesta y/o festival", "Artística", "s/d", ("cultura/artistica", "tematica-artistica")),
        ("Fiesta y/o festival", "s/d", "s/d", ("cultura/general", "reserva-general")),
    ],
)
def test_mapeo_de_tematicas(categoria, principal, secundaria, esperado):
    assert mapear_tematica(categoria, principal, secundaria) == esperado


@pytest.mark.parametrize(
    "principal,categoria,esperado",
    [
        ("Religiosa / de Culto", "Fiesta y/o festival", "no"),
        ("Gastronómica", "Fiesta y/o festival", "no"),
        ("s/d", "Fiesta y/o festival", "no"),
        ("Folclórico", "Fiesta y/o festival", "opcional"),
        ("Artística", "Fiesta y/o festival", "opcional"),
        ("Otra", "Carnaval", "opcional"),
    ],
)
def test_artistas_requeridos_segun_naturaleza(principal, categoria, esperado):
    assert artistas_requeridos(principal, categoria) == esperado


@pytest.mark.parametrize(
    "texto,esperado",
    [("Febrero", 2), ("febrero", 2), ("FEBRERO", 2), ("s/d", None), ("", None)],
)
def test_mes_numero(texto, esperado):
    assert mes_numero(texto) == esperado


def test_procesar_separa_historico_de_lo_por_generar():
    semillas, informe = procesar(
        [
            fila_sinca(),
            fila_sinca(slug="fiesta-patronal", nombre="Fiesta Patronal", tematica_principal="Religiosa / de Culto"),
            fila_sinca(slug="fiesta-sin-mes", nombre="Fiesta Sin Mes", mes_realizacion="s/d"),
        ]
    )

    por_slug = {s["slug"]: s for s in semillas}
    mate = por_slug["fiesta-del-mate"]
    assert mate["utilizable"] == 1
    assert mate["genero_asignado"] == "musica/folklore"
    assert mate["tematica_principal"] == "Folclórico"  # la clasificación original se conserva
    assert mate["asistentes_aprox_historico"] == "2500"
    assert "capacidad" not in mate  # los asistentes históricos jamás son capacidad
    assert "fecha" in mate["campos_por_generar"] and "sectores" in mate["campos_por_generar"]
    assert mate["fuente"] == "sinca-fiestas-festivales"

    patronal = por_slug["fiesta-patronal"]
    assert patronal["genero_asignado"] == "fiesta/patronal"
    assert patronal["artistas_requeridos"] == "no"

    sin_mes = por_slug["fiesta-sin-mes"]
    assert sin_mes["mes_fuente"] == "generado-semilla"
    assert 1 <= int(sin_mes["mes_numero"]) <= 12

    assert informe["total"] == 3
    assert informe["utilizables"] == 3
    assert informe["con_mes_real"] == 2
    assert informe["mes_generado"] == 1


def test_asignar_mes_es_reproducible_y_acotado_para_carnaval():
    assert asignar_mes("fiesta-x", "Fiesta y/o festival") == asignar_mes("fiesta-x", "Fiesta y/o festival")
    assert asignar_mes("fiesta-x", "Carnaval") in (2, 3)
    meses = {asignar_mes(f"fiesta-{n}", "Fiesta y/o festival") for n in range(200)}
    assert len(meses) >= 4  # ponderada: no devuelve siempre el mismo mes


@pytest.mark.parametrize(
    "asistentes,tipo,esperado",
    [
        (10_000, "aire_libre", (2_500, "asistentes-historicos-x0.25")),
        (880_000, "aire_libre", (20_000, "asistentes-historicos-x0.25")),  # tope máximo
        (100, "teatro", (200, "asistentes-historicos-x0.25")),  # piso mínimo
        (None, "aire_libre", (4_000, "default-aire_libre")),
        (None, "teatro", (800, "default-teatro")),
    ],
)
def test_capacidad_sintetica_acotada_y_trazable(asistentes, tipo, esperado):
    assert capacidad_sintetica(asistentes, tipo) == esperado


def test_cli_escribe_semillas(tmp_path, capsys):
    entrada = tmp_path / "fiestas.csv"
    slugs = fila_sinca()
    campos = list(slugs.keys())
    with entrada.open("w", encoding="utf-8", newline="") as archivo:
        writer = csv.DictWriter(archivo, fieldnames=campos)
        writer.writeheader()
        writer.writerow(slugs)
    salida = tmp_path / "semillas-fiestas.csv"

    codigo = main(["--entrada", str(entrada), "--salida", str(salida)])

    assert codigo == 0
    filas = list(csv.DictReader(salida.open(encoding="utf-8")))
    assert filas[0]["utilizable"] == "1"
    assert filas[0]["mes_numero"] == "2"
    assert "1 utilizables" in capsys.readouterr().out
