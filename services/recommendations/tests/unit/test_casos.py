"""Casos de uso con repos en memoria: preferencias, dedup y purga de vistas."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fakes import RelojFalso, RepoPreferencias, RepoVistas

from recommendations.application.casos import (
    Dependencias,
    GuardarPreferencias,
    ObtenerPreferencias,
    RegistrarVista,
    VistasRecientes,
)
from recommendations.application.errores import DatosInvalidos
from recommendations.domain.preferencias import DatosPreferencia

AHORA = datetime(2026, 12, 13, 15, 30, tzinfo=UTC)


@pytest.fixture
def deps():
    reloj = RelojFalso(AHORA)
    prefs, vistas = RepoPreferencias(), RepoVistas()

    @contextmanager
    def uow():
        yield SimpleNamespace(preferencias=prefs, vistas=vistas)

    return Dependencias(uow=uow, reloj=reloj, retencion_vistas_dias=30), reloj, prefs, vistas


def test_obtener_sin_guardar_devuelve_el_default(deps):
    d, *_ = deps
    p = ObtenerPreferencias(d).ejecutar("u-1")
    assert (p.provincia, p.ciudad, p.tipos) == (None, None, ())


def test_guardar_y_releer_conserva_creacion(deps):
    d, reloj, *_ = deps
    GuardarPreferencias(d).ejecutar("u-1", DatosPreferencia(provincia="Santa Fe", tipos=["folk"]))
    reloj.fijar(AHORA + timedelta(days=1))
    guardada = GuardarPreferencias(d).ejecutar("u-1", DatosPreferencia(ciudad="Rosario"))
    assert guardada.creada_en == AHORA
    assert guardada.actualizada_en == AHORA + timedelta(days=1)
    assert (guardada.provincia, guardada.ciudad, guardada.tipos) == (None, "Rosario", ())


def test_guardar_invalido_es_datos_invalidos_por_campo(deps):
    d, *_ = deps
    with pytest.raises(DatosInvalidos) as exc:
        GuardarPreferencias(d).ejecutar("u-1", DatosPreferencia(tipos=["nope"]))
    assert exc.value.errores[0].campo == "tipos"


def test_vista_dedup_en_el_mismo_minuto_y_purga_al_registrar(deps):
    d, reloj, _, vistas = deps
    RegistrarVista(d).ejecutar("u-1", "e-1")
    reloj.fijar(AHORA.replace(second=40))
    RegistrarVista(d).ejecutar("u-1", "e-1")
    assert len(vistas.datos) == 1

    # 31 días después: la vista vieja se purga al registrar la siguiente.
    reloj.fijar(AHORA + timedelta(days=31))
    RegistrarVista(d).ejecutar("u-1", "e-2")
    assert [v.evento_id for v in vistas.datos.values()] == ["e-2"]


def test_recientes_solo_ultimas_24_horas(deps):
    d, reloj, _, vistas = deps
    reloj.fijar(AHORA - timedelta(hours=25))
    RegistrarVista(d).ejecutar("u-1", "e-fuera")
    reloj.fijar(AHORA - timedelta(hours=23))
    RegistrarVista(d).ejecutar("u-1", "e-viejo")
    reloj.fijar(AHORA)
    RegistrarVista(d).ejecutar("u-1", "e-nuevo")
    assert [v.evento_id for v in VistasRecientes(d).ejecutar("u-1")] == ["e-nuevo", "e-viejo"]


def test_vista_sin_evento_es_datos_invalidos(deps):
    d, *_ = deps
    with pytest.raises(DatosInvalidos):
        RegistrarVista(d).ejecutar("u-1", "")
