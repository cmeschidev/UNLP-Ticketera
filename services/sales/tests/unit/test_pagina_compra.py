"""Página `/compra/{id}`: carga, botón "Actualizar" y consulta periódica (el State real con `.fn`)."""

import json
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from reflex.istate.data import ReflexURL

import sales.container as container_module
import sales.presentation.pages.compra as compra_module
from sales.container import Container
from sales.domain.errores import OrdenNoEncontrada
from sales.presentation.pages.compra import CompraState
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-compra")
DUENO = "99999999-9999-4999-8999-999999999999"


def vista(estado="PENDIENTE", *, tickets=(), email=None):
    orden = SimpleNamespace(
        id=77,
        email_comprador=email,
        evento_id=900001,
        estado=SimpleNamespace(value=estado),
        monto_total=SimpleNamespace(valor=Decimal("15000.00")),
        pendiente=estado == "PENDIENTE",
    )
    return SimpleNamespace(orden=orden, reserva=SimpleNamespace(id=5), evento_nombre="Recital", tickets=list(tickets))


def ticket():
    return SimpleNamespace(
        codigo=uuid.uuid4(),
        estado="VALIDO",
        sector_nombre="Platea",
        fila="A",
        numero=1,
        asiento_evento_id=9001001,
        precio_pagado="15000.00",
    )


class Compras:
    """`ActualizarCompra` simulado: responde en orden y registra con qué usuario y rol se llamó."""

    def __init__(self, *respuestas, token: str | None = None):
        self.respuestas = list(respuestas)
        self.token = token  # el token del invitado dueño de la orden, si es de un invitado
        self.llamadas: list[tuple] = []

    def ejecutar(self, orden_id, usuario, es_admin, pagos, token_invitado=None):
        if token_invitado is not None:
            self.llamadas.append((orden_id, "token", token_invitado))
            if token_invitado != self.token:
                raise OrdenNoEncontrada("x")
        else:
            self.llamadas.append((orden_id, usuario, es_admin))
        r = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def usar(monkeypatch):
    def _usar(*respuestas, token: str | None = None) -> Compras:
        compras = Compras(*respuestas, token=token)
        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.actualizar_compra = lambda: compras

        async def sin_pagos():
            return None

        c.pagos = sin_pagos
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return compras

    return _usar


def state(orden_id=77, *, sub: str | None = DUENO, roles=("customer",), invitado: str | None = None):
    cookie = f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}" if sub else ""
    if invitado:
        cookie = f"{cookie}; tiketear_invitado={invitado}" if cookie else f"tiketear_invitado={invitado}"
    s = SimpleNamespace(
        estado="cargando",
        orden_id=0,
        reserva_id=0,
        evento_id=0,
        evento="",
        estado_orden="",
        monto="",
        tickets=[],
        es_invitado=False,
        email_comprador="",
    )
    s.router = SimpleNamespace(url=ReflexURL(f"{UI}/compra/{orden_id}"), headers=SimpleNamespace(cookie=cookie))
    return s


def redirect_url(evento) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"])


class ProxyDeFondo:
    """Imita el StateProxy de una tarea en segundo plano: solo se modifica dentro de `async with`."""

    def __init__(self, base):
        object.__setattr__(self, "_base", base)
        object.__setattr__(self, "_mutable", False)

    def __getattr__(self, nombre):
        return getattr(self._base, nombre)

    def __setattr__(self, nombre, valor):
        if not self._mutable:
            raise RuntimeError(f"se modificó {nombre} fuera de async with self")
        setattr(self._base, nombre, valor)

    async def __aenter__(self):
        object.__setattr__(self, "_mutable", True)
        return self

    async def __aexit__(self, *exc):
        object.__setattr__(self, "_mutable", False)


async def test_carga_de_una_compra_pendiente(usar):
    compras = usar(vista("PENDIENTE"))
    s = state()
    siguiente = await CompraState.on_load.fn(s)
    assert (s.estado, s.estado_orden, s.orden_id, s.evento, s.monto) == (
        "ok",
        "PENDIENTE",
        77,
        "Recital",
        "$ 15.000,00",
    )
    assert siguiente is CompraState.consultar_periodicamente
    assert compras.llamadas == [(77, uuid.UUID(DUENO), False)]


@pytest.mark.parametrize(
    ("respuesta", "estado"), [(OrdenNoEncontrada("x"), "no_encontrada"), (ConnectionError("x"), "no_disponible")]
)
async def test_carga_ajena_o_sin_base(usar, respuesta, estado):
    usar(respuesta)
    s = state()
    assert await CompraState.on_load.fn(s) is None
    assert s.estado == estado


async def test_actualizar_del_dueno(usar):
    compras = usar(vista("PAGADA", tickets=[ticket()]))
    s = state()
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    assert await CompraState.actualizar.fn(s) is None
    assert s.estado_orden == "PAGADA"
    assert [(t.sector, t.ubicacion, t.precio, t.estado) for t in s.tickets] == [
        ("Platea", "Fila A · Asiento 1", "$ 15.000,00", "Válida")
    ]
    assert compras.llamadas == [(77, uuid.UUID(DUENO), False)]


async def test_actualizar_como_admin_ve_la_compra_ajena(usar):
    admin = str(uuid.uuid4())
    compras = usar(vista("PAGADA"))
    s = state(sub=admin, roles=("admin",))
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    await CompraState.actualizar.fn(s)
    assert s.estado_orden == "PAGADA"
    assert compras.llamadas == [(77, uuid.UUID(admin), True)]


async def test_actualizar_con_la_sesion_vencida_va_al_login(usar):
    compras = usar(vista("PAGADA"))
    s = state(sub=None)
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    evento = await CompraState.actualizar.fn(s)
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")
    assert s.estado_orden == "PENDIENTE" and compras.llamadas == []


async def test_actualizar_sin_base_conserva_lo_que_mostraba(usar):
    usar(ConnectionError("base caída"))
    s = state()
    s.orden_id, s.estado_orden = 77, "PENDIENTE"
    assert await CompraState.actualizar.fn(s) is None
    assert s.estado_orden == "PENDIENTE"


async def test_la_consulta_periodica_aplica_el_pago_dentro_de_async_with(usar, monkeypatch):
    monkeypatch.setattr(compra_module, "INTERVALO_CONSULTA_SEGUNDOS", 0)
    compras = usar(vista("PENDIENTE"), vista("PAGADA", tickets=[ticket()]))
    base = state()
    base.orden_id, base.estado_orden = 77, "PENDIENTE"
    assert await CompraState.consultar_periodicamente.fn(ProxyDeFondo(base)) is None
    assert base.estado_orden == "PAGADA" and len(base.tickets) == 1
    assert len(compras.llamadas) == 2


async def test_la_consulta_periodica_se_corta_si_la_compra_ya_no_esta_pendiente(usar, monkeypatch):
    monkeypatch.setattr(compra_module, "INTERVALO_CONSULTA_SEGUNDOS", 0)
    compras = usar(vista("PAGADA"))
    base = state()
    base.orden_id, base.estado_orden = 77, "PAGADA"
    assert await CompraState.consultar_periodicamente.fn(ProxyDeFondo(base)) is None
    assert compras.llamadas == []


# --- comprador invitado (etapa2-sales-checkout-invitado, design D9) ----------------------------------


async def test_el_invitado_vuelve_de_payments_con_su_cookie(usar):
    compras = usar(vista("PAGADA", tickets=[ticket()]), token="tok-1")
    s = state(sub=None, invitado="tok-1")
    assert await CompraState.on_load.fn(s) is None
    assert (s.estado, s.estado_orden, s.es_invitado) == ("ok", "PAGADA", True)
    assert compras.llamadas == [(77, "token", "tok-1")]  # sin resolver la sesión


async def test_el_invitado_actualiza_y_consulta_con_su_cookie(usar, monkeypatch):
    monkeypatch.setattr(compra_module, "INTERVALO_CONSULTA_SEGUNDOS", 0)
    compras = usar(vista("PENDIENTE"), vista("PAGADA"), token="tok-1")
    base = state(sub=None, invitado="tok-1")
    base.orden_id, base.estado_orden = 77, "PENDIENTE"
    await CompraState.consultar_periodicamente.fn(ProxyDeFondo(base))
    assert base.estado_orden == "PAGADA"
    assert all(llamada[1] == "token" for llamada in compras.llamadas)


async def test_otra_cookie_con_sesion_es_una_compra_no_encontrada(usar):
    compras = usar(OrdenNoEncontrada("x"), token="tok-1")
    s = state(invitado="tok-otro")
    assert await CompraState.on_load.fn(s) is None
    assert s.estado == "no_encontrada"
    assert compras.llamadas == [(77, "token", "tok-otro"), (77, uuid.UUID(DUENO), False)]


async def test_otra_cookie_sin_sesion_va_al_login(usar):
    usar(vista("PAGADA"), token="tok-1")
    evento = await CompraState.on_load.fn(state(sub=None, invitado="tok-otro"))
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")


async def test_sin_sesion_ni_cookie_va_al_login(usar):
    compras = usar(vista("PAGADA"))
    evento = await CompraState.on_load.fn(state(sub=None))
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")
    assert compras.llamadas == []


def test_la_compra_oculta_mis_entradas_al_invitado():
    from sales.presentation.pages.compra import compra_page

    render = json.dumps(compra_page().render(), default=str, ensure_ascii=False)
    assert "es_invitado" in render and "Ver mis entradas" in render and "Ver mi compra" in render


# --- etapa2-sales-compra-confirmada, tarea 5.3: aviso del código de compra ------------------------


async def test_invitado_con_la_compra_pagada_ve_el_aviso_del_codigo(usar):
    usar(vista("PAGADA", tickets=[ticket()], email="ana@example.com"), token="tok-1")
    s = state(sub=None, invitado="tok-1")
    await CompraState.on_load.fn(s)
    assert (s.es_invitado, s.estado_orden, s.email_comprador) == (True, "PAGADA", "ana@example.com")


async def test_invitado_con_la_compra_pendiente_no_ve_el_aviso(usar):
    usar(vista("PENDIENTE", email="ana@example.com"), token="tok-1")
    s = state(sub=None, invitado="tok-1")
    await CompraState.on_load.fn(s)
    assert s.estado_orden == "PENDIENTE"  # el aviso se muestra solo con PAGADA (ver el render)


async def test_cliente_con_cuenta_no_ve_el_aviso(usar):
    usar(vista("PAGADA", tickets=[ticket()], email="juan@example.com"))
    s = state()
    await CompraState.on_load.fn(s)
    assert (s.es_invitado, s.email_comprador) == (False, "")


def test_el_aviso_pide_compra_pagada_de_invitado_con_email():
    from sales.presentation.pages.compra import compra_page

    render = json.dumps(compra_page().render(), default=str, ensure_ascii=False)
    assert "para volver a ver tus entradas desde cualquier dispositivo" in render
    assert "/mi-compra" in render and "email_comprador" in render


# --- etapa2-sales-compra-visual: chip, resumen y banner del evento --------------------------------


@pytest.mark.parametrize(
    ("estado", "texto", "clase"),
    [
        ("PAGADA", "Compra confirmada", "tk-me-chip--exito"),
        ("PENDIENTE", "Procesando tu pago", "tk-me-chip"),
        ("VENCIDA", "El pago venció", "tk-me-chip--error"),
        ("CANCELADA", "Compra cancelada", "tk-me-chip--neutro"),
    ],
)
def test_chip_de_cada_estado(estado, texto, clase):
    assert compra_module.chip_de(estado)[0] == texto
    assert clase in compra_module.chip_de(estado)[1].split()


def test_resumen_cuenta_los_items_de_la_reserva_aunque_el_pago_este_pendiente():
    v = vista("PENDIENTE")
    v.reserva = SimpleNamespace(id=5, items=[1, 2])
    assert compra_module.resumen_de(v) == "2 entradas · Total $ 15.000,00"


def test_resumen_sin_items_cuenta_los_tickets_en_singular():
    assert compra_module.resumen_de(vista("PAGADA", tickets=[ticket()])) == "1 entrada · Total $ 15.000,00"


def test_resumen_sin_items_ni_tickets_muestra_solo_el_total():
    assert compra_module.resumen_de(vista("PENDIENTE")) == "Total $ 15.000,00"


def test_banner_con_los_datos_del_evento():
    from datetime import UTC, datetime

    v = vista("PAGADA")
    v.evento = SimpleNamespace(
        inicia_en=datetime(2026, 12, 21, 23, 0, tzinfo=UTC),
        lugar="Teatro Argentino",
        imagen_hero="eventos/recital-hero.jpg",
    )
    s = SimpleNamespace()
    compra_module.aplicar_evento(s, v, "http://localhost:3001/")
    assert (s.evento, s.evento_inicial, s.evento_fecha, s.evento_lugar, s.evento_imagen) == (
        "Recital",
        "R",
        "Lun 21/12/2026 · 20:00 h",
        "Teatro Argentino",
        "http://localhost:3001/eventos/recital-hero.jpg",
    )


def test_banner_sin_datos_del_evento_muestra_el_nombre_y_la_inicial():
    v = vista("PAGADA")
    v.evento_nombre = ""
    s = SimpleNamespace()
    compra_module.aplicar_evento(s, v, "http://localhost:3001")
    assert (s.evento, s.evento_inicial, s.evento_fecha, s.evento_lugar, s.evento_imagen) == (
        "Evento 900001",
        "E",
        "",
        "",
        "",
    )


async def test_la_carga_arma_chip_resumen_y_link_al_catalogo(usar):
    usar(vista("PAGADA", tickets=[ticket()]))
    s = state()
    await CompraState.on_load.fn(s)
    assert (s.chip_texto, s.resumen) == ("Compra confirmada", "1 entrada · Total $ 15.000,00")
    assert s.catalogo_url and s.evento_inicial == "R"


def test_la_pagina_muestra_banner_talones_y_acciones():
    from sales.presentation.pages.compra import compra_page

    render = json.dumps(compra_page().render(), default=str, ensure_ascii=False)
    for texto in ("tk-me-imagen--banner", "tk-cp-resumen", "tk-entrada--fila", "Seguir explorando eventos"):
        assert texto in render
    assert "Continuar el pago" in render and "Volver al evento" in render
