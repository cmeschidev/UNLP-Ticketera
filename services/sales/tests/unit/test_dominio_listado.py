"""Mapeo del listado de catalog con datos provisorios (etapa1-sales-eventos-catalog, tareas 1.1 y 1.2)."""

from datetime import UTC, datetime, timedelta

import pytest

from sales.domain.configuracion import DatosDescriptivos
from sales.domain.errores import ConfiguracionInvalida
from sales.domain.inventario import InventarioDeEvento
from sales.domain.listado import (
    ParametrosProvisorios,
    asientos_generados,
    configuracion_desde_listado,
    id_de_asiento,
    nombre_de_fila,
)
from sales.domain.valores import EstadoVenta, TipoSector

PROVISORIOS = ParametrosProvisorios(duracion=timedelta(hours=3), owner_id="owner-provisorio")


def item(**kw) -> dict:
    """Un evento como lo devuelve `GET /api/v1/events` (el `e-1` de la semilla de catalog)."""
    base = {
        "id": "e-1",
        "nombre": "Concierto de primavera",
        "fecha_inicio": "2026-12-15",
        "hora_inicio": "20:00:00",
        "lugar": "Teatro Argentino",
        "direccion": None,
        "inicio_venta": "2026-11-01T00:00:00Z",
        "precio_desde": "50.00",
        "sectores": [
            {"id": "s-1", "nombre": "Platea numerada", "es_numerado": True, "capacidad": 100, "precio": "100.00"},
            {"id": "s-2", "nombre": "Campo no numerado", "es_numerado": False, "capacidad": 200, "precio": "50.00"},
        ],
    }
    return {**base, **kw}


def test_fechas_del_evento():
    c = configuracion_desde_listado(item(), PROVISORIOS)
    assert c.inicia_en == datetime(2026, 12, 15, 23, 0, tzinfo=UTC)  # 20:00 en Argentina (UTC−3)
    assert c.finaliza_en == datetime(2026, 12, 16, 2, 0, tzinfo=UTC)
    assert (c.ventas.desde, c.ventas.hasta) == (datetime(2026, 11, 1, tzinfo=UTC), c.inicia_en)


def test_el_cierre_de_venta_es_fijo_una_hora_antes_del_inicio():
    c = configuracion_desde_listado(item(), PROVISORIOS)
    inv = InventarioDeEvento.desde_configuracion(c)

    # La ventana persistida sigue siendo [inicio_venta, inicio); el cierre efectivo lo deriva sales.
    assert c.ventas.hasta == c.inicia_en
    assert inv.cierra_venta_en == c.inicia_en - timedelta(hours=1)
    assert inv.a_la_venta(c.inicia_en - timedelta(hours=1, seconds=1))
    assert not inv.a_la_venta(c.inicia_en - timedelta(minutes=30))


def test_fin_real_del_evento_tiene_prioridad_sobre_la_duracion_provisoria():
    c = configuracion_desde_listado(item(fecha_fin="2026-12-16", hora_fin="01:30:00"), PROVISORIOS)

    assert c.finaliza_en == datetime(2026, 12, 16, 4, 30, tzinfo=UTC)  # 01:30 ART del día 16


def test_fin_real_anterior_al_inicio_es_invalido():
    with pytest.raises(ConfiguracionInvalida, match="no es posterior"):
        configuracion_desde_listado(item(fecha_fin="2026-12-15", hora_fin="19:59:59"), PROVISORIOS)


@pytest.mark.parametrize(
    "cambio",
    [{"fecha_fin": "2026-12-16"}, {"hora_fin": "01:30:00"}],
    ids=["solo-fecha", "solo-hora"],
)
def test_fin_a_medias_es_invalido(cambio):
    with pytest.raises(ConfiguracionInvalida, match="solo una parte del fin"):
        configuracion_desde_listado(item(**cambio), PROVISORIOS)


def test_estado_owner_y_sectores():
    c = configuracion_desde_listado(item(), PROVISORIOS)
    assert (c.evento_id, c.nombre, c.estado, c.owner_id) == (
        "e-1",
        "Concierto de primavera",
        EstadoVenta.HABILITADO,
        "owner-provisorio",
    )
    platea, campo = c.sectores
    assert (platea.sector_evento_id, platea.tipo, platea.capacidad, str(platea.precio)) == (
        "s-1",
        TipoSector.NUMERADO,
        100,
        "100.00",
    )
    assert len(platea.asientos) == 100
    assert (campo.tipo, campo.capacidad, campo.asientos) == (TipoSector.GENERAL, 200, ())


OWNER_DEMO = "00000000-0000-4000-8000-000000000101"


def test_owner_del_listado():
    """Con `owner_id` en el listado, sales lo usa y payments liquida al organizador real."""
    c = configuracion_desde_listado(item(owner_id=OWNER_DEMO, moneda="ARS"), PROVISORIOS)
    assert c.owner_id == OWNER_DEMO


@pytest.mark.parametrize("owner", [None, ""], ids=["null", "vacio"])
def test_owner_ausente_usa_el_provisorio(owner):
    assert configuracion_desde_listado(item(owner_id=owner), PROVISORIOS).owner_id == "owner-provisorio"


def test_owner_demasiado_largo_es_invalido():
    with pytest.raises(ConfiguracionInvalida, match="owner_id"):
        configuracion_desde_listado(item(owner_id="x" * 65), PROVISORIOS)


@pytest.mark.parametrize("moneda", ["USD", "ars", 1], ids=["usd", "minusculas", "numero"])
def test_moneda_distinta_de_ars_es_invalida(moneda):
    with pytest.raises(ConfiguracionInvalida, match="ARS"):
        configuracion_desde_listado(item(moneda=moneda), PROVISORIOS)


def test_sin_moneda_asume_ars():
    assert configuracion_desde_listado(item(), PROVISORIOS).evento_id == "e-1"


def test_duracion_provisoria_configurable():
    c = configuracion_desde_listado(item(), ParametrosProvisorios(timedelta(hours=5), "o"))
    assert c.finaliza_en - c.inicia_en == timedelta(hours=5)


@pytest.mark.parametrize(
    "cambio",
    [
        {"inicio_venta": "2026-12-16T00:00:00Z"},  # la venta empieza después del evento
        {"inicio_venta": "2026-11-01T00:00:00"},  # sin zona horaria
        {"fecha_inicio": "15/12/2026"},
        {"hora_inicio": None},
        {"id": "x" * 37},
        {"id": 1},
        {"nombre": "  "},
        {"sectores": None},
        {"sectores": [{"id": "s/1", "nombre": "A", "es_numerado": False, "capacidad": 1, "precio": "1"}]},
        {"sectores": [{"id": "s-1", "nombre": "A", "es_numerado": False, "capacidad": -1, "precio": "1"}]},
        {"sectores": [{"id": "s-1", "nombre": "A", "es_numerado": False, "capacidad": 1, "precio": "-1"}]},
        {"sectores": [{"id": "s-1", "nombre": "A", "es_numerado": "si", "capacidad": 1, "precio": "1"}]},
        {"sectores": [{"id": "s-1", "nombre": "A", "es_numerado": False, "capacidad": 1}]},
        {
            "sectores": [
                {
                    "id": "s-1",
                    "nombre": "A",
                    "es_numerado": True,
                    "capacidad": 1,
                    "precio": "1",
                    "asientos_por_fila": 0,
                }
            ]
        },
        {
            "sectores": [
                {
                    "id": "s-1",
                    "nombre": "A",
                    "es_numerado": True,
                    "capacidad": 1,
                    "precio": "1",
                    "asientos_por_fila": 101,
                }
            ]
        },
        {
            "sectores": [
                {
                    "id": "s-1",
                    "nombre": "A",
                    "es_numerado": True,
                    "capacidad": 1,
                    "precio": "1",
                    "asientos_por_fila": True,
                }
            ]
        },
        {
            "sectores": [
                {
                    "id": "s-1",
                    "nombre": "A",
                    "es_numerado": True,
                    "capacidad": 1,
                    "precio": "1",
                    "asientos_por_fila": "10",
                }
            ]
        },
        {
            "sectores": [
                {"id": "s-1", "nombre": "A", "es_numerado": False, "capacidad": 1, "precio": "1"},
                {"id": "s-1", "nombre": "B", "es_numerado": False, "capacidad": 1, "precio": "1"},
            ]
        },
    ],
)
def test_evento_invalido(cambio):
    with pytest.raises(ConfiguracionInvalida):
        configuracion_desde_listado(item(**cambio), PROVISORIOS)


def test_campo_faltante():
    datos = item()
    del datos["inicio_venta"]
    with pytest.raises(ConfiguracionInvalida):
        configuracion_desde_listado(datos, PROVISORIOS)


# --- 1.2 asientos generados ---------------------------------------------------------------------


def test_capacidad_25():
    asientos = asientos_generados("s-1", 25)
    assert [f"{a.fila}{a.numero}" for a in asientos] == (
        [f"A{n}" for n in range(1, 11)] + [f"B{n}" for n in range(1, 11)] + [f"C{n}" for n in range(1, 6)]
    )


def test_asientos_con_layout_configurable():
    asientos = asientos_generados("s-1", 12, 5)
    assert [f"{a.fila}{a.numero}" for a in asientos] == (
        [f"A{n}" for n in range(1, 6)] + [f"B{n}" for n in range(1, 6)] + ["C1", "C2"]
    )


def test_sector_numerado_usa_asientos_por_fila_del_listado():
    c = configuracion_desde_listado(
        item(
            sectores=[
                {
                    "id": "s-1",
                    "nombre": "A",
                    "es_numerado": True,
                    "capacidad": 12,
                    "precio": "1",
                    "asientos_por_fila": 5,
                }
            ]
        ),
        PROVISORIOS,
    )
    assert [f"{a.fila}{a.numero}" for a in c.sectores[0].asientos] == (
        [f"A{n}" for n in range(1, 6)] + [f"B{n}" for n in range(1, 6)] + ["C1", "C2"]
    )


def test_sector_numerado_sin_layout_usa_filas_de_10():
    platea = configuracion_desde_listado(item(), PROVISORIOS).sectores[0]
    assert (platea.asientos[9].fila, platea.asientos[9].numero) == ("A", 10)
    assert (platea.asientos[10].fila, platea.asientos[10].numero) == ("B", 1)


def test_sector_general_ignora_asientos_por_fila():
    c = configuracion_desde_listado(
        item(
            sectores=[
                {
                    "id": "s-1",
                    "nombre": "Campo",
                    "es_numerado": False,
                    "capacidad": 10,
                    "precio": "1",
                    "asientos_por_fila": 5,
                }
            ]
        ),
        PROVISORIOS,
    )
    assert c.sectores[0].asientos == ()


def test_capacidad_cero():
    assert asientos_generados("s-1", 0) == ()


def test_filas_despues_de_la_z():
    assert [nombre_de_fila(i) for i in (0, 25, 26, 27, 51, 52)] == ["A", "Z", "AA", "AB", "AZ", "BA"]
    asientos = asientos_generados("s-1", 265)
    assert (asientos[259].fila, asientos[259].numero) == ("Z", 10)
    assert (asientos[260].fila, asientos[260].numero, asientos[-1].numero) == ("AA", 1, 5)


def test_ids_de_asiento_estables_unicos_y_de_36_caracteres():
    uno, otro = asientos_generados("s-1", 30), asientos_generados("s-1", 30)
    assert [a.asiento_evento_id for a in uno] == [a.asiento_evento_id for a in otro]
    ids = {a.asiento_evento_id for a in uno} | {a.asiento_evento_id for a in asientos_generados("s-2", 30)}
    assert len(ids) == 60
    assert all(len(i) == 36 for i in ids)
    uuid_sector = "3f2b8c1e-9a4d-4e7b-8c2f-1d5e6a7b8c9d"
    assert len(id_de_asiento(uuid_sector, "AA", 10)) == 36


def test_mismo_listado_misma_configuracion():
    assert configuracion_desde_listado(item(), PROVISORIOS) == configuracion_desde_listado(item(), PROVISORIOS)


# --- datos descriptivos (etapa2-sales-mis-entradas-visual) ----------------------------------


def test_lugar_e_imagenes_del_listado():
    c = configuracion_desde_listado(
        item(imagen_hero="eventos/e1-hero.jpg", imagen_tile="eventos/e1-tile.webp"), PROVISORIOS
    )
    assert c.descriptivos == DatosDescriptivos("Teatro Argentino", "eventos/e1-hero.jpg", "eventos/e1-tile.webp")
    assert c.descriptivos.descartadas == ()


def test_sin_imagenes_quedan_nulas():
    assert configuracion_desde_listado(item(), PROVISORIOS).descriptivos == DatosDescriptivos("Teatro Argentino")


def test_sin_lugar_no_informa_los_descriptivos():
    """La consulta individual de un catalog anterior no trae `lugar`: sales conserva lo guardado."""
    sin_lugar = item()
    del sin_lugar["lugar"]
    assert configuracion_desde_listado(sin_lugar, PROVISORIOS).descriptivos is None


@pytest.mark.parametrize(
    "ruta",
    ["https://otro.sitio/x.png", "/eventos/x.jpg", "eventos/../x.jpg", "eventos/X.jpg", "eventos/x.gif", 7],
)
def test_ruta_invalida_queda_nula_sin_rechazar_el_evento(ruta):
    c = configuracion_desde_listado(item(imagen_hero=ruta, imagen_tile="eventos/ok.png"), PROVISORIOS)
    assert c.descriptivos == DatosDescriptivos("Teatro Argentino", None, "eventos/ok.png")
    assert c.descriptivos.descartadas == ("imagen_hero",)


@pytest.mark.parametrize("lugar", ["", "   ", None, 3])
def test_lugar_vacio_o_invalido_queda_nulo(lugar):
    assert configuracion_desde_listado(item(lugar=lugar), PROVISORIOS).descriptivos.lugar is None


def test_lugar_largo_se_recorta():
    assert len(configuracion_desde_listado(item(lugar="x" * 300), PROVISORIOS).descriptivos.lugar) == 200
