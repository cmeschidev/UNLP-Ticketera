"""Tests unitarios de los DTOs de gestión (tarea 4.1)."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
from pydantic import ValidationError

from catalog.application.use_cases import ResultadoListado
from catalog.domain.evento import Evento
from catalog.domain.sector import Sector
from catalog.presentation.api.schemas import EventoGestionIn, EventoGestionOut, PaginaEventosPropios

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
    assert set(datos.model_dump()) == set(CUERPO) | {"tipo"}


@pytest.mark.parametrize("campo", ["owner_id", "publicado", "estado", "sectores", "id"])
def test_evento_gestion_in_rechaza_campos_internos(campo):
    with pytest.raises(ValidationError):
        EventoGestionIn.model_validate({**CUERPO, campo: "inyectado"})


@pytest.mark.parametrize("campo", ["nombre", "lugar", "fecha_inicio", "hora_inicio", "inicio_venta"])
def test_evento_gestion_in_exige_campos_obligatorios(campo):
    cuerpo = {clave: valor for clave, valor in CUERPO.items() if clave != campo}

    with pytest.raises(ValidationError):
        EventoGestionIn.model_validate(cuerpo)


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


def test_pagina_eventos_propios_usa_la_misma_envoltura():
    page = PaginaEventosPropios.de(
        ResultadoListado(eventos=[evento(), evento(id="otro-id", nombre="Otro")], page=1, size=20, total=2)
    )

    assert (page.page, page.size, page.total) == (1, 20, 2)
    assert [item.id for item in page.items] == [
        "9f1c1d0e-5a2b-4c7f-9c3a-2b6f0e1d4a77",
        "otro-id",
    ]
