import json

import pytest

from notifications.domain.errores import EventoInvalido, VersionNoSoportada
from notifications.domain.eventos import (
    ContextoReglas,
    aplicar_regla,
    formatear_inicio,
    parsear_envoltorio,
    streams_con_regla,
)

CTX = ContextoReglas(identity_ui_url="http://localhost:3001/")
DATA = {
    "entrada_id": "en-1",
    "evento_id": "ev-1",
    "evento_nombre": "Recital X",
    "inicio_evento": "2026-12-01T21:00:00-03:00",
    "user_id": "u-invitado",
    "owner_id": "u-owner",
}


def campos(**cambios) -> dict[str, str]:
    base = {
        "event_id": "e-1",
        "event_type": "sales.cortesia.emitida",
        "version": "1",
        "occurred_at": "2026-11-22T12:00:00+00:00",
        "request_id": "r-1",
        "data": json.dumps(DATA),
    }
    base.update(cambios)
    return {k: v for k, v in base.items() if v is not None}


def test_cortesia_valida_genera_aviso_sin_secretos():
    [aviso] = aplicar_regla(parsear_envoltorio(campos()), CTX)
    assert aviso.user_id == "u-invitado" and aviso.plantilla == "cortesia-emitida"
    assert aviso.parametros == {
        "evento_nombre": "Recital X",
        "inicio_evento": "01/12/2026 21:00",
        "link_registro": "http://localhost:3001/completar-registro",
    }


@pytest.mark.parametrize("faltante", ["event_id", "event_type", "version", "data"])
def test_envoltorio_incompleto(faltante):
    with pytest.raises(EventoInvalido, match=faltante):
        parsear_envoltorio(campos(**{faltante: None}))


@pytest.mark.parametrize(("campo", "valor"), [("version", "uno"), ("data", "{no es json"), ("data", "[1, 2]")])
def test_envoltorio_mal_formado(campo, valor):
    with pytest.raises(EventoInvalido):
        parsear_envoltorio(campos(**{campo: valor}))


def test_version_no_soportada():
    with pytest.raises(VersionNoSoportada):
        aplicar_regla(parsear_envoltorio(campos(version="2")), CTX)


def test_evento_sin_regla():
    assert aplicar_regla(parsear_envoltorio(campos(event_type="payments.pago.aprobado")), CTX) is None


@pytest.mark.parametrize("campo", ["user_id", "evento_nombre", "inicio_evento", "entrada_id", "evento_id"])
def test_datos_incompletos(campo):
    data = {k: v for k, v in DATA.items() if k != campo}
    with pytest.raises(EventoInvalido, match=campo):
        aplicar_regla(parsear_envoltorio(campos(data=json.dumps(data))), CTX)


def test_inicio_no_iso_se_deja_como_vino():
    assert formatear_inicio("el sábado") == "el sábado"


def test_streams_con_regla():
    # sales.cortesia es de la Etapa III; los de identity se leen siempre
    assert streams_con_regla() == ["identity.solicitud_rol", "identity.usuario"]
    assert streams_con_regla(incluir_etapa_iii=True) == ["identity.solicitud_rol", "identity.usuario", "sales.cortesia"]


def test_la_regla_de_cortesia_declara_lo_que_usa_de_su_plantilla():
    from notifications.domain.canales import Canal
    from notifications.domain.eventos import usos_de
    from notifications.domain.plantillas import CORTESIA_EMITIDA

    [aviso] = aplicar_regla(parsear_envoltorio(campos()), CTX)
    (uso,) = usos_de("cortesia-emitida")
    assert aviso.canal is Canal.EMAIL and uso.canal is Canal.EMAIL
    assert set(aviso.parametros) == uso.variables
    assert uso.variables <= CORTESIA_EMITIDA.nombres and CORTESIA_EMITIDA.tiene_canal(Canal.EMAIL)
    assert usos_de("completar-registro") == []
