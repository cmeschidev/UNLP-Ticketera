"""Página `/reservas/[reserva_id]`: el State real (`Handler.fn`) sobre un objeto que imita al State."""

import json
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fabricas import config, sector_general, sector_numerado
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.application.comprador import ConsultarComprador
from sales.application.compras import QuienPaga
from sales.application.reservas import ConsultarReserva
from sales.container import Container
from sales.domain.comprador import CodigosDeVerificacion, DatosDeComprador, VerificacionComprador
from sales.domain.errores import (
    CodigoInvalido,
    CodigoVencido,
    CompradorNoVerificado,
    IntentosAgotados,
    NotificacionesNoDisponibles,
    ReenvioDemasiadoPronto,
)
from sales.domain.inventario import InventarioDeEvento
from sales.domain.invitados import Dueño, emitir_token
from sales.domain.reservas import ClaveIdempotencia, ItemSolicitado, Reserva, SolicitudDeReserva, ValidadorDeSolicitud
from sales.presentation.pages.reserva import ReservaState, formatear_restante, reserva_id_de_url, reserva_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-reserva")
DUENO = "99999999-9999-4999-8999-999999999999"


def reserva(creada: datetime) -> Reserva:
    inv = InventarioDeEvento.desde_configuracion(config(101, sectores=(sector_numerado(11), sector_general(12))))
    inv = inv.__class__(
        **{**inv.__dict__, "ventas": inv.ventas.__class__(creada - timedelta(days=1), inv.ventas.hasta)}
    )
    sol = SolicitudDeReserva.desde_items(
        "101", [ItemSolicitado("11", asiento_evento_id="11000"), ItemSolicitado("12", cantidad=2)]
    )
    plan = ValidadorDeSolicitud(10).planificar(inv, sol, creada)
    r = Reserva.nueva(plan, uuid.UUID(DUENO), ClaveIdempotencia(uuid.uuid4()), sol.hash, creada, timedelta(minutes=10))
    return r.__class__(**{**r.__dict__, "id": 7}), inv


@pytest.fixture
def usar(monkeypatch):
    def _usar(r: Reserva | None, inv: InventarioDeEvento | None = None, tokens=(), verificacion=None):
        por_hash = {e.fila.hash: e.fila for e in tokens}

        @contextmanager
        def uow():
            yield SimpleNamespace(
                obtener=lambda rid: r if r and rid == r.id else None,
                orden_de_reserva=lambda rid: None,
                token_por_hash=por_hash.get,
                verificacion=lambda rid: verificacion,
            )

        @contextmanager
        def lectura():
            yield SimpleNamespace(obtener=lambda eid: inv if inv and eid == inv.evento_id else None)

        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.__dict__["lectura"] = lectura
        c.consultar_reserva = lambda: ConsultarReserva(uow)
        c.consultar_comprador = lambda: ConsultarComprador(uow, CodigosDeVerificacion("x"))
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return c

    return _usar


def state(url: str, sub: str | None = DUENO, roles=("customer",), invitado: str | None = None):
    cookie = f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}" if sub else ""
    if invitado:
        cookie = f"{cookie}; tiketear_invitado={invitado}" if cookie else f"tiketear_invitado={invitado}"
    s = SimpleNamespace(
        estado="cargando",
        reserva_id=0,
        evento_id=0,
        evento="",
        evento_fecha="",
        items=[],
        total="",
        estado_reserva="",
        estado_texto="",
        estado_color="gray",
        vence_hora="",
        vence_en_iso="",
        restante="",
    )
    s.router = SimpleNamespace(url=ReflexURL(url), headers=SimpleNamespace(cookie=cookie))
    return s


def redirect_url(evento) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"])


def test_la_pagina_se_construye_con_el_pago_habilitado():
    render = json.dumps(reserva_page().render(), default=str, ensure_ascii=False)
    assert "Pagar" in render and "Reserva no encontrada" in render


@pytest.mark.parametrize(
    ("url", "esperado"),
    [(f"{UI}/reservas/7", 7), (f"{UI}/reservas/abc", None), (f"{UI}/reservas/0", None), (f"{UI}/otra/7", None)],
)
def test_reserva_id_de_url(url, esperado):
    assert reserva_id_de_url(url) == esperado


def test_formatear_restante():
    t = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
    assert formatear_restante(t + timedelta(minutes=9, seconds=12), t) == "09:12"
    assert formatear_restante(t, t + timedelta(seconds=5)) == "00:00"


async def test_reserva_vigente(usar):
    r, inv = reserva(datetime.now(UTC) - timedelta(minutes=1))
    usar(r, inv)
    s = state(f"{UI}/reservas/7")
    evento = await ReservaState.on_load.fn(s)
    assert evento is ReservaState.cuenta_regresiva  # arranca la cuenta regresiva
    assert s.estado == "ok" and s.reserva_id == 7 and s.evento == "Recital X"
    assert (s.estado_reserva, s.estado_texto) == ("PENDIENTE", "Pendiente de pago")
    assert s.total == "$ 31.000,00"
    assert [(i.sector, i.lugar, i.precio, i.cantidad, i.subtotal) for i in s.items] == [
        ("Platea", "Fila A, asiento 1", "$ 15.000,00", 1, "$ 15.000,00"),
        ("Campo", "General", "$ 8.000,00", 2, "$ 16.000,00"),
    ]
    minutos, segundos = map(int, s.restante.split(":"))
    assert 8 <= minutos <= 9 and 0 <= segundos < 60


async def test_reserva_vencida(usar):
    r, inv = reserva(datetime.now(UTC) - timedelta(minutes=11))
    usar(r, inv)
    s = state(f"{UI}/reservas/7")
    assert await ReservaState.on_load.fn(s) is None
    assert (s.estado_reserva, s.estado_texto, s.estado_color) == ("VENCIDA", "Vencida", "red")
    assert s.evento_id == "101"  # para el link "Volver al evento"


async def test_admin_ve_la_reserva(usar):
    r, inv = reserva(datetime.now(UTC))
    usar(r, inv)
    s = state(f"{UI}/reservas/7", sub=str(uuid.uuid4()), roles=("admin",))
    await ReservaState.on_load.fn(s)
    assert s.estado == "ok"


@pytest.mark.parametrize("url", [f"{UI}/reservas/7", f"{UI}/reservas/999", f"{UI}/reservas/abc"])
async def test_ajena_inexistente_o_invalida(usar, url):
    r, inv = reserva(datetime.now(UTC))
    usar(r, inv)
    s = state(url, sub=str(uuid.uuid4()))
    assert await ReservaState.on_load.fn(s) is None
    assert s.estado == "no_encontrada" and s.items == []


async def test_sin_sesion_va_al_login(usar):
    r, inv = reserva(datetime.now(UTC))
    usar(r, inv)
    evento = await ReservaState.on_load.fn(state(f"{UI}/reservas/7", sub=None))
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")


async def test_cada_reserva_paga_con_su_propia_clave(monkeypatch):
    """El State sobrevive a la navegación: pagar otra reserva en la misma sesión no reutiliza la clave
    (si no, sales responde "la clave ya se usó para el checkout de otra reserva")."""
    claves: list[tuple[int, uuid.UUID]] = []

    class Checkout:
        def ejecutar(self, usuario, reserva_id, clave, pagos):
            claves.append((reserva_id, clave.valor))
            return SimpleNamespace(orden=SimpleNamespace(id=reserva_id, checkout_url=f"http://pagos/{reserva_id}"))

    async def pagos():
        return object()

    c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
    c.pagos = pagos
    c.iniciar_checkout = Checkout
    monkeypatch.setattr(container_module, "get_container", lambda: c)

    s = state(f"{UI}/reservas/7")
    s.__dict__.update(clave_checkout="", clave_checkout_reserva_id=0, enviando=False, pago_mensaje="")
    for reserva_id in (7, 7, 8):  # reintento de la 7 y después otra reserva
        s.reserva_id = reserva_id
        assert redirect_url(await ReservaState.pagar.fn(s)) == f"http://pagos/{reserva_id}"

    assert claves[0] == claves[1]  # reintentar la misma reserva es idempotente
    assert claves[2][0] == 8 and claves[2][1] != claves[0][1]


@pytest.mark.parametrize("roles", [("admin",), ("admin", "customer"), ("event_owner", "customer")])
async def test_un_admin_no_paga(monkeypatch, roles):
    """ "Pagar" no inicia el checkout para un admin ni para un event owner, aunque tengan `customer`."""
    llamadas = []

    class Checkout:
        def ejecutar(self, *args):
            llamadas.append(args)

    c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
    c.iniciar_checkout = Checkout
    monkeypatch.setattr(container_module, "get_container", lambda: c)
    s = state(f"{UI}/reservas/7", roles=roles)
    s.__dict__.update(reserva_id=7, clave_checkout="", clave_checkout_reserva_id=0, enviando=False, pago_mensaje="")

    assert await ReservaState.pagar.fn(s) is None
    assert s.pago_mensaje == "Tu usuario no puede comprar entradas." and s.enviando is False and llamadas == []


# --- comprador invitado (etapa2-sales-reserva-invitado, design D7) ---------------------------------


def de_invitado(creada: datetime):
    r, inv = reserva(creada)
    emitido = emitir_token(creada, timedelta(hours=24))
    r = r.__class__(**{**r.__dict__, "usuario_id": None, "invitado_id": emitido.fila.id})
    assert r.dueño == Dueño.de_invitado(emitido.fila.id)
    return r, inv, emitido


async def test_invitado_ve_su_reserva_y_el_formulario(usar):
    r, inv, emitido = de_invitado(datetime.now(UTC) - timedelta(minutes=1))
    usar(r, inv, tokens=[emitido])
    s = state(f"{UI}/reservas/7", sub=None, invitado=emitido.token)
    assert await ReservaState.on_load.fn(s) is ReservaState.cuenta_regresiva
    assert s.estado == "ok" and s.estado_reserva == "PENDIENTE" and s.es_de_invitado is True
    assert s.total == "$ 31.000,00"
    assert s.paso_invitado == "datos"
    assert s.verificacion_email is True


async def test_con_la_verificacion_apagada_el_formulario_no_anuncia_un_codigo(usar):
    r, inv, emitido = de_invitado(datetime.now(UTC) - timedelta(minutes=1))
    c = usar(r, inv, tokens=[emitido])
    c.settings = SalesSettings(verificacion_email=False)
    s = state(f"{UI}/reservas/7", sub=None, invitado=emitido.token)
    await ReservaState.on_load.fn(s)
    assert s.paso_invitado == "datos" and s.verificacion_email is False


async def test_otro_invitado_va_al_login(usar):
    r, inv, emitido = de_invitado(datetime.now(UTC))
    otro = emitir_token(datetime.now(UTC), timedelta(hours=24))
    usar(r, inv, tokens=[emitido, otro])
    evento = await ReservaState.on_load.fn(state(f"{UI}/reservas/7", sub=None, invitado=otro.token))
    assert redirect_url(evento).startswith("http://localhost:8001/api/v1/auth/refresh?next=")


async def test_usuario_con_la_reserva_de_su_navegador_como_invitado(usar):
    r, inv, emitido = de_invitado(datetime.now(UTC))
    usar(r, inv, tokens=[emitido])
    s = state(f"{UI}/reservas/7", invitado=emitido.token)  # con sesión del usuario y la cookie
    await ReservaState.on_load.fn(s)
    assert s.estado == "ok" and s.es_de_invitado is True


async def test_con_sesion_la_reserva_de_un_invitado_ajeno_no_existe(usar):
    r, inv, _ = de_invitado(datetime.now(UTC))
    usar(r, inv)
    s = state(f"{UI}/reservas/7")
    assert await ReservaState.on_load.fn(s) is None and s.estado == "no_encontrada"


# --- comprador invitado: datos, código y pago (etapa2-sales-checkout-invitado, design D9) ------------

ANA = DatosDeComprador.crear("Ana", "Pérez", "ana@example.com", "+5492215550101")
FORM = {"nombre": "Ana", "apellido": "Pérez", "email": "ana@example.com", "email_repetido": "ana@example.com"}


def verificacion(ahora: datetime, *, enviado_hace: int | None = 10, verificada: bool = False):
    v = VerificacionComprador.nueva(7, ANA, ahora)
    if enviado_hace is not None:
        enviado = ahora - timedelta(seconds=enviado_hace)
        v = v.con_codigo("h" * 64, enviado, ahora + timedelta(minutes=9))
    return v.verificada_sin_codigo(ahora) if verificada else v


@pytest.mark.parametrize(
    ("guardada", "paso"),
    [(None, "datos"), ("pendiente", "codigo"), ("verificada", "pagar")],
)
async def test_el_paso_depende_de_lo_guardado(usar, guardada, paso):
    ahora = datetime.now(UTC)
    r, inv, emitido = de_invitado(ahora - timedelta(minutes=1))
    v = {None: None, "pendiente": verificacion(ahora), "verificada": verificacion(ahora, verificada=True)}[guardada]
    usar(r, inv, tokens=[emitido], verificacion=v)
    s = state(f"{UI}/reservas/7", sub=None, invitado=emitido.token)
    await ReservaState.on_load.fn(s)
    assert s.paso_invitado == paso
    if guardada:
        assert (s.comprador_nombre, s.comprador_email, s.comprador_telefono) == (
            "Ana",
            "ana@example.com",
            "+5492215550101",
        )
    if guardada == "pendiente":
        assert 49 <= s.reenvio_segundos <= 51 and s.reenvio_desde_iso


def de_comprador(monkeypatch, **casos):
    """Un contenedor con los casos de uso del comprador falsos (`nombre=función(*args)`)."""
    c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
    llamadas: list[tuple] = []

    def caso(fn):
        class Caso:
            def ejecutar(self, *args):
                llamadas.append(args)
                return fn(*args)

        return Caso

    for nombre, fn in casos.items():
        setattr(c, nombre, caso(fn))

    async def notificador():
        return "notificador"

    async def pagos():
        return "pagos"

    c.notificador, c.pagos = notificador, pagos
    monkeypatch.setattr(container_module, "get_container", lambda: c)
    return llamadas


def state_invitado(token="tok-invitado", **kw):
    s = state(f"{UI}/reservas/7", sub=kw.pop("sub", None), invitado=token, **kw)
    s.__dict__.update(
        reserva_id=7,
        es_de_invitado=True,
        enviando=False,
        paso_invitado="datos",
        comprador_nombre="",
        comprador_apellido="",
        comprador_email="",
        comprador_telefono="",
        comprador_mensaje="",
        codigo_mensaje="",
        codigo_aviso="",
        reenvio_desde_iso="",
        reenvio_segundos=0,
        clave_checkout="",
        clave_checkout_reserva_id=0,
        pago_mensaje="",
        orden_id=0,
        checkout_url="",
    )
    return s


def falla(exc):
    def fn(*args):
        raise exc

    return fn


async def test_los_emails_no_coinciden(monkeypatch):
    llamadas = de_comprador(monkeypatch, guardar_comprador=lambda *a: None)
    s = state_invitado()
    await ReservaState.guardar_comprador.fn(s, {**FORM, "email_repetido": "otra@example.com"})
    assert s.comprador_mensaje == "Los emails no coinciden" and s.paso_invitado == "datos" and llamadas == []
    assert s.comprador_nombre == "Ana"  # el formulario conserva lo escrito


async def test_datos_invalidos(monkeypatch):
    llamadas = de_comprador(monkeypatch, guardar_comprador=lambda *a: None)
    s = state_invitado()
    await ReservaState.guardar_comprador.fn(s, {**FORM, "telefono": "221-555"})
    assert "E.164" in s.comprador_mensaje and llamadas == []


async def test_guardar_manda_el_codigo(monkeypatch):
    ahora = datetime.now(UTC)
    llamadas = de_comprador(monkeypatch, guardar_comprador=lambda *a: verificacion(ahora, enviado_hace=0))
    s = state_invitado()
    await ReservaState.guardar_comprador.fn(s, {**FORM, "email_repetido": "ANA@example.com "})
    ((reserva_id, token, datos, notificador),) = llamadas
    assert (reserva_id, token, datos.email, notificador) == (7, "tok-invitado", "ana@example.com", "notificador")
    assert s.paso_invitado == "codigo" and s.codigo_aviso == "Te mandamos un código a ana@example.com"
    assert s.reenvio_segundos > 55 and s.enviando is False


async def test_guardar_con_la_verificacion_apagada_va_a_pagar(monkeypatch):
    ahora = datetime.now(UTC)
    de_comprador(monkeypatch, guardar_comprador=lambda *a: verificacion(ahora, enviado_hace=None, verificada=True))
    s = state_invitado()
    await ReservaState.guardar_comprador.fn(s, FORM)
    assert s.paso_invitado == "pagar"


@pytest.mark.parametrize(
    ("error", "mensaje"),
    [
        (NotificacionesNoDisponibles("x"), "No pudimos enviar el código, probá de nuevo"),
        (ReenvioDemasiadoPronto(42), "Esperá 42 segundos para pedir otro código"),
    ],
)
async def test_guardar_sin_envio(monkeypatch, error, mensaje):
    de_comprador(monkeypatch, guardar_comprador=falla(error))
    s = state_invitado()
    await ReservaState.guardar_comprador.fn(s, FORM)
    assert s.comprador_mensaje == mensaje and s.paso_invitado == "datos" and s.enviando is False


@pytest.mark.parametrize(
    ("error", "mensaje"),
    [
        (NotificacionesNoDisponibles("x"), "No pudimos enviar el código, probá de nuevo"),
        (ReenvioDemasiadoPronto(30), "Esperá 30 segundos para pedir otro código"),
    ],
)
async def test_reenviar_falla(monkeypatch, error, mensaje):
    de_comprador(monkeypatch, reenviar_codigo=falla(error))
    s = state_invitado()
    s.paso_invitado = "codigo"
    await ReservaState.reenviar_codigo.fn(s)
    assert s.codigo_mensaje == mensaje and s.paso_invitado == "codigo"


async def test_reenviar(monkeypatch):
    ahora = datetime.now(UTC)
    llamadas = de_comprador(monkeypatch, reenviar_codigo=lambda *a: verificacion(ahora, enviado_hace=0))
    s = state_invitado()
    s.paso_invitado, s.comprador_email = "codigo", "ana@example.com"
    await ReservaState.reenviar_codigo.fn(s)
    assert llamadas == [(7, "tok-invitado", "notificador")]
    assert s.codigo_aviso == "Te mandamos un código nuevo a ana@example.com" and s.reenvio_segundos > 55


@pytest.mark.parametrize(
    ("error", "mensaje"),
    [
        (CodigoInvalido(4), "El código no es correcto. Te quedan 4 intentos."),
        (CodigoInvalido(1), "El código no es correcto. Te queda 1 intento."),
        (CodigoVencido("x"), "El código venció, pedí otro"),
        (IntentosAgotados("x"), "Se agotaron los intentos, pedí otro código"),
    ],
)
async def test_verificar_falla(monkeypatch, error, mensaje):
    de_comprador(monkeypatch, verificar_codigo=falla(error))
    s = state_invitado()
    s.paso_invitado = "codigo"
    await ReservaState.verificar_codigo.fn(s, {"codigo": "123456"})
    assert s.codigo_mensaje == mensaje and s.paso_invitado == "codigo"


async def test_verificar_formato(monkeypatch):
    llamadas = de_comprador(monkeypatch, verificar_codigo=lambda *a: None)
    s = state_invitado()
    s.paso_invitado = "codigo"
    await ReservaState.verificar_codigo.fn(s, {"codigo": "12ab"})
    assert s.codigo_mensaje == "El código tiene 6 dígitos" and llamadas == []


async def test_verificar_lleva_a_pagar(monkeypatch):
    ahora = datetime.now(UTC)
    llamadas = de_comprador(monkeypatch, verificar_codigo=lambda *a: verificacion(ahora, verificada=True))
    s = state_invitado()
    s.paso_invitado = "codigo"
    await ReservaState.verificar_codigo.fn(s, {"codigo": " 123456 "})
    assert llamadas == [(7, "tok-invitado", "123456")]
    assert s.paso_invitado == "pagar" and s.codigo_mensaje == ""


async def test_cambiar_datos():
    s = state_invitado()
    s.paso_invitado, s.codigo_mensaje = "codigo", "algo"
    ReservaState.cambiar_datos.fn(s)
    assert s.paso_invitado == "datos" and s.codigo_mensaje == ""


async def test_el_invitado_paga_con_su_token(monkeypatch):
    llamadas = de_comprador(
        monkeypatch,
        iniciar_checkout=lambda quien, rid, clave, pagos: SimpleNamespace(
            orden=SimpleNamespace(id=55, checkout_url="http://pagos/55")
        ),
    )
    s = state_invitado()
    s.paso_invitado = "pagar"
    assert redirect_url(await ReservaState.pagar.fn(s)) == "http://pagos/55"
    ((quien, rid, _, pagos),) = llamadas
    assert (quien, rid, pagos) == (QuienPaga(None, False, "tok-invitado"), 7, "pagos")
    assert s.orden_id == 55


async def test_un_customer_paga_la_reserva_de_su_navegador(monkeypatch):
    llamadas = de_comprador(
        monkeypatch,
        iniciar_checkout=lambda *a: SimpleNamespace(orden=SimpleNamespace(id=55, checkout_url="http://pagos/55")),
    )
    s = state_invitado(sub=DUENO)
    await ReservaState.pagar.fn(s)
    quien = llamadas[0][0]
    assert (quien.usuario_id, quien.puede_comprar, quien.token_invitado) == (uuid.UUID(DUENO), True, "tok-invitado")
    # el token de la sesión viaja para leer nombre y email en identity (etapa2-sales-compra-confirmada, D5)
    assert quien.access_token and quien.access_token.count(".") == 2


@pytest.mark.parametrize("roles", [("admin",), ("event_owner", "customer")])
async def test_un_admin_no_paga_la_reserva_de_un_invitado(monkeypatch, roles):
    llamadas = de_comprador(monkeypatch, iniciar_checkout=lambda *a: None)
    s = state_invitado(sub=str(uuid.uuid4()), roles=roles)
    assert await ReservaState.pagar.fn(s) is None
    assert s.pago_mensaje == "Tu usuario no puede comprar entradas." and llamadas == []


async def test_pagar_sin_verificar_vuelve_al_codigo(monkeypatch):
    de_comprador(monkeypatch, iniciar_checkout=falla(CompradorNoVerificado("x")))
    s = state_invitado()
    s.paso_invitado, s.comprador_email = "pagar", "ana@example.com"
    await ReservaState.pagar.fn(s)
    assert s.paso_invitado == "codigo" and s.pago_mensaje == "Primero verificá tu email"


def test_la_pagina_tiene_los_pasos_del_invitado():
    render = json.dumps(reserva_page().render(), default=str, ensure_ascii=False)
    for texto in ("Continuar", "Repet", "Reenviar el c", "Verificar", "Cambiar mis datos", "Email verificado"):
        assert texto in render, texto  # Reflex escapa los acentos
    assert "paso_invitado" in render and "verificacion_email" in render
    assert "Enviar el c" not in render and "El pago sin cuenta" not in render
