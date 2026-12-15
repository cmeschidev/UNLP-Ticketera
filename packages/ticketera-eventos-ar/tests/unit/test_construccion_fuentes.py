"""Fuentes nacionales: descarga fijada por recurso y normalización sin inventar datos (sin red)."""

import csv
import hashlib
import json

import httpx

from ticketera_eventos_ar.construccion.fuentes_nacionales import (
    RECURSOS,
    _provincia,
    main,
    normalizar_fiestas,
    normalizar_lugares,
)

TEATRO = (
    b"cod_loc,id_prov,provincia,departamento,localidad,nombre,domicilio,latitud,longitud,capacidad,ano_actualizacion\n"
    b"1,02,CABA,Buenos Aires,Buenos Aires,Teatro Gran Rex,Av. Corrientes 857,-34.6033,-58.3789,3262,2020\n"
    b"2,02,CABA,Buenos Aires,Buenos Aires,Sala Sin Capacidad,Calle 1,-34.60,-58.40,0,2017\n"
    b"3,02,CABA,Buenos Aires,Buenos Aires,Sin Coordenadas,Calle 2,, ,100,2020\n"
)

# En latin-1 a propósito: la normalización debe decodificarlo sin romper los acentos.
CENTROS = (
    "Cod_Loc,ID_PROV,Provincia,Departamento,Localidad,Nombre,Domicilio,Latitud,Longitud,Capacidad,Actualizacion\n"
    "1,02,CABA,Buenos Aires,Buenos Aires,Teatro Gran Rex,Otra calle 9,-34.6033,-58.3789,9999,2021\n"
    "2,82,Santa Fe,Rosario,Rosario,Peña Cultural Girard,Italia 123,-32.95,-60.67,,2020\n"
).encode("latin-1")

CASAS = (
    "cod_loc,id_provincia,provincia,departamento,localidad,nombre,domicilio,latitud,longitud,capacidad,ano_actualizacion\n"
    "1,82,Santa Fe,Rosario,Rosario,Casa del Bicentenario,Vélez 55,-32.94,-60.66,120,2021\n"
).encode()

FIESTAS = (
    "cod_prov,Provincia ,Departamento,Localidad/Paraje,Nombre,Latitud,Longitud,Categoria,Temática_principal,"
    "Temática_secundaria,Mes de realización,Duracion (días),Cantidad aprox de asistentes,Periodicidad,Tipo_Entrada\n"
    "82,Santa Fe,Rosario,Rosario,Fiesta del Mate,-32.95,-60.67,Fiesta y/o festival,Gastronómica,,Febrero,3,2.500,Anual,Paga\n"
    "82,Santa Fe,Rosario,Rosario,Fiesta del Mate,-32.95,-60.67,Fiesta y/o festival,Gastronómica,,Febrero,3,2.500,Anual,Paga\n"
    "02,CABA,Buenos Aires,Buenos Aires,,-34.60,-58.40,Aniversario,,,,,,,,\n"
).encode()

CRUDOS = {"teatro": TEATRO, "centros": CENTROS, "casas": CASAS, "fiestas": FIESTAS}
MODIFICADO = "2023-06-23T16:54:37.798269"


def paquete(slug: str) -> dict:
    recursos = [
        {
            "id": r.recurso_id,
            "name": f"Recurso {r.clave}",
            "url": f"https://datos.cultura.gob.ar/descarga/{r.clave}.csv",
            "modified": MODIFICADO,
            "size": len(CRUDOS[r.clave]),
        }
        for r in RECURSOS.values()
        if r.paquete == slug
    ]
    return {"success": True, "result": {"name": slug, "license_id": "CC-BY-4.0", "resources": recursos}}


def transporte(fallar_en: str | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == fallar_en:
            return httpx.Response(503, text="caído")
        if "package_show" in url:
            slug = url.rsplit("id=", 1)[-1]
            return httpx.Response(200, json=paquete(slug))
        for clave, crudo in CRUDOS.items():
            if url.endswith(f"/{clave}.csv"):
                return httpx.Response(200, content=crudo)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def rutas(tmp_path) -> list[str]:
    return [
        "--carpeta-cruda",
        str(tmp_path / "crudo"),
        "--metadatos",
        str(tmp_path / "metadatos.json"),
        "--salida-lugares",
        str(tmp_path / "lugares-fuentes.csv"),
        "--salida-fiestas",
        str(tmp_path / "fiestas.csv"),
        "--fecha",
        "2026-12-11",
    ]


def test_codigos_sinca_14_a_26_segun_texto_y_coordenadas():
    # En los archivos del SINCA, 14=Córdoba, 18=Corrientes, 22=Chaco, 26=Chubut.
    assert _provincia({"id_prov": "14"}) == ("14", "Córdoba")
    assert _provincia({"cod_prov": "18"}) == ("18", "Corrientes")
    assert _provincia({"id_provincia": "22"}) == ("22", "Chaco")
    assert _provincia({"id_prov": "26"}) == ("26", "Chubut")


def test_normaliza_lugares_sin_inventar_capacidad():
    lugares, informes = normalizar_lugares({"teatro": TEATRO, "centros": CENTROS, "casas": CASAS})

    por_slug = {r["slug"]: r for r in lugares}
    assert por_slug["teatro-gran-rex"]["capacidad"] == 3262
    assert por_slug["teatro-gran-rex"]["provincia"] == "Ciudad Autónoma de Buenos Aires"  # por INDEC, no por el texto
    assert por_slug["sala-sin-capacidad"]["capacidad"] == ""  # 0 en el crudo -> vacío, no estimado
    assert por_slug["sala-sin-capacidad"]["capacidad_estimada"] == 0
    assert por_slug["pena-cultural-girard"]["nombre"] == "Peña Cultural Girard"  # latin-1 decodificado
    assert por_slug["pena-cultural-girard"]["provincia"] == "Santa Fe"
    assert por_slug["casa-del-bicentenario"]["capacidad"] == 120
    assert informes["teatro"].descartes["coordenadas_invalidas"] == 1
    assert informes["centros"].duplicados == 1  # el Gran Rex del centro duplica al de salas


def test_fiestas_preserva_asistentes_sin_convertirlos_en_capacidad():
    fiestas, informe = normalizar_fiestas(FIESTAS, fecha_actualizacion="2023-06-23")

    assert len(fiestas) == 1
    assert fiestas[0]["asistentes_aprox"] == 2500
    assert "capacidad" not in fiestas[0]
    assert fiestas[0]["provincia"] == "Santa Fe"
    assert fiestas[0]["localidad"] == "Rosario"
    assert fiestas[0]["mes_realizacion"] == "Febrero"
    assert informe.duplicados == 1
    assert informe.descartes["sin_nombre"] == 1


def test_cli_descarga_preserva_crudos_y_metadatos(tmp_path, capsys):
    codigo = main(rutas(tmp_path), transport=transporte())

    assert codigo == 0
    crudo = (tmp_path / "crudo" / "teatro.csv").read_bytes()
    assert crudo == TEATRO  # byte a byte, tal como vino
    metadatos = json.loads((tmp_path / "metadatos.json").read_text(encoding="utf-8"))
    assert metadatos["recursos"]["teatro"]["sha256"] == hashlib.sha256(TEATRO).hexdigest()
    assert metadatos["recursos"]["fiestas"]["paquete"] == "agentes-culturales-argentina"
    assert "CC-BY-4.0" in metadatos["atribucion"]

    lugares = list(csv.DictReader((tmp_path / "lugares-fuentes.csv").open(encoding="utf-8")))
    assert {r["slug"] for r in lugares} == {
        "teatro-gran-rex",
        "sala-sin-capacidad",
        "pena-cultural-girard",
        "casa-del-bicentenario",
    }
    fiestas = list(csv.DictReader((tmp_path / "fiestas.csv").open(encoding="utf-8")))
    assert len(fiestas) == 1 and fiestas[0]["asistentes_aprox"] == "2500"
    assert "teatro: 3 filas" in capsys.readouterr().out


def test_cli_sin_descargar_regenera_desde_los_crudos(tmp_path):
    assert main(rutas(tmp_path), transport=transporte()) == 0
    (tmp_path / "lugares-fuentes.csv").unlink()

    assert main(["--sin-descargar", *rutas(tmp_path)]) == 0
    assert (tmp_path / "lugares-fuentes.csv").exists()


def test_cli_por_recurso_refresca_solo_ese_crudo(tmp_path):
    assert main(rutas(tmp_path), transport=transporte()) == 0
    antes = (tmp_path / "crudo" / "teatro.csv").read_bytes()

    def transporte_vacio(request: httpx.Request) -> httpx.Response:
        if "package_show" in str(request.url):
            return httpx.Response(200, json=paquete("agentes-culturales-argentina"))
        return httpx.Response(200, content=b"cod_prov,Nombre,Latitud,Longitud\n")

    assert main(["--recurso", "fiestas", *rutas(tmp_path)], transport=httpx.MockTransport(transporte_vacio)) == 0
    assert (tmp_path / "crudo" / "teatro.csv").read_bytes() == antes


def test_cli_con_error_de_descarga_no_regenera(tmp_path, capsys):
    salidas = tmp_path / "lugares-fuentes.csv"
    salidas.write_text("anterior\n", encoding="utf-8")

    codigo = main(rutas(tmp_path), transport=transporte(fallar_en="https://datos.cultura.gob.ar/descarga/centros.csv"))

    assert codigo == 1
    assert salidas.read_text(encoding="utf-8") == "anterior\n"
    assert "error:" in capsys.readouterr().err
