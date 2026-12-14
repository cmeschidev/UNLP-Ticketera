"""Reglas de calidad: un dataset válido no da errores y cada regla detecta su caso inválido."""

from dataclasses import replace
from datetime import date, datetime

import pytest
from fabrica import ARTISTA, EVENTO, GENERO, LUGAR, METADATOS, PERSONA, PLATEA, PRODUCTORA, PULLMAN, dataset

from ticketera_eventos_ar.calidad import validar
from ticketera_eventos_ar.modelo import ZONA, Sector


def reglas(ds):
    return {(e.registro, e.regla) for e in validar(ds)}


def con_evento(**cambios):
    return dataset(eventos=(replace(EVENTO, **cambios),))


def test_dataset_valido_no_tiene_errores():
    assert validar(dataset()) == []


def test_ids_repetidos():
    assert ("lugar teatro-gran-rex", "ids") in reglas(dataset(lugares=(LUGAR, LUGAR)))


def test_genero_con_tipo_invalido():
    ds = dataset(generos=(replace(GENERO, tipo_catalog="rock"),))
    assert ("genero musica/rock", "correspondencia") in reglas(ds)


def test_lugar_con_coordenadas_fuera_de_la_argentina():
    ds = dataset(lugares=(replace(LUGAR, latitud=40.4, longitud=-3.7),))
    assert ("lugar teatro-gran-rex", "lugares") in reglas(ds)


def test_lugar_con_tipo_de_sala_invalido():
    ds = dataset(lugares=(replace(LUGAR, tipo_sala="cine"),))
    assert ("lugar teatro-gran-rex", "lugares") in reglas(ds)


def test_artista_real_sin_referencia():
    ds = dataset(artistas=(replace(ARTISTA, referencia=""),))
    assert ("artista divididos", "fuente") in reglas(ds)


def test_productora_que_no_es_sintetica():
    ds = dataset(productoras=(replace(PRODUCTORA, fuente="real"),))
    assert ("productora sur-produce", "fuente") in reglas(ds)


def test_evento_con_lugar_inexistente():
    otro = replace(LUGAR, id="luna-park")
    assert ("evento e-0001", "referencias") in reglas(con_evento(lugar=otro))


def test_evento_sin_artistas_es_valido():
    # Las fiestas comunitarias pueden no tener artistas asociados (ajuste previo a la generación).
    assert validar(con_evento(artistas=())) == []


def test_lugar_sintetico_con_referencia_y_capacidad_estimada():
    sintetico = replace(LUGAR, fuente="sintetico", capacidad_estimada=True, referencia="semilla:fiesta-x")
    ds = dataset(lugares=(sintetico,), eventos=(replace(EVENTO, lugar=sintetico),))
    assert validar(ds) == []


def test_lugar_sintetico_sin_referencia_falla():
    sintetico = replace(LUGAR, fuente="sintetico", capacidad_estimada=True, referencia="")
    assert ("lugar teatro-gran-rex", "fuente") in reglas(dataset(lugares=(sintetico,)))


def test_lugar_sintetico_sin_marcar_estimacion_falla():
    sintetico = replace(LUGAR, fuente="sintetico", capacidad_estimada=False, referencia="semilla:fiesta-x")
    assert ("lugar teatro-gran-rex", "fuente") in reglas(dataset(lugares=(sintetico,)))


def test_persona_con_genero_inexistente():
    ds = dataset(personas=(replace(PERSONA, generos=(("musica/tango", 1.0),)),))
    assert ("persona p-001", "referencias") in reglas(ds)


def test_descripcion_demasiado_larga():
    errores = validar(con_evento(descripcion="x" * 1200))
    assert any(e.registro == "evento e-0001" and e.regla == "textos" and "1000" in e.detalle for e in errores)


def test_titulo_demasiado_largo():
    assert ("evento e-0001", "textos") in reglas(con_evento(titulo="x" * 201))


def test_sectores_que_exceden_el_lugar():
    grande = replace(PULLMAN, cupo=5000)
    errores = validar(con_evento(sectores=(PLATEA, grande)))
    assert any(e.regla == "capacidad" and "teatro-gran-rex" in e.detalle for e in errores)


def test_numerado_sin_filas_de_diez():
    raro = replace(PLATEA, asientos_por_fila=12)
    assert ("evento e-0001", "sectores") in reglas(con_evento(sectores=(raro,)))


def test_numerado_por_encima_del_maximo():
    enorme = replace(PLATEA, filas=1001)
    lugar = replace(LUGAR, capacidad=20000)
    ds = dataset(lugares=(lugar,), eventos=(replace(EVENTO, lugar=lugar, sectores=(enorme,)),))
    assert ("evento e-0001", "sectores") in reglas(ds)


def test_general_con_filas():
    raro = Sector(nombre="Campo", clase="general", es_numerado=False, precio=20000, cupo=100, filas=3)
    assert ("evento e-0001", "sectores") in reglas(con_evento(sectores=(raro,)))


def test_evento_sin_sectores():
    assert ("evento e-0001", "sectores") in reglas(con_evento(sectores=()))


def test_precio_que_no_es_multiplo_de_500():
    assert ("evento e-0001", "precios") in reglas(con_evento(sectores=(replace(PLATEA, precio=45100),)))


def test_vip_mas_barato_que_el_general():
    vip = Sector(nombre="VIP", clase="vip", es_numerado=False, precio=20000, cupo=100)
    assert ("evento e-0001", "precios") in reglas(con_evento(sectores=(PULLMAN, vip)))


def test_fecha_fuera_de_la_ventana():
    assert ("evento e-0001", "fechas") in reglas(con_evento(fecha=date(2028, 2, 1)))


def test_venta_posterior_al_evento():
    venta = datetime(2027, 3, 14, 10, 0, tzinfo=ZONA)
    assert ("evento e-0001", "fechas") in reglas(con_evento(inicio_venta=venta))


def test_ventana_invertida():
    ds = dataset(metadatos=replace(METADATOS, ventana_desde=date(2028, 1, 1)))
    assert ("metadatos", "fechas") in reglas(ds)


@pytest.mark.parametrize(
    "cambio",
    [
        {"email": "lucia@gmail.com"},
        {"precio_min": 70000},
        {"generos": ()},
        {"grupo": 0},
    ],
)
def test_persona_invalida(cambio):
    assert ("persona p-001", "personas") in reglas(dataset(personas=(replace(PERSONA, **cambio),)))
