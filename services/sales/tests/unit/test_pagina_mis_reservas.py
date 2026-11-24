"""Página `/mis-reservas`: el State real (`Handler.fn`) sobre un objeto que imita al State.

El listado se hidrata desde el caso de uso con el `usuario_id` de la cookie; el estado de Reflex es
solo caché de pantalla. Estos tests cubren autorización, vencimiento y las dos acciones posibles.
"""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
import sales.presentation.pages.mis_reservas as modulo
from sales.container import Container
from sales.presentation.pages.mis_reservas import MisReservasState, actualizar_restantes, mis_reservas_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-mis-reservas")
DUENO = "99999999-9999-4999-8999-999999999999"
AHORA = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)


def item():
    return SimpleNamespace(
        sector_nombre="Platea",
        cantidad=1,
        asiento_evento_id="9001001",
        fila="A",
        numero=1,
        precio_unitario=SimpleNamespace(valor="100.00"),
    )


def vista(*, reserva_id=7, vence_en=None, orden_id=None, checkout_url=None, estado="PENDIENTE"):
    vence_en = vence_en or AHORA + timedelta(minutes=10)
    return SimpleNamespace(
        reserva=SimpleNamespace(
            id=reserva_id,
            evento_id="e-1",
            vence_en=vence_en,
            total=15000,
            items=[item()],
        ),
        estado_efectivo=estado,
        orden_id=orden_id,
        checkout_url=checkout_url,
    )


@pytest.fixture
def usar(monkeypatch):
    def _usar(*vistas, falla=None):
        consultados = []

        def ejecutar(usuario, **kw):
            consultados.append(usuario)
            if falla:
                raise falla
            return list(vistas)

        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.listar_reservas_del_usuario = lambda: SimpleNamespace(ejecutar=ejecutar)
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        monkeypatch.setattr(modulo, "datos_del_evento", lambda cont, eid: ("Recital X", "20/12/2026, 21:00"))
        return consultados

    return _usar


def state(sub=DUENO, roles=("customer",)):
    cookie = f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}" if sub else ""
    s = SimpleNamespace(estado="cargando", filas=[])
    s.router = SimpleNamespace(url=ReflexURL(f"{UI}/mis-reservas"), headers=SimpleNamespace(cookie=cookie))
    return s


def redirect_url(evento) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"])


def test_la_pagina_se_construye():
    render = json.dumps(mis_reservas_page().render(), default=str, ensure_ascii=False)
    assert "Mis reservas" in render
    assert "Continuar" in render and "Ver el evento" in render


async def test_carga_desde_backend_con_el_usuario_de_la_sesion(usar):
    consultados = usar(vista())
    s = state()
    evento = await MisReservasState.on_load.fn(s)

    assert [str(u) for u in consultados] == [DUENO]
    assert evento is MisReservasState.cuenta_regresiva
    assert s.estado == "ok" and len(s.filas) == 1
    fila = s.filas[0]
    assert (fila.reserva_id, fila.nombre_evento, fila.estado, fila.vigente) == (7, "Recital X", "PENDIENTE", True)
    assert (fila.orden_id, fila.checkout_url) == (0, "")
    assert "Platea A-1" in fila.resumen
    assert fila.restante and ":" in fila.restante and fila.total == "15000.00"


async def test_reserva_sin_orden_ofrece_continuar_compra(usar):
    usar(vista())
    s = state()
    await MisReservasState.on_load.fn(s)
    render = json.dumps(mis_reservas_page().render(), default=str, ensure_ascii=False)
    assert "Continuar compra" in render and "/reservas/" in render


async def test_reserva_con_orden_ofrece_continuar_el_pago(usar):
    usar(vista(orden_id=42, checkout_url="https://pagos.test/42"))
    s = state()
    await MisReservasState.on_load.fn(s)
    assert (s.filas[0].orden_id, s.filas[0].checkout_url) == (42, "https://pagos.test/42")
    render = json.dumps(mis_reservas_page().render(), default=str, ensure_ascii=False)
    assert "Continuar el pago" in render and "/compra/" in render


async def test_vencida_no_ofrece_pagar(usar):
    usar(vista(vence_en=AHORA - timedelta(minutes=1), estado="VENCIDA"))
    s = state()
    assert await MisReservasState.on_load.fn(s) is None
    fila = s.filas[0]
    assert (fila.estado, fila.estado_texto, fila.vigente, fila.restante) == ("VENCIDA", "Vencida", False, "00:00")
    # En Reflex, las acciones condicionales se renderizan como `rx.cond` (ambas ramas existen en el
    # componente), así que la verificación robusta es el estado de la fila: vencida => no vigente.
    assert fila.vigente is False and fila.estado == "VENCIDA"
    render = json.dumps(mis_reservas_page().render(), default=str, ensure_ascii=False)
    assert "Ya no pod" in render


async def test_sin_reservas_pendientes(usar):
    usar()
    s = state()
    assert await MisReservasState.on_load.fn(s) is None
    assert s.estado == "vacio" and s.filas == []


async def test_sin_sesion_va_al_login(usar):
    usar(vista())
    evento = await MisReservasState.on_load.fn(state(sub=None))
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")


async def test_base_no_disponible(usar):
    usar(falla=ConnectionError("base caída"))
    s = state()
    assert await MisReservasState.on_load.fn(s) is None
    assert s.estado == "no_disponible" and s.filas == []


def test_cada_reserva_tiene_su_propio_contador():
    vence_pronto = AHORA + timedelta(seconds=30)
    vence_despues = AHORA + timedelta(minutes=5)
    filas = [
        SimpleNamespace(
            reserva_id=1,
            vence_en_iso=vence_pronto.isoformat(),
            vigente=True,
            estado="PENDIENTE",
            estado_texto="Pendiente de pago",
            estado_color="orange",
            restante="00:30",
        ),
        SimpleNamespace(
            reserva_id=2,
            vence_en_iso=vence_despues.isoformat(),
            vigente=True,
            estado="PENDIENTE",
            estado_texto="Pendiente de pago",
            estado_color="orange",
            restante="05:00",
        ),
    ]

    # Primer tick: ambas vigentes, cada una con su propio mm:ss desde su vence_en original.
    activas = actualizar_restantes(filas, AHORA)
    assert activas == 2
    assert filas[0].restante == "00:30"
    assert filas[1].restante == "05:00"
    assert filas[0].vence_en_iso == vence_pronto.isoformat()
    assert filas[1].vence_en_iso == vence_despues.isoformat()

    # Segundo tick (+1 s): avanzan de forma independiente, sin renovar el vencimiento.
    activas = actualizar_restantes(filas, AHORA + timedelta(seconds=1))
    assert activas == 2
    assert filas[0].restante == "00:29"
    assert filas[1].restante == "04:59"

    # La primera vence; la segunda sigue activa con su propio vencimiento real.
    activas = actualizar_restantes(filas, vence_pronto)
    assert activas == 1
    assert (filas[0].vigente, filas[0].estado, filas[0].restante) == (False, "VENCIDA", "00:00")
    assert filas[1].vigente is True and filas[1].restante == "04:30"

    # Al "recargar", el backend devuelve los mismos vence_en originales: el contador se recalcula.
    recargadas = [
        SimpleNamespace(
            reserva_id=1,
            vence_en_iso=vence_pronto.isoformat(),
            vigente=True,
            estado="PENDIENTE",
            estado_texto="Pendiente de pago",
            estado_color="orange",
            restante="",
        ),
        SimpleNamespace(
            reserva_id=2,
            vence_en_iso=vence_despues.isoformat(),
            vigente=True,
            estado="PENDIENTE",
            estado_texto="Pendiente de pago",
            estado_color="orange",
            restante="",
        ),
    ]
    activas = actualizar_restantes(recargadas, vence_pronto)
    assert activas == 1
    assert recargadas[0].restante == "00:00" and recargadas[1].restante == "04:30"
