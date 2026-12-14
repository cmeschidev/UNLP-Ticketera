"""Página `/eventos/[evento_id]`: el State real (`Handler.fn`) sobre un objeto que imita al State.

Incluye la selección de lugares y la reserva (change de reservas), con `ReservarEntradas` simulado.
"""

import json
import uuid
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fabricas import config
from reflex.istate.data import ReflexURL

import sales.container as container_module
from sales.application.reservas import ResultadoReserva
from sales.container import Container
from sales.domain.errores import (
    AsientosNoDisponibles,
    DemasiadasReservasActivas,
    DemasiadosPedidos,
    EventoNoALaVenta,
    ReservaOcupada,
)
from sales.domain.inventario import InventarioDeEvento
from sales.domain.reservas import Reserva
from sales.domain.valores import EstadoAsiento, EstadoReserva, EstadoVenta
from sales.presentation.pages.evento import EventoDisponibilidadState, aplicar_seleccion, evento_id_de_url, evento_page
from sales.settings import SalesSettings
from ticketera_auth import StaticKeyProvider, load_config
from ticketera_auth.testing import generate_keypair, issue_token

UI = "http://localhost:3003"
KEYPAIR = generate_keypair("k-evento")
CLIENTE = "88888888-8888-4888-8888-888888888888"


def inventario(**cambios) -> InventarioDeEvento:
    return replace(InventarioDeEvento.desde_configuracion(config()), **cambios)


class ReservarFalso:
    """Imita a `ReservarEntradas`: devuelve la misma reserva para la misma clave, o lanza `errores`."""

    def __init__(self, errores=()):
        self.errores = list(errores)
        self.llamadas = []
        self.por_clave = {}

    def ejecutar(self, usuario, clave, evento_id, items):
        self.llamadas.append((usuario, clave, evento_id, items))
        if self.errores:
            raise self.errores.pop(0)
        if clave in self.por_clave:
            return ResultadoReserva(self.por_clave[clave], nueva=False)
        r = Reserva(
            len(self.por_clave) + 500, evento_id, usuario, EstadoReserva.PENDIENTE, None, None, clave.valor, "h"
        )
        self.por_clave[clave] = r
        return ResultadoReserva(r, nueva=True)


@pytest.fixture
def usar(monkeypatch):
    def _usar(evento: InventarioDeEvento | None = None, error: Exception | None = None, reservar=None):
        estado = {"evento": evento}

        @contextmanager
        def lectura():
            if error:
                raise error
            ev = estado["evento"]
            yield SimpleNamespace(obtener=lambda eid: ev if ev and eid == ev.evento_id else None)

        c = Container(SalesSettings(), load_config({}), key_provider=StaticKeyProvider(KEYPAIR.jwks))
        c.__dict__["lectura"] = lectura
        c.reservar = lambda: reservar
        monkeypatch.setattr(container_module, "get_container", lambda: c)
        return estado

    return _usar


def state(url: str, cookie: str = ""):
    s = SimpleNamespace(
        estado="cargando",
        evento_id=0,
        nombre="",
        fechas="",
        ventana="",
        aviso="",
        aviso_color="gray",
        a_la_venta=False,
        sectores=[],
        max_entradas=10,
        seleccion=[],
        cantidades={},
        resumen=[],
        total="",
        total_entradas=0,
        clave_intento="",
        enviando=False,
        mensaje="",
    )
    s.router = SimpleNamespace(url=ReflexURL(url), headers=SimpleNamespace(cookie=cookie))
    return s


async def cargar(url: str, cookie: str = ""):
    s = state(url, cookie)
    resultado = await EventoDisponibilidadState.on_load.fn(s)
    assert resultado is None  # nunca redirige (página pública, también sin sesión)
    return s


def test_la_pagina_se_construye():
    assert evento_page() is not None


@pytest.mark.parametrize(
    ("url", "esperado"),
    [
        (f"{UI}/eventos/101", "101"),
        (f"{UI}/eventos/101/", "101"),
        (f"{UI}/eventos/e-1", "e-1"),
        (f"{UI}/eventos/3f2b8c1e-9a4d-4e7b-8c2f-1d5e6a7b8c9d", "3f2b8c1e-9a4d-4e7b-8c2f-1d5e6a7b8c9d"),
        (f"{UI}/otra/101", None),
        (f"{UI}/eventos/{'x' * 37}", None),
        (f"{UI}/eventos/e.1", None),
        (f"{UI}/eventos/a%20b", None),
    ],
)
def test_evento_id_de_url(url, esperado):
    assert evento_id_de_url(url) == esperado


async def test_evento_a_la_venta(usar):
    inv = inventario()
    platea, campo = inv.sectores
    asientos = list(platea.asientos)
    asientos[3] = replace(asientos[3], estado=EstadoAsiento.RESERVADO)
    asientos[5] = replace(asientos[5], estado=EstadoAsiento.VENDIDO)
    inv = replace(
        inv,
        sectores=(
            replace(platea, asientos=tuple(asientos), cantidad_reservada=1, cantidad_vendida=1),
            replace(campo, cantidad_vendida=50),
        ),
    )
    usar(inv)
    s = await cargar(f"{UI}/eventos/101")

    assert s.estado == "ok" and s.nombre == "Recital X"
    assert (s.aviso, s.aviso_color) == ("A la venta", "green")
    assert "h" in s.fechas and s.ventana.startswith("Venta: del ")
    platea_v, campo_v = s.sectores
    assert (platea_v.nombre, platea_v.tipo, platea_v.precio, platea_v.numerado) == (
        "Platea",
        "Numerado",
        "$ 15.000,00",
        True,
    )
    assert platea_v.disponibles == "8 disponibles de 10"
    assert [f.fila for f in platea_v.filas] == ["A", "B"]
    fila_a = platea_v.filas[0].asientos
    assert [a.numero for a in fila_a] == [1, 2, 3, 4, 5]
    assert (fila_a[3].estado, fila_a[3].simbolo, fila_a[3].etiqueta) == (
        "RESERVADO",
        "◐",
        "Fila A, asiento 4: Reservado",
    )
    vendido = platea_v.filas[1].asientos[0]
    assert (vendido.estado, vendido.simbolo, vendido.etiqueta) == ("VENDIDO", "●", "Fila B, asiento 1: Vendido")
    assert fila_a[0].simbolo == "○" and fila_a[0].etiqueta.endswith("Disponible")
    assert (campo_v.tipo, campo_v.disponibles, campo_v.numerado, campo_v.filas) == (
        "General",
        "150 disponibles de 200",
        False,
        [],
    )
    assert campo_v.porcentaje == 75


@pytest.mark.parametrize(
    ("estado", "aviso"),
    [
        (EstadoVenta.CANCELADO, "Evento cancelado"),
        (EstadoVenta.SUSPENDIDO, "Evento suspendido"),
        (EstadoVenta.PENDIENTE, "Ventas no habilitadas"),
    ],
)
async def test_evento_que_no_esta_a_la_venta(usar, estado, aviso):
    usar(inventario(estado=estado))
    s = await cargar(f"{UI}/eventos/101")
    assert s.estado == "ok" and s.aviso == aviso and len(s.sectores) == 2  # igual muestra la disponibilidad


async def test_ventas_no_iniciadas_y_cerradas(usar):
    from datetime import UTC, datetime

    from sales.domain.valores import VentanaDeVentas

    ahora = datetime.now(UTC)
    base = inventario()
    usar(replace(base, ventas=VentanaDeVentas(ahora + timedelta(days=1), base.inicia_en)))
    assert (await cargar(f"{UI}/eventos/101")).aviso == "Ventas no iniciadas"

    inicia = ahora - timedelta(hours=1)
    usar(
        replace(
            base,
            inicia_en=inicia,
            finaliza_en=inicia + timedelta(hours=3),
            ventas=VentanaDeVentas(inicia - timedelta(days=5), inicia),
        )
    )
    assert (await cargar(f"{UI}/eventos/101")).aviso == "Ventas cerradas"


@pytest.mark.parametrize("url", [f"{UI}/eventos/999999", f"{UI}/eventos/abc"])
async def test_evento_inexistente(usar, url):
    usar(inventario())
    assert (await cargar(url)).estado == "no_encontrado"


async def test_base_caida_muestra_un_aviso(usar):
    usar(error=OSError("sin base"))
    assert (await cargar(f"{UI}/eventos/101")).estado == "error"


# --- selección y reserva ------------------------------------------------------------------------


def ids_platea(s):
    return [a.asiento_id for f in s.sectores[0].filas for a in f.asientos]


def alternar(s, asiento_id):
    EventoDisponibilidadState.alternar_asiento.fn(s, asiento_id)


def cantidad(s, delta):
    EventoDisponibilidadState.cambiar_cantidad.fn(s, s.sectores[1].sector_id, delta)


async def reservar(s):
    return [e async for e in EventoDisponibilidadState.reservar.fn(s)]


def redirect_url(evento) -> str:
    args = dict((k._js_expr, v._js_expr) for k, v in evento.args)
    return json.loads(args["path"])


def cookie(roles=("customer",), sub=CLIENTE):
    return f"access_token={issue_token(KEYPAIR, sub=sub, roles=list(roles))}"


async def test_seleccion_y_total(usar):
    inv = inventario()
    platea = inv.sectores[0]
    asientos = list(platea.asientos)
    asientos[2] = replace(asientos[2], estado=EstadoAsiento.RESERVADO)
    usar(replace(inv, sectores=(replace(platea, asientos=tuple(asientos), cantidad_reservada=1), inv.sectores[1])))
    s = await cargar(f"{UI}/eventos/101")
    a1, a2, a3 = ids_platea(s)[:3]
    assert s.a_la_venta and s.total_entradas == 0 and s.total == "$ 0,00"

    alternar(s, a1)
    alternar(s, a2)
    alternar(s, a3)  # RESERVADO: no se puede seleccionar
    cantidad(s, +1)
    cantidad(s, +1)
    assert s.seleccion == [a1, a2] and s.total_entradas == 4
    assert s.total == "$ 46.000,00"
    assert s.resumen == ["2 × Platea (A1, A2): $ 30.000,00", "2 × Campo: $ 16.000,00"]
    assert [a.seleccionado for a in s.sectores[0].filas[0].asientos][:3] == [True, True, False]
    assert s.sectores[1].cantidad == 2

    alternar(s, a1)  # deseleccionar
    cantidad(s, -5)  # no baja de 0
    assert s.seleccion == [a2] and s.sectores[1].cantidad == 0 and s.total_entradas == 1


async def test_maximo_de_entradas_por_compra(usar):
    usar(inventario())
    s = await cargar(f"{UI}/eventos/101")
    for _ in range(12):
        cantidad(s, +1)
    assert s.total_entradas == 10 and "hasta 10 entradas" in s.mensaje
    alternar(s, ids_platea(s)[0])
    assert s.seleccion == []


async def test_fuera_de_la_venta_no_hay_seleccion(usar):
    usar(inventario(estado=EstadoVenta.CANCELADO))
    s = await cargar(f"{UI}/eventos/101")
    alternar(s, ids_platea(s)[0])
    cantidad(s, +1)
    assert not s.a_la_venta and s.seleccion == [] and s.total_entradas == 0
    assert await reservar(s) == []


def test_controles_solo_si_esta_a_la_venta():
    """Los controles de selección y el botón "Reservar" están condicionados a `a_la_venta`."""
    render = json.dumps(evento_page().render(), default=str)
    assert "Reservar" in render and "a_la_venta" in render


async def test_reserva_exitosa(usar):
    falso = ReservarFalso()
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", cookie())
    alternar(s, ids_platea(s)[0])
    cantidad(s, +2)
    eventos = await reservar(s)
    assert redirect_url(eventos[-1]) == "/reservas/500"
    ((usuario, clave, evento_id, items),) = falso.llamadas
    assert usuario == uuid.UUID(CLIENTE) and evento_id == "101"
    assert [(i.sector_evento_id, i.asiento_evento_id, i.cantidad) for i in items] == [
        (s.sectores[0].sector_id, ids_platea(s)[0], None),
        (s.sectores[1].sector_id, None, 2),
    ]
    assert s.enviando is False


async def test_doble_clic_crea_una_sola_reserva(usar):
    falso = ReservarFalso()
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", cookie())
    alternar(s, ids_platea(s)[0])
    primero = await reservar(s)
    segundo = await reservar(s)
    assert redirect_url(primero[-1]) == redirect_url(segundo[-1]) == "/reservas/500"
    assert falso.llamadas[0][1] == falso.llamadas[1][1]  # misma K1
    assert len(falso.por_clave) == 1


async def test_cambiar_la_seleccion_cambia_la_clave(usar):
    falso = ReservarFalso(errores=[ReservaOcupada("lock")])
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", cookie())
    alternar(s, ids_platea(s)[0])
    await reservar(s)
    clave = s.clave_intento
    assert clave and "Intentá de nuevo" in s.mensaje and s.seleccion  # 503: conserva selección y K1
    alternar(s, ids_platea(s)[1])
    assert s.clave_intento == ""
    await reservar(s)
    assert falso.llamadas[1][1].valor != uuid.UUID(clave)


class ReservarInvitadoFalso(ReservarFalso):
    """Además imita `ejecutar_invitado`: sin token vigente emite `T-<n>` y lo entrega por `al_emitir`
    antes de fallar o reservar, como el caso de uso real."""

    def __init__(self, errores=(), vigentes=()):
        super().__init__(errores)
        self.vigentes = set(vigentes)
        self.pedidos = []
        self.emitidos = 0

    def ejecutar_invitado(self, pedido, clave, evento_id, items, al_emitir=None):
        self.pedidos.append(pedido)
        token, emitido = pedido.token, None
        if token not in self.vigentes:
            self.emitidos += 1
            token = emitido = f"T-{self.emitidos}"
            self.vigentes.add(token)
            al_emitir(token)
        if self.errores:
            raise self.errores.pop(0)
        r = Reserva(
            600 + len(self.pedidos),
            evento_id,
            None,
            EstadoReserva.PENDIENTE,
            None,
            None,
            clave.valor,
            "h",
            invitado_id=uuid.uuid4(),
        )
        return ResultadoReserva(r, nueva=True, token_emitido=emitido)


ENTREGA = "http://localhost:8003/api/v1/invitado/sesion?token="


async def test_sin_sesion_reserva_como_invitado_y_entrega_la_cookie(usar):
    falso = ReservarInvitadoFalso()
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101")
    s.router.session = SimpleNamespace(client_ip="10.3.3.3")
    alternar(s, ids_platea(s)[0])
    eventos = await reservar(s)
    # Sin pasar por el login: la API escribe la cookie y vuelve a la reserva.
    assert redirect_url(eventos[-1]) == ENTREGA + "T-1&next=%2Freservas%2F601"
    ((pedido),) = falso.pedidos
    assert (pedido.token, pedido.ip) == (None, "10.3.3.3")
    assert falso.llamadas == []  # no reservó como usuario


async def test_invitado_con_cookie_va_directo_a_la_reserva(usar):
    falso = ReservarInvitadoFalso(vigentes={"T-cookie"})
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", "tiketear_invitado=T-cookie")
    alternar(s, ids_platea(s)[0])
    eventos = await reservar(s)
    assert redirect_url(eventos[-1]) == "/reservas/601"
    assert falso.pedidos[0].token == "T-cookie" and falso.emitidos == 0


async def test_reintento_tras_asiento_tomado_reusa_el_token(usar):
    inv = inventario()
    usar(inv)
    s = await cargar(f"{UI}/eventos/101")
    a1, a2 = ids_platea(s)[:2]
    falso = ReservarInvitadoFalso(errores=[AsientosNoDisponibles([a1])])
    container_module.get_container().reservar = lambda: falso
    alternar(s, a1)
    alternar(s, a2)
    await reservar(s)
    assert "Platea A1" in s.mensaje and s.seleccion == [a2]
    eventos = await reservar(s)
    assert falso.emitidos == 1  # el segundo intento usa el token del primero
    assert falso.pedidos[1].token == "T-1"
    assert redirect_url(eventos[-1]) == ENTREGA + "T-1&next=%2Freservas%2F602"


async def test_invitado_al_limite_de_reservas_activas(usar):
    falso = ReservarInvitadoFalso(errores=[DemasiadasReservasActivas("x")], vigentes={"T-cookie"})
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", "tiketear_invitado=T-cookie")
    alternar(s, ids_platea(s)[0])
    eventos = await reservar(s)
    assert eventos and all(e is None for e in eventos)  # no redirige
    assert s.mensaje == "Ya tenés 2 reservas sin pagar. Pagalas o esperá a que venzan para reservar otra."
    assert s.seleccion  # conserva la selección


async def test_invitado_con_demasiados_pedidos(usar):
    falso = ReservarInvitadoFalso(errores=[DemasiadosPedidos(60)], vigentes={"T-cookie"})
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", "tiketear_invitado=T-cookie")
    alternar(s, ids_platea(s)[0])
    await reservar(s)
    assert s.mensaje == "Hiciste muchas reservas seguidas. Probá de nuevo en unos minutos."


async def test_sesion_vencida_renueva_y_no_reserva_como_invitado(usar):
    """Con un access token que no valida, la página renueva la sesión como siempre (design D3)."""
    falso = ReservarInvitadoFalso()
    usar(inventario(), reservar=falso)
    vencido = issue_token(KEYPAIR, sub=CLIENTE, roles=["customer"], ttl_seconds=-60)
    s = await cargar(f"{UI}/eventos/101", f"access_token={vencido}")
    alternar(s, ids_platea(s)[0])
    eventos = await reservar(s)
    assert redirect_url(eventos[0]).startswith("http://localhost:8001/api/v1/auth/refresh?next=")
    assert "eventos%2F101" in redirect_url(eventos[0])
    assert falso.pedidos == [] and falso.llamadas == []


async def test_con_sesion_y_cookie_de_invitado_reserva_el_usuario(usar):
    falso = ReservarInvitadoFalso(vigentes={"T-cookie"})
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", f"{cookie()}; tiketear_invitado=T-cookie")
    alternar(s, ids_platea(s)[0])
    eventos = await reservar(s)
    assert redirect_url(eventos[-1]) == "/reservas/500"
    assert falso.pedidos == [] and falso.llamadas[0][0] == uuid.UUID(CLIENTE)


async def test_sin_rol_customer(usar):
    falso = ReservarFalso()
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", cookie(roles=("event_owner",)))
    alternar(s, ids_platea(s)[0])
    assert await reservar(s) == []
    assert s.mensaje == "Tu usuario no puede comprar entradas." and falso.llamadas == []


@pytest.mark.parametrize("roles", [("admin",), ("admin", "customer"), ("event_owner", "customer")])
async def test_un_admin_no_reserva(usar, roles):
    """Ni un admin (D1 de admin-sin-customer) ni un event owner compran, aunque tengan `customer`."""
    falso = ReservarFalso()
    usar(inventario(), reservar=falso)
    s = await cargar(f"{UI}/eventos/101", cookie(roles=roles))
    alternar(s, ids_platea(s)[0])
    assert await reservar(s) == []
    assert s.mensaje == "Tu usuario no puede comprar entradas." and falso.llamadas == []


async def test_asiento_tomado_por_otro(usar):
    inv = inventario()
    estado = usar(inv)
    s = await cargar(f"{UI}/eventos/101", cookie())
    a1, a2 = ids_platea(s)[:2]
    platea = inv.sectores[0]
    ocupado = replace(
        platea,
        asientos=(replace(platea.asientos[0], estado=EstadoAsiento.RESERVADO), *platea.asientos[1:]),
        cantidad_reservada=1,
    )
    estado["evento"] = replace(inv, sectores=(ocupado, inv.sectores[1]))
    container_module.get_container().reservar = lambda: ReservarFalso(errores=[AsientosNoDisponibles([a1])])
    alternar(s, a1)
    alternar(s, a2)
    eventos = await reservar(s)
    assert eventos and all(e is None for e in eventos)  # no redirige
    assert "Platea A1" in s.mensaje and s.seleccion == [a2]
    assert s.sectores[0].filas[0].asientos[0].estado == "RESERVADO"
    assert s.sectores[0].filas[0].asientos[1].seleccionado is True


async def test_evento_que_cerro_la_venta_mientras_tanto(usar):
    inv = inventario()
    estado = usar(inv, reservar=ReservarFalso(errores=[EventoNoALaVenta("el evento 101 no está a la venta")]))
    s = await cargar(f"{UI}/eventos/101", cookie())
    alternar(s, ids_platea(s)[0])
    estado["evento"] = replace(inv, estado=EstadoVenta.CANCELADO)
    await reservar(s)
    assert s.mensaje.startswith("El evento 101 no está a la venta") and s.a_la_venta is False


def test_aplicar_seleccion_sin_sectores():
    s = SimpleNamespace(sectores=[], seleccion=[], cantidades={})
    aplicar_seleccion(s)
    assert (s.total, s.total_entradas, s.resumen) == ("$ 0,00", 0, [])
