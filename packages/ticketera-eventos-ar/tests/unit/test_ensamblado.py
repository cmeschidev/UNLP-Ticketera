"""Ensamblado: reproducible byte a byte, sin red, y sin escribir nada si una regla falla."""

import json
import socket

import pytest

from ticketera_eventos_ar.ensamblado import EnsambladoFallido, ensamblar, main
from ticketera_eventos_ar.instantaneas import InstantaneaInvalida

EVENTO = {
    "titulo": "Divididos en el Teatro Gran Rex",
    "descripcion": "Una noche de rock en la calle Corrientes.",
    "fecha": "2027-03-13",
    "hora": "21:00",
    "inicio_venta": "2027-02-01T10:00",
    "lugar": "teatro-gran-rex",
    "productora": "sur-produce",
    "genero": "musica/rock",
    "artistas": ["divididos"],
    "sectores": [
        {"nombre": "Platea", "clase": "platea", "numerado": True, "filas": 100, "precio": 45000},
        {"nombre": "Pullman", "clase": "general", "numerado": False, "cupo": 1500, "precio": 30000},
    ],
}


def escribir(carpeta, eventos=None):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "metadatos.json").write_text(
        json.dumps(
            {
                "version": "1.0.0",
                "semilla": 7,
                "ventana_desde": "2027-01-01",
                "ventana_hasta": "2027-12-31",
                "fecha_precios": "2026-12-01",
            }
        ),
        encoding="utf-8",
    )
    (carpeta / "generos.csv").write_text(
        "id,categoria,nombre,tipo_catalog\nmusica/rock,musica,rock,concierto\n", encoding="utf-8"
    )
    (carpeta / "lugares.csv").write_text(
        "id,nombre,direccion,ciudad,provincia,latitud,longitud,capacidad,capacidad_estimada,tipo_sala,fuente,referencia\n"
        "teatro-gran-rex,Teatro Gran Rex,Av. Corrientes 857,CABA,CABA,-34.6033,-58.3787,3300,0,teatro,real,"
        "https://www.wikidata.org/wiki/Q7691917\n",
        encoding="utf-8",
    )
    (carpeta / "artistas.csv").write_text(
        "id,nombre,origen,generos,fuente,referencia\n"
        "divididos,Divididos,Hurlingham,musica/rock,real,https://www.wikidata.org/wiki/Q3244088\n",
        encoding="utf-8",
    )
    (carpeta / "productoras.csv").write_text("id,nombre,perfil\nsur-produce,Sur Produce,Rock\n", encoding="utf-8")
    (carpeta / "personas.jsonl").write_text(
        json.dumps(
            {
                "nombre": "Lucía Ferraro",
                "email": "lucia@ejemplo.test",
                "ciudad": "La Plata",
                "provincia": "Buenos Aires",
                "generos": {"musica/rock": 0.8},
                "precio_min": 10000,
                "precio_max": 60000,
                "compras_por_anio": 4,
                "grupo": 2,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    lineas = [json.dumps(e, ensure_ascii=False) for e in (eventos if eventos is not None else [EVENTO])]
    (carpeta / "eventos.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return carpeta


def test_dos_ensamblados_dan_bytes_identicos(tmp_path):
    carpeta = escribir(tmp_path / "inst")
    ensamblar(carpeta, tmp_path / "a.sqlite")
    ensamblar(carpeta, tmp_path / "b.sqlite")
    assert (tmp_path / "a.sqlite").read_bytes() == (tmp_path / "b.sqlite").read_bytes()


def test_reensamblar_sobre_el_mismo_archivo_da_los_mismos_bytes(tmp_path):
    carpeta = escribir(tmp_path / "inst")
    salida = tmp_path / "d.sqlite"
    ensamblar(carpeta, salida)
    primero = salida.read_bytes()
    ensamblar(carpeta, salida)
    assert salida.read_bytes() == primero
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".eventos-ar-")] == []


def test_referencia_rota_falla_sin_escribir(tmp_path):
    carpeta = escribir(tmp_path / "inst", eventos=[{**EVENTO, "lugar": "luna-park"}])
    salida = tmp_path / "d.sqlite"
    with pytest.raises(EnsambladoFallido) as exc:
        ensamblar(carpeta, salida)
    assert any(e.registro == "evento e-0001" and "luna-park" in e.detalle for e in exc.value.errores)
    assert not salida.exists()


def test_sector_que_excede_el_lugar_falla_sin_escribir(tmp_path):
    sectores = [{"nombre": "Campo", "clase": "general", "numerado": False, "cupo": 9000, "precio": 20000}]
    carpeta = escribir(tmp_path / "inst", eventos=[{**EVENTO, "sectores": sectores}])
    salida = tmp_path / "d.sqlite"
    with pytest.raises(EnsambladoFallido) as exc:
        ensamblar(carpeta, salida)
    assert [(e.registro, e.regla) for e in exc.value.errores] == [("evento e-0001", "capacidad")]
    assert not salida.exists()


def test_un_error_no_pisa_el_archivo_anterior(tmp_path):
    salida = tmp_path / "d.sqlite"
    ensamblar(escribir(tmp_path / "ok"), salida)
    anterior = salida.read_bytes()
    with pytest.raises(EnsambladoFallido):
        ensamblar(escribir(tmp_path / "mal", eventos=[{**EVENTO, "genero": "musica/jazz"}]), salida)
    assert salida.read_bytes() == anterior


def test_ensamblado_sin_red(tmp_path, monkeypatch):
    def sin_red(*args, **kwargs):
        raise AssertionError("el ensamblado no debe abrir conexiones de red")

    monkeypatch.setattr(socket, "socket", sin_red)
    monkeypatch.setattr(socket, "create_connection", sin_red)
    carpeta = escribir(tmp_path / "inst")
    ensamblar(carpeta, tmp_path / "d.sqlite")
    assert (tmp_path / "d.sqlite").stat().st_size > 0


def test_instantanea_faltante(tmp_path):
    carpeta = escribir(tmp_path / "inst")
    (carpeta / "artistas.csv").unlink()
    with pytest.raises(InstantaneaInvalida, match="artistas.csv"):
        ensamblar(carpeta, tmp_path / "d.sqlite")


def test_cli_ok_y_con_errores(tmp_path, capsys):
    ok = escribir(tmp_path / "ok")
    assert main(["--instantaneas", str(ok), "--salida", str(tmp_path / "a.sqlite")]) == 0
    assert "1 eventos" in capsys.readouterr().out

    mal = escribir(tmp_path / "mal", eventos=[{**EVENTO, "artistas": ["nadie"]}])
    assert main(["--instantaneas", str(mal), "--salida", str(tmp_path / "b.sqlite")]) == 1
    err = capsys.readouterr().err
    assert "artista inexistente: nadie" in err and "no se escribió" in err
    assert not (tmp_path / "b.sqlite").exists()
