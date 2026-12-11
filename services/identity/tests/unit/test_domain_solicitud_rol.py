"""Agregado `SolicitudRol`: validaciones, transiciones y contenido de los eventos."""

from datetime import UTC, datetime, timedelta

import pytest

from identity.domain.errors import DatoInvalido
from identity.domain.solicitud_rol import EstadoSolicitud, SolicitudNoPendiente, SolicitudRol
from identity.domain.values import Rol

AHORA = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
LUEGO = AHORA + timedelta(hours=1)
ORIGENES = frozenset({"http://localhost:3002", "https://catalogo.test"})
LINK = "http://localhost:3002/admin/owners/7?x=1#datos"
BASE = {"solicitud_id", "user_id", "rol", "servicio", "referencia"}


def crear(**cambios):
    datos = {
        "usuario_id": "u-1",
        "rol": Rol.crear("event_owner"),
        "servicio": "catalog",
        "resumen": "  Datos validados  ",
        "link": LINK,
        "referencia": "tramite-7",
        "origenes": ORIGENES,
        "ahora": AHORA,
    }
    return SolicitudRol.crear(**{**datos, **cambios})


def test_crear():
    s, evento = crear()

    assert s.pendiente and s.resumen == "Datos validados" and s.link == LINK
    assert s.creada_en == s.actualizada_en == AHORA and s.decidida_por is None
    assert evento.event_type == "SolicitudRolCreada" and evento.version == 1
    assert evento.data == {
        "solicitud_id": s.id,
        "user_id": "u-1",
        "rol": "event_owner",
        "servicio": "catalog",
        "referencia": "tramite-7",
    }


def test_sin_referencia():
    assert crear(referencia=None)[0].referencia is None


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("resumen", ""),
        ("resumen", "   "),
        ("resumen", "x" * 501),
        ("referencia", ""),
        ("referencia", " "),
        ("referencia", "x" * 101),
    ],
)
def test_textos_invalidos(campo, valor):
    with pytest.raises(DatoInvalido) as exc:
        crear(**{campo: valor})
    assert exc.value.campo == campo


def test_limites_validos():
    s, _ = crear(resumen="x" * 500, referencia="y" * 100)
    assert len(s.resumen) == 500 and len(s.referencia) == 100


@pytest.mark.parametrize(
    "link",
    [
        "",
        "/detalle",
        "detalle",
        "//localhost:3002/x",
        "javascript:alert(1)",
        "data:text/html,x",
        "ftp://localhost:3002/x",
        "http://",
        "http://[mal/x",
        "https://localhost:3002/x",
        "https://evil.example/detalle",
        "http://localhost:3002@evil.example/",
        "http://localhost:3002.evil.example/",
        "http://localhost:3002\\@evil.example/",
        "http://localhost:3002/a b",
        " http://localhost:3002/x",
        "http://localhost:3002/x\n",
        "http://localhost:3002/\x00",
        "http://localhost:3002/" + "x" * 2048,
    ],
)
def test_links_rechazados(link):
    with pytest.raises(DatoInvalido) as exc:
        crear(link=link)
    assert exc.value.campo == "link"


@pytest.mark.parametrize("link", [LINK, "https://catalogo.test", "HTTPS://Catalogo.test/x"])
def test_links_aceptados(link):
    assert crear(link=link)[0].link == link


def test_reenviar_actualiza_sin_cambiar_el_estado():
    s, _ = crear()

    s.reenviar(resumen="Otro", link="https://catalogo.test/9", referencia=None, origenes=ORIGENES, ahora=LUEGO)

    assert (s.resumen, s.link, s.referencia) == ("Otro", "https://catalogo.test/9", None)
    assert s.pendiente and s.creada_en == AHORA and s.actualizada_en == LUEGO


def test_reenviar_con_un_dato_invalido_no_cambia_nada():
    s, _ = crear()

    with pytest.raises(DatoInvalido):
        s.reenviar(resumen="Otro", link="https://evil.example", referencia=None, origenes=ORIGENES, ahora=LUEGO)

    assert s.resumen == "Datos validados" and s.actualizada_en == AHORA


@pytest.mark.parametrize(
    ("accion", "estado", "tipo"),
    [
        ("aprobar", EstadoSolicitud.APROBADA, "SolicitudRolAprobada"),
        ("rechazar", EstadoSolicitud.RECHAZADA, "SolicitudRolRechazada"),
    ],
)
def test_decidir(accion, estado, tipo):
    s, _ = crear()

    evento = getattr(s, accion)(por="admin-1", ahora=LUEGO)

    assert s.estado is estado and s.decidida_por == "admin-1" and s.decidida_en == LUEGO
    assert evento.event_type == tipo
    assert set(evento.data) == BASE | {"decidida_por"} and evento.data["decidida_por"] == "admin-1"


def test_cancelar_y_repetir():
    s, _ = crear()

    evento = s.cancelar(ahora=LUEGO)

    assert s.estado is EstadoSolicitud.CANCELADA and s.decidida_por is None and s.actualizada_en == LUEGO
    assert evento.event_type == "SolicitudRolCancelada" and set(evento.data) == BASE
    assert s.cancelar(ahora=LUEGO + timedelta(hours=1)) is None and s.actualizada_en == LUEGO


FINALES = ["aprobar", "rechazar", "cancelar"]
TRANSICIONES = [(f, a) for f in FINALES for a in [*FINALES, "reenviar"] if (f, a) != ("cancelar", "cancelar")]


@pytest.mark.parametrize(("final", "accion"), TRANSICIONES)
def test_un_estado_final_no_cambia(final, accion):
    s, _ = crear()
    getattr(s, final)(ahora=AHORA, **({} if final == "cancelar" else {"por": "admin-1"}))
    estado = s.estado
    reenvio = {"resumen": "x", "link": LINK, "referencia": None, "origenes": ORIGENES}
    datos = {"aprobar": {"por": "x"}, "rechazar": {"por": "x"}, "cancelar": {}, "reenviar": reenvio}[accion]

    with pytest.raises(SolicitudNoPendiente) as exc:
        getattr(s, accion)(ahora=LUEGO, **datos)

    assert exc.value.estado is estado and s.estado is estado


def test_los_eventos_no_llevan_resumen_ni_link():
    s, creada = crear(resumen="SECRETO-RESUMEN")
    otra, _ = crear(resumen="SECRETO-RESUMEN")
    eventos = [creada, s.aprobar(por="admin-1", ahora=LUEGO), otra.cancelar(ahora=LUEGO)]

    for e in eventos:
        assert "SECRETO-RESUMEN" not in repr(e.data) and "localhost:3002" not in repr(e.data)
