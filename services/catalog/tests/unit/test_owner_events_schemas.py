"""Tests unitarios de los DTOs de gestión (tarea 4.1)."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from pydantic import ValidationError

from catalog.application.use_cases import ResultadoListado
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector
from catalog.presentation.api.schemas import (
    EventoGestionIn,
    EventoGestionOut,
    PaginaEventosPropios,
    SectorGestionOut,
)

CUERPO = {
    "nombre": "Concierto de primavera",
    "descripcion": "Una descripción",
    "lugar": "Teatro Argentino",
    "direccion": "Av. Colón 1234",
    "fecha_inicio": "2026-12-15",
    "hora_inicio": "20:00:00",
    "inicio_venta": "2026-11-01T00:00:00Z",
}


def test_evento_gestion_in_acepta_solo_campos_editables():
    datos = EventoGestionIn.model_validate(CUERPO)

    assert datos.a_datos().nombre == "Concierto de primavera"
    assert datos.a_datos().inicio_venta == datetime(2026, 11, 1, tzinfo=UTC)
    assert set(datos.model_dump()) == set(CUERPO) | {"tipo", "sectores", "fecha_fin", "hora_fin", "ciudad", "provincia"}


@pytest.mark.parametrize("campo", ["owner_id", "publicado", "estado", "id"])
def test_evento_gestion_in_rechaza_campos_internos(campo):
    with pytest.raises(ValidationError):
        EventoGestionIn.model_validate({**CUERPO, campo: "inyectado"})


def test_evento_gestion_in_convierte_el_fin_opcional():
    datos = EventoGestionIn.model_validate({**CUERPO, "fecha_fin": "2026-12-16", "hora_fin": "01:30:00"})

    assert datos.a_datos().fecha_fin == date(2026, 12, 16)
    assert datos.a_datos().hora_fin == time(1, 30)
    assert EventoGestionIn.model_validate(CUERPO).a_datos().fecha_fin is None


def test_evento_gestion_in_distingue_fin_omitido_del_enviado_en_null():
    omitido = EventoGestionIn.model_validate(CUERPO)
    en_null = EventoGestionIn.model_validate({**CUERPO, "fecha_fin": None, "hora_fin": None})
    con_fin = EventoGestionIn.model_validate({**CUERPO, "fecha_fin": "2026-12-16", "hora_fin": "01:30:00"})

    assert omitido.incluye_fin() is False
    assert en_null.incluye_fin() is True
    assert con_fin.incluye_fin() is True


def test_evento_gestion_out_expone_el_fin_cuando_existe():
    sin_fin = EventoGestionOut.de(evento())
    con_fin = EventoGestionOut.de(evento(fecha_fin=date(2026, 12, 16), hora_fin=time(1, 30)))

    assert (sin_fin.fecha_fin, sin_fin.hora_fin) == (None, None)
    assert (con_fin.fecha_fin, con_fin.hora_fin) == (date(2026, 12, 16), time(1, 30))


def test_evento_gestion_in_acepta_sectores_validos_y_los_convierte():
    datos = EventoGestionIn.model_validate(
        {
            **CUERPO,
            "sectores": [
                {
                    "id": "s-1",
                    "nombre": "VIP",
                    "es_numerado": True,
                    "capacidad": 100,
                    "precio": "1500.00",
                    "asientos_por_fila": 10,
                },
                {
                    "nombre": "Campo",
                    "es_numerado": False,
                    "capacidad": 500,
                    "precio": "800.00",
                },
            ],
        }
    )

    sectores = datos.a_sectores()

    assert [sector.nombre for sector in sectores] == ["VIP", "Campo"]
    assert sectores[0].id == "s-1" and sectores[0].asientos_por_fila == 10
    assert sectores[1].id is None and sectores[1].asientos_por_fila is None
    assert sectores[0].precio == Decimal("1500.00")


def test_evento_gestion_in_distingue_ausente_vacio_y_presente():
    assert EventoGestionIn.model_validate(CUERPO).a_sectores() is None
    assert EventoGestionIn.model_validate({**CUERPO, "sectores": None}).a_sectores() is None
    assert EventoGestionIn.model_validate({**CUERPO, "sectores": []}).a_sectores() == []
    assert len(EventoGestionIn.model_validate({**CUERPO, "sectores": [SECTOR]}).a_sectores()) == 1


SECTOR = {
    "nombre": "VIP",
    "es_numerado": True,
    "capacidad": 100,
    "precio": "1500.00",
    "asientos_por_fila": 10,
}


@pytest.mark.parametrize(
    "cambios",
    [
        {"asientos_por_fila": None},
        {"asientos_por_fila": 0},
        {"asientos_por_fila": 101},
        {"nombre": "   "},
        {"nombre": "x" * 101},
        {"capacidad": 0},
        {"precio": "NaN"},
        {"precio": "-1"},
        {"es_numerado": False},
        {"campo_desconocido": 1},
    ],
)
def test_evento_gestion_in_rechaza_sectores_invalidos(cambios):
    with pytest.raises(ValidationError):
        EventoGestionIn.model_validate({**CUERPO, "sectores": [{**SECTOR, **cambios}]})


def test_evento_gestion_in_rechaza_un_general_con_asientos_por_fila():
    with pytest.raises(ValidationError):
        EventoGestionIn.model_validate(
            {**CUERPO, "sectores": [{**SECTOR, "es_numerado": False, "asientos_por_fila": 10}]}
        )


@pytest.mark.parametrize("campo", ["nombre", "lugar", "fecha_inicio", "hora_inicio", "inicio_venta"])
def test_evento_gestion_in_exige_campos_obligatorios(campo):
    cuerpo = {clave: valor for clave, valor in CUERPO.items() if clave != campo}

    with pytest.raises(ValidationError):
        EventoGestionIn.model_validate(cuerpo)


def test_evento_gestion_in_localidad_opcional():
    cuerpo = EventoGestionIn.model_validate({**CUERPO, "ciudad": "  La Plata ", "provincia": "Buenos Aires"})
    assert (cuerpo.ciudad, cuerpo.provincia) == ("La Plata", "Buenos Aires")
    assert cuerpo.a_datos().ciudad == "La Plata"

    vacio = EventoGestionIn.model_validate({**CUERPO, "ciudad": "   ", "provincia": None})
    assert (vacio.ciudad, vacio.provincia) == (None, None)

    salida = EventoGestionOut.de(evento(ciudad="La Plata", provincia="Buenos Aires"))
    assert (salida.ciudad, salida.provincia) == ("La Plata", "Buenos Aires")


def test_evento_gestion_in_rechaza_inicio_venta_naive():
    with pytest.raises(ValidationError):
        EventoGestionIn.model_validate({**CUERPO, "inicio_venta": "2026-11-01T00:00:00"})


def evento(**kwargs):
    datos = {
        "id": "9f1c1d0e-5a2b-4c7f-9c3a-2b6f0e1d4a77",
        "nombre": "Concierto de primavera",
        "descripcion": None,
        "fecha_inicio": date(2026, 12, 15),
        "hora_inicio": time(20, 0),
        "lugar": "Teatro Argentino",
        "direccion": None,
        "inicio_venta": datetime(2026, 11, 1, tzinfo=UTC),
        "owner_id": "3f9a4c2e-1b5d-4e6f-8a90-1234567890ab",
        "publicado": False,
        "sectores": [],
    }
    datos.update(kwargs)
    return Evento(**datos)


def test_evento_gestion_out_deriva_estado_y_publica_owner_id():
    borrador = EventoGestionOut.de(evento())
    publicado = EventoGestionOut.de(evento(publicado=True))

    assert borrador.estado == "borrador"
    assert publicado.estado == "publicado"
    assert borrador.owner_id == "3f9a4c2e-1b5d-4e6f-8a90-1234567890ab"
    assert "publicado" not in borrador.model_dump()


def test_evento_gestion_out_serializa_importes_como_cadena():
    sectores = [
        Sector(
            id="s-1",
            nombre="Campo",
            es_numerado=False,
            capacidad=100,
            precio=Decimal("7.5"),
        )
    ]

    salida = EventoGestionOut.de(evento(sectores=sectores))

    assert salida.precio_desde == "7.50"
    assert salida.sectores[0].precio == "7.50"


def test_evento_gestion_out_sin_sectores_tiene_precio_null():
    assert EventoGestionOut.de(evento()).precio_desde is None


def test_sector_gestion_out_expone_totales_y_preview_acotada():
    sector = Sector(
        id="s-1",
        nombre="Platea",
        es_numerado=True,
        capacidad=25,
        precio=Decimal("1500.5"),
        asientos_por_fila=10,
    )

    salida = SectorGestionOut.de(sector)

    assert salida.precio == "1500.50"
    assert salida.asientos_por_fila == 10
    assert salida.cantidad_filas == 3 and salida.cantidad_asientos == 25
    assert [fila.fila for fila in salida.preview] == ["A", "B", "C"]
    assert [len(fila.asientos) for fila in salida.preview] == [10, 10, 5]
    assert salida.preview[0].asientos[0].numero == 1
    assert salida.filas_adicionales == 0


def test_sector_gestion_out_de_un_general_no_tiene_preview():
    sector = Sector(
        id="s-1",
        nombre="Campo",
        es_numerado=False,
        capacidad=500,
        precio=Decimal("100.00"),
    )

    salida = SectorGestionOut.de(sector)

    assert salida.asientos_por_fila is None
    assert salida.cantidad_filas == 0 and salida.cantidad_asientos == 0
    assert salida.preview == []
    assert salida.filas_adicionales == 0


def test_pagina_eventos_propios_usa_la_misma_envoltura():
    page = PaginaEventosPropios.de(
        ResultadoListado(eventos=[evento(), evento(id="otro-id", nombre="Otro")], page=1, size=20, total=2)
    )

    assert (page.page, page.size, page.total) == (1, 20, 2)
    assert [item.id for item in page.items] == [
        "9f1c1d0e-5a2b-4c7f-9c3a-2b6f0e1d4a77",
        "otro-id",
    ]
