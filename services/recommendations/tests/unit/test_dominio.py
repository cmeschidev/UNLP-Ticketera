"""Dominio: normalización y validación de preferencias y vistas."""

from datetime import UTC, datetime

import pytest
from fakes import RepoVistas

from recommendations.domain.errores import PreferenciaInvalida, VistaInvalida
from recommendations.domain.preferencias import DatosPreferencia, Preferencia, Vista, minuto_de

AHORA = datetime(2026, 12, 13, 15, 30, 45, tzinfo=UTC)


def test_preferencia_normaliza_zona_y_tipos():
    p = Preferencia.nueva(
        "u-1", DatosPreferencia(provincia="  Buenos Aires ", ciudad="", tipos=["jazz", " jazz ", "", "folk"])
    )
    assert (p.provincia, p.ciudad, p.tipos) == ("Buenos Aires", None, ("jazz", "folk"))


def test_preferencia_rechaza_tipo_desconocido_y_zona_larga():
    with pytest.raises(PreferenciaInvalida) as exc:
        Preferencia.nueva("u-1", DatosPreferencia(provincia="x" * 101, tipos=["reggaeton"]))
    campos = {e.campo for e in exc.value.errores}
    assert campos == {"provincia", "tipos"}


def test_vacia_es_el_default_sin_zona_ni_tipos():
    p = Preferencia.vacia("u-1")
    assert (p.provincia, p.ciudad, p.tipos) == (None, None, ())


def test_minuto_trunca_segundos_y_microsegundos():
    assert minuto_de(AHORA) == datetime(2026, 12, 13, 15, 30, tzinfo=UTC)


def test_vista_exige_evento():
    with pytest.raises(VistaInvalida):
        Vista.nueva("u-1", "  ", AHORA)
    assert Vista.nueva("u-1", " e-1 ", AHORA).evento_id == "e-1"


def test_dedup_del_repo_falso_por_usuario_evento_y_minuto():
    repo = RepoVistas()
    assert repo.registrar(Vista("u-1", "e-1", AHORA)) is True
    assert repo.registrar(Vista("u-1", "e-1", AHORA.replace(second=5))) is False  # mismo minuto
    assert repo.registrar(Vista("u-2", "e-1", AHORA)) is True  # otro usuario
    assert repo.registrar(Vista("u-1", "e-1", AHORA.replace(minute=31))) is True  # otro minuto
