"""CLI `cargar-eventos`: validación previa, resumen y código de salida (contra los fakes HTTP)."""

import json
from datetime import datetime

import pytest
from fakes import ADMIN, CATALOG, IDENTITY, Fakes

from ticketera_eventos_ar.carga import cli
from ticketera_eventos_ar.carga.orquestador import Servicios
from ticketera_eventos_ar.modelo import ZONA

AHORA = datetime(2026, 12, 9, 15, 0, tzinfo=ZONA)


def servicios(f: Fakes, password=ADMIN[1]) -> Servicios:
    return Servicios(
        IDENTITY, CATALOG, ADMIN[0], password, transporte=f.transporte, dormir=f.reloj.dormir, reloj=f.reloj
    )


@pytest.mark.parametrize(
    ("args", "opcion"),
    [
        (["--eventos", "0"], "--eventos"),
        (["--eventos", "5", "--borradores", "120"], "--borradores"),
        (["--eventos", "5", "--borradores", "-1"], "--borradores"),
        (["--eventos", "5", "--factor-precios", "0"], "--factor-precios"),
        (["--eventos", "5", "--factor-precios", "abc"], "--factor-precios"),
        (["--eventos", "5", "--tope-numerados", "5"], "--tope-numerados"),
        (["--eventos", "5", "--concurrencia", "0"], "--concurrencia"),
        (["--eventos", "5", "--corrida", "C 1"], "--corrida"),
        (["--eventos", "5", "--dataset", "no-esta.sqlite"], "--dataset"),
        ([], "--eventos"),
        (["--eventos", "5", "--todos"], "--todos"),
    ],
)
def test_opciones_invalidas_fallan_sin_llamadas(args, opcion, tmp_path, capsys):
    f = Fakes()
    with pytest.raises(SystemExit) as exc:
        cli.main([*args, "--estado", str(tmp_path)], servicios=servicios(f), ahora=AHORA)
    assert exc.value.code == cli.OPCIONES_INVALIDAS
    assert opcion in capsys.readouterr().err
    assert f.llamadas == []


def test_carga_completa(tmp_path, capsys):
    f = Fakes()
    codigo = cli.main(
        ["--eventos", "10", "--borradores", "10", "--corrida", "c1", "--estado", str(tmp_path)],
        servicios=servicios(f),
        ahora=AHORA,
    )
    salida = capsys.readouterr().out
    assert codigo == cli.OK
    for linea in ("publicados: 9", "borradores: 1", "fallidos: 0", "salteados: 0", "owners creados:", "duración:"):
        assert linea in salida
    ruta = tmp_path / "corridas" / "c1.json"
    assert f"registro: {ruta}" in salida
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert datos["opciones"]["eventos"] == 10 and len(datos["eventos"]) == 10
    assert "password" not in salida and not (tmp_path / "corridas" / "c1.lock").exists()


def test_carga_con_fallas(tmp_path, capsys):
    f = Fakes()
    f.catalog_caido = True
    codigo = cli.main(
        ["--eventos", "3", "--corrida", "c1", "--estado", str(tmp_path)], servicios=servicios(f), ahora=AHORA
    )
    salida = capsys.readouterr().out
    assert codigo == cli.CON_FALLAS
    assert "fallidos: 3" in salida and "error de conexión" in salida


def test_admin_invalido(tmp_path, capsys):
    f = Fakes()
    codigo = cli.main(["--eventos", "3", "--estado", str(tmp_path)], servicios=servicios(f, "otra"), ahora=AHORA)
    assert codigo == cli.NO_SE_PUDO_EMPEZAR
    assert "credenciales inválidas" in capsys.readouterr().err
    assert not f.eventos


def test_corrida_en_uso(tmp_path, capsys):
    from ticketera_eventos_ar.carga.registro import Lock

    f = Fakes()
    with Lock(tmp_path, "c1"):
        codigo = cli.main(
            ["--eventos", "3", "--corrida", "c1", "--estado", str(tmp_path)], servicios=servicios(f), ahora=AHORA
        )
    assert codigo == cli.NO_SE_PUDO_EMPEZAR
    assert "en uso" in capsys.readouterr().err
    assert f.llamadas == []


def test_corrida_generada():
    assert cli.CORRIDA_VALIDA.match(cli.nueva_corrida(AHORA))
