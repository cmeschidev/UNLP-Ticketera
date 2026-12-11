"""Dominio de sectores y asientos: generación determinista, preview, límites y UUID5 de Sales."""

from decimal import Decimal
from uuid import UUID

import pytest

from catalog.domain.errors import DatoInvalido
from catalog.domain.sector import (
    ASIENTOS_POR_FILA_DEFECTO,
    ASIENTOS_POR_FILA_MAX,
    ASIENTOS_POR_FILA_MIN,
    CAPACIDAD_GENERAL_MAX,
    CAPACIDAD_NUMERADO_MAX,
    FILAS_PREVIEW,
    NAMESPACE_ASIENTOS,
    Asiento,
    Sector,
    generar_asientos,
    id_de_asiento,
    nombre_de_fila,
    preview_asientos,
)
from sales.domain import listado as sales_listado


def sector(**kwargs):
    datos = {
        "id": "s-1",
        "nombre": "Platea",
        "es_numerado": True,
        "capacidad": 100,
        "precio": Decimal("100.00"),
        "asientos_por_fila": 10,
    }
    datos.update(kwargs)
    return Sector(**datos)


# ---------------------------------------------------------------------------
# Compatibilidad exacta con `sales.domain.listado` (tarea 1.2 y 6.4).
# ---------------------------------------------------------------------------


def test_namespace_y_nombre_de_fila_coinciden_con_sales():
    assert NAMESPACE_ASIENTOS == sales_listado.NAMESPACE_ASIENTOS

    for indice in (0, 1, 25, 26, 27, 51, 52, 701, 702):
        assert nombre_de_fila(indice) == sales_listado.nombre_de_fila(indice)


def test_id_de_asiento_coincide_con_sales_para_todos_los_asientos():
    for capacidad in (1, 9, 10, 11, 25, 100, 101):
        propios = generar_asientos("sector-compat", capacidad, ASIENTOS_POR_FILA_DEFECTO)
        de_sales = sales_listado.asientos_generados("sector-compat", capacidad)

        assert [(a.id, a.fila, a.numero) for a in propios] == [
            (a.asiento_evento_id, a.fila, a.numero) for a in de_sales
        ]


@pytest.mark.parametrize("asientos_por_fila", [1, 5, 10, 25, 100])
@pytest.mark.parametrize("capacidad", [1, 17, 100, 263])
def test_layouts_variables_coinciden_con_sales(asientos_por_fila, capacidad):
    """Con el layout publicado, Catalog y Sales generan los mismos ids, filas y números."""
    propios = generar_asientos("sector-variable", capacidad, asientos_por_fila)
    de_sales = sales_listado.asientos_generados("sector-variable", capacidad, asientos_por_fila)

    assert [(a.id, a.fila, a.numero) for a in propios] == [(a.asiento_evento_id, a.fila, a.numero) for a in de_sales]


def test_generar_270_asientos_cruza_de_z_a_aa_y_coincide_con_sales():
    """270 asientos con 10 por fila: A..Z + AA completas, numeración reiniciada y UUID5 de Sales."""
    capacidad = 270
    propios = generar_asientos("sector-270", capacidad, ASIENTOS_POR_FILA_DEFECTO)
    de_sales = sales_listado.asientos_generados("sector-270", capacidad)

    assert len(propios) == capacidad

    filas = list(dict.fromkeys(asiento.fila for asiento in propios))
    assert filas == [nombre_de_fila(indice) for indice in range(27)]
    assert filas[:26] == [chr(ord("A") + indice) for indice in range(26)]
    assert filas[26] == "AA"

    numeros_por_fila = {fila: [] for fila in filas}
    for asiento in propios:
        numeros_por_fila[asiento.fila].append(asiento.numero)
    assert all(numeros == list(range(1, 11)) for numeros in numeros_por_fila.values())

    assert len({asiento.id for asiento in propios}) == capacidad
    assert len({(asiento.fila, asiento.numero) for asiento in propios}) == capacidad

    assert [(a.id, a.fila, a.numero) for a in propios] == [(a.asiento_evento_id, a.fila, a.numero) for a in de_sales]


def test_ids_conocidos_no_cambian():
    """Valores fijados: cambiarlos rompería el inventario ya emitido a Sales."""

    assert id_de_asiento("s-1", "A", 1) == "667f3e39-1766-51f6-8b3a-b601332c1aca"
    assert id_de_asiento("s-1", "A", 10) == "ccb7546c-2313-5c0f-8021-3971f699bc27"
    assert id_de_asiento("s-1", "B", 1) == "cfe7e74f-ccf3-5289-8360-3abac65f258e"
    assert UUID(id_de_asiento("sector-x", "AA", 3)).version == 5


def test_generar_asientos_es_puro_y_estable():
    primera = generar_asientos("s-1", 25, 10)
    segunda = generar_asientos("s-1", 25, 10)

    assert primera == segunda
    assert (primera[0].fila, primera[0].numero) == ("A", 1)
    assert (primera[9].fila, primera[9].numero) == ("A", 10)
    assert (primera[10].fila, primera[10].numero) == ("B", 1)
    assert (primera[-1].fila, primera[-1].numero) == ("C", 5)
    assert list(dict.fromkeys(asiento.fila for asiento in primera)) == ["A", "B", "C"]


def test_generar_asientos_con_capacidad_exacta_a_una_fila():
    asientos = generar_asientos("s-1", 10, 10)

    assert len(asientos) == 10
    assert {asiento.fila for asiento in asientos} == {"A"}
    assert [asiento.numero for asiento in asientos] == list(range(1, 11))


@pytest.mark.parametrize(
    "capacidad,asientos_por_fila",
    [(0, 10), (-1, 10), (True, 10), (10, 0), (10, ASIENTOS_POR_FILA_MAX + 1), (10, 1.5)],
)
def test_generar_asientos_rechaza_layout_invalido(capacidad, asientos_por_fila):
    with pytest.raises(ValueError):
        generar_asientos("s-1", capacidad, asientos_por_fila)


def test_preview_limita_filas_y_asientos_por_fila():
    preview = preview_asientos("s-1", 250, 10)

    assert len(preview.filas) == FILAS_PREVIEW
    assert [fila.fila for fila in preview.filas] == ["A", "B", "C"]
    assert all(len(fila.asientos) == 10 for fila in preview.filas)
    assert preview.cantidad_filas == 25
    assert preview.cantidad_asientos == 250
    assert preview.filas_adicionales == 22


def test_preview_muestra_la_ultima_fila_parcial():
    preview = preview_asientos("s-1", 25, 10)

    assert [len(fila.asientos) for fila in preview.filas] == [10, 10, 5]
    assert preview.filas_adicionales == 0


def test_preview_de_un_sector_general_no_existe():
    assert sector(es_numerado=False, asientos_por_fila=None).preview() is None


# ---------------------------------------------------------------------------
# Validaciones de `Sector`.
# ---------------------------------------------------------------------------


def test_sector_numerado_exige_un_layout_entre_uno_y_cien():
    for invalido in (None, 0, ASIENTOS_POR_FILA_MAX + 1, 10.0, True):
        with pytest.raises(DatoInvalido) as exc:
            sector(asientos_por_fila=invalido)
        assert exc.value.campo == "asientos_por_fila"

    for valido in (ASIENTOS_POR_FILA_MIN, ASIENTOS_POR_FILA_DEFECTO, ASIENTOS_POR_FILA_MAX):
        assert sector(asientos_por_fila=valido).asientos_por_fila == valido


def test_sector_general_no_admite_asientos_por_fila():
    with pytest.raises(DatoInvalido) as exc:
        sector(es_numerado=False, asientos_por_fila=10)

    assert exc.value.campo == "asientos_por_fila"


def test_limite_de_capacidad_segun_el_tipo():
    assert sector(capacidad=CAPACIDAD_NUMERADO_MAX).capacidad == CAPACIDAD_NUMERADO_MAX
    with pytest.raises(DatoInvalido) as exc:
        sector(capacidad=CAPACIDAD_NUMERADO_MAX + 1)
    assert exc.value.campo == "capacidad"

    general = sector(es_numerado=False, asientos_por_fila=None, capacidad=CAPACIDAD_GENERAL_MAX)
    assert general.capacidad == CAPACIDAD_GENERAL_MAX
    with pytest.raises(DatoInvalido):
        sector(es_numerado=False, asientos_por_fila=None, capacidad=CAPACIDAD_GENERAL_MAX + 1)


def test_sector_generico_genera_asientos_y_calcula_totales():
    numerado = sector(capacidad=25, asientos_por_fila=10)

    assert numerado.generar_asientos() == generar_asientos("s-1", 25, 10)
    assert numerado.cantidad_asientos == 25
    assert numerado.cantidad_filas == 3

    general = sector(es_numerado=False, asientos_por_fila=None, capacidad=500)
    assert general.generar_asientos() == ()
    assert general.cantidad_asientos == 0
    assert general.cantidad_filas == 0
    assert general.preview() is None


def test_asiento_valida_identidad_fila_y_numero():
    with pytest.raises(DatoInvalido) as exc:
        Asiento(id="   ", fila="A", numero=1)
    assert exc.value.campo == "id"

    with pytest.raises(DatoInvalido) as exc:
        Asiento(id="a-1", fila="", numero=1)
    assert exc.value.campo == "fila"

    with pytest.raises(DatoInvalido) as exc:
        Asiento(id="a-1", fila="A", numero=0)
    assert exc.value.campo == "numero"

    assert Asiento(id=" a-1 ", fila=" A ", numero=1).fila == "A"


@pytest.mark.parametrize("precio", [Decimal("NaN"), Decimal("Infinity"), Decimal("-0.01"), 100, 10.0])
def test_precio_debe_ser_decimal_finito_no_negativo(precio):
    with pytest.raises(DatoInvalido) as exc:
        sector(precio=precio)
    assert exc.value.campo == "precio"
